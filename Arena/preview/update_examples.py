"""Refresh known Arena fixtures and insert new sample tickets. Read fixture JSON from stdin."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from uuid import NAMESPACE_URL, uuid5

from seed import (ADDED_EXAMPLES, ARENA_SEED_AUTHOR, Board, EXAMPLE_GOAL, add_example_claim, add_example_status, add_sample_upvotes,
                  check_example_artifact, insert_queue_example, roadmap_text, sample_owner)
from board import dispatch_fields, ensure_direction_feedback


# Fingerprints of saved revisions 1 and 2 and of the legacy comment ID/body/revision/kind
# lists served by the published roadmap beta on December 1, 2026.
PUBLISHED = {
    "preview-amps": (
        "cf0790b9108fa3d87e07782760e8bc0449498370ec5311db1010abaffccbb70d",
        "bcc65bd61cc77c06d2dc8e83aefd0273abd9463ee5a4c133721fd8a6d59c44df",
        "9f8ad658ef2be66db54537625c1070f7f99acbd5b4a74655f7f3ac595855e8a9",
    ),
    "preview-compactification": (
        "8d83a847fab89bc9314e364d5976dd36939999da73cd8ea244b98219643d9f34",
        "d59ae106942a0242ff1514ea26b39628fc8ae2a6032f3988382204a869c93f42",
        "9da684a278f8e7379a6a276e5434e19749b5e9f6a2d93f838f556432ce37ede7",
    ),
    "preview-null-cone": (
        "2bdb8958eae031549423ba7b7069cb4a646e019e2087ccd2d8d8dabe4d6a8313",
        "885ffea735ebacab56f32e399d7f996561ecd21d53f702bb50ecbf3f5c32b509",
        "538f4aecd640d875976a2dd2eeb91bd818de7c5a2ca1193bacfce2bc3c6e8969",
    ),
}
REVISION_FIELDS = ("title", "category", "description", "evidence", "roadmap", "source_label", "source_url", "queued")
COMMENT_FIELDS = ("goal_id", "text", "author_voter", "author_login", "question_revision", "kind", "reply_to", "deleted")
WILSON_CONVENTIONS_ID = "direction-de47630947154b75a360a946d0607c4a"


def values(row, fields):
    return tuple(row[field] for field in fields)


def fingerprint(fields):
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def require(condition, key, reason):
    if not condition:
        raise ValueError(f"{key}: {reason}.")


def update_ticket(conn, key, ticket):
    original, narrowed, comments_hash = PUBLISHED[key]
    goal = conn.execute("SELECT * FROM goals WHERE id = ?", (key,)).fetchone()
    owner = sample_owner(ticket["author"])
    require(goal is not None, key, "published fixture is missing")
    require(goal["author_login"] is None and goal["source_id"] is None and goal["issue_number"] is None
            and not goal["source_workspace"], key, "ticket has a real author or a source workspace")
    require(values(goal, ("status", "prs")) == ("proposed", "[]"), key, "ticket has a changed status or linked PR")
    require(not conn.execute("SELECT 1 FROM goal_approvals WHERE goal_id = ?", (key,)).fetchone(),
            key, "ticket has an approval")
    current = goal["revision"]
    already_updated = current == 3
    require(current in (2, 3) and goal["author_voter"] == (owner if already_updated else ARENA_SEED_AUTHOR),
            key, "ticket revision or fixture ownership changed")
    versions = conn.execute("SELECT * FROM goal_revisions WHERE goal_id = ? ORDER BY revision", (key,)).fetchall()
    require([row["revision"] for row in versions] == list(range(1, current + 1))
            and all(values(row, ("editor_login", "source_id", "issue_number")) == (None, None, None) for row in versions),
            key, "saved revisions changed")
    require(all(row["sample_editor"] in (None, ticket["author"]) for row in versions), key, "sample editor changed")
    require([fingerprint(values(row, REVISION_FIELDS)) for row in versions[:2]] == [original, narrowed],
            key, "published revision contents changed")
    require(values(goal, REVISION_FIELDS) == values(versions[-1], REVISION_FIELDS),
            key, "current ticket differs from its saved revision")

    fields = (ticket["title"], ticket["category"], ticket["question"], ticket["evidence"],
              roadmap_text(ticket["tasks"]), ticket["source"]["title"], ticket["source"]["url"], int(ticket["queued"]))
    require(fields[-3:] == values(versions[1], REVISION_FIELDS[-3:]), key, "fixture source or queue status changed")
    if already_updated:
        require(values(goal, REVISION_FIELDS) == fields, key, "refreshed fixture has subsequent changes")
    else:
        conn.execute("""
            UPDATE goals SET title = ?, category = ?, description = ?, evidence = ?, roadmap = ?,
                source_label = ?, source_url = ?, queued = ?, author_voter = ?, revision = 3
            WHERE id = ?
        """, (*fields, owner, key))
        Board._save_revision(conn, key, None)
    conn.execute("""
        UPDATE goal_revisions SET sample_editor = ?
        WHERE goal_id = ? AND revision IN (1, 2, 3) AND sample_editor IS NULL
    """, (ticket["author"], key))

    published = [comment for comment in ticket["discussion"] if "publishedId" in comment]
    require(fingerprint([values(c, ("publishedId", "text", "revision", "kind")) for c in published]) == comments_hash,
            key, "fixture legacy comment list differs from the published seed")
    ids = {}
    added = 0
    corrected_author = False
    for comment in ticket["discussion"]:
        comment_key = comment["key"]
        require(comment_key not in ids, key, f"duplicate fixture comment key {comment_key}")
        comment_owner = sample_owner(comment["author"])
        parent = comment.get("replyTo")
        require(parent is None or parent in ids, key, f"unknown fixture parent {parent}")
        legacy_id = comment.get("publishedId")
        direction_id = legacy_id or "direction-" + uuid5(NAMESPACE_URL, f"physlib-arena-fixture:{key}:{comment_key}").hex
        ids[comment_key] = direction_id
        row = conn.execute("SELECT * FROM directions WHERE id = ?", (direction_id,)).fetchone()
        expected = (key, comment["text"], comment_owner, None, comment.get("revision", 3), comment["kind"], ids.get(parent), 0)
        if legacy_id and not already_updated:
            original_comment = (*expected[:2], ARENA_SEED_AUTHOR, *expected[3:])
            require(row is not None and values(row, COMMENT_FIELDS) == original_comment and row["edited_at"] is None,
                    key, f"published comment {legacy_id} changed")
            conn.execute("UPDATE directions SET author_voter = ? WHERE id = ?", (comment_owner, legacy_id))
        elif already_updated:
            require(row is not None and row["edited_at"] is None,
                    key, f"refreshed comment {direction_id} changed")
            saved = values(row, COMMENT_FIELDS)
            if (key == EXAMPLE_GOAL and direction_id == WILSON_CONVENTIONS_ID
                    and comment["author"] == "trace-pencil"
                    and saved == (*expected[:2], sample_owner("bundle-sieve"), *expected[3:])):
                conn.execute("UPDATE directions SET author_voter = ? WHERE id = ?", (comment_owner, direction_id))
                corrected_author = True
            else:
                require(saved == expected, key, f"refreshed comment {direction_id} changed")
        else:
            require(row is None, key, f"reserved example reply ID {direction_id} already exists")
            conn.execute("""
                INSERT INTO directions (id, goal_id, text, author_voter, author_login, question_revision,
                                        kind, reply_to, deleted, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (direction_id, *expected, datetime.now(timezone.utc).isoformat()))
            added += 1
    if corrected_author:
        return f"{key}: corrected sample commenter"
    return f"{key}: already refreshed" if already_updated else f"{key}: revision 3, {added} new replies"


def update(database, roadmaps, *, apply=False):
    require(set(roadmaps) == set(PUBLISHED).union(ADDED_EXAMPLES), "fixture data", "unexpected fixture IDs")
    check_example_artifact()
    database = database.resolve()
    worker_database = database.with_name(f"{database.stem}-workers.sqlite3")
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("ATTACH DATABASE ? AS worker_store", (worker_database.as_uri() + "?mode=rw",))
        conn.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(directions)")}
        if "reply_to" not in columns:
            conn.execute("ALTER TABLE directions ADD COLUMN reply_to TEXT REFERENCES directions(id)")
            conn.execute("CREATE INDEX IF NOT EXISTS directions_by_parent ON directions (reply_to)")
        if "deleted" not in columns:
            conn.execute("ALTER TABLE directions ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1))")
        ensure_direction_feedback(conn, columns)
        revision_columns = {row["name"] for row in conn.execute("PRAGMA table_info(goal_revisions)")}
        for column in ("sample_editor", "goal_type"):
            if column not in revision_columns:
                conn.execute(f"ALTER TABLE goal_revisions ADD COLUMN {column} TEXT")
        summary = [update_ticket(conn, key, roadmaps[key]) for key in PUBLISHED]
        for key in ADDED_EXAMPLES:
            inserted = insert_queue_example(conn, key, roadmaps[key])
            summary.append(f"{key}: " + ("added queued ticket" if inserted else "sample ticket already present"))
        count = add_sample_upvotes(conn, roadmaps)
        summary.append(f"{count} new sample upvotes")
        goal = conn.execute("SELECT * FROM goals WHERE id = ?", (EXAMPLE_GOAL,)).fetchone()
        added = add_example_claim(conn, dispatch_fields(goal), schema="worker_store")
        add_example_status(conn, goal["revision"], schema="worker_store")
        summary.append(f"{EXAMPLE_GOAL}: " + ("one evidence-ready example claim" if added else "example claim already present"))
        if not apply:
            conn.rollback()
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Path to the existing published-beta board.sqlite3 or its copy")
    parser.add_argument("--apply", action="store_true", help="Commit the fixture update. Omit to dry-run and roll back.")
    args = parser.parse_args()
    try:
        result = update(args.database, json.load(sys.stdin), apply=args.apply)
    except (KeyError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Fixture update refused: {exc}\n")
    print("Applied fixture update." if args.apply else "Dry run passed. No changes committed.")
    print(*result, sep="\n")
