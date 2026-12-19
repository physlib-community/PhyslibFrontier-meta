"""The CI scripts' input reaches them through a container volume, readable by them (they run as you, and the
writer's umask makes its files private) (Sandbox.fill_ci_input), not a folder
shared from this computer: Docker Desktop can show a container a file as it was a moment before,
missing, when it was just deleted and made again, so each check must see exactly its own input.

Needs Docker or Podman (as the writer chooses, see sandbox.choose_engine) and the writer's sandbox image
there; skipped without them.
Run from Writer/: python3 -m unittest discover -s tests
"""

import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))


def ready_engine() -> str | None:
    from sandbox import choose_engine, engine_env
    cfg = tomllib.loads((WRITER / "writer.toml").read_text())["sandbox"]
    engine, _ = choose_engine(cfg.get("engine", "auto"))
    if engine is None:
        return None
    found = subprocess.run([engine, "image", "inspect", cfg["image"]], capture_output=True, env=engine_env(engine))
    return engine if found.returncode == 0 else None


ENGINE = ready_engine()


@unittest.skipUnless(ENGINE, "needs Docker or Podman and the writer's sandbox image")
class CiInputVolume(unittest.TestCase):
    def setUp(self):
        # As the writer runs (main.py): the files it copies are readable only by their owner.
        self.addCleanup(os.umask, os.umask(0o077))
        from sandbox import Sandbox, engine_cli, engine_env
        from workspace import Workspace
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name) / "data"
        self.workspace = Workspace(data)
        self.workspace.root.mkdir(parents=True)
        self.workspace.git("init", "-q")
        (self.workspace.root / "A.lean").write_text("v0\n")
        self.workspace.git("add", "-A")
        self.workspace.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base")
        self.base = self.workspace.git("rev-parse", "HEAD").strip()
        cfg = tomllib.loads((WRITER / "writer.toml").read_text())
        deps = tomllib.loads((WRITER.parent / "Reviewer" / "reviewer.toml").read_text())["dependencies"]
        self.box = Sandbox(cfg, deps, self.workspace.root, data / "state", engine=ENGINE)
        self.box.deps_volume = f"{self.box.ci_volume}-test-deps"
        engine_cli(ENGINE, "volume", "create", self.box.deps_volume)
        self.addCleanup(subprocess.run, [ENGINE, "volume", "rm", "-f", self.box.ci_volume, self.box.deps_volume],
                        capture_output=True, env=engine_env(ENGINE))
        self.dest = data / "ci-input"

    def read(self) -> str:
        result = self.box._run(["sh", "-c", "cat /ci-input/source/A.lean /ci-input/task.txt 2>&1; ls /ci-input/source; "
                                "touch /ci-input/x 2>/dev/null || echo read-only"],
                               mounts=self.box._work_mounts(self.dest), network="none", workdir="/work",
                               timeout_minutes=2)
        return " ".join(result.output.split())

    def test_every_check_sees_exactly_its_own_input_at_once(self):
        for version in ("v1", "v2", "v3"):
            (self.workspace.root / "A.lean").write_text(f"{version}\n")
            if version == "v2":
                (self.workspace.root / "Gone.lean").write_text("only in v2\n")
            if version == "v3":
                (self.workspace.root / "Gone.lean").unlink()
            self.workspace.prepare_ci_input(self.base, self.dest, f"task-{version}")
            self.box.fill_ci_input(self.dest)
            files = "A.lean Gone.lean" if version == "v2" else "A.lean"
            self.assertEqual(self.read(), f"{version} task-{version} {files} read-only")


if __name__ == "__main__":
    unittest.main()
