"""Diagnostic collection, calendar planning and gated full-session pilot."""
import argparse
import asyncio
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import re
import signal
import sys
from time import monotonic
from zoneinfo import ZoneInfo

from .browser import ViewerPages
from .calendar import session, parse_utc
from .operations import Health, audit, file_hash, inventory, seal, session_window, verify
from .contract import STUDY_SYMBOLS, DEFAULT_CONTRACT, load_contract, pilot_gaps
from .runner import assess_two_days, run_schedule, summarize
from .store import Journal, atomic_json, utc_now, writer_lease


async def heartbeat(journal, done, stop, health, provider):
    started = monotonic()
    while not done.is_set():
        try:
            await asyncio.wait_for(done.wait(), timeout=30)
        except asyncio.TimeoutError:
            if health:
                try:
                    health.sample('during', journal)
                    if health.failure:
                        stop.set()
                        return
                    now = datetime.now(timezone.utc)
                    stale = [symbol for symbol in provider.pages
                             if symbol not in provider.latest or (now - parse_utc(
                                 provider.latest[symbol]['timing']['host_response_observed_utc']
                             )).total_seconds() > 60]
                    if stale:
                        print(json.dumps({'warning': 'missing_recent_response', 'symbols': stale}), flush=True)
                except Exception:
                    stop.set()
                    raise
            print(json.dumps({'status': 'collection_alive', 'elapsed_seconds': round(monotonic()-started),
                              'attempt_statuses': journal.counts()}), flush=True)


def code_hashes():
    root = Path(__file__).resolve().parents[1]
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob('*.py'))}


def validate_output(root):
    legacy = Path(__file__).resolve().parents[2]/'data'/'raw'
    resolved = root.resolve()
    if resolved == legacy or legacy in resolved.parents:
        raise ValueError('Legacy raw directory cannot be used as a v2 destination')


async def execute(args):
    contract = load_contract(args.contract)
    supervised = args.command == 'session'
    root = args.output
    validate_output(root)
    health = None
    if supervised:
        window, start, end = session_window(args.date)
        if tuple(contract['symbols']) != STUDY_SYMBOLS or args.symbols or args.interval_seconds != 5:
            raise ValueError('Session requires the fixed 18 assets and 5-second grid')
        if not math.isfinite(args.reserve_gib) or args.reserve_gib <= 0:
            raise ValueError('Positive disk reserve required')
        root = root / args.date.isoformat()
        validate_output(root)
        now = datetime.now(timezone.utc)
        if now >= end or (not args.resume and now > start):
            raise ValueError('Session window missed')
        if args.resume and not (root / 'captures.sqlite3').is_file():
            raise FileNotFoundError('No session to resume')
        health = Health(root, args.clock_reader, args.reserve_gib)
    if not args.resume and root.exists() and any(item.name != '.writer.lock' for item in root.iterdir()):
        raise FileExistsError('Choose a new output directory or use --resume')
    if args.command == 'pilot':
        gaps = pilot_gaps(contract, args.clock_uncertainty_seconds)
        if gaps:
            raise ValueError('Pilot prerequisites unresolved: '+', '.join(gaps))
    with writer_lease(root), ExitStack() as resources:
        if (root / 'manifest.json').exists():
            raise ValueError('Sealed session cannot be resumed')
        if health:
            initial = health.sample('before')
            if health.failure:
                raise RuntimeError(health.failure)
        journal = Journal(root, create=not args.resume)
        # Keep one connection open so WAL does not close after each commit.
        resources.enter_context(journal.connection())
        if args.resume:
            previous = journal.metadata()
            if previous['contract'] != contract or previous['code_sha256'] != code_hashes():
                raise ValueError('Resume requires the same contract and collector code')
            plan = previous['plan']
            if plan['mode'] != args.command:
                raise ValueError('Resume mode differs from original run')
            if supervised and (plan['session'] != window or plan['clock_reader_sha256'] != file_hash(health.reader)
                               or plan['reserve_gib'] != args.reserve_gib):
                raise ValueError('Resume requires original session and health settings')
            journal.event('recovery', {'interrupted_attempts': journal.recover()})
        else:
            symbols = args.symbols.split(',') if args.symbols else contract['symbols']
            if not symbols or len(set(symbols)) != len(symbols) or any(not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,9}', symbol) for symbol in symbols):
                raise ValueError('Unique uppercase stock symbols required')
            now = datetime.now(timezone.utc)
            day = args.date if supervised or args.command == 'pilot' else now.astimezone(ZoneInfo('America/New_York')).date()
            window = session(day)
            if args.command == 'pilot':
                if args.symbols or args.interval_seconds != 5:
                    raise ValueError('Pilot fixes the 18 assets and 5-second grid')
                if not window or window['early_close']:
                    raise ValueError('Pilot requires a full regular session')
                start = parse_utc(window['open_utc'])-timedelta(minutes=15)
                end = parse_utc(window['close_utc'])+timedelta(minutes=1)
                if now > start:
                    raise ValueError('Start pilot before its pre-open window')
            elif not supervised:
                start, end = now, now+timedelta(seconds=args.duration_seconds)
            plan = {'mode': args.command, 'symbols': symbols, 'session': window,
                    'start_utc': start.isoformat(), 'end_utc': end.isoformat(),
                    'interval_seconds': args.interval_seconds, 'concurrency': args.concurrency,
                    'host_clock_uncertainty_seconds': args.clock_uncertainty_seconds}
            if supervised:
                plan.update(clock_reader_sha256=file_hash(health.reader), reserve_gib=args.reserve_gib)
            for key, value in [('plan', plan), ('contract', contract), ('code_sha256', code_hashes()),
                               ('runtime', {'python': sys.version, 'versions': {
                                   name: importlib.metadata.version(name) for name in
                                   ('playwright', 'beautifulsoup4', 'exchange-calendars')}})]:
                journal.set_metadata(key, value)
        start, end = parse_utc(plan['start_utc']), parse_utc(plan['end_utc'])
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        outcome = 'completed'
        done = asyncio.Event()
        provider = ViewerPages(journal, plan['symbols'], contract['source_market'],
                               executable_path=args.browser_binary)
        if health:
            journal.event('health', initial)
        alive = asyncio.create_task(heartbeat(journal, done, stop, health, provider))
        alive.add_done_callback(lambda task: stop.set() if not done.is_set() else None)
        print(json.dumps({'status': 'collector_started', 'mode': plan['mode'], 'symbols': plan['symbols']}), flush=True)
        try:
            async with provider:
                await run_schedule(journal, provider, contract, plan['symbols'], start, end,
                                   plan['interval_seconds'], concurrency=plan['concurrency'], stop=stop,
                                   session_date=date.fromisoformat(plan['session']['date']) if plan['session'] else None)
            if stop.is_set():
                outcome = 'interrupted'
        except BaseException:
            outcome = 'failed'
            raise
        finally:
            done.set()
            heartbeat_result = await asyncio.gather(alive, return_exceptions=True)
            if isinstance(heartbeat_result[0], BaseException):
                outcome = 'failed'
                journal.event('heartbeat_error', {'error': str(heartbeat_result[0])})
            if health:
                health.sample('after', journal)
                if health.failure:
                    outcome = 'failed'
            journal.event('run_ended', {'state': outcome, 'at_utc': utc_now()})
            journal.recover()
            report = summarize(journal)
            report['execution_state'] = outcome
            if supervised:
                report['audit'] = audit(journal)
                report['session_date'] = args.date.isoformat()
                report['operational_checks_passed'] = (
                    outcome == 'completed'
                    and all(value for key, value in report['checks'].items()
                            if key != 'source_contract_and_host_clock_identified')
                    and not any(report['audit'][key] for key in (
                        'requests_without_response', 'responses_without_request', 'health_failures'))
                    and not report['attempt_statuses'].get('started')
                )
            atomic_json(root/'report.json', report)
            if supervised and outcome == 'completed':
                seal(journal)
            else:
                journal.checkpoint()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
            print(json.dumps(report, ensure_ascii=False))
    if outcome == 'failed':
        return 2
    return 130 if outcome == 'interrupted' else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    planning = sub.add_parser('preflight', help='Calendar/source inspection; no browser')
    planning.add_argument('--date', type=date.fromisoformat, required=True)
    planning.add_argument('--contract', type=Path, default=DEFAULT_CONTRACT)
    planning.add_argument('--clock-uncertainty-seconds', type=float)
    reporting = sub.add_parser('report', help='Read journal without collecting')
    reporting.add_argument('--output', type=Path, required=True)
    assessment = sub.add_parser('assess-pilot', help='Assess two recorded days; no new collection')
    assessment.add_argument('--runs', type=Path, nargs=2, required=True)
    listing = sub.add_parser('inventory', help='Verify scheduled dates including missing sessions')
    listing.add_argument('--output', type=Path, required=True)
    listing.add_argument('--first', type=date.fromisoformat, required=True)
    listing.add_argument('--last', type=date.fromisoformat, required=True)
    verification = sub.add_parser('verify', help='Verify sealed session or backup offline')
    verification.add_argument('--output', type=Path, required=True)
    for name in ('collect', 'pilot', 'session'):
        command = sub.add_parser(name)
        command.add_argument('--output', type=Path, required=True)
        command.add_argument('--contract', type=Path, default=DEFAULT_CONTRACT)
        command.add_argument('--symbols', help='Comma-separated diagnostic subset')
        command.add_argument('--interval-seconds', type=float, default=5)
        command.add_argument('--concurrency', type=int, default=6)
        command.add_argument('--clock-uncertainty-seconds', type=float)
        command.add_argument('--browser-binary', help='Optional installed Chrome executable')
        command.add_argument('--resume', action='store_true')
        if name == 'session':
            command.add_argument('--clock-reader', type=Path, required=True)
            command.add_argument('--reserve-gib', type=float, default=5)
        if name == 'collect':
            command.add_argument('--duration-seconds', type=float, default=60)
        else:
            command.add_argument('--date', type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'inventory':
            print(json.dumps(inventory(args.output, args.first, args.last)))
            return 0
        if args.command == 'verify':
            print(json.dumps(verify(args.output)))
            return 0
        if args.command == 'preflight':
            contract = load_contract(args.contract)
            gaps = pilot_gaps(contract, args.clock_uncertainty_seconds)
            print(json.dumps({'status': 'preflight', 'session': session(args.date),
                              'source_contract_gaps': gaps, 'source_prerequisites_met': not gaps,
                              'pilot_day_accepted': False, 'training_ready': False}, ensure_ascii=False))
            return 0
        if args.command == 'report':
            validate_output(args.output)
            if not (args.output/'captures.sqlite3').exists():
                raise FileNotFoundError(args.output/'captures.sqlite3')
            with writer_lease(args.output):
                result = summarize(Journal(args.output))
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command == 'assess-pilot':
            if len({path.resolve() for path in args.runs}) != 2:
                raise ValueError('Two distinct journals required')
            for path in args.runs:
                validate_output(path)
                if not (path/'captures.sqlite3').exists():
                    raise FileNotFoundError(path/'captures.sqlite3')
            with ExitStack() as stack:
                for path in args.runs:
                    stack.enter_context(writer_lease(path))
                result = assess_two_days([Journal(path) for path in args.runs])
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if not math.isfinite(args.interval_seconds) or args.interval_seconds <= 0 or args.concurrency < 1 or not math.isfinite(getattr(args, 'duration_seconds', 1)) or getattr(args, 'duration_seconds', 1) <= 0:
            raise ValueError('Interval, concurrency and duration must be positive')
        return asyncio.run(execute(args))
    except (ValueError, FileExistsError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
