"""Operational safeguards for supervised sessions. No market-time inference."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import shutil
import subprocess
from time import monotonic
import zlib

from .calendar import parse_utc, session
from .store import atomic_json, utc_now


def session_window(day):
    window = session(day)
    if not window or window['early_close']:
        raise ValueError('Supervised session requires a full trading day')
    return (window, parse_utc(window['open_utc']) - timedelta(minutes=15),
            parse_utc(window['close_utc']) + timedelta(minutes=1))


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


class Health:
    def __init__(self, root, reader, reserve_gib):
        self.root = root
        self.reader = reader.resolve(strict=True)
        self.reserve = reserve_gib * 2**30
        self.wall = datetime.now(timezone.utc)
        self.tick = monotonic()
        self.failure = None

    def sample(self, phase, journal=None):
        try:
            clock = json.loads(subprocess.check_output([str(self.reader)], timeout=3))
            elapsed = monotonic() - self.tick
            drift = (datetime.now(timezone.utc) - self.wall).total_seconds() - elapsed
            free = shutil.disk_usage(self.root).free
            data = dict(clock=clock, utc_monotonic_delta_s=drift, free_bytes=free)
            if clock['synchronized'] is not True or clock['maxerror_us'] < 0:
                self.failure = 'unsynchronized_clock'
            elif abs(drift) > 2:
                self.failure = 'clock_jump'
            elif free < self.reserve + (2 * 2**30 if phase == 'before' else 0):
                self.failure = 'low_disk'
        except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
            data = {'error': str(exc)}
            self.failure = 'health_check_failed'
        data.update(phase=phase, observed_utc=utc_now(), failure=self.failure)
        if journal:
            journal.event('health', data)
        print(json.dumps(data), flush=True)
        return data


def audit(journal):
    counts = {}
    with journal.connection() as con:
        if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or con.execute(
                'PRAGMA foreign_key_check').fetchone():
            raise ValueError('Journal integrity check failed')
        for table, name in [('responses', 'body'), ('captures', 'html')]:
            counts[table] = 0
            for body, expected in con.execute(f'SELECT {name}_zlib,{name}_sha256 FROM {table}'):
                if hashlib.sha256(zlib.decompress(body)).hexdigest() != expected:
                    raise ValueError(f'Hash mismatch in {table}')
                counts[table] += 1
        requests = {json.loads(row[0])['id'] for row in con.execute(
            "SELECT data_json FROM events WHERE kind='source_request_started'")}
        responses = {row[0] for row in con.execute('SELECT id FROM responses')}
        counts['requests_without_response'] = len(requests - responses)
        counts['responses_without_request'] = len(responses - requests)
        counts['health_failures'] = sum(bool(json.loads(row[0])['failure']) for row in con.execute(
            "SELECT data_json FROM events WHERE kind='health'"))
    return counts


def seal(journal):
    journal.checkpoint()
    manifest = journal.root / 'manifest.json'
    if manifest.exists():
        raise FileExistsError(manifest)
    atomic_json(manifest, {'sealed_utc': utc_now(), 'sha256': {
        name: file_hash(journal.root / name) for name in ('captures.sqlite3', 'report.json')}})


def verify(root):
    wal = root / 'captures.sqlite3-wal'
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Unconsolidated WAL')
    hashes = json.loads((root / 'manifest.json').read_text())['sha256']
    for name in ('captures.sqlite3', 'report.json'):
        if hashes.get(name) != file_hash(root / name):
            raise ValueError(f'Hash mismatch: {name}')
    return {'status': 'verified', 'sha256': hashes}


def inventory(root, first, last):
    """One row per scheduled date, even when the collector never started."""
    if first > last:
        raise ValueError('Invalid date range')
    rows = []
    day = first
    while day <= last:
        window = session(day)
        if window:
            folder = root / day.isoformat()
            state = 'partial' if (folder / 'captures.sqlite3').exists() else 'missing'
            row = {'date': day.isoformat(), 'early_close': window['early_close'], 'status': state}
            if (folder / 'manifest.json').is_file():
                try:
                    verify(folder)
                    report = json.loads((folder / 'report.json').read_text())
                    if report['mode'] != 'session' or report['session_date'] != day.isoformat():
                        raise ValueError('Wrong session')
                    row.update(status='sealed', manifest_sha256=file_hash(folder / 'manifest.json'),
                               regular_slots=report['regular_slots'],
                               valid_by_asset=report['valid_regular_points_by_asset'],
                               joint=report['jointly_valid_regular_points'],
                               operational_checks_passed=report['operational_checks_passed'])
                except (OSError, KeyError, ValueError) as exc:
                    row.update(status='invalid', error=str(exc))
            rows.append(row)
        day += timedelta(days=1)
    return {'scheduled': len(rows), 'days': rows, 'training_ready': False,
            'passing_days': sum(bool(row.get('operational_checks_passed')) for row in rows)}
