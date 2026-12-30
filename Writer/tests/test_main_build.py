"""Starting from the reviewer server's build of main (writer/sandbox.py, fetch_main_build): used when it matches,
and never in the way when it doesn't.

Run from Writer/: python3 -m unittest discover -s tests
"""

import hashlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "writer"))
import sandbox  # noqa: E402
from workspace import Workspace  # noqa: E402

URL = "https://builds.example.org/"


class Shared:
    """A reviewer server sharing its build of main, and a writer whose dependencies are "mine". Docker is
    replaced: the unpacking only makes the folder it would. The project is real git: Base, ten files that import
    it (one through another), and Alone, which imports nothing."""

    def __init__(self, key="mine"):
        root = Path(tempfile.mkdtemp())
        self.box = sandbox.Sandbox.__new__(sandbox.Sandbox)
        self.box.workspace, self.box.state = root / "workspace", root / "state"
        self.box.state.mkdir()
        self.project = Workspace(root)
        self.project.root.mkdir()
        self.project.git("init", "-q")
        self.write("P/Base.lean", "def base := 0")
        self.write("P/Alone.lean", "def alone := 0")
        self.write("P/User0.lean", "module\n\npublic import P.Base")
        for n in range(1, 10):
            self.write(f"P/User{n}.lean", "import P.User0" if n == 1 else "import P.Base")
        self.box.elan, self.box.deps_volume = "elan", "physlib-writer-deps-mine"
        self.archive = self.sent = b"a build of main"
        self.manifest = {"commit": self.merge(), "key": key, "bytes": len(self.archive),
                         "sha256": hashlib.sha256(self.archive).hexdigest()}
        self.asked, self.logged, self.downloads, self.unpacked = [], [], 0, 0
        self.result = sandbox.Result(0, "")

    def write(self, path, text):
        (self.project.root / path).parent.mkdir(exist_ok=True)
        (self.project.root / path).write_text(text + "\n")

    def merge(self):
        """Commit the workspace as the latest main."""
        self.project.git("add", "P")
        self.project.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        return self.project.git("rev-parse", "HEAD").strip()

    def main_moves_on(self, path):
        """`path` changes on main, and the reviewer server shares the build of that."""
        self.write(path, f"def new := {len(self.asked)}")
        self.manifest["commit"] = self.merge()

    def open(self, url, timeout):
        self.asked.append(url)
        if url == URL + "main-build.json":
            return io.BytesIO(json.dumps(self.manifest).encode())
        assert url == f"{URL}main-build-{self.manifest['commit']}.tar.gz", url
        self.downloads += 1
        return io.BytesIO(self.sent)

    def run(self, command, *, mounts, network, **kwargs):
        assert network == "none" and any(m.endswith("dst=/archive,readonly") for m in mounts)
        if self.result.passed:
            self.unpacked += 1
            (self.box.workspace / ".lake" / "build" / "lib").mkdir(parents=True, exist_ok=True)
        return self.result

    def fetch(self, url=URL, min_files=5):
        with mock.patch.object(sandbox, "_open", side_effect=self.open), \
                mock.patch.object(self.box, "_run", side_effect=self.run):
            self.box.fetch_main_build(url, min_files, self.project, self.logged.append)


class MainBuild(unittest.TestCase):
    def test_a_newer_build_is_taken_only_when_it_saves_enough(self):
        shared = Shared()
        shared.fetch()
        shared.fetch()
        self.assertEqual(shared.downloads, 1)
        shared.main_moves_on("P/Alone.lean")     # nothing imports it: one file to compile
        shared.fetch()
        self.assertEqual(shared.downloads, 1)
        self.assertIn("Using the build already here", shared.logged[-1])
        self.assertIn("about 1.", shared.logged[-1])
        shared.main_moves_on("P/Base.lean")      # everything imports it
        shared.fetch()
        self.assertEqual((shared.downloads, shared.unpacked), (2, 2))
        self.assertIn("about 12 fewer files", shared.logged[-1])

    def test_what_it_compiled_itself_counts(self):
        shared = Shared()
        shared.fetch()
        shared.main_moves_on("P/Base.lean")
        shared.box.note_built(shared.project)    # it built the new main before the next round
        shared.fetch()
        self.assertEqual(shared.downloads, 1)

    def test_its_own_change_counts_against_the_shared_build(self):
        shared = Shared()
        shared.fetch()
        shared.write("P/Base.lean", "def base := 1")     # the change it is working on, built and not merged
        shared.box.note_built(shared.project)
        shared.write("P/Base.lean", "def base := 0")
        shared.main_moves_on("P/Alone.lean")
        shared.write("P/Base.lean", "def base := 1")
        shared.fetch(min_files=1)
        self.assertEqual(shared.downloads, 1)

    def test_a_build_nothing_is_known_about_is_replaced(self):
        for forget in (lambda box: (box.state / "built.json").unlink(),
                       lambda box: (box.state / "built.json").write_text("[]"),
                       lambda box: (box.state / "built.json").write_text('{"dependencies": "old", "files": {}}')):
            shared = Shared()
            shared.fetch()
            forget(shared.box)
            shared.fetch()
            self.assertEqual(shared.downloads, 2)

    def test_a_build_of_a_commit_it_doesnt_have_is_taken_only_when_nothing_is_built(self):
        shared = Shared()
        shared.manifest["commit"] = "b" * 40
        shared.fetch()
        self.assertEqual(shared.downloads, 1)
        shared.fetch()
        self.assertEqual(shared.downloads, 1)
        self.assertIn("Using the build already here", shared.logged[-1])

    def test_one_made_with_other_versions_is_left_and_said_so(self):
        shared = Shared("other")
        shared.fetch()
        self.assertEqual(shared.downloads, 0)
        self.assertIn("other versions", shared.logged[-1])

    def test_it_is_taken_again_when_the_build_folder_is_gone(self):
        shared = Shared()
        shared.fetch()
        (shared.box.workspace / ".lake" / "build" / "lib").rmdir()
        shared.fetch()
        self.assertEqual(shared.unpacked, 2)

    def test_nothing_is_asked_without_an_https_address(self):
        for url in ("", "http://builds.example.org/"):
            shared = Shared()
            shared.fetch(url)
            self.assertEqual((shared.asked, shared.logged), ([], []))

    def test_a_description_it_doesnt_understand_is_refused_before_downloading(self):
        for wrong in ({"commit": "../../etc"}, {"commit": None}, {"bytes": sandbox.MAIN_BUILD_LIMIT + 1},
                      {"bytes": "9"}, {"bytes": -1}, {"sha256": "abc"}):
            shared = Shared()
            shared.manifest.update(wrong)
            shared.fetch()
            self.assertEqual((shared.downloads, shared.unpacked), (0, 0), wrong)
            self.assertIn("building it here instead", shared.logged[-1])
        shared = Shared()
        shared.manifest = ["not", "an", "object"]
        shared.fetch()
        self.assertIn("building it here instead", shared.logged[-1])

    def test_a_short_download_or_a_failed_unpacking_isnt_counted_as_taken(self):
        shared = Shared()
        shared.sent = shared.archive[:-3]
        shared.fetch()
        self.assertEqual(shared.unpacked, 0)
        shared.sent, shared.result = shared.archive, sandbox.Result(1, "tar: broken")
        shared.fetch()
        self.assertIn("tar: broken", shared.logged[-1])
        shared.result = sandbox.Result(0, "")
        shared.fetch()
        self.assertEqual(shared.unpacked, 1)

    def test_a_server_that_doesnt_answer_is_only_logged(self):
        shared = Shared()
        with mock.patch.object(sandbox, "_open", side_effect=urllib.error.URLError("refused")):
            shared.box.fetch_main_build(URL, 5, shared.project, shared.logged.append)
        self.assertIn("building it here instead", shared.logged[-1])


if __name__ == "__main__":
    unittest.main()
