"""Regression test for a backup whose source still holds committed WAL pages."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from state import MANIFEST, backup, restore, state_files


class StateRecoveryTests(unittest.TestCase):
    def test_wal_snapshot_is_self_contained(self):
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            board = directory / "board.sqlite3"
            files = state_files(board.name)
            for filename, table in files.items():
                with closing(sqlite3.connect(directory / filename)) as database:
                    database.execute(f"CREATE TABLE {table} (label TEXT)")

            worker = directory / "board-workers.sqlite3"
            with closing(sqlite3.connect(worker)) as reader, closing(sqlite3.connect(worker)) as writer:
                self.assertEqual(reader.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT * FROM oracle_workers").fetchall(), [])
                writer.execute("INSERT INTO oracle_workers VALUES (?)", ("committed in WAL",))
                writer.commit()
                self.assertGreater(worker.with_name(worker.name + "-wal").stat().st_size, 32)

                bundle = directory / "backup"
                recovered = directory / "restored"
                backup(board, bundle)
                self.assertEqual({path.name for path in bundle.iterdir()}, set(files) | {MANIFEST})
                restore(bundle, recovered)
                self.assertEqual({path.name for path in recovered.iterdir()}, set(files))
                with closing(sqlite3.connect(recovered / worker.name)) as database:
                    self.assertEqual(database.execute("SELECT * FROM oracle_workers").fetchall(),
                                     [("committed in WAL",)])
