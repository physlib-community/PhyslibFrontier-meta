"""Back up quiesced Arena SQLite state or restore it to a new private directory."""

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from time import monotonic


MANIFEST = "arena-state.json"
# SQLite result codes used by the backup callback. Python 3.10 passes the
# numbers through but does not export the named constants.
SQLITE_OK = 0
SQLITE_DONE = 101


def state_files(board_name):
    if (not isinstance(board_name, str) or Path(board_name).name != board_name
            or board_name in {"", ".", "..", MANIFEST, "github-auth.sqlite3"}):
        raise ValueError("Invalid Arena board database filename.")
    stem = Path(board_name).stem
    return {
        board_name: "goals",
        f"{stem}-workers.sqlite3": "oracle_workers",
    }


@contextmanager
def private_directory(path):
    # Hold the leaf name exclusively, even if two operators choose the same path.
    path.mkdir(mode=0o700)
    try:
        yield
    except BaseException:
        shutil.rmtree(path)
        raise


def private_file(path):
    path.touch(mode=0o600, exist_ok=False)
    return path


def digest(path):
    checksum = sha256()
    with path.open("rb") as data:
        for chunk in iter(lambda: data.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def verify_database(connection, name, required_table):
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError(f"SQLite integrity check failed for {name}.")
    if not connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (required_table,)
    ).fetchone():
        raise ValueError(f"{name} is missing the Arena table {required_table}.")


def snapshot(source, destination, required_table):
    if not source.is_file():
        raise ValueError(f"Missing Arena database: {source}")
    # The SQLite backup API includes committed pages still present in a WAL.
    lock_deadline = monotonic() + 5

    def check_lock(status, _remaining, _total):
        nonlocal lock_deadline
        if status == SQLITE_OK:
            lock_deadline = monotonic() + 5
        elif status != SQLITE_DONE and monotonic() >= lock_deadline:
            raise ValueError(f"{source.name} stayed locked. Stop its writers before backing up.")

    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
        with closing(sqlite3.connect(private_file(destination))) as copy:
            # The private destination never needs a shared-memory file when the source uses WAL.
            copy.execute("PRAGMA locking_mode=EXCLUSIVE").fetchone()
            original.backup(copy, pages=256, progress=check_lock)
            # Publish each database as a standalone file, regardless of the original's journal mode.
            if copy.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise ValueError(f"Could not make {source.name} a standalone SQLite snapshot.")
            verify_database(copy, source.name, required_table)


def backup(database, output):
    files = state_files(database.name)
    with private_directory(output):
        checksums = {}
        for name, required_table in files.items():
            destination = output / name
            snapshot(database.with_name(name), destination, required_table)
            checksums[name] = digest(destination)
        private_file(output / MANIFEST).write_text(
            json.dumps({"version": 1, "board": database.name, "sha256": checksums}, indent=2) + "\n",
            encoding="utf-8",
        )
    return output / database.name


def restore(source, output):
    manifest = json.loads((source / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("Unsupported Arena state manifest.")
    board_name = manifest.get("board")
    files = state_files(board_name)
    checksums = manifest.get("sha256")
    # Backups made while Arena kept GitHub issue reservations list a third database. It is no longer restored.
    retired = {f"{Path(board_name).stem}-issue-claims.sqlite3"}
    if not isinstance(checksums, dict) or checksums.keys() - retired != files.keys():
        raise ValueError("The manifest must list the Arena board and workers databases.")
    with private_directory(output):
        for name, required_table in files.items():
            original = source / name
            if original.is_symlink() or not original.is_file():
                raise ValueError(f"Missing regular backup file: {name}")
            destination = private_file(output / name)
            shutil.copyfile(original, destination)
            if digest(destination) != checksums[name]:
                raise ValueError(f"Backup checksum mismatch for {name}.")
            with closing(sqlite3.connect(destination.resolve().as_uri() + "?mode=ro", uri=True)) as copy:
                verify_database(copy, name, required_table)
    return output / board_name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    save = commands.add_parser("backup", help="Snapshot the board and workers.")
    save.add_argument("database", type=Path, help="The --database path used by the stopped Arena.")
    save.add_argument("output", type=Path, help="A new private backup directory.")
    load = commands.add_parser("restore", help="Verify a backup and restore into fresh state.")
    load.add_argument("backup", type=Path, help="A backup directory created by this tool.")
    load.add_argument("output", type=Path, help="A new private state directory.")
    args = parser.parse_args()
    try:
        database = backup(args.database, args.output) if args.command == "backup" else restore(args.backup, args.output)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Arena state {args.command} failed: {error}\n")
    print(database)


if __name__ == "__main__":
    main()
