"""Offline synthetic closing benchmark. From release root: PYTHONPATH=tests python -m deploy.check_day."""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import resource
import shutil
import tempfile
from time import monotonic
import zlib

from cboe_finance_scraper.collection.calendar import slot_count
from cboe_finance_scraper.collection.contract import DEFAULT_CONTRACT, STUDY_SYMBOLS, load_contract
from cboe_finance_scraper.collection.operations import audit, seal, session_window, verify
from cboe_finance_scraper.collection.runner import summarize
from cboe_finance_scraper.collection.store import Journal, atomic_json
from fixtures import snapshot


def blob(raw):
    return zlib.compress(raw), hashlib.sha256(raw).hexdigest()


def benchmark(root):
    window, start, end = session_window(date(2026, 12, 21))
    journal = Journal(root, create=True)
    journal.set_metadata('plan', dict(mode='session', session=window, start_utc=start.isoformat(),
                                      end_utc=end.isoformat(), interval_seconds=5, symbols=STUDY_SYMBOLS))
    journal.set_metadata('contract', load_contract(DEFAULT_CONTRACT))
    # Fixture insertion in batches measures finalization only, not acquisition throughput.
    with journal.connection() as db:
        for symbol in STUDY_SYMBOLS:
            snap = snapshot(symbol)
            html = blob(snap.pop('html').encode())
            body = blob(json.dumps({'success': True, 'data': snap['source_state']}).encode())
            for slot in range(slot_count(start, end, 5)):
                stamp = (start + timedelta(seconds=slot * 5)).isoformat()
                key = f'{symbol}-{slot}'
                db.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?)',
                           (key, slot, symbol, stamp, stamp, 'captured', stamp,
                            json.dumps({'dom_read_completed_utc': stamp})))
                db.execute('INSERT INTO captures VALUES (?,?,?,?,?)',
                           (key, *html, json.dumps(snap), '{}'))
                if slot % 2 == 0:
                    db.execute('INSERT INTO events(observed_utc,kind,data_json) VALUES (?,?,?)',
                               (stamp, 'source_request_started', json.dumps({'id': key})))
                    db.execute('INSERT INTO responses VALUES (?,?,?,?,?,?,?,?,?)',
                               (key, symbol, stamp, 'synthetic', 200,
                                json.dumps({'response_end_utc': stamp}), *body, None))
            db.commit()
    tick = monotonic()
    report = summarize(journal)
    report['audit'] = audit(journal)
    assert report['recorded_asset_slots'] == 87696
    assert report['jointly_valid_regular_points'] == 4680
    assert not report['training_ready'] and not report['pilot_day_accepted']
    atomic_json(root / 'report.json', report)
    seal(journal)
    duration = monotonic() - tick
    copy = root.parent / 'restore'
    shutil.copytree(root, copy)
    verify(copy)
    print(json.dumps(dict(synthetic=True, attempts=report['recorded_asset_slots'],
                          regular_joint=report['jointly_valid_regular_points'],
                          close_seconds=duration, peak_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          restore_verified=True, audit=report['audit'])))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir='.') as folder:
        benchmark(Path(folder) / 'synthetic')
