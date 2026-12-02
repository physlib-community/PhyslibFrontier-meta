"""Exercise the offline checker at its command-line entry point."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CHECKER = Path(__file__).with_name("review_evidence.py")
FIXTURE = CHECKER.parents[1] / "public" / "examples" / "wilson-line.lean"
FIXTURE_DIGEST = "3d2dde53cf4d5cff85d25f0f33a0281eb251fffdc6e9d580809164a9efdb7d52"
WORKER_ID = "1" * 24
TEST_LEAN = os.environ.get("ARENA_TEST_LEAN")


class EvidenceCheckTests(unittest.TestCase):
    def invoke(self, *args, artifact=FIXTURE):
        return subprocess.run(
            [sys.executable, "-B", str(CHECKER), str(artifact), "--goal-id", "preview-compactification",
             "--revision", "3", "--worker-id", WORKER_ID, *args],
            capture_output=True, text=True,
        )

    def test_public_hash_matches_local_bytes(self):
        url = f"https://physcode.org/arena/examples/wilson-line.lean#sha256={FIXTURE_DIGEST.upper()}"
        result = self.invoke("--evidence-url", url)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual((receipt["goal_id"], receipt["revision"], receipt["worker_id"]),
                         ("preview-compactification", 3, WORKER_ID))
        self.assertEqual(receipt["evidence_url"], url)
        self.assertEqual(receipt["integrity"], {
            "status": "matched", "expected_sha256": FIXTURE_DIGEST, "observed_sha256": FIXTURE_DIGEST,
        })
        self.assertEqual(receipt["lean"], {"status": "not-run"})

    def test_conflicting_and_missing_digests_are_input_errors(self):
        url = "https://physcode.org/arena/examples/wilson-line.lean"
        for options in [("--evidence-url", url), ("--sha256", "0" * 64,
                        "--evidence-url", f"{url}#sha256={FIXTURE_DIGEST}")]:
            with self.subTest(options=options):
                result = self.invoke(*options)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_mismatch_never_runs_lean_or_creates_a_log(self):
        with TemporaryDirectory() as scratch:
            log = Path(scratch) / "lean.log"
            # This is deliberately not a Lean binary: a mismatch must not execute anything.
            result = self.invoke("--sha256", "0" * 64, "--lean", sys.executable,
                                 "--lean-project", scratch, "--lean-log", str(log))
            self.assertEqual(result.returncode, 1, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["integrity"]["status"], "mismatch")
            self.assertEqual(receipt["integrity"]["observed_sha256"], FIXTURE_DIGEST)
            self.assertEqual(receipt["lean"], {"status": "not-run"})
            self.assertFalse(log.exists())

    @unittest.skipUnless(TEST_LEAN, "Set ARENA_TEST_LEAN to an installed Lean binary.")
    def test_shipped_fixture_checks_and_log_matches(self):
        with TemporaryDirectory() as scratch:
            log = Path(scratch) / "lean.log"
            result = self.invoke("--sha256", FIXTURE_DIGEST, "--lean", TEST_LEAN,
                                 "--lean-project", scratch, "--lean-log", str(log))
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["lean"]["status"], "passed")
            self.assertIn("Lean (version", receipt["lean"]["version"])
            output = log.read_bytes()
            self.assertIn(b"[1, 0, 1, 0]", output)
            self.assertIn(b"[1, 1, 1, 0]", output)
            self.assertEqual(receipt["lean"]["log_sha256"], sha256(output).hexdigest())
            self.assertEqual(log.stat().st_mode & 0o077, 0)

    @unittest.skipUnless(TEST_LEAN, "Set ARENA_TEST_LEAN to an installed Lean binary.")
    def test_local_import_and_sorry_remain_distinct_from_integrity(self):
        with TemporaryDirectory() as scratch:
            scratch = Path(scratch)
            imports = scratch / "imports"
            imports.mkdir()
            (scratch / "Prior.lean").write_text("theorem prior : True := True.intro\n", encoding="utf-8")
            subprocess.run([TEST_LEAN, "-o", str(imports / "Prior.olean"), "Prior.lean"],
                           cwd=scratch, check=True, capture_output=True)
            artifact = scratch / "Draft.lean"
            for proof, status, exit_code in [("prior", "passed", 0), ("by sorry", "failed", 1)]:
                with self.subTest(proof=proof):
                    content = f"import Prior\ntheorem result : True := {proof}\n".encode("ascii")
                    artifact.write_bytes(content)
                    result = self.invoke("--sha256", sha256(content).hexdigest(),
                                         "--lean", TEST_LEAN, "--lean-project", str(scratch),
                                         "--lean-path", "imports", artifact=artifact)
                    self.assertEqual(result.returncode, exit_code, result.stderr)
                    receipt = json.loads(result.stdout)
                    self.assertEqual(receipt["integrity"]["status"], "matched")
                    self.assertEqual(receipt["lean"]["status"], status)


if __name__ == "__main__":
    unittest.main()
