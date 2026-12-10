"""Create or restore a consistent BranchLens SQLite snapshot into a new file."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile


def copy_snapshot(source, destination):
    source = Path(source).resolve(strict=True)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    # Keep the temporary file on the destination filesystem for atomic publication.
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        snapshot = Path(staging) / 'snapshot.sqlite'
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as live:
            with closing(sqlite3.connect(snapshot)) as copy:
                live.backup(copy)
                copy.execute('pragma journal_mode=delete')
                for table in ('repos', 'reports', 'jobs', 'sessions', 'deliveries', 'events', 'cache'):
                    copy.execute(f'select 1 from {table} limit 0')
                if copy.execute('pragma integrity_check').fetchall() != [('ok',)]:
                    raise ValueError('Snapshot failed SQLite integrity check')
        snapshot.chmod(0o600)
        with snapshot.open('rb') as file:
            os.fsync(file.fileno())
        os.link(snapshot, destination)
        directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    copy_snapshot(args.source, args.destination)
