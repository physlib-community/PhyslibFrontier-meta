"""A meta release takes its runtime and attribution from the same published commit."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

BUILDER = Path(__file__).resolve().parents[1] / "prepare_release.py"


class MetaReleaseTests(unittest.TestCase):
    def test_package_published_tree_and_leave_existing_output_intact(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            repo = root / "checkout"
            repo.mkdir()

            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

            git("init", "-q", "-b", "review")
            files = {
                "Arena/backend/server.py": "# published backend\n",
                "Arena/backend/frontier_activity.py": "# current activity feed\n",
                "Arena/backend/pr-additions.json": "{}",
                "Arena/backend/contributor-additions.json": "{}",
                "Arena/backend/LICENSE": "backend",
                "Arena/backend/tests/local-fixture.sqlite3": "test fixture",
                "Arena/public/index.html": "published frontend",
                "Arena/LICENSE": "Arena",
                "Arena/LICENSE.physlib-website": "site",
            }
            for vendor in ("vendor-navbar", "vendor-globe"):
                files[f"Arena/{vendor}/LICENSE.fixture"] = "attribution"
                files[f"Arena/{vendor}/UPSTREAM.md"] = "source"
            for filename, content in files.items():
                path = repo / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            builder = repo / "Arena/backend/prepare_release.py"
            shutil.copyfile(BUILDER, builder)
            git("add", ".")
            git("-c", "user.name=Arena test", "-c", "user.email=arena@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "Published fixture")
            sha = git("rev-parse", "HEAD")
            git("init", "-q", "--bare", str(root / "remote.git"))
            git("remote", "add", "origin", str(root / "remote.git"))
            git("push", "-q", "origin", "review")
            (repo / "Arena/backend/server.py").write_text("unpublished")
            (repo / "Arena/public/local.txt").write_text("local only")
            release = root / "release"
            args = [sys.executable, str(builder), str(release), "--meta-branch", "review"]
            subprocess.run(args, check=True, capture_output=True)
            for marker in (".frontier-revision", ".frontend-revision", ".backend-revision"):
                self.assertEqual((release / marker).read_text().strip(), sha)
            self.assertEqual((release / "server.py").read_text(), files["Arena/backend/server.py"])
            self.assertEqual((release / "public/index.html").read_text(), "published frontend")
            self.assertFalse((release / "public/local.txt").exists())
            self.assertFalse((release / "tests").exists())
            self.assertTrue((release / "frontier_activity.py").is_file())
            self.assertFalse((release / "pr-additions.json").exists())
            self.assertFalse((release / "contributor-additions.json").exists())
            self.assertEqual((release / "licenses/vendor-globe/LICENSE.fixture").read_text(), "attribution")
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
            self.assertEqual((release / ".frontier-revision").read_text().strip(), sha)
