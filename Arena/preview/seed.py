"""Build an isolated read-only preview fixture in a new directory."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import time
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from board import ARENA_SEED_AUTHOR, Board
from server import goal_brief
from workers import ACTIVE_STATUSES, ONLINE_SECONDS, Workers


EXAMPLE_GOAL = "preview-compactification"
QUEUE_EXAMPLES = ("preview-triatomic-modes", "preview-spinor-turn")
SAMPLE_UPVOTERS = {
    "preview-amps": ("entropy-index", "trace-pencil", "affine-notes", "character-loom", "spin-frame", "cut-check"),
    "preview-compactification": ("bundle-sieve", "projection-notes", "trace-pencil", "mode-ledger"),
    "preview-null-cone": ("shear-integral",),
    "preview-triatomic-modes": ("spring-index", "spin-frame", "projection-notes"),
    "preview-spinor-turn": ("trace-pencil", "packet-ledger"),
}
EXAMPLE_OWNER = "character-loom"
LEGACY_SUMMARY = "Example submission: standalone Lean checks the character projection and the asymmetric test. Ready for human review."
EXAMPLE_REPORT = {
    "name": "orbit-enumerator (example)",
    "status": "evidence-ready",
    "summary": "The projection retains both Higgs doublets and neither color triplet. Adding the inverse character (1, 1) also retains the triplet with character (2, 2).",
    "evidence_url": "https://physcode.org/arena/examples/wilson-line.lean",
}
WORKER_FIELDS = ("id", "token_hash", "goal_id", "name", "status", "summary", "evidence_url",
                 "claimed_at", "updated_at", "owner", "owner_github", "revision")
UPDATE_FIELDS = ("worker_id", "name", "status", "summary", "evidence_url", "recorded_at")


def check_example_artifact():
    artifact = Path(__file__).resolve().parents[1] / "public" / "examples" / "wilson-line.lean"
    if not artifact.is_file() or not artifact.stat().st_size:
        raise ValueError(f"Missing example evidence file: {artifact}")


def add_example_claim(conn, goal, *, schema="main"):
    """Materialize one terminal sample report in an enclosing SQLite transaction."""
    goal_id, revision = goal["id"], goal["revision"]
    if goal_id != EXAMPLE_GOAL or revision not in (2, 3):
        raise ValueError("The illustrative claim must use the saved compactification fixture.")
    # Worker credentials always resolve to SHA-256 hex digests. This marker is unmatchable.
    marker = f"arena-example:{goal_id}:{revision}"
    workers = f"{schema}.oracle_workers"
    updates = f"{schema}.worker_updates"
    now = time()
    occupied = conn.execute(f"""
        SELECT 1 FROM {workers} WHERE goal_id = ? AND token_hash != ? AND (
            revision = ? OR (updated_at > ? AND (
                status IN (?, ?, ?) OR (revision IS NULL AND status != 'done')
            ))
        )
    """, (goal_id, marker, revision, now - ONLINE_SECONDS, *ACTIVE_STATUSES)).fetchone()
    pending_pairing = conn.execute(f"""
        SELECT 1 FROM {schema}.worker_pairings WHERE goal_id = ? AND expires_at > ?
    """, (goal_id, now)).fetchone()
    if occupied or pending_pairing:
        raise ValueError("Compactification already has a different current worker or pairing.")

    existing = conn.execute(f"SELECT * FROM {workers} WHERE token_hash = ?", (marker,)).fetchone()
    if existing is not None:
        event = conn.execute(f"SELECT {', '.join(UPDATE_FIELDS)} FROM {updates} WHERE worker_id = ?",
                             (existing["id"],)).fetchall()
        details = (existing["goal_id"], existing["revision"], existing["owner"], existing["owner_github"])
        expected_event = (existing["id"], *(existing[field] for field in UPDATE_FIELDS[1:-1]),
                          existing["updated_at"])
        if (details != (goal_id, revision, EXAMPLE_OWNER, None)
                or any(existing[field] != value for field, value in EXAMPLE_REPORT.items() if field != "summary")
                or existing["summary"] not in (EXAMPLE_REPORT["summary"], LEGACY_SUMMARY)
                or ("claimant_id" in existing.keys() and existing["claimant_id"] is not None)
                or existing["claimed_at"] is None or existing["claimed_at"] != existing["updated_at"]
                or [tuple(row) for row in event] != [expected_event]):
            raise ValueError("Existing compactification example submission has changed.")
        if existing["summary"] == LEGACY_SUMMARY:
            params = (EXAMPLE_REPORT["summary"], existing["id"])
            conn.execute(f"UPDATE {workers} SET summary = ? WHERE id = ?", params)
            conn.execute(f"UPDATE {updates} SET summary = ? WHERE worker_id = ?", params)
        return False

    # Validate the actual invitation and submission path privately. The pairing code and
    # worker secret live only in this temporary database and process, never in beta state.
    with TemporaryDirectory(prefix="arena-example-worker-") as directory:
        staged = Workers(Path(directory) / "workers.sqlite3")
        invitation = staged.invite(goal_id, owner=EXAMPLE_OWNER, revision=revision, brief=goal_brief(goal))
        worker_id = staged.report(invitation["pairing_code"], EXAMPLE_REPORT)["worker"]["id"]
        with closing(staged._connect()) as source:
            worker = dict(source.execute("SELECT * FROM oracle_workers WHERE id = ?", (worker_id,)).fetchone())
            event = source.execute(f"SELECT {', '.join(UPDATE_FIELDS)} FROM worker_updates WHERE worker_id = ?",
                                   (worker_id,)).fetchone()
        worker["token_hash"] = marker
        conn.execute(f"INSERT INTO {workers} ({', '.join(WORKER_FIELDS)}) VALUES ({', '.join('?' for _ in WORKER_FIELDS)})",
                     tuple(worker[field] for field in WORKER_FIELDS))
        conn.execute(f"INSERT INTO {updates} ({', '.join(UPDATE_FIELDS)}) VALUES (?, ?, ?, ?, ?, ?)", tuple(event))
    return True


def sample_owner(handle):
    return f"{ARENA_SEED_AUTHOR}:{handle}"


def add_sample_upvotes(conn, goal_ids):
    rows = [(key, sample_owner(handle)) for key in goal_ids for handle in SAMPLE_UPVOTERS.get(key, ())]
    return conn.executemany("""
        INSERT INTO votes (kind, target_id, voter, value) VALUES ('goal', ?, ?, 1)
        ON CONFLICT(kind, target_id, voter) DO NOTHING
    """, rows).rowcount


def roadmap_text(tasks):
    return "\n\n".join(
        f"{number}. {task['title']}\n{task['output']}"
        + ("\nDepends on " + ", ".join(map(str, task["depends"])) if task["depends"] else "")
        for number, task in enumerate(tasks, 1)
    )


def add_comment(board, goal_id, comment, ids):
    ids[comment["key"]] = board.add_direction(
        sample_owner(comment["author"]), goal_id, comment["text"],
        question_revision=comment.get("revision", 2), kind=comment["kind"],
        reply_to=ids[comment["replyTo"]] if "replyTo" in comment else None,
    )


def insert_queue_example(conn, key, ticket):
    """Add an unclaimed sample in one transaction, leaving established tickets untouched."""
    owner = sample_owner(ticket["author"])
    existing = conn.execute("SELECT author_voter, author_login, source_id, source_workspace FROM goals WHERE id = ?",
                            (key,)).fetchone()
    if existing:
        if tuple(existing) != (owner, None, None, 0):
            raise ValueError(f"{key}: reserved sample ID belongs to another ticket.")
        return False
    conn.execute("""
        INSERT INTO goals (id, title, category, description, evidence, roadmap, source_label, source_url,
                           goal_type, author_voter, queued)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'established-results', ?, 1)
    """, (key, ticket["title"], ticket["category"], ticket["question"], ticket["evidence"],
          roadmap_text(ticket["tasks"]), ticket["source"]["title"], ticket["source"]["url"], owner))
    Board._save_revision(conn, key, None)
    conn.execute("UPDATE goal_revisions SET sample_editor = ? WHERE goal_id = ? AND revision = 1",
                 (ticket["author"], key))
    ids = {}
    for comment in ticket["discussion"]:
        parent = ids[comment["replyTo"]] if "replyTo" in comment else None
        comment_id = "direction-" + uuid5(NAMESPACE_URL, f"physlib-arena-fixture:{key}:{comment['key']}").hex
        conn.execute("""
            INSERT INTO directions (id, goal_id, text, author_voter, kind, reply_to, question_revision, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """, (comment_id, key, comment["text"], sample_owner(comment["author"]), comment["kind"],
              parent, datetime.now(timezone.utc).isoformat()))
        ids[comment["key"]] = comment_id
    return True


def seed(directory, roadmaps):
    if EXAMPLE_GOAL in roadmaps:
        check_example_artifact()
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    board = Board(directory / "board.sqlite3")
    workers = Workers(directory / "board-workers.sqlite3")
    for key, ticket in roadmaps.items():
        if key in QUEUE_EXAMPLES:
            with closing(board.connect()) as conn, conn:
                insert_queue_example(conn, key, ticket)
            continue
        owner = sample_owner(ticket["author"])
        with closing(board.connect()) as conn, conn:
            conn.execute("""
                INSERT INTO goals (id, title, category, description, evidence, author_voter, source_label, source_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (key, ticket["title"], ticket["category"], ticket["broad"], "", owner,
                  ticket["source"]["title"], ticket["source"]["url"]))
            board._save_revision(conn, key, None)
        ids = {}
        for comment in ticket["discussion"]:
            if comment.get("revision") == 1:
                add_comment(board, key, comment, ids)
        board.edit_goal(owner, key, ticket["title"], ticket["category"], ticket["question"], ticket["evidence"],
                        queued=ticket["queued"], revision=1, roadmap=roadmap_text(ticket["tasks"]))
        with closing(board.connect()) as conn, conn:
            conn.execute("UPDATE goal_revisions SET sample_editor = ? WHERE goal_id = ? AND revision IN (1, 2)",
                         (ticket["author"], key))
        for comment in ticket["discussion"]:
            if comment.get("revision") != 1:
                add_comment(board, key, comment, ids)
    with closing(board.connect()) as conn, conn:
        add_sample_upvotes(conn, roadmaps)
    if EXAMPLE_GOAL in roadmaps:
        goal = board.dispatchable_goal(EXAMPLE_GOAL, revision=2)
        with closing(workers._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            add_example_claim(conn, goal)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory for sample state")
    seed(parser.parse_args().directory, json.load(sys.stdin))
