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
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import ARENA_DEMO_PROPOSAL_AUTHOR, Board, MAX_ROADMAP_CHARS, SCHEMA
from server import goal_brief, make_handler


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "board.sqlite3"

    def test_migration_keeps_unsaved_roadmaps_unknown(self):
        previous_schema = SCHEMA.replace("    roadmap TEXT NOT NULL DEFAULT '',\n", "")
        prefix, revision_table, revisions_schema = previous_schema.partition("CREATE TABLE IF NOT EXISTS goal_revisions (")
        previous_schema = prefix + revision_table + revisions_schema.replace("    goal_type TEXT,\n", "", 1)
        previous_schema = previous_schema.replace(
            ",\n    kind TEXT NOT NULL DEFAULT 'discussion' CHECK (kind IN ('discussion', 'prompt', 'feasibility'))",
            "",
        )
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.executescript(previous_schema)
            conn.execute("""
                INSERT INTO goals (id, title, category, goal_type, description, evidence, author_voter, revision)
                VALUES ('legacy', 'Ticket', 'Physics', 'established-results', 'Second prompt', 'Check', 'voter', 2)
            """)
            conn.executemany("""
                INSERT INTO goal_revisions (goal_id, revision, title, category, description, evidence, queued)
                VALUES ('legacy', ?, 'Ticket', 'Physics', ?, 'Check', 0)
            """, [(1, "First prompt"), (2, "Second prompt")])
            conn.execute("INSERT INTO directions (id, goal_id, text) VALUES ('comment', 'legacy', 'Earlier comment')")

        board = Board(self.database)
        ticket, = board.get()["goals"]
        self.assertEqual(ticket["roadmap"], "")
        self.assertEqual(ticket["directions"][0]["kind"], "discussion")
        board.edit_goal("voter", "legacy", "Ticket", "Physics", "Second prompt", "Check",
                        revision=2, roadmap="Check the special case")
        reopened = Board(self.database)
        history = reopened.revisions("legacy")
        self.assertEqual([(row["revision"], row["roadmap"]) for row in history],
                         [(3, "Check the special case"), (2, ""), (1, "")])
        self.assertIsNone(history[1]["saved_at"])
        self.assertEqual([row["goal_type"] for row in history], ["established-results", None, None])
        self.assertNotIn("Draft roadmap", goal_brief(history[1]))

    def request_client(self, board, *, public_origin=None, preview_writes=True, issue_detail=None):
        class QuietHandler(make_handler(board, None, public_origin=public_origin, preview_writes=preview_writes,
                                       issue_detail=issue_detail)):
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

        def request(path, payload=None, *, ensure_ascii=True):
            nonlocal cookie
            headers = {"Cookie": cookie} if cookie else {}
            if public_origin:
                headers["Origin"] = public_origin
            if payload is None:
                connection.request("GET", path, headers=headers)
            else:
                encoded = json.dumps(payload, ensure_ascii=ensure_ascii).encode("utf-8")
                connection.request("POST", path, encoded, {**headers, "Content-Type": "application/json"})
            response = connection.getresponse()
            set_cookie = response.getheader("Set-Cookie")
            if set_cookie:
                cookie = set_cookie.split(";", 1)[0]
            body = response.read().decode()
            return response.status, json.loads(body) if response.headers.get_content_type() == "application/json" else body

        return request

    def test_requests_keep_roadmaps_in_history_and_agent_briefs(self):
        board = Board(self.database)
        request = self.request_client(board)
        fields = {"title": "Ticket", "category": "Physics", "description": "Prompt", "evidence": "Check"}
        status, created = request("/api/goals", fields)
        self.assertEqual(status, 200, created)
        goal_id = created["created"]
        for supporter in ("first-reader", "second-reader"):
            board.vote(supporter, "goal", goal_id, 1)
        draft = {"id": goal_id, "revision": 1, "description": "Edited prompt", "roadmap": "  First step\nSecond step  "}
        status, response = request("/api/goals/draft", draft)
        self.assertEqual(status, 200, response)
        saved, = response["goals"]
        self.assertEqual(saved["roadmap"], "First step\nSecond step")
        self.assertIn("Draft roadmap\nFirst step\nSecond step", saved["brief"])

        edit = {**fields, "id": goal_id, "revision": 2, "description": "Prompt edited by an older client"}
        status, response = request("/api/goals/edit", edit)
        self.assertEqual(status, 200, response)
        self.assertEqual(response["goals"][0]["description"], edit["description"])
        self.assertTrue(response["goals"][0]["can_return_to_proposal"])
        status, response = request("/api/goals/edit", {**edit, "roadmap": None})
        self.assertEqual(status, 400, response)

        status, response = request("/api/goals/queue", {"id": goal_id, "queued": True, "revision": 3})
        self.assertEqual(status, 200, response)
        status, invitation = request("/api/workers/invite", {"goal_id": goal_id, "revision": 4})
        self.assertEqual(status, 201, invitation)
        self.assertIn("Draft roadmap\nFirst step\nSecond step", invitation["brief"])
        status, brief = request(f"/briefs/{goal_id}.txt")
        self.assertEqual(status, 200)
        self.assertEqual(brief, invitation["brief"])

        status, response = request("/api/goals/edit", {**edit, "revision": 4, "roadmap": ""})
        self.assertEqual(status, 409, response)
        status, response = request(f"/api/goals/revisions?id={goal_id}")
        self.assertEqual(status, 200)
        self.assertEqual([row["roadmap"] for row in response["revisions"]], [saved["roadmap"]] * 3 + [""])
        self.assertNotIn("Draft roadmap", response["revisions"][-1]["brief"])

    def test_planning_prompt_includes_ranked_feedback_for_the_pinned_revision(self):
        board = Board(self.database)
        request = self.request_client(board)
        fields = dict(title="Ticket", category="Physics", description="Check the limit", evidence="Derive its value")
        goal_id = board.propose("author", **fields)
        suggestion = board.add_direction("reader", goal_id, "Start from equation 3",
                                         question_revision=1, kind="roadmap")
        board.add_direction("reader", goal_id, "Supply a numerical example", question_revision=1, kind="evidence")
        comment = board.add_direction("reader", goal_id, "Ordinary comment", question_revision=1)
        board.vote("supporter", "direction", suggestion, 1)
        board.edit_goal("author", goal_id, **{**fields, "description": "New scope"}, revision=1)
        board.add_direction("reader", goal_id, "Use a different method", question_revision=2, kind="roadmap")
        board.add_direction("reader", goal_id, "Reply after the scope change", question_revision=2, reply_to=comment)

        status, prompt = request(f"/briefs/{goal_id}.txt?revision=1&view=roadmap")
        self.assertEqual(status, 200, prompt)
        guidelines, context = prompt.split("\n\n", 1)
        self.assertIn("# Acceptance criteria", guidelines)
        context = json.loads(context)
        self.assertEqual(context["prompt"], "Check the limit")
        self.assertEqual(context["requested_evidence"], "Derive its value")
        self.assertEqual([(row["kind"], row["text"], row["likes"]) for row in context["community_feedback"]], [
            ("roadmap", "Start from equation 3", 1), ("evidence", "Supply a numerical example", 0),
            ("discussion", "Ordinary comment", 0),
        ])
        status, draft = request(f"/briefs/{goal_id}.txt?revision=1&view=draft")
        self.assertEqual(status, 200, draft)
        instructions, draft_context = draft.split("\n\n", 1)
        # The drafting agent's instructions are its handoff. The draft brief carries only the material.
        self.assertIn("follow your handoff", instructions)
        self.assertNotIn("# Prompt", instructions)
        self.assertEqual(json.loads(draft_context), context)
        status, brief = request(f"/briefs/{goal_id}.txt?revision=1")
        self.assertEqual(status, 200, brief)
        self.assertNotIn("Start from equation 3", brief)
        self.assertEqual(request(f"/briefs/{goal_id}.txt?view=roadmap")[0], 400)
        self.assertEqual(request(f"/briefs/{goal_id}.txt?view=draft")[0], 400)

    def test_public_pinned_brief_uses_only_the_named_saved_revision(self):
        board = Board(self.database)
        url = "https://github.com/leanprover-community/physlib/issues/83"
        goal = board.propose("tester", "First title", "Physics", "Original prompt", "First check",
                             issue=(83, "Original source", url), roadmap="1. First roadmap step.")
        detail = Mock()
        detail.get.return_value = {"issue": {"title": "Upstream title", "body": "Upstream scope",
                                              "url": url, "agent_prompt": "Current upstream prompt"}}
        request = self.request_client(board, public_origin="https://arena.example",
                                      preview_writes=False, issue_detail=detail)
        path = f"/briefs/{goal}.txt"
        first = request(path + "?revision=1")
        self.assertEqual(first[0], 200)
        for text in ("First title", "Revision 1", "Original prompt", "First check",
                     "1. First roadmap step.", f"Original source: {url}"):
            self.assertIn(text, first[1])
        board.edit_goal("tester", goal, "Second title", "Physics", "Revised prompt", "Second check",
                        revision=1, roadmap="1. Second roadmap step.")
        self.assertEqual(request(path + "?revision=1"), first)
        status, second = request(path + "?revision=2")
        self.assertEqual(status, 200)
        self.assertIn("Revision 2", second)
        self.assertIn("Revised prompt", second)
        self.assertIn("Second roadmap step", second)
        self.assertNotIn("Upstream", second)
        for query, code in (("revision=3", 404), ("revision=", 400), ("revision", 400),
                            ("revision=1&revision=2", 400), ("revision=abc", 400), ("revision=0", 400),
                            ("revision=9223372036854775808", 400)):
            with self.subTest(query=query):
                self.assertEqual(request(path + "?" + query)[0], code)
        detail.get.assert_not_called()
        status, latest = request(path)
        self.assertEqual(status, 200)
        self.assertIn("Current upstream prompt", latest)
        self.assertIn("Upstream scope", latest)
        detail.get.assert_called_once_with("issue-83", allow_stale=True)

    def test_long_roadmaps_round_trip_over_utf8_and_escaped_json(self):
        board = Board(self.database)
        request = self.request_client(board)
        sections = [
            f"## Task {index:04}: spectra of a discretized field operator\n"
            f"Prerequisites: tasks {index - 2:04} and {index - 1:04}.\n"
            "Formalize the convergence estimate ∥ψₙ − ψ∥ ≤ ε in the finite-volume limit.\n"
            "Evidence: the Lean statement and a check on a nonzero eigenmode. Vérifier le cas limite."
            for index in range(3, 2800)
        ]
        roadmap = "\n\n".join(sections)
        self.assertGreater(len(roadmap), 600_000)
        fields = {"title": "Roadmap de théorie quantique", "category": "Physique", "description": "Étudier ψ",
                  "evidence": "Poster la vérification"}
        status, created = request("/api/goals", {**fields, "roadmap": roadmap}, ensure_ascii=False)
        self.assertEqual(status, 200, created.get("error"))
        self.assertEqual(board.revisions(created["created"])[0]["roadmap"], roadmap)
        goal_id = request("/api/goals", fields)[1]["created"]
        for supporter in ("first-reader", "second-reader"):
            board.vote(supporter, "goal", goal_id, 1)
        boundary = "🌌" * MAX_ROADMAP_CHARS
        long_text = "🌌" * 600
        draft = {"id": goal_id, "revision": 1, "description": long_text}
        status, response = request("/api/goals/draft", {**draft, "roadmap": boundary + "λ"})
        self.assertEqual(status, 400)
        self.assertEqual(response["error"], f"Roadmap must be {MAX_ROADMAP_CHARS} characters or fewer.")
        status, response = request("/api/goals/draft", {**draft, "roadmap": boundary})
        self.assertEqual(status, 200, response.get("error"))
        self.assertEqual([revision["roadmap"] for revision in board.revisions(goal_id)], [boundary, ""])

    def test_typed_comments_keep_their_kind_when_edited(self):
        request = self.request_client(Board(self.database))
        fields = {"title": "Ticket", "category": "Physics", "description": "Prompt", "evidence": "Check"}
        status, created = request("/api/goals", fields)
        self.assertEqual(status, 200, created)
        goal_id = created["created"]
        for kind in ("discussion", "prompt", "feasibility"):
            payload = {"goal_id": goal_id, "text": "Vérifier ∀ ε > 0", "question_revision": 1}
            if kind != "discussion":
                payload["kind"] = kind
            status, response = request("/api/directions", payload, ensure_ascii=False)
            self.assertEqual(status, 200, response)
            direction = response["goals"][0]["directions"][-1]
            self.assertEqual((direction["kind"], direction["question_revision"]), (kind, 1))
        status, response = request("/api/directions/edit", {"id": direction["id"], "text": "Révision de la portée",
                                                           "kind": "prompt"}, ensure_ascii=False)
        self.assertEqual(status, 200, response)
        edited = response["goals"][0]["directions"][-1]
        self.assertEqual((edited["kind"], edited["text"]), ("feasibility", "Révision de la portée"))
        status, response = request("/api/directions", {"goal_id": goal_id, "text": "Comment", "kind": "unsupported"})
        self.assertEqual(status, 400, response)
        status, response = request("/api/directions", {"goal_id": goal_id, "text": "Comment", "padding": "x" * 16_384})
        self.assertEqual((status, response["error"]), (400, "Invalid request size."))

    def test_comment_likes_are_reversible_and_independent_of_ticket_votes(self):
        board = Board(self.database)
        goal_id = board.propose("owner", "Ticket", "Physics", "Prompt", "")
        comment_id = board.add_direction("author", goal_id, "Discuss the prompt")
        with closing(board.connect()) as conn, conn:
            conn.executemany("INSERT INTO votes (kind, target_id, voter, value) VALUES (?, ?, ?, ?)", [
                ("direction", comment_id, "old-like", 1), ("direction", comment_id, "old-downvote", -1),
                ("goal", goal_id, "old-downvote", -1),
            ])
        def counts(ticket):
            comment, = ticket["directions"]
            return ticket["votes"], comment["likes"], comment["liked"]

        self.assertEqual(counts(board.get("old-downvote")["goals"][0]), (-1, 1, False))
        self.assertEqual(counts(board.get("old-like")["goals"][0]), (-1, 1, True))
        request = self.request_client(board)
        for value, expected in [(1, (2, True)), (1, (2, True)), (0, (1, False)), (0, (1, False))]:
            status, response = request("/api/vote", {"kind": "direction", "id": comment_id, "value": value})
            self.assertEqual(status, 200, response)
            self.assertEqual(counts(response["goals"][0]), (-1, *expected))
        status, response = request("/api/vote", {"kind": "direction", "id": comment_id, "value": -1})
        self.assertEqual((status, response["error"]), (400, "Choose whether to like this comment."))
        _, response = request("/api/board")
        self.assertEqual(counts(response["goals"][0]), (-1, 1, False))

    def test_native_ticket_cannot_be_created_or_saved_without_its_prompt(self):
        board = Board(self.database)
        request = self.request_client(board)
        fields = {"title": "Ticket", "category": "Physics", "description": "  ", "evidence": "",
                  "roadmap": "Check the limiting case."}
        status, response = request("/api/goals", fields)
        self.assertEqual((status, response["error"]), (400, "Enter prompt."))
        status, response = request("/api/goals", {**fields, "description": "Find the limit.", "roadmap": ""})
        self.assertEqual(status, 200, response)
        goal_id = response["created"]
        status, response = request("/api/goals/edit-proposal", {**fields, "id": goal_id, "revision": 1})
        self.assertEqual((status, response["error"]), (400, "Enter proposal."))
        title, description = "🌌" * 160, "🌌" * 600
        status, response = request("/api/goals/edit-proposal", {"id": goal_id, "revision": 1, "title": title,
                                                          "description": description, "category": "Other",
                                                          "goal_type": "open-problems", "evidence": "Injected"})
        self.assertEqual(status, 200, response.get("error"))
        self.assertEqual(response["goals"][0]["goal_types"], ["open-problems"])
        saved, original = board.revisions(goal_id)
        self.assertEqual((saved["title"], saved["description"], saved["category"], saved["goal_type"], saved["evidence"]),
                         (title, description, "Other", "open-problems", ""))
        self.assertEqual((original["category"], original["goal_type"]), ("Physics", None))
        self.assertEqual(original["description"], "Find the limit.")

    def test_public_read_only_mode_keeps_roadmap_and_comment_write_gates(self):
        board = Board(self.database)
        goal_id = board.propose("owner", "Ticket", "Physics", "Prompt", "Check", roadmap="Saved roadmap")
        request = self.request_client(board, public_origin="https://arena.example.invalid", preview_writes=False)
        for path, payload in (
            ("/api/goals", {"roadmap": "Unsubmitted roadmap"}),
            ("/api/goals/edit", {"id": goal_id, "roadmap": "Modified roadmap"}),
            ("/api/goals/edit-proposal", {"id": goal_id, "revision": 1, "title": "Modified title"}),
            ("/api/directions", {"goal_id": goal_id, "kind": "feasibility", "text": "Unsubmitted comment"}),
        ):
            with self.subTest(path=path):
                status, response = request(path, payload)
                self.assertEqual((status, response["error"]), (403, "This Arena is read-only."))
        status, response = request("/api/board")
        self.assertEqual(status, 200, response)
        saved, = response["goals"]
        self.assertEqual((saved["roadmap"], saved["directions"]), ("Saved roadmap", []))

    def test_marked_demo_proposal_can_be_edited_only_in_a_writable_local_preview(self):
        board = Board(self.database)
        demo = board.propose(ARENA_DEMO_PROPOSAL_AUTHOR, "Demo", "Physics", "Proposal body", "Check")
        ordinary = board.propose("another-owner", "Ordinary", "Physics", "Proposal body", "Check")
        edit = {"id": demo, "revision": 1, "title": "Edited demo", "description": "Updated proposal"}
        self.assertFalse(board.get()["goals"][0]["can_edit"])
        self.assertFalse(board.get("github:123", hosted=True)["goals"][0]["can_edit"])
        with self.assertRaises(PermissionError):
            board.edit_proposal("github:123", demo, 1, edit["title"], edit["description"], hosted=True)

        request = self.request_client(board)
        status, response = request("/api/board")
        self.assertEqual(status, 200)
        self.assertEqual({row["id"]: row["can_edit"] for row in response["goals"]}, {demo: True, ordinary: False})
        self.assertEqual(request("/api/goals/edit-proposal", {**edit, "id": ordinary})[0], 403)
        self.assertEqual(request("/api/goals/edit-proposal", edit)[0], 200)
        for supporter in ("first-reader", "second-reader"):
            board.vote(supporter, "goal", demo, 1)
        self.assertEqual(request("/api/goals/draft", {**edit, "revision": 2, "roadmap": "1. Check."})[0], 200)
        self.assertEqual(request("/api/goals/edit-proposal", {**edit, "revision": 3})[0], 409)
