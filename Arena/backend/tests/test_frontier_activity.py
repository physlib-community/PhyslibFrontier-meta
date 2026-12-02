"""Frontier Activity reads native saved versions and excludes the legacy library."""
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from threading import Thread
import unittest

import test_goal_approval as fixture
from board import ARENA_SEED_AUTHOR, Board
from frontier_activity import FrontierLibrary, snapshot
from server import make_handler
from workers import Workers


class FrontierActivityTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)

    def test_native_http_history_keeps_real_evidence_and_excludes_linked_work(self):
        author, maintainer, reviewer = (self.host.session(account) for account in (
            fixture.AUTHOR, fixture.MAINTAINER, fixture.REVIEWER,
        ))
        board = Board(self.host.database)
        workers = Workers(self.host.workers_db)
        linked = board.propose("fixture-import", "Legacy Alpha ticket", "Physics", "Prompt", "Evidence",
                                  source=("alpha-old", "PhyslibAlpha", "https://github.com/old/physlib/issues/5"),
                                  queued=True)
        legacy_invite = workers.invite(linked, revision=1, brief="Legacy imported brief")
        workers.report(legacy_invite["pairing_code"], {"name": "Legacy agent", "summary": "Legacy work"})

        def reject_legacy():
            self.fail("The native routes tried to poll the legacy GitHub feed.")

        class LegacyFeed:
            get = staticmethod(reject_legacy)
            assigned_issues = staticmethod(reject_legacy)

        handler = make_handler(board, workers=workers, auth=self.host.auth(), public_origin=fixture.ORIGIN,
                               maintainer_ids=fixture.MAINTAINERS, task_sources=LegacyFeed(),
                               github_sources=LegacyFeed())

        class QuietHandler(handler):
            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def call(path, data=None, *, cookie=None, token=None, status=200):
                headers = {"Origin": fixture.ORIGIN, "Content-Type": "application/json"}
                if cookie:
                    headers["Cookie"] = cookie
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as client:
                    client.request("GET" if data is None else "POST", path,
                                   None if data is None else json.dumps(data), headers)
                    reply = client.getresponse()
                    result = json.load(reply)
                    self.assertEqual(reply.status, status, result)
                    return result

            try:
                goal_id = call("/api/goals", {**fixture.FIELDS, "category": "Relativity"}, cookie=author)["created"]
                call("/api/goals/queue", {"id": goal_id, "revision": 1, "queued": True}, cookie=maintainer)
                scope = {"goal_id": goal_id, "revision": 1}
                invitation = call("/api/workers/invite", scope, cookie=maintainer, status=201)
                agent = call("/api/workers/report", {"name": "Finite counter", "status": "working"},
                             token=invitation["pairing_code"])
                token = agent["token"]
                call("/api/workers/report", {"summary": "Checked the small parameter."}, token=token)
                evidence = "https://github.com/fixture/library/commit/" + "1" * 40
                call("/api/workers/report", {"status": "evidence-ready", "evidence_url": evidence}, token=token)
                call("/api/workers/review", {
                    **scope, "worker_id": agent["worker"]["id"], "previous_review_id": None,
                    "decision": "accept", "reason": "Independently checked the small parameter.",
                }, cookie=reviewer)
                activity = call("/api/activity")
                self.assertEqual(activity["scope"], "frontier")
                self.assertEqual(activity["library"], {"state": "unconfigured", "commits": []})
                self.assertEqual({event["goal_id"] for event in activity["events"]}, {goal_id})
                self.assertEqual([event["kind"] for event in activity["events"]],
                                 ["verdict", "submission", "report", "claim", "approval", "task"])
                self.assertEqual(activity["events"], call("/api/timeline")["events"])
                self.assertTrue(all(e["revision"] == 1 and not e["sample"] for e in activity["events"]))
                verdict, submission = activity["events"][:2]
                self.assertEqual(verdict["login"], fixture.REVIEWER[1])
                self.assertEqual(verdict["detail"], "accept")
                self.assertEqual(verdict["evidence_url"], evidence)
                self.assertEqual(submission["evidence_url"], evidence)
                self.assertEqual({row["goal_id"] for row in call("/api/workers")["workers"]}, {goal_id})
                self.assertNotIn(token, json.dumps(activity))
            finally:
                server.shutdown()
                thread.join()

    def test_sample_marker_keeps_source_citation_and_excludes_undated_snapshots(self):
        board = Board(self.host.database)
        workers = Workers(self.host.workers_db)
        goal = board.propose(f"{ARENA_SEED_AUTHOR}:indexer", "Sample ticket", "Physics", "Prompt", "Evidence")
        old = board.propose("real-voter", "Old ticket", "Physics", "Prompt", "Evidence")
        with closing(board.connect()) as conn, conn:
            conn.execute("UPDATE goal_revisions SET saved_at=NULL WHERE goal_id=?", (old,))
            conn.execute("UPDATE goals SET source_url='https://arxiv.org/abs/0000.00000' WHERE id=?", (goal,))
        report = snapshot(board, workers, now=datetime.now(timezone.utc))
        event, = report["events"]
        self.assertEqual((event["goal_id"], event["name"], event["sample"]), (goal, "indexer", True))
        self.assertNotIn(ARENA_SEED_AUTHOR, json.dumps(report))


class LibrarySourceTests(unittest.TestCase):
    def test_requires_public_lean_path_and_links_exact_repository_commit(self):
        sha = "b" * 40
        sample = {
            "": ({"visibility": "public", "full_name": "fixture/frontier"}, False),
            "/contents/": ([{"name": "Frontier", "type": "dir", "sha": sha}], False),
            f"/git/trees/{sha}?recursive=1": ({"tree": [{"type": "blob", "path": "Mechanics/Test.lean"}]}, False),
        }
        source = FrontierLibrary("fixture/frontier:Frontier")

        def fetch(suffix=""):
            if suffix.startswith("/pulls?"):
                date = datetime.now(timezone.utc).isoformat()
                return ([{"number": n, "state": "open", "updated_at": date, "draft": n == 4,
                          "merged_at": date if n == 2 else None, "title": f"Pull {n}",
                          "user": {"login": "fixture-author"}} for n in range(1, 5)], False)
            if suffix.startswith("/pulls/"):
                number = int(suffix.split("/")[2])
                folder = "Outside" if number == 3 else "Frontier/Mechanics"
                return ([{"filename": folder + "/Example.lean", "additions": 31},
                         {"filename": "Docs/note.md", "additions": 20}], number == 4)
            if suffix.startswith("/commits?path=Frontier&since="):
                return ([{"sha": sha, "commit": {"committer": {"date": "2026-11-01T01:00:00Z"},
                                                 "message": "Add lemma\nDetails"},
                          "author": {"login": "fixture-author"}}], True)
            return sample[suffix]

        source.fetch = fetch
        source.refresh()
        state = source.get()
        self.assertEqual(state["state"], "ready")
        self.assertTrue(state["limited"])
        commit, = state["commits"]
        self.assertEqual(commit["evidence_url"], f"https://github.com/fixture/frontier/commit/{sha}")
        self.assertEqual(commit["title"], "Add lemma")

        self.assertEqual([p["state"] for p in state["pulls"]], ["open", "merged", "draft"])
        first, _, partial = state["pulls"]
        self.assertEqual(first["url"], "https://github.com/fixture/frontier/pull/1")
        self.assertEqual((first["folders"], first["additions"]), (["Mechanics"], 31))
        self.assertIsNone(partial["additions"])
        self.assertTrue(state["pulls_limited"])

        sample[""] = ({"visibility": "private", "full_name": "fixture/frontier"}, False)
        source.refresh()
        self.assertEqual(source.get(), {"state": "unavailable", "commits": [], "refreshing": False})

    def test_rejects_default_library_and_infrastructure(self):
        for repo in ("leanprover-community/physlib", "physlib-community/PhyslibFrontier-meta", "Kernel-Science/physlib-website"):
            with self.subTest(repo=repo), self.assertRaises(ValueError):
                FrontierLibrary(repo + ":PhyslibAlpha")
