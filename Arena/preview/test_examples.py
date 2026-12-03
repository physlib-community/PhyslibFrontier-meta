"""Regression checks for the worked examples and the guarded board update."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from subprocess import check_output
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from seed import ADDED_EXAMPLES, RUN_EXAMPLE, ARENA_SEED_AUTHOR, Board, EXAMPLE_GOAL, EXAMPLE_OWNER, EXAMPLE_REPORT, LEGACY_SUMMARY, QUEUE_EXAMPLES, Workers, add_example_claim, seed
import update_examples as migration


class FixtureUpdateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        arena = Path(__file__).resolve().parents[1]
        source = (arena / "public" / "preview-roadmaps.js").read_text(encoding="utf-8")
        cls.roadmaps = json.loads(check_output([
            "node", "--input-type=module",
        ], input=source + "\nconsole.log(JSON.stringify(previewRoadmaps))\n", text=True, encoding="utf-8"))

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name) / "state"
        seed(self.state, self.roadmaps)
        self.board = Board(self.state / "board.sqlite3")
        self.workers = Workers(self.state / "board-workers.sqlite3")

    def test_fresh_fixture_seeds_sample_authors_and_nested_replies(self):
        goals = self.board.get()["goals"]
        self.assertEqual({g["sample_author"] for g in goals}, {t["author"] for t in self.roadmaps.values()})
        for goal in goals:
            self.assertIsNone(goal["author_login"])
            directions = {d["id"]: d for d in goal["directions"]}
            self.assertGreaterEqual(len({d["sample_author"] for d in directions.values()}), 3)
            self.assertTrue(all(d["author_login"] is None for d in directions.values()))
            self.assertTrue(any(directions[d["reply_to"]]["reply_to"] for d in directions.values() if d["reply_to"]))
        self.check_revisions(latest=2)
        self.check_claim(2)
        self.check_available_queue()

    def test_sample_votes_use_the_regular_tally_without_github_attribution(self):
        counts = {"preview-amps": 6, "preview-compactification": 4, "preview-null-cone": 1,
                  "preview-triatomic-modes": 3, "preview-spinor-turn": 2, RUN_EXAMPLE: 5}
        goals = self.board.get()["goals"]
        self.assertEqual({g["id"]: (g["votes"], g["upvotes"]) for g in goals},
                         {key: (n, n) for key, n in counts.items()})
        self.assertTrue(all(not g["upvoters"] and not g["vote"] for g in goals))
        with patch.dict(migration.PUBLISHED, self.legacy_board(), clear=True):
            with closing(self.board.connect()) as conn, conn:
                conn.execute("INSERT INTO votes (kind, target_id, voter, value) VALUES ('goal', 'preview-amps', 'github:23', 1)")
                conn.execute("INSERT INTO verified_voter_logins VALUES ('github:23', 'existing-contributor')")
            for _ in range(2):
                migration.update(self.board.database, self.roadmaps, apply=True)
                updated = {g["id"]: g for g in self.board.get("github:23")["goals"]}
                for key, n in counts.items():
                    real_vote = int(key == "preview-amps")
                    self.assertEqual((updated[key]["votes"], updated[key]["upvotes"]), (n + real_vote, n + real_vote))
                    self.assertEqual(updated[key]["upvoters"], ["existing-contributor"] if real_vote else [])
                    self.assertEqual(updated[key]["vote"], real_vote)

    def check_available_queue(self):
        native = {goal["id"]: goal for goal in self.board.get()["goals"] if not goal["source_id"]}
        feed = self.workers.get()
        assigned = {worker["goal_id"] for worker in feed["workers"]
                    if worker["online"] or worker["sample_run_in_progress"] or worker["status"] == "evidence-ready"}
        run, = [worker for worker in feed["workers"] if worker["goal_id"] == RUN_EXAMPLE]
        self.assertTrue(run["sample_run_in_progress"])
        self.assertFalse(run["online"])
        self.assertEqual((run["completed_steps"], run["total_steps"]), (1, 3))
        reports = sorted((event for event in feed["events"] if event["worker_id"] == run["id"]),
                         key=lambda event: event["recorded_at"])
        self.assertEqual([report["completed_steps"] for report in reports], [0, 1, 1])
        wilson, = [worker for worker in feed["workers"] if worker["goal_id"] == EXAMPLE_GOAL and worker["sample_owner"]]
        review, = wilson["reviews"]
        self.assertEqual((review["decision"], review["sample_reviewer"], review["reviewer_login"]),
                         ("accept", "projection-notes", None))
        for key in ("preview-amps", *QUEUE_EXAMPLES):
            with self.subTest(key=key):
                self.assertTrue(native[key]["queued"])
                self.assertNotIn(key, assigned)
                brief = self.board.dispatchable_goal(key, revision=native[key]["revision"])
                self.assertEqual(brief["description"], self.roadmaps[key]["question"])
                self.assertIn("1. ", brief["roadmap"])
                self.assertEqual(brief["source"]["url"], self.roadmaps[key]["source"]["url"])

    def test_existing_sample_report_updates_its_single_event(self):
        goal = self.board.dispatchable_goal(EXAMPLE_GOAL, revision=2)
        with closing(self.workers._connect()) as conn, conn:
            conn.execute("UPDATE oracle_workers SET summary = ? WHERE goal_id = ?", (LEGACY_SUMMARY, EXAMPLE_GOAL))
            conn.execute("UPDATE worker_updates SET summary = ? WHERE worker_id IN (SELECT id FROM oracle_workers WHERE goal_id = ?)", (LEGACY_SUMMARY, EXAMPLE_GOAL))
            self.assertFalse(add_example_claim(conn, goal))
            self.assertFalse(add_example_claim(conn, goal))
            event, = conn.execute("SELECT summary FROM worker_updates WHERE worker_id IN (SELECT id FROM oracle_workers WHERE goal_id = ?)", (EXAMPLE_GOAL,))
            self.assertEqual(event["summary"], EXAMPLE_REPORT["summary"])
        self.check_claim(2)

    def check_revisions(self, *, latest):
        with closing(self.board.connect()) as conn:
            for key, ticket in self.roadmaps.items():
                editors = conn.execute("""
                    SELECT revision, sample_editor, editor_login FROM goal_revisions WHERE goal_id = ? ORDER BY revision
                """, (key,))
                count = 1 if key in ADDED_EXAMPLES else latest
                self.assertEqual([tuple(row) for row in editors], [(r, ticket["author"], None) for r in range(1, count + 1)])
            real = conn.execute("SELECT sample_editor FROM goal_revisions WHERE goal_id = 'real-ticket'").fetchone()
            if real:
                self.assertIsNone(real["sample_editor"])

    def check_claim(self, revision):
        with patch("workers.time.time", return_value=4_000_000_000):
            snapshot = self.workers.get()
        candidates = [w for w in snapshot["workers"] if w["revision"] == revision and w["goal_id"] == EXAMPLE_GOAL]
        self.assertEqual(len(candidates), 1)
        sample = candidates[0]
        self.assertEqual({key: sample[key] for key in EXAMPLE_REPORT}, EXAMPLE_REPORT)
        self.assertEqual(sample["owner"], EXAMPLE_OWNER)
        self.assertEqual(sample["sample_owner"], EXAMPLE_OWNER)
        self.assertFalse(sample["online"])
        self.assertIsNone(sample["owner_github"])
        self.assertEqual([e["status"] for e in snapshot["events"] if e["worker_id"] == sample["id"]], ["evidence-ready"])
        with closing(self.workers._connect()) as conn:
            row = conn.execute("SELECT token_hash FROM oracle_workers WHERE id = ?", (sample["id"],)).fetchone()
            self.assertEqual(row["token_hash"], f"arena-example:{EXAMPLE_GOAL}:{revision}")
        return sample

    def legacy_board(self):
        """Build an old-schema test board with the published IDs and two versions of each example."""
        published = {}
        with closing(self.board.connect()) as conn, conn:
            conn.execute("DELETE FROM votes WHERE voter LIKE ?", (ARENA_SEED_AUTHOR + ":%",))
            for key, ticket in self.roadmaps.items():
                if key in ADDED_EXAMPLES:
                    for table in ("directions", "goal_revisions"):
                        conn.execute(f"DELETE FROM {table} WHERE goal_id = ?", (key,))
                    conn.execute("DELETE FROM goals WHERE id = ?", (key,))
                    continue
                for row, comment in reversed(list(zip(conn.execute(
                    "SELECT id FROM directions WHERE goal_id = ? ORDER BY rowid", (key,),
                ), ticket["discussion"], strict=True))):
                    if "publishedId" not in comment:
                        conn.execute("DELETE FROM directions WHERE id = ?", (row["id"],))
                    else:
                        conn.execute("UPDATE directions SET id = ?, author_voter = ? WHERE id = ?",
                                     (comment["publishedId"], ARENA_SEED_AUTHOR, row["id"]))
                conn.execute("UPDATE goals SET author_voter = ?, roadmap = '' WHERE id = ?", (ARENA_SEED_AUTHOR, key))
                conn.execute("UPDATE goal_revisions SET roadmap = '' WHERE goal_id = ? AND revision = 2", (key,))
                versions = conn.execute("SELECT * FROM goal_revisions WHERE goal_id = ? ORDER BY revision", (key,))
                published[key] = (*[migration.fingerprint(migration.values(v, migration.REVISION_FIELDS)) for v in versions],
                                  migration.PUBLISHED[key][-1])
            conn.execute("DROP INDEX directions_by_parent")
            conn.execute("DROP INDEX directions_discussion_by_revision")
            conn.execute("ALTER TABLE directions DROP COLUMN reply_to")
            conn.execute("ALTER TABLE directions DROP COLUMN deleted")
            conn.execute("ALTER TABLE directions DROP COLUMN feedback_kind")
            conn.execute("""
                INSERT INTO goals (id, title, category, description, evidence, author_voter, author_login)
                VALUES ('real-ticket', 'A real ticket', 'Math', 'Real prompt', '', 'test-real-voter', 'test-real-user')
            """)
            self.board._save_revision(conn, "real-ticket", "test-real-user")
            conn.execute("ALTER TABLE goal_revisions DROP COLUMN sample_editor")
            conn.execute("""
                INSERT INTO directions (id, goal_id, text, author_voter, author_login, question_revision)
                VALUES ('real-comment', 'preview-amps', 'A real comment', 'test-real-voter', 'test-real-user', 2)
            """)
            conn.execute("INSERT INTO votes (kind, target_id, voter, value) VALUES ('direction', 'real-comment', 'test-real-voter', 1)")
        with closing(self.workers._connect()) as conn, conn:
            conn.execute("DELETE FROM worker_reviews")
            conn.execute("DELETE FROM worker_updates")
            conn.execute("DELETE FROM oracle_workers")
        with patch("workers.time.time", return_value=1000):
            invitation = self.workers.invite(EXAMPLE_GOAL, owner="Example contributor", revision=2, brief="Old example prompt")
            self.workers.report(invitation["pairing_code"], {"name": "Example agent", "status": "blocked",
                                "summary": "Illustrative report: waiting for the character-table convention before comparing multiplicities."})
        real = self.workers.invite("real-ticket", owner="Real agent owner", revision=1, brief="Real prompt")
        self.workers.report(real["pairing_code"], {"name": "Real agent", "status": "working"})
        return published

    def dump(self):
        with closing(sqlite3.connect(self.board.database)) as conn:
            return list(conn.iterdump())

    def real_comment_fields(self):
        with closing(sqlite3.connect(self.board.database)) as conn:
            return conn.execute("""
                SELECT goal_id, text, author_voter, author_login, created_at, edited_at, question_revision, kind
                FROM directions WHERE id = 'real-comment'
            """).fetchone()

    def original_worker_rows(self):
        with closing(self.workers._connect()) as conn:
            workers = conn.execute("SELECT * FROM oracle_workers WHERE token_hash NOT LIKE 'arena-example:%' ORDER BY id")
            events = conn.execute("""
                SELECT events.* FROM worker_updates AS events JOIN oracle_workers AS workers ON workers.id = events.worker_id
                WHERE workers.token_hash NOT LIKE 'arena-example:%' ORDER BY events.rowid
            """)
            return [tuple(row) for row in workers], [tuple(row) for row in events]

    def prior_revisions(self):
        with closing(self.board.connect()) as conn:
            rows = conn.execute("""
                SELECT goal_id, revision, title, category, description, evidence, roadmap, source_label, source_url,
                       source_id, issue_number, queued, saved_at, editor_login
                FROM goal_revisions WHERE revision <= 2 ORDER BY goal_id, revision
            """)
            return [tuple(row) for row in rows if row["goal_id"] not in ADDED_EXAMPLES]

    def test_update_preserves_existing_records_and_is_repeatable(self):
        published = self.legacy_board()
        with patch.dict(migration.PUBLISHED, published, clear=True):
            before = self.dump()
            before_comment = self.real_comment_fields()
            prior_revisions = self.prior_revisions()
            worker_path = self.workers.path
            workers_before = worker_path.read_bytes()
            preserved_workers = self.original_worker_rows()
            migration.update(self.board.database, self.roadmaps)
            self.assertEqual(self.dump(), before)
            self.assertEqual(worker_path.read_bytes(), workers_before)
            migration.update(self.board.database, self.roadmaps, apply=True)
            migrated = self.dump()
            workers_after = worker_path.read_bytes()
            migration.update(self.board.database, self.roadmaps, apply=True)
            self.assertEqual(self.dump(), migrated)
            self.assertEqual(worker_path.read_bytes(), workers_after)
            self.assertEqual(self.original_worker_rows(), preserved_workers)
        self.check_claim(3)
        self.check_revisions(latest=3)
        self.check_available_queue()
        self.assertEqual(prior_revisions, self.prior_revisions())
        self.assertEqual(before_comment, self.real_comment_fields())
        for row in before:
            if row.startswith(('INSERT INTO "votes"', 'INSERT INTO "goals" VALUES(\'real-ticket\'')):
                self.assertIn(row, migrated)
        for goal in self.board.get()["goals"]:
            if goal["id"] == "real-ticket":
                continue
            self.assertEqual(goal["revision"], 1 if goal["id"] in ADDED_EXAMPLES else 3)
            self.assertEqual(goal["queued"], self.roadmaps[goal["id"]]["queued"])
            directions = {d["id"]: d for d in goal["directions"]}
            self.assertTrue(any(directions[d["reply_to"]]["reply_to"] for d in directions.values() if d["reply_to"]))
            for comment in self.roadmaps[goal["id"]]["discussion"]:
                if "publishedId" in comment:
                    direction = directions[comment["publishedId"]]
                    self.assertEqual((direction["text"], direction["sample_author"]), (comment["text"], comment["author"]))

    def test_changed_legacy_comment_rolls_back_all_tickets(self):
        published = self.legacy_board()
        with closing(self.board.connect()) as conn, conn:
            conn.execute("UPDATE directions SET text = 'Changed' WHERE id = ?",
                         (self.roadmaps["preview-null-cone"]["discussion"][0]["publishedId"],))
        before = self.dump()
        with patch.dict(migration.PUBLISHED, published, clear=True), self.assertRaisesRegex(ValueError, "published comment"):
            migration.update(self.board.database, self.roadmaps, apply=True)
        self.assertEqual(self.dump(), before)

    def test_new_sample_cannot_replace_a_real_ticket_with_the_same_id(self):
        with patch.dict(migration.PUBLISHED, self.legacy_board(), clear=True):
            with closing(self.board.connect()) as conn, conn:
                conn.execute("INSERT INTO goals (id, title, category, description, evidence, author_voter, author_login) "
                             "VALUES (?, 'Existing', 'Physics', 'A real task', '', 'voter', 'other-account')",
                             (QUEUE_EXAMPLES[-1],))
            before = self.dump()
            with self.assertRaisesRegex(ValueError, "reserved sample ID"):
                migration.update(self.board.database, self.roadmaps, apply=True)
            self.assertEqual(self.dump(), before)

    def test_refresh_corrects_only_known_synthetic_commenter_on_revision_three(self):
        comment_id = migration.WILSON_CONVENTIONS_ID
        with patch.dict(migration.PUBLISHED, self.legacy_board(), clear=True):
            migration.update(self.board.database, self.roadmaps, apply=True)
            corrected = self.dump()
            with closing(self.board.connect()) as conn, conn:
                conn.execute("UPDATE directions SET author_voter = ? WHERE id = ?",
                             (migration.sample_owner("bundle-sieve"), comment_id))
            old = self.dump()
            self.assertNotEqual(old, corrected)
            migration.update(self.board.database, self.roadmaps)
            self.assertEqual(self.dump(), old)
            for _ in range(2):
                migration.update(self.board.database, self.roadmaps, apply=True)
                self.assertEqual(self.dump(), corrected)
            with closing(self.board.connect()) as conn, conn:
                conn.execute("UPDATE directions SET author_voter = ?, author_login = ? WHERE id = ?",
                             (migration.sample_owner("bundle-sieve"), "real-contributor", comment_id))
            protected = self.dump()
            with self.assertRaisesRegex(ValueError, "refreshed comment .* changed"):
                migration.update(self.board.database, self.roadmaps, apply=True)
            self.assertEqual(self.dump(), protected)

    def test_pending_real_pairing_rolls_back_board_and_workers(self):
        published = self.legacy_board()
        self.workers.invite(EXAMPLE_GOAL, owner="Real claimant", revision=3, brief="Real prompt")
        before, workers_before = self.dump(), self.workers.path.read_bytes()
        with patch.dict(migration.PUBLISHED, published, clear=True), self.assertRaisesRegex(ValueError, "different current worker or pairing"):
            migration.update(self.board.database, self.roadmaps, apply=True)
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.workers.path.read_bytes(), workers_before)

    def test_retry_recovers_either_half_of_an_interrupted_update(self):
        published = self.legacy_board()
        board_before, workers_before = self.board.database.read_bytes(), self.workers.path.read_bytes()
        with patch.dict(migration.PUBLISHED, published, clear=True):
            migration.update(self.board.database, self.roadmaps, apply=True)
            created = self.check_claim(3)
            self.board.database.write_bytes(board_before)
            migration.update(self.board.database, self.roadmaps, apply=True)
            self.assertEqual(self.check_claim(3), created)
            self.workers.path.write_bytes(workers_before)
            migration.update(self.board.database, self.roadmaps, apply=True)
            self.check_claim(3)
        self.assertEqual(self.board.revisions(EXAMPLE_GOAL)[0]["revision"], 3)


if __name__ == "__main__":
    unittest.main()
