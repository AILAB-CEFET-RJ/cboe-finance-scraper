"""SQLite journal: commit each attempt and raw response, never rewrite old days."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import zlib
from urllib.parse import quote

from . import SCHEMA_VERSION
from .parsing import canonical


class EvidenceWriteError(RuntimeError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


@contextmanager
def writer_lease(root):
    """OS releases the lease after a crash; do not unlink the locked inode."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root/'.writer.lock').open('a+') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another collector owns this output directory') from None
        try:
            handle.seek(0); handle.truncate()
            handle.write(canonical({'pid': os.getpid(), 'acquired_utc': utc_now()}))
            handle.flush(); os.fsync(handle.fileno())
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class Journal:
    def __init__(self, root, *, create=False):
        self.root = Path(root)
        self.path = self.root/'captures.sqlite3'
        if create and self.path.exists():
            raise FileExistsError('Use --resume for an existing collection journal')
        if not create and not self.path.exists():
            raise FileNotFoundError(self.path)
        if not create:
            # Validate an existing database read-only before any WAL/header change.
            check = sqlite3.connect('file:'+quote(str(self.path.resolve()))+'?mode=ro', uri=True)
            try:
                row = check.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
                if row is None or json.loads(row[0]) != SCHEMA_VERSION:
                    raise ValueError('Unsupported journal schema; existing files preserved')
            finally:
                check.close()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connection() as con:
            con.execute('PRAGMA journal_mode=WAL')
            if create:
                con.executescript('''
                CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE attempts(
                    id TEXT PRIMARY KEY, slot INTEGER NOT NULL, symbol TEXT NOT NULL,
                    scheduled_utc TEXT NOT NULL, started_utc TEXT NOT NULL,
                    status TEXT NOT NULL, completed_utc TEXT, result_json TEXT);
                CREATE UNIQUE INDEX slot_asset ON attempts(slot,symbol);
                CREATE TABLE captures(
                    attempt_id TEXT PRIMARY KEY REFERENCES attempts(id),
                    html_zlib BLOB NOT NULL, html_sha256 TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL, parsed_json TEXT);
                CREATE TABLE responses(
                    id TEXT PRIMARY KEY, symbol TEXT NOT NULL, observed_utc TEXT NOT NULL,
                    url TEXT NOT NULL, status INTEGER, timing_json TEXT NOT NULL,
                    body_zlib BLOB NOT NULL, body_sha256 TEXT NOT NULL, error TEXT);
                CREATE TABLE events(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, observed_utc TEXT NOT NULL,
                    kind TEXT NOT NULL, data_json TEXT NOT NULL);
                ''')
                con.execute('INSERT INTO metadata VALUES (?,?)', ('schema_version', canonical(SCHEMA_VERSION)))
            row = con.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
            if row is None or json.loads(row[0]) != SCHEMA_VERSION:
                raise ValueError('Unsupported journal schema; existing files preserved')

    @contextmanager
    def connection(self):
        con = sqlite3.connect(self.path, timeout=15)
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('PRAGMA synchronous=FULL')
        try:
            with con:
                yield con
        finally:
            con.close()

    def set_metadata(self, key, value):
        encoded = canonical(value)
        with self.connection() as con:
            old = con.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
            if old is not None and old[0] != encoded:
                raise ValueError(f'Immutable run metadata differs: {key}')
            con.execute('INSERT OR IGNORE INTO metadata VALUES (?,?)', (key, encoded))

    def metadata(self):
        with self.connection() as con:
            return {key: json.loads(value) for key, value in con.execute('SELECT key,value FROM metadata')}

    def begin(self, attempt_id, slot, symbol, scheduled_utc):
        with self.connection() as con:
            con.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,NULL,NULL)',
                        (attempt_id, slot, symbol, scheduled_utc, utc_now(), 'started'))

    def finish(self, attempt_id, status, result, *, snapshot=None, parsed=None):
        encoded = canonical(result)
        html = snapshot.get('html', '').encode() if snapshot is not None else None
        digest = hashlib.sha256(html).hexdigest() if html is not None else None
        details = canonical({k: v for k, v in snapshot.items() if k != 'html'}) if snapshot is not None else None
        parsed_json = canonical(parsed) if parsed is not None else None
        with self.connection() as con:
            row = con.execute('SELECT status,result_json FROM attempts WHERE id=?', (attempt_id,)).fetchone()
            if row is None:
                raise KeyError(attempt_id)
            if row[0] != 'started':
                saved = con.execute('SELECT html_sha256,snapshot_json,parsed_json FROM captures WHERE attempt_id=?', (attempt_id,)).fetchone()
                expected = (digest, details, parsed_json) if snapshot is not None else None
                if row != (status, encoded) or saved != expected:
                    raise ValueError('Conflicting retry for a completed attempt')
                return
            if snapshot is not None:
                con.execute('INSERT INTO captures VALUES (?,?,?,?,?)',
                            (attempt_id, zlib.compress(html), digest, details, parsed_json))
            con.execute('UPDATE attempts SET status=?,completed_utc=?,result_json=? WHERE id=?',
                        (status, utc_now(), encoded, attempt_id))

    def response(self, response_id, symbol, url, status, timing, body, error=None):
        row = (response_id, symbol, utc_now(), url, status, canonical(timing),
               zlib.compress(body), hashlib.sha256(body).hexdigest(), error)
        with self.connection() as con:
            con.execute('INSERT INTO responses VALUES (?,?,?,?,?,?,?,?,?)', row)

    def event(self, kind, data):
        with self.connection() as con:
            con.execute('INSERT INTO events(observed_utc,kind,data_json) VALUES (?,?,?)',
                        (utc_now(), kind, canonical(data)))

    def recover(self):
        with self.connection() as con:
            count = con.execute("SELECT count(*) FROM attempts WHERE status='started'").fetchone()[0]
            con.execute("UPDATE attempts SET status='interrupted',completed_utc=?,result_json=? WHERE status='started'",
                        (utc_now(), canonical({'reason': 'process_ended_before_commit'})))
        return count

    def occupied_slots(self):
        with self.connection() as con:
            return set(con.execute('SELECT slot,symbol FROM attempts'))

    def confirmation_times(self):
        with self.connection() as con:
            for symbol, result in con.execute("""SELECT a.symbol,a.result_json
                    FROM attempts a JOIN captures c ON c.attempt_id=a.id
                    WHERE a.status='captured' AND c.parsed_json IS NOT NULL"""):
                yield symbol, json.loads(result)['dom_read_completed_utc']

    def attempts(self):
        with self.connection() as con:
            rows = con.execute('''SELECT a.slot,a.symbol,a.scheduled_utc,a.status,a.result_json,c.parsed_json
                FROM attempts a LEFT JOIN captures c ON c.attempt_id=a.id ORDER BY a.slot,a.symbol''').fetchall()
        return [{'slot': row[0], 'symbol': row[1], 'scheduled_utc': row[2], 'status': row[3],
                 'result': json.loads(row[4]) if row[4] else {},
                 'parsed': json.loads(row[5]) if row[5] else None} for row in rows]

    def checkpoint(self):
        with self.connection() as con:
            if con.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
                raise RuntimeError('WAL checkpoint busy')

    def counts(self):
        with self.connection() as con:
            return dict(con.execute('SELECT status,count(*) FROM attempts GROUP BY status'))

    def completed_response_ids(self):
        with self.connection() as con:
            return {row[0] for row in con.execute('SELECT id FROM responses WHERE status=200 AND error IS NULL')}

    def source_responses(self):
        with self.connection() as con:
            for row in con.execute('SELECT id,symbol,observed_utc,status,timing_json,body_zlib,error FROM responses ORDER BY observed_utc,rowid'):
                yield {'id':row[0], 'symbol':row[1], 'available_utc':row[2], 'status':row[3],
                       'timing':json.loads(row[4]), 'body':zlib.decompress(row[5]), 'error':row[6]}


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name+'.tmp')
    with temporary.open('w') as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write('\n'); handle.flush(); os.fsync(handle.fileno())
    os.replace(temporary, path)
