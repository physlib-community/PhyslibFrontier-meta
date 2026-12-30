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

URL = "https://builds.example.org/"


class Shared:
    """A reviewer server sharing one build, and a writer whose dependencies are "mine". Docker is replaced: the
    unpacking only makes the folder it would."""

    def __init__(self, key="mine"):
        root = Path(tempfile.mkdtemp())
        self.box = sandbox.Sandbox.__new__(sandbox.Sandbox)
        self.box.workspace, self.box.state = root / "workspace", root / "state"
        self.box.state.mkdir()
        self.box.elan, self.box.deps_volume = "elan", "physlib-writer-deps-mine"
        self.archive = self.sent = b"a build of main"
        self.manifest = {"commit": "a" * 40, "key": key, "bytes": len(self.archive),
                         "sha256": hashlib.sha256(self.archive).hexdigest()}
        self.asked, self.logged, self.downloads, self.unpacked = [], [], 0, 0
        self.result = sandbox.Result(0, "")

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

    def fetch(self, url=URL):
        with mock.patch.object(sandbox, "_open", side_effect=self.open), \
                mock.patch.object(self.box, "_run", side_effect=self.run):
            self.box.fetch_main_build(url, self.logged.append)


class MainBuild(unittest.TestCase):
    def test_a_newer_build_replaces_the_one_taken_before(self):
        shared = Shared()
        shared.fetch()
        shared.fetch()
        self.assertEqual(shared.unpacked, 1)
        shared.manifest["commit"] = "b" * 40
        shared.fetch()
        self.assertEqual(shared.unpacked, 2)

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
            shared.box.fetch_main_build(URL, shared.logged.append)
        self.assertIn("building it here instead", shared.logged[-1])


if __name__ == "__main__":
    unittest.main()
