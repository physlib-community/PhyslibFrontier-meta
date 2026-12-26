"""The build queue (main.Reviewer.build_next): a build that fails is tried again after the other queued changes, and
given up after max_attempts; and the state can be saved while the other worker changes it.

Run from Reviewer/: python3 -m unittest discover -s tests
"""

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
try:
    import main
    LOADED = True
except ImportError:
    LOADED = False


def job(number, rev):
    return {"change": {"_number": number, "project": "PhyslibFrontier", "current_revision": rev,
                       "revisions": {rev: {"_number": 1}}},
            "rev": rev, "task_id": "clean-up", "labels": {"Security-Check": 1, "Code-Review": 1},
            "parts": ["Security check: passed."], "log_dir": "/tmp", "trailer": ""}


@unittest.skipUnless(LOADED, "needs the reviewer's packages")
class FailedBuilds(unittest.TestCase):
    def reviewer(self):
        r = main.Reviewer.__new__(main.Reviewer)
        r.cfg = {"gerrit": {"max_attempts": 2}}
        r.state = mock.Mock(data={"reviewed": {}, "attempts": {}, "build_queue": [job(1, "a"), job(2, "b")]})
        r.gerrit = mock.Mock()
        r.gerrit.change_id.side_effect = lambda c: str(c["_number"])
        r.gerrit.get.side_effect = lambda path: {"status": "NEW", "current_revision": "a" if "/1?" in path else "b"}
        r.posted = []
        r._post = lambda change, rev, labels, message, comments: r.posted.append((change["_number"], message))
        return r

    def test_a_failed_build_goes_behind_the_others_and_is_given_up_in_the_end(self):
        r = self.reviewer()
        built = []

        def build(entry):
            built.append(entry["rev"])
            if entry["rev"] == "a":
                raise RuntimeError("Downloading dependencies failed")
        r.build = build
        r._unqueue = lambda rev: r.state.data["build_queue"].__setitem__(
            slice(None), [e for e in r.state.data["build_queue"] if e["rev"] != rev])
        self.assertFalse(r.build_next())                       # failed: tried again later
        self.assertEqual([e["rev"] for e in r.state.data["build_queue"]], ["b", "a"])
        self.assertTrue(r.build_next())                        # the other change isn't held up
        with mock.patch.object(main, "STATE", Path(tempfile.mkdtemp()) / "state.json"):
            self.assertFalse(r.build_next())                   # the second failure: given up
        self.assertEqual(built, ["a", "b", "a"])
        self.assertEqual(r.state.data["build_queue"], [])
        self.assertEqual(len(r.posted), 1)
        self.assertIn("A person needs to look at it", r.posted[0][1])
        self.assertEqual(r.state.data["reviewed"]["a"]["result"], "gave up")


@unittest.skipUnless(LOADED, "needs the reviewer's packages")
class SavedWhileChanged(unittest.TestCase):
    def test_saving_while_the_other_worker_changes_the_state(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch.object(main, "STATE", folder / "state.json"):
            state = main.State()
            stop = threading.Event()

            def change_it():
                n = 0
                while not stop.is_set():
                    state.data["attempts"][str(n % 500)] = n
                    state.data["attempts"].pop(str((n + 250) % 500), None)
                    n += 1
            other = threading.Thread(target=change_it)
            other.start()
            try:
                for _ in range(200):
                    state.save()
            finally:
                stop.set()
                other.join()
            self.assertTrue((folder / "state.json").is_file())


if __name__ == "__main__":
    unittest.main()
