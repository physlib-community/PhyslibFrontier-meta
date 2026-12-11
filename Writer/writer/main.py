"""Write a change to PhyslibFrontier with an AI agent, on your own computer.

    ./Writer/write list                    list the tasks
    ./Writer/write goals                   list the goals (from the Core server)
    ./Writer/write TASK                    work on a task, then upload the change for review
    ./Writer/write goal --goal ID          work on the goal in Goals/ID/Goal.md

Options:
    --note TEXT     extra directions for the agent
    --no-upload     stop before uploading, leaving the change in Writer/.data/workspace
    --yes           upload without asking first

Each run starts from the Core server's latest code, runs the agent, runs the
reviewers' checks, and, if they pass and you agree, uploads the change with
your Gerrit account. Run ./Writer/setup once first.

Goals and directions come only from the repository: Goals/<id>/Goal.md and
Directions/*.md. Every task gets the directions; the goal task also gets its
goal. The writer never contacts PhyslibArena.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import sys
import tempfile
import tomllib
from pathlib import Path

import handbook
from agent import Context, run_agent, system_prompt
from sandbox import DependencyError, Sandbox, check_docker
from workspace import Workspace, allowed

WRITER = Path(__file__).resolve().parent.parent
META = WRITER.parent
DATA = WRITER / ".data"
SECRETS = WRITER / "secrets"


# Terminal control sequences (colours, but also window titles and clipboard
# writes) from model or tool output, and other control characters.
TERMINAL_CONTROL = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
                              r"|[\x00-\x08\x0b-\x1f\x7f]")


def log(message: str) -> None:
    print(TERMINAL_CONTROL.sub("", message), flush=True)


GOAL_ID = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")


def goal_title(text: str, fallback: str) -> str:
    first = text.splitlines()[0] if text else ""
    return first[2:].strip() if first.startswith("# ") else fallback


def load_toml(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def load_env() -> dict[str, str]:
    env = {}
    path = WRITER / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
    missing = [key for key in ("GERRIT_USER", "GIT_NAME", "GIT_EMAIL") if not env.get(key)]
    secrets = [name for name in ("anthropic-api-key", "gerrit-http-password") if not (SECRETS / name).is_file()]
    if missing or secrets:
        raise SystemExit("The writer isn't set up yet. Run ./Writer/setup first.")
    return env


def ci_report(results) -> tuple[bool, str]:
    lines, passed = [], True
    for name, result in results:
        if result.passed:
            lines.append(f"{name}: passed")
        else:
            passed = False
            lines.append(f"{name}: FAILED (exit code {result.code})\n{result.output[-6000:]}")
    return passed, "\n\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("task")
    parser.add_argument("--goal")
    parser.add_argument("--note", default="")
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    cfg = load_toml(WRITER / "writer.toml")
    reviewer_cfg = load_toml(META / "Reviewer" / "reviewer.toml")
    tasks = load_toml(WRITER / "tasks.toml").get("writer-task", {})

    core = cfg["core"]
    project_url = core["url"].rstrip("/") + "/" + core["project"]
    if args.task == "list":
        for task_id, task in tasks.items():
            if task.get("made_by") != "arena":
                log(f"{task_id:12} {task.get('name', '')}\n{'':12} {task.get('description', '')}\n")
        return 0
    if args.task == "goals":
        with tempfile.TemporaryDirectory() as scratch:
            listing = Workspace(Path(scratch))
            rev = listing.reset(project_url, core["branch"])
            for goal_id in listing.committed_names(rev, "Goals"):
                text = listing.committed_file(rev, f"Goals/{goal_id}/Goal.md")
                if text is not None:
                    log(f"{goal_id}\n    {goal_title(text, goal_id)}")
        return 0
    if args.task not in tasks or tasks[args.task].get("made_by") == "arena":
        raise SystemExit(f"Unknown task `{args.task}`. See ./Writer/write list.")
    task = tasks[args.task]
    needs_goal = any("<specific-goal>" in p for p in task.get("permissions", []))
    if needs_goal and not args.goal:
        raise SystemExit(f"Task `{args.task}` works on a goal: give --goal ID (see ./Writer/write goals).")
    if args.goal and not GOAL_ID.fullmatch(args.goal):
        raise SystemExit("A goal id is lowercase letters, digits and hyphens, as listed by ./Writer/write goals.")
    may_change = lambda path: allowed(path, task.get("permissions", []), args.goal)  # noqa: E731

    env = load_env()
    check_docker()
    DATA.mkdir(exist_ok=True)
    lock = (DATA / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Another ./Writer/write is already running.") from None

    # 1. Start from the Core server's latest code, and read the goal and the
    #    directions from it.
    workspace = Workspace(DATA)
    log(f"Fetching the latest {core['project']} from {core['url']}")
    base = workspace.reset(project_url, core["branch"])
    goal = None
    if needs_goal:
        goal_text = workspace.committed_file(base, f"Goals/{args.goal}/Goal.md")
        if goal_text is None:
            raise SystemExit(f"There is no goal `{args.goal}` (no Goals/{args.goal}/Goal.md). See ./Writer/write goals.")
        goal = (args.goal, goal_text)
    directions = {name: text for name in workspace.committed_names(base, "Directions")
                  if name.endswith(".md") and (text := workspace.committed_file(base, f"Directions/{name}")) is not None}

    # 2. Dependencies, downloaded once per version, without the project's code present.
    sandbox = Sandbox(cfg, reviewer_cfg["dependencies"], workspace.root, DATA / "state")
    if not sandbox.runtime:
        log("gVisor isn't available, so commands run in an ordinary Docker container.")
    try:
        sandbox.prepare_dependencies(log)
    except DependencyError as error:
        raise SystemExit(f"The project's dependency files aren't allowed: {error}") from None

    def check() -> str:
        workspace.prepare_ci_input(base, DATA / "ci-input")
        passed, report = ci_report(sandbox.run_ci(reviewer_cfg["ci"]["build_command"], DATA / "ci-input"))
        return ("All checks passed.\n\n" if passed else "Some checks failed.\n\n") + report

    # 3. The agent.
    prompt_path = (WRITER / task.get("prompt", "")).resolve() if task.get("prompt") else None
    task_prompt = prompt_path.read_text() if prompt_path and prompt_path.is_file() else ""
    if task.get("prompt") and not task_prompt:
        log(f"Note: the task's prompt file {task['prompt']} doesn't exist; using its description only.")
    system = system_prompt(args.task, task, task_prompt, goal, directions,
                           handbook.pages(reviewer_cfg["code_review"], DATA, log))
    ctx = Context(workspace=workspace, sandbox=sandbox, may_change=may_change, check=check,
                  can_update_dependencies=may_change("lake-manifest.json"),
                  output_characters=cfg["agent"]["output_characters"], log=log)
    log(f"Starting the agent on task `{args.task}`.\n")
    submission = run_agent((SECRETS / "anthropic-api-key").read_text().strip(), cfg, system, args.note, ctx)
    if submission is None:
        log("\nThe agent stopped without submitting a change. Nothing was uploaded.")
        return 1

    # 4. What changed, limited to what the task may change.
    changed, deleted = workspace.changes(base)
    outside = [path for path in changed + deleted if not may_change(path)]
    files = [path for path in changed + deleted if may_change(path)]
    if outside:
        log("\nThese files changed but the task may not change them, so they are left out:\n  "
            + "\n  ".join(outside))
    if not files:
        log(f"\nThe agent made no change it may upload.\n\n{submission['description']}")
        return 1

    # 5. The reviewers' checks, one last time.
    log("\nRunning the reviewers' CI checks on the final change.")
    report = check()
    log(report)
    if not report.startswith("All checks passed"):
        log(f"\nThe change doesn't pass CI, so it wasn't uploaded. It's in {workspace.root}.")
        return 1

    message = f"{submission['title']}\n\n{submission['description']}\n\nTask: {args.task}"
    if args.goal:
        message += f"\nGoal: {args.goal}"
    log(f"\n{'=' * 72}\n{message}\n{'=' * 72}\nFiles:\n  " + "\n  ".join(files))
    if args.no_upload:
        log(f"\nNot uploaded (--no-upload). The change is in {workspace.root}.")
        return 0
    if not args.yes:
        answer = input(f"\nUpload this change to {core['url']} as {env['GERRIT_USER']}? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            log(f"Not uploaded. The change is in {workspace.root}.")
            return 0

    # 6. Upload for review.
    workspace.commit(files, message, env["GIT_NAME"], env["GIT_EMAIL"])
    output = workspace.push(project_url, env["GERRIT_USER"], SECRETS / "gerrit-http-password", core["branch"])
    log("\nUploaded for review.")
    for line in output.splitlines():
        if "http" in line:
            log(line.removeprefix("remote:").strip())
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
