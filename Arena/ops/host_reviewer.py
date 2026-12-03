#!/usr/bin/env python3
"""Run the reviewer in Reviewer/ on one Mac, without Docker or an API key.

This starts the reviewer program from Reviewer/server unchanged: the same
steps, votes, prompts, handbook pages and CI scripts. Only two parts that
depend on the host are replaced.

- The AI reviews go through a subscription command-line client (`claude -p`
  by default) instead of an API key. The model still gets the change as text
  and no tools.
- The build and the CI scripts run on this machine under macOS's
  `sandbox-exec`, with no network and no access to your home folder, instead
  of in a gVisor container.

Use it to try the whole pipeline against a local Core server. Production
reviewer servers should run Reviewer/initial-setup instead.

    python3 Arena/ops/host_reviewer.py --meta PATH/TO/PhyslibFrontier-meta \\
        --credentials core.json --data /path/with/space --passes 1

`core.json` holds {"url": ..., "arena-reviewer": {"user": ..., "password": ...}}.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import types


def load_reviewer(meta: Path):
    """Import the reviewer program without its API client."""
    sys.modules.setdefault("anthropic", types.ModuleType("anthropic"))
    sys.path.insert(0, str(meta / "Reviewer" / "server"))
    import ai, main, sandbox  # noqa: E401
    return ai, main, sandbox


def build(args):
    meta = args.meta.resolve()
    data = args.data.resolve()
    ai, main, sandbox = load_reviewer(meta)
    elan = Path(os.environ.get("ELAN_HOME", Path.home() / ".elan")).resolve()
    scratch = Path(tempfile.gettempdir()).resolve()

    # The reviewer's folders, which are container paths in production.
    folders = {name: data / name for name in ("repo", "checkout", "prep", "ci-input", "logs", "handbook", "deps", "home")}
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    main.CONFIG = meta / "Reviewer" / "reviewer.toml"
    main.STATE, main.LOGS, main.HANDBOOK = data / "state.json", folders["logs"], folders["handbook"]
    sandbox.REPO, sandbox.PREP, sandbox.CI_INPUT = folders["repo"], folders["prep"], folders["ci-input"]
    sandbox.CHECKOUT = main.CHECKOUT = folders["checkout"]
    sandbox.CI_SCRIPTS = meta / "Reviewer" / "CI-scripts"
    sandbox.give_to_runner = lambda folder: None   # no separate sandbox user on the host

    def profile(writable):
        quote = lambda path: '"' + str(path).replace('"', '\\"') + '"'
        return "\n".join([
            "(version 1)", "(allow default)", "(deny network*)",
            "(deny file-write*)",
            f"(allow file-write* {' '.join(f'(subpath {quote(path)})' for path in writable)} "
            '(literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper"))',
            f"(deny file-read-data (subpath {quote(Path.home())}))",
            f"(allow file-read-data (subpath {quote(elan)}) (subpath {quote(data)}) (subpath {quote(meta / 'Reviewer' / 'CI-scripts')}))",
        ])

    class HostSandbox(sandbox.Sandbox):
        def __init__(self, cfg):
            self.cfg = cfg

        def ensure_ready(self):
            for tool in (str(elan / "bin" / "lake"), "git", "/usr/bin/sandbox-exec"):
                if not shutil.which(tool):
                    raise SystemExit(f"{tool} is missing. Install elan and run this on macOS.")

        def _step(self, name, command, *, cwd, network, timeout_minutes, log, env=None):
            environment = {
                "PATH": f"{elan / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin",
                "HOME": str(folders["home"]), "ELAN_HOME": str(elan), "TMPDIR": str(scratch),
                "MATHLIB_CACHE_DIR": str(data / "mathlib-cache"), "LANG": "en_US.UTF-8", **(env or {}),
            }
            if not network:
                command = ["/usr/bin/sandbox-exec", "-p", profile([cwd, scratch, folders["home"]]), *command]
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("wb") as out:
                process = subprocess.Popen(command, cwd=cwd, env=environment, stdout=out, stderr=subprocess.STDOUT,
                                           start_new_session=True)
                try:
                    code = process.wait(timeout=timeout_minutes * 60)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                    code = 124
            return sandbox.Step(name, code == 0, code == 124, sandbox._tail(log, self.cfg["ci"]["log_lines"]))

        def dependencies(self, key, files, ready, log):
            """Download this dependency set once. Only the three pinning files are present."""
            folder = folders["deps"] / key
            if key in ready and (folder / ".lake" / "packages").is_dir():
                return str(folder), None
            shutil.rmtree(folder, ignore_errors=True)
            (folder / ".lake").mkdir(parents=True)
            for name, content in files.items():
                (folder / name).write_text(content)
            deps = self.cfg["dependencies"]
            step = self._step("download dependencies", deps["command"], cwd=folder, network=True,
                              timeout_minutes=deps["timeout_minutes"], log=log)
            if not step.passed:
                shutil.rmtree(folder, ignore_errors=True)
                return str(folder), step
            return str(folder), None

        def remove_dependencies(self, keys):
            for key in keys:
                shutil.rmtree(folders["deps"] / key, ignore_errors=True)

        def ci(self, deps_folder, log_dir):
            ci = self.cfg["ci"]
            checkout = folders["checkout"]
            # Each build gets its own copy of the packages. On APFS the copy is a clone, so it is quick.
            packages = checkout / ".lake" / "packages"
            shutil.rmtree(packages, ignore_errors=True)
            subprocess.run(["/bin/cp", "-cR", f"{deps_folder}/.lake/packages", str(packages)], check=True)
            steps = [self._step("build", ci["build_command"], cwd=checkout, network=False,
                                timeout_minutes=ci["build_timeout_minutes"], log=log_dir / "build.log")]
            if not steps[-1].passed:
                return steps
            inputs = {"CI_SOURCE": str(folders["ci-input"] / "source"),
                      "CI_CHANGED_FILES": str(folders["ci-input"] / "changed-files.txt")}
            for script in sorted(p for p in sandbox.CI_SCRIPTS.iterdir() if p.is_file() and os.access(p, os.X_OK)):
                steps.append(self._step(script.name, [str(script)], cwd=checkout, network=False, env=inputs,
                                        timeout_minutes=ci["script_timeout_minutes"], log=log_dir / f"{script.name}.log"))
            return steps

    class CommandLineReviewer(ai.AIReviewer):
        """Ask a subscription command-line client, with no tools, and hold its answer to the schema."""

        def __init__(self, cfg, command):
            self.cfg, self.command = cfg, command

        def _ask(self, system, content, schema, effort):
            prompt = "\n\n".join([
                system, *(block["text"] for block in content),
                "Answer with one JSON object that matches this JSON Schema, and nothing else:\n" + json.dumps(schema),
            ])
            with tempfile.TemporaryDirectory() as empty:   # no project files or instructions in reach
                try:
                    done = subprocess.run(self.command, input=prompt, text=True, capture_output=True, cwd=empty,
                                          timeout=args.ai_timeout_minutes * 60)
                except subprocess.TimeoutExpired:
                    raise ai.ReviewUnavailable("the review timed out") from None
            if done.returncode != 0:
                raise ai.ReviewUnavailable(f"the review command failed: {done.stderr.strip()[-300:]}")
            text = done.stdout.strip()
            start, end = text.find("{"), text.rfind("}")
            try:
                answer = json.loads(text[start:end + 1])
            except ValueError:
                raise ai.ReviewUnavailable("the review wasn't valid JSON") from None
            for key, rule in schema["properties"].items():
                if key not in answer or ("enum" in rule and answer[key] not in rule["enum"]):
                    raise ai.ReviewUnavailable(f"the review left out `{key}`")
            return answer

    class HostReviewer(main.Reviewer):
        def __init__(self):
            with main.CONFIG.open("rb") as f:
                self.cfg = tomllib.load(f)
            credentials = json.loads(args.credentials.read_text())
            account = credentials["arena-reviewer"]
            self.gerrit = main.Gerrit(credentials["url"], account["user"], account["password"])
            self.ai = CommandLineReviewer(self.cfg, args.ai_command)
            self.repo = sandbox.Repo(self.gerrit.project_url(self.cfg["gerrit"]["project"]))
            self.sandbox = HostSandbox(self.cfg)
            self.handbook = main.Handbook(self.cfg["code_review"])
            self.code_review_prompt = main.read_config_file(self.cfg["code_review"]["prompt"])
            self.security_prompt = main.read_config_file(self.cfg["security_review"]["prompt"])
            with (meta / "Writer" / "tasks.toml").open("rb") as f:
                self.tasks = tomllib.load(f).get("writer-task", {})
            self.state = main.State()

        def run_passes(self, passes, poll_seconds):
            """Review what is pending, a fixed number of times. The production reviewer loops forever."""
            account = self.gerrit.get("accounts/self")
            main.log(f"Signed in to {self.gerrit.url} as {account.get('username')}.")
            self.sandbox.ensure_ready()
            self.handbook.pages()
            gerrit_cfg = self.cfg["gerrit"]
            for number in range(passes):
                for change in self.gerrit.open_changes(gerrit_cfg["project"], gerrit_cfg["branch"]):
                    if change["current_revision"] not in self.state.data["reviewed"]:
                        self.review_with_retries(change)
                if number + 1 < passes:
                    time.sleep(poll_seconds)

    return HostReviewer()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--meta", type=Path, required=True, help="A PhyslibFrontier-meta checkout with Reviewer/ and Writer/.")
    parser.add_argument("--credentials", type=Path, required=True, help="JSON with the Core address and the reviewer account.")
    parser.add_argument("--data", type=Path, required=True, help="Where to keep fetched changes, dependencies and logs.")
    parser.add_argument("--passes", type=int, default=1, help="How many times to look for pending changes before exiting.")
    parser.add_argument("--poll-seconds", type=int, default=30)
    parser.add_argument("--ai-timeout-minutes", type=int, default=15)
    parser.add_argument("--ai-command", nargs="+", default=["claude", "-p", "--tools", ""],
                        help="A command that reads a prompt on standard input and prints the answer.")
    args = parser.parse_args()
    reviewer = build(args)
    reviewer.run_passes(args.passes, args.poll_seconds)


if __name__ == "__main__":
    main()
