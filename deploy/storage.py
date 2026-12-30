"""Configure Tauri's private collection directories, without moving live data."""
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

APP = Path.home() / 'ailab/cboe-collector'
DATA = Path('/data/home2/ebezerra/cboe-collection')
NAMES = ('sessions', 'diagnostics', 'manifests', 'exports')


def configure(app, root):
    if root.resolve(strict=True) != root or root.stat().st_uid != os.getuid():
        raise RuntimeError(f'Expected a real directory owned by this account: {root}')
    for folder in (root, *(root / name for name in NAMES)):
        folder.mkdir(mode=0o700, exist_ok=True)
        if (folder.is_symlink() or folder.stat().st_uid != os.getuid()
                or folder.stat().st_mode & 0o077 or not os.access(folder, os.W_OK | os.X_OK)):
            raise RuntimeError(f'Expected private, writable directory: {folder}')
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            probe = Path(temp) / 'probe'
            probe.write_bytes(b'test')
            assert probe.read_bytes() == b'test'

    for name in NAMES:
        link = app / name
        if link.is_symlink():
            if link.resolve() != root / name:
                raise RuntimeError(f'Unexpected existing link: {link}')
        elif link.exists() and (not link.is_dir() or any(link.iterdir())):
            raise RuntimeError(f'Existing data requires separate migration: {link}')

    for name in NAMES:
        link = app / name
        if not link.is_symlink():
            if link.exists():
                link.rmdir()  # Only an empty directory can be removed.
            link.symlink_to(root / name, target_is_directory=True)
        print(f'{link} -> {link.resolve(strict=True)}')

    for name in ('sessions', 'diagnostics'):
        with tempfile.TemporaryDirectory(dir=app / name) as temp:
            path = Path(temp) / 'captures.sqlite3'
            con = sqlite3.connect(path)
            try:
                assert con.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
                con.execute('CREATE TABLE probe (n INTEGER)')
                con.execute('INSERT INTO probe VALUES (1)')
                con.commit()
                assert con.execute('PRAGMA integrity_check').fetchone() == ('ok',)
                assert path.stat().st_dev == root.stat().st_dev
            finally:
                con.close()
    print(f'SQLite/WAL OK. Free: {shutil.disk_usage(root).free / 2**30:.1f} GiB')


if __name__ == '__main__':
    os.umask(0o077)
    if not Path('/data').is_mount() or not (APP / 'current/deploy/session.sh').is_file():
        raise RuntimeError('Check /data mount and installed collector')
    configure(APP, DATA)
