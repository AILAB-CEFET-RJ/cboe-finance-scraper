"""Absolute, auditable slots. Late or unattempted observations are never hidden."""
import asyncio
from datetime import datetime, timedelta, timezone, date
import math
import json
from bisect import bisect_right
from time import monotonic, monotonic_ns
from uuid import uuid4

from .calendar import parse_utc, slot_count
from .contract import decode_marker, pilot_gaps
from .parsing import InvalidCapture, decode_state, parse_snapshot, source_data
from .store import EvidenceWriteError, utc_now


async def capture_one(journal, provider, contract, symbol, slot, scheduled, gate, session_date=None):
    attempt_id = str(uuid4())
    journal.begin(attempt_id, slot, symbol, scheduled.isoformat())
    snapshot = None
    started = monotonic_ns()
    result = {'scheduled_utc': scheduled.isoformat()}
    try:
        async with gate:
            snapshot = await provider.sample(symbol)
        result.update(dom_read_completed_utc=snapshot['dom_read_completed_utc'],
                      dom_read_started_utc=snapshot['dom_read_started_utc'],
                      source_response_id=snapshot.get('source_response_id'),
                      source_response_matches_state=snapshot.get('source_response_matches_state', False))
        parsed = parse_snapshot(snapshot, symbol, contract['source_market'])
        if contract.get('book_row_semantics') == 'price_level':
            for side in ('asks', 'bids'):
                if len({row['price'] for row in parsed['book'] if row['side'] == side}) < 5:
                    raise InvalidCapture('fewer_than_five_distinct_price_levels')
        parsed['venue_mic'] = contract['venue_mic']
        parsed['source_timestamp_utc'] = decode_marker(parsed['source_update_marker_raw'], contract, session_date)
        parsed['source_clock_semantics'] = contract['clock']['kind']
        timing = snapshot.get('source_response_timing') or {}
        receipt = timing.get('response_end_utc')
        read = parse_utc(snapshot['dom_read_completed_utc'])
        age = (read-parse_utc(receipt)).total_seconds() if receipt else None
        result.update(source_response_end_utc=receipt, source_response_age_seconds=age,
                      dom_schedule_lateness_seconds=(read-scheduled).total_seconds(),
                      attempt_duration_ns=monotonic_ns()-started)
        if age is not None and age < 0:
            result['clock_inconsistency'] = True
        journal.finish(attempt_id, 'captured', result, snapshot=snapshot, parsed=parsed)
    except (asyncio.CancelledError, KeyboardInterrupt):
        journal.finish(attempt_id, 'interrupted', {'reason': 'cancelled', **result}, snapshot=snapshot)
        raise
    except (InvalidCapture, ValueError) as exc:
        journal.finish(attempt_id, 'rejected', {'error': str(exc), **result}, snapshot=snapshot)
    except EvidenceWriteError:
        raise
    except Exception as exc:
        # Storage failures propagate if even this transaction cannot commit.
        journal.finish(attempt_id, 'failed', {'error': f'{type(exc).__name__}: {exc}', **result}, snapshot=snapshot)


def slots_due_to_skip(now_mono, target_mono, interval):
    return max(0, math.floor((now_mono-target_mono)/interval))


async def run_schedule(journal, provider, contract, symbols, start, end, interval, *, concurrency=6,
                       stop=None, session_date=None):
    count = slot_count(start, end, interval)
    gate = asyncio.Semaphore(concurrency)
    base_wall = datetime.now(timezone.utc)
    base_mono = monotonic()
    existing = journal.occupied_slots()
    for slot in range(count):
        if stop is not None and stop.is_set():
            break
        scheduled = start+timedelta(seconds=slot*interval)
        target = base_mono+(scheduled-base_wall).total_seconds()
        if target > monotonic():
            delay = target-monotonic()
            if stop is not None:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delay)
                    break
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(delay)
        pending = [symbol for symbol in symbols if (slot, symbol) not in existing]
        if not pending:
            continue
        if slots_due_to_skip(monotonic(), target, interval):
            for symbol in pending:
                attempt_id = str(uuid4())
                journal.begin(attempt_id, slot, symbol, scheduled.isoformat())
                journal.finish(attempt_id, 'missed', {'reason': 'slot_deadline_elapsed'})
            continue
        outcomes = await asyncio.gather(*(capture_one(journal, provider, contract, symbol, slot, scheduled,
                                           gate, session_date) for symbol in pending), return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome
        journal.event('slot_completed', {'slot': slot, 'scheduled_utc': scheduled.isoformat()})


def summarize(journal):
    meta = journal.metadata()
    plan, contract = meta['plan'], meta['contract']
    start, end = parse_utc(plan['start_utc']), parse_utc(plan['end_utc'])
    interval, symbols = plan['interval_seconds'], plan['symbols']
    count = slot_count(start, end, interval)
    window = plan.get('session')
    regular_slots = {slot for slot in range(count)
                     if window and parse_utc(window['open_utc']) <= start+timedelta(seconds=slot*interval) < parse_utc(window['close_utc'])}
    statuses, confirmed = journal.counts(), {}
    recorded = sum(statuses.values())
    for symbol, completed in journal.confirmation_times():
        stamp = parse_utc(completed)
        confirmed[symbol] = min(stamp, confirmed.get(symbol, stamp))
    events = {symbol: [] for symbol in symbols}
    failures = {}
    for response in journal.source_responses():
        if response['symbol'] not in events:
            continue
        available = parse_utc(response['available_utc'])
        raw_receipt = response['timing'].get('response_end_utc')
        receipt = parse_utc(raw_receipt) if raw_receipt else None
        good = False
        try:
            if response['status'] != 200 or response['error']:
                raise InvalidCapture('unsuccessful_source_response')
            parsed = decode_state(source_data(json.loads(response['body']), contract['source_market']),
                                  response['symbol'], contract['source_market'])
            if contract.get('book_row_semantics') == 'price_level':
                for side in ('asks', 'bids'):
                    if len({row['price'] for row in parsed['book'] if row['side'] == side}) < 5:
                        raise InvalidCapture('fewer_than_five_distinct_price_levels')
            decode_marker(parsed['source_update_marker_raw'], contract,
                          date.fromisoformat(window['date']) if window else None)
            if receipt is None or receipt > available:
                raise InvalidCapture('missing_or_inconsistent_response_clock')
            good = True
        except (ValueError, TypeError, KeyError) as exc:
            reason = str(exc)
            failures[reason] = failures.get(reason, 0)+1
        events[response['symbol']].append((available, receipt, good))
    # Source-response bodies have their own observed availability. A DOM read
    # after t must never make that response retrospectively available at t.
    clocks = {symbol: [event[0] for event in items] for symbol, items in events.items()}
    valid = {symbol: 0 for symbol in symbols}
    exclusions = {symbol: {} for symbol in symbols}
    streak = dict.fromkeys(symbols, 0)
    longest = streak.copy()
    joint, spreads = 0, []
    for slot in sorted(regular_slots):
        point = start+timedelta(seconds=slot*interval)
        receipts = []
        for symbol in symbols:
            idx = bisect_right(clocks[symbol], point)-1
            if idx < 0:
                reason = 'no_response'
            elif symbol not in confirmed or confirmed[symbol] > point:
                reason = 'identity_unconfirmed'
            else:
                available, receipt, good = events[symbol][idx]
                if not good:
                    reason = 'invalid_response'
                elif (point-receipt).total_seconds() > 10:
                    reason = 'stale_receipt'
                else:
                    valid[symbol] += 1
                    receipts.append(receipt)
                    streak[symbol] = 0
                    continue
            exclusions[symbol][reason] = exclusions[symbol].get(reason, 0) + 1
            streak[symbol] += 1
            longest[symbol] = max(longest[symbol], streak[symbol])
        if len(receipts) == len(symbols):
            joint += 1
            spreads.append((max(receipts)-min(receipts)).total_seconds())
    spreads.sort()
    spread95 = spreads[max(0, math.ceil(.95*len(spreads))-1)] if spreads else None
    gaps = pilot_gaps(contract, plan.get('host_clock_uncertainty_seconds'))
    full_window = bool(window and not window['early_close'] and start <= parse_utc(window['open_utc'])-timedelta(minutes=15)
                       and end >= parse_utc(window['close_utc'])+timedelta(minutes=1))
    expected = len(regular_slots)
    checks = {'full_regular_session_scheduled': full_window,
              'all_nominal_slots_accounted_for': recorded == count*len(symbols),
              'source_contract_and_host_clock_identified': not gaps,
              'minimum_per_asset_coverage_99_percent': bool(expected and all(value/expected >= .99 for value in valid.values())),
              'joint_coverage_95_percent': bool(expected and joint/expected >= .95),
              'joint_capture_spread_p95_at_most_5_seconds': spread95 is not None and spread95 <= 5}
    return {'schema_version': 2, 'status': 'collection_report', 'generated_utc': utc_now(),
            'mode': plan['mode'], 'full_session_eligibility_assessed': plan['mode'] == 'pilot',
            'pilot_day_accepted': plan['mode'] == 'pilot' and all(checks.values()),
            'pilot_completed_two_days': False, 'training_ready': False,
            'financial_outcomes_computed': False, 'source_contract_gaps': gaps,
            'planned_slots': count, 'planned_asset_slots': count*len(symbols),
            'recorded_asset_slots': recorded, 'unrecorded_asset_slots': count*len(symbols)-recorded,
            'attempt_statuses': statuses, 'regular_slots': expected, 'valid_regular_points_by_asset': valid,
            'excluded_regular_points_by_asset': exclusions, 'longest_gap_slots_by_asset': longest,
            'jointly_valid_regular_points': joint, 'joint_capture_spread_p95_seconds': spread95,
            'coverage_time_basis': 'source_response_available_at_or_before_nominal_point',
            'source_response_quality_failures': failures,
            'checks': checks, 'source_event_identity_inferred_from_polling': False}


def assess_two_days(journals):
    if len(journals) != 2:
        raise ValueError('Exactly two journals required')
    metadata = [journal.metadata() for journal in journals]
    dates = [item['plan']['session']['date'] if item['plan'].get('session') else None for item in metadata]
    if None in dates or len(set(dates)) != 2:
        raise ValueError('Two distinct session dates required')
    for key in ('contract', 'code_sha256'):
        if metadata[0][key] != metadata[1][key]:
            raise ValueError('Pilot days must use the same contract and collector code')
    reports = [summarize(journal) for journal in journals]
    return {'status': 'two_day_pilot_assessment', 'session_dates': dates,
            'pilot_completed_two_days': all(report['pilot_day_accepted'] for report in reports),
            'days': reports, 'training_ready': False, 'financial_outcomes_computed': False}
