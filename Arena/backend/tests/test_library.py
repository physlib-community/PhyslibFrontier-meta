"""The Library page's data: Lean files as blocks to read, and the library's files from a clone of the Core."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lean_file
from core import Core, CoreError
from library import HISTORY_RETRY_SECONDS, Library

LEAN = """import Mathlib.Algebra.Basic
/-!
# The `Klein-Gordon` equation

sorry, words only
-/
namespace Physics
variable (m : ℝ)

/-- The mass. -/
def mass (x : ℝ := 1) : ℝ := x

/-- It is
positive. -/
@[simp]
lemma mass_pos (h : 0 < m) : let y := m; 0 < y := by
  -- not sorry
  sorry

private theorem hidden : True := trivial

variable (n : ℕ) in
theorem Inner.named : n = n := rfl
end Physics
theorem outside : True := by
  trivial
"""


class LeanFileTest(unittest.TestCase):
    def setUp(self):
        self.blocks = lean_file.blocks(LEAN)
        self.declared = {b["name"]: b for b in self.blocks if b["type"] == "declaration"}

    def test_blocks_in_order(self):
        self.assertEqual([b["type"] for b in self.blocks],
                         ["import", "text", "code", *["declaration"] * 5])
        self.assertEqual(self.blocks[0]["module"], "Mathlib.Algebra.Basic")

    def test_names_are_within_their_namespace(self):
        self.assertEqual([b["full"] for b in self.declared.values()],
                         ["Physics.mass", "Physics.mass_pos", "Physics.hidden", "Physics.Inner.named", "outside"])

    def test_a_statement_ends_where_its_proof_starts(self):
        self.assertEqual(self.declared["mass"]["statement"], "def mass (x : ℝ := 1) : ℝ")
        self.assertEqual(self.declared["mass"]["body"], ":= x")
        result = self.declared["mass_pos"]
        self.assertTrue(result["statement"].endswith("let y := m; 0 < y"))
        self.assertTrue(result["body"].startswith(":= by"))

    def test_what_is_before_a_declaration_belongs_to_it(self):
        result = self.declared["mass_pos"]
        self.assertEqual(result["doc"], "It is\npositive.")
        self.assertTrue(result["statement"].startswith("@[simp]\nlemma"))
        lines = LEAN.split("\n")
        self.assertEqual(lines[result["line"] - 1], "/-- It is")
        self.assertEqual(lines[result["at"] - 1], "@[simp]")
        self.assertEqual(lines[result["end"] - 1], "  sorry")
        self.assertIn("variable (n : ℕ) in", self.declared["Inner.named"]["statement"])

    def test_summary(self):
        about = lean_file.summary(LEAN)
        self.assertEqual((about["title"], about["results"], about["definitions"], about["unfinished"]),
                         ("The Klein-Gordon equation", 4, 1, 1))
        self.assertNotIn("Physics.hidden", [name for name, _, _ in about["names"]])   # private


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b.test", "-c", "commit.gpgsign=false", *args],
                   cwd=folder, check=True, capture_output=True)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "secret.txt").write_text("secret")
        self.origin = root / "PhyslibFrontier"
        (self.origin / "PhyslibFrontier").mkdir(parents=True)
        git(self.origin, "init", "-q", "-b", "main")
        (self.origin / "PhyslibFrontier" / "Waves.lean").write_text(LEAN)
        (self.origin / "README.md").write_text("# Read me\n")
        (self.origin / "picture.png").write_bytes(b"\x89PNG\0\xff")
        (self.origin / "link.txt").symlink_to(root / "secret.txt")
        git(self.origin, "add", ".")
        git(self.origin, "commit", "-q", "-m", "Start\n\nChange-Id: I1")
        self.now = 0
        self.core = Core("http://core.test/", f"file://{root}/", "PhyslibFrontier", "main", root / "data" / "repository")
        self.library = Library(self.core, clock=lambda: self.now)

    def test_index(self):
        index = self.library.index()
        files = {file["path"]: file for file in index["files"]}
        self.assertEqual(set(files), {"PhyslibFrontier/Waves.lean", "README.md", "picture.png"})   # no links
        self.assertEqual(files["README.md"]["title"], "Read me")
        self.assertIsNone(files["picture.png"]["lines"])
        self.assertEqual(files["PhyslibFrontier/Waves.lean"]["commit"], index["commit"])
        stats = index["stats"]
        self.assertEqual((stats["files"], stats["results"], stats["unfinished"], stats["changes"]), (1, 4, 1, 1))
        self.assertEqual(index["download"]["unpacked"], sum(file["size"] for file in index["files"]))
        self.assertGreater(index["download"]["packed"], 0)

    def test_only_the_librarys_files_are_given(self):
        self.assertEqual(self.library.file("README.md")["text"], "# Read me\n")
        self.assertIsNone(self.library.file("picture.png")["text"])
        self.assertEqual(self.library.file("PhyslibFrontier/Waves.lean")["blocks"][0]["type"], "import")
        for path in ("", "../secret.txt", "/etc/passwd", "link.txt", ".git/config", "PhyslibFrontier", "nothing.lean"):
            self.assertIsNone(self.library.file(path), path)

    def test_search_reads_hyphens_and_line_ends_as_spaces(self):
        for words in ("klein gordon", "Klein-Gordon", "it is positive"):
            self.assertEqual(self.library.search(words)["paths"], ["PhyslibFrontier/Waves.lean"], words)
        self.assertEqual(self.library.search("x")["count"], 0)   # too short to look for

    def test_without_the_history_only_the_dates_are_missing(self):
        asked = []

        def failing():
            asked.append(self.now)
            raise CoreError("no")
        self.core.history = failing
        for self.now in (0, 1, HISTORY_RETRY_SECONDS):   # it isn't asked for again at once
            index = self.library.index()
        self.assertEqual(asked, [0, HISTORY_RETRY_SECONDS])
        self.assertEqual(len(index["files"]), 3)
        self.assertIsNone(index["files"][0]["changed"])
        self.assertIsNone(index["stats"]["changes"])


if __name__ == "__main__":
    unittest.main()
