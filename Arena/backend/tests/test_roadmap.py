"""Roadmaps on old and new tickets and in their agent briefs."""
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import Board, SCHEMA
from server import goal_brief, make_handler


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "board.sqlite3"

    def test_migration_keeps_unsaved_roadmaps_unknown(self):
        previous_schema = SCHEMA.replace("    roadmap TEXT NOT NULL DEFAULT '',\n", "")
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.executescript(previous_schema)
            conn.execute("""
                INSERT INTO goals (id, title, category, description, evidence, author_voter, revision)
                VALUES ('legacy', 'Ticket', 'Physics', 'Second prompt', 'Check', 'voter', 2)
            """)
            conn.executemany("""
                INSERT INTO goal_revisions (goal_id, revision, title, category, description, evidence, queued)
                VALUES ('legacy', ?, 'Ticket', 'Physics', ?, 'Check', 0)
            """, [(1, "First prompt"), (2, "Second prompt")])

        board = Board(self.database)
        self.assertEqual(board.get()["goals"][0]["roadmap"], "")
        board.edit_goal("voter", "legacy", "Ticket", "Physics", "Second prompt", "Check",
                        revision=2, roadmap="Check the special case")
        reopened = Board(self.database)
        history = reopened.revisions("legacy")
        self.assertEqual([(row["revision"], row["roadmap"]) for row in history],
                         [(3, "Check the special case"), (2, ""), (1, "")])
        self.assertIsNone(history[1]["saved_at"])
        self.assertNotIn("Draft roadmap", goal_brief(history[1]))

    def test_requests_keep_roadmaps_in_history_and_agent_briefs(self):
        board = Board(self.database)

        class QuietHandler(make_handler(board, None)):
            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        self.addCleanup(connection.close)
        cookie = ""

        def request(path, payload=None):
            nonlocal cookie
            headers = {"Cookie": cookie} if cookie else {}
            if payload is None:
                connection.request("GET", path, headers=headers)
            else:
                connection.request("POST", path, json.dumps(payload), {**headers, "Content-Type": "application/json"})
            response = connection.getresponse()
            set_cookie = response.getheader("Set-Cookie")
            if set_cookie:
                cookie = set_cookie.split(";", 1)[0]
            body = response.read().decode()
            return response.status, json.loads(body) if response.headers.get_content_type() == "application/json" else body

        fields = {"title": "Ticket", "category": "Physics", "description": "Prompt", "evidence": "Check"}
        status, created = request("/api/goals", {**fields, "roadmap": "  First step\nSecond step  "})
        self.assertEqual(status, 200, created)
        goal_id = created["created"]
        saved, = created["goals"]
        self.assertEqual(saved["roadmap"], "First step\nSecond step")
        self.assertIn("Draft roadmap\nFirst step\nSecond step", saved["brief"])

        edit = {**fields, "id": goal_id, "revision": 1, "description": "Prompt edited by an older client"}
        status, response = request("/api/goals/edit", edit)
        self.assertEqual(status, 200, response)
        self.assertEqual(response["goals"][0]["roadmap"], saved["roadmap"])
        status, response = request("/api/goals/edit", {**edit, "revision": 2, "roadmap": None})
        self.assertEqual(status, 400, response)

        status, response = request("/api/goals/queue", {"id": goal_id, "queued": True, "revision": 2})
        self.assertEqual(status, 200, response)
        status, invitation = request("/api/workers/invite", {"goal_id": goal_id, "revision": 3})
        self.assertEqual(status, 201, invitation)
        self.assertIn("Draft roadmap\nFirst step\nSecond step", invitation["brief"])
        status, brief = request(f"/briefs/{goal_id}.txt")
        self.assertEqual(status, 200)
        self.assertEqual(brief, invitation["brief"])

        status, response = request("/api/goals/edit", {**edit, "revision": 3, "roadmap": ""})
        self.assertEqual(status, 200, response)
        self.assertEqual(response["goals"][0]["roadmap"], "")
        status, response = request(f"/api/goals/revisions?id={goal_id}")
        self.assertEqual(status, 200)
        self.assertEqual([row["roadmap"] for row in response["revisions"]], ["", *([saved["roadmap"]] * 3)])
        self.assertNotIn("Draft roadmap", response["revisions"][0]["brief"])

        long_text = "🌌" * 2500
        status, response = request("/api/goals", {**fields, "description": long_text, "evidence": long_text,
                                                  "roadmap": long_text})
        self.assertEqual(status, 200, response)
        self.assertEqual(response["goals"][-1]["roadmap"], long_text)

    def test_roadmap_length_is_independent_of_other_ticket_fields(self):
        board = Board(self.database)
        long_text = "λ" * 2500
        goal_id = board.propose("voter", "Ticket", "Physics", long_text, long_text, roadmap=long_text)
        self.assertEqual(board.revisions(goal_id)[0]["roadmap"], long_text)
        with self.assertRaisesRegex(ValueError, "Roadmap must be 2500 characters or fewer"):
            board.edit_goal("voter", goal_id, "Ticket", "Physics", long_text, long_text, roadmap=long_text + "λ")
