"""Write a change to PhyslibFrontier with an AI agent, on your own computer.

    ./Writer/write list                    list the tasks
    ./Writer/write goals                   list the goals, open ones first (from the Core server)
    ./Writer/write directions              list the directions
    ./Writer/write TASK                    work on a task, then upload the change for review
    ./Writer/write goal                    work on an open goal, chosen at random
    ./Writer/write goal --goal ID          work on the goal in Goals/ID/Goal.md
    ./Writer/write direction               apply a direction, chosen at random
    ./Writer/write direction --direction ID  apply the direction in Directions/ID.md
    ./Writer/write papers                  list the papers, least linked first
    ./Writer/write paper                   link results of a paper, chosen at random
    ./Writer/write paper --paper ID        link results of the paper in Papers/ID/

Options:
    --note TEXT     extra directions for the agent
    --no-upload     stop before uploading, leaving the change in Writer/.data/workspace
    --yes           upload without asking first

Each run starts from the Core server's latest code, runs the agent, runs the
reviewers' checks, and, if they pass and you agree, uploads the change with
your Gerrit account. Run ./Writer/setup once first.

Goals, directions and papers come only from the repository: Goals/<id>/Goal.md,
Directions/*.md and Papers/<arXiv id>/. A goal is open until it has
Evidence/Solution.lean. Every task gets all the directions; the goal,
direction and paper tasks also get the one they work on. For a paper, the
writer downloads its PDF from arxiv.org (the version in _defaults.json) and
gives it to the agent. The writer never contacts PhyslibArena.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import random
import re
import sys
import tempfile
import tomllib
import urllib.error
import urllib.request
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


ITEM_ID = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")


def goals_in(workspace: Workspace, rev: str) -> dict[str, tuple[str, bool]]:
    """Every goal: its title, and whether it is solved (has Evidence/Solution.lean)."""
    found = {}
    for goal_id in workspace.committed_names(rev, "Goals"):
        text = workspace.committed_file(rev, f"Goals/{goal_id}/Goal.md") if ITEM_ID.fullmatch(goal_id) else None
        if text is not None:
            solved = workspace.committed_file(rev, f"Goals/{goal_id}/Evidence/Solution.lean") is not None
            found[goal_id] = (goal_title(text, goal_id), solved)
    return found


def directions_in(workspace: Workspace, rev: str) -> dict[str, str]:
    """Every direction's text, by ID."""
    found = {}
    for name in workspace.committed_names(rev, "Directions"):
        direction_id = name.removesuffix(".md")
        if name.endswith(".md") and ITEM_ID.fullmatch(direction_id):
            text = workspace.committed_file(rev, f"Directions/{name}")
            if text is not None:
                found[direction_id] = text
    return found


# A paper's folder: its arXiv ID, with "/" in an old-style ID written as "_".
PAPER_ID = re.compile(r"\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[A-Z]{2})?_\d{7}")
PDF_LIMIT = 30_000_000


def papers_in(workspace: Workspace, rev: str) -> dict[str, tuple[str, str | None, int]]:
    """Every paper: its title, its version, and how many links it has."""
    found = {}
    for paper_id in workspace.committed_names(rev, "Papers"):
        text = workspace.committed_file(rev, f"Papers/{paper_id}/_defaults.json") if PAPER_ID.fullmatch(paper_id) else None
        if text is None:
            continue
        try:
            subject = json.loads(text).get("subject", {})
            title = subject.get("citation", {}).get("title") or f"arXiv:{paper_id}"
            version = subject.get("version")
        except (ValueError, AttributeError):
            title, version = f"arXiv:{paper_id}", None
        links = workspace.committed_file(rev, f"Papers/{paper_id}/links.jsonl") or ""
        version = version if isinstance(version, str) and re.fullmatch(r"v\d{1,3}", version) else None
        found[paper_id] = (str(title), version, sum(1 for line in links.splitlines() if line.strip()))
    return found


def paper_pdf(paper_id: str, version: str | None) -> bytes:
    """The paper's PDF, from arxiv.org itself, at the version the links refer to."""
    url = f"https://arxiv.org/pdf/{paper_id.replace('_', '/')}{version or ''}"
    request = urllib.request.Request(url, headers={"User-Agent": "PhyslibFrontier-Writer"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read(PDF_LIMIT + 1)
    except (urllib.error.URLError, OSError) as error:
        raise SystemExit(f"Couldn't download {url}: {error}") from None
    if len(data) > PDF_LIMIT or not data.startswith(b"%PDF"):
        raise SystemExit(f"{url} didn't give a PDF the agent can read.")
    return data


def choose(options: list[str], what: str) -> str:
    if not options:
        raise SystemExit(f"There is no {what} to work on.")
    return random.choice(options)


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
    parser.add_argument("--goal", help="a goal's ID (default: an open goal at random)")
    parser.add_argument("--direction", help="a direction's ID (default: one at random)")
    parser.add_argument("--paper", help="a paper's folder in Papers/, its arXiv ID (default: one at random)")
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
    if args.task in ("goals", "directions", "papers"):
        with tempfile.TemporaryDirectory() as scratch:
            listing = Workspace(Path(scratch))
            rev = listing.reset(project_url, core["branch"])
            if args.task == "goals":
                found = goals_in(listing, rev)
                for goal_id, (title, solved) in sorted(found.items(), key=lambda item: item[1][1]):
                    log(f"{goal_id}{'  (solved)' if solved else ''}\n    {title}")
                if not found:
                    log("There are no goals yet.")
            elif args.task == "directions":
                for direction_id, text in directions_in(listing, rev).items():
                    log(f"{direction_id}\n    {goal_title(text, direction_id)}")
            else:
                found = papers_in(listing, rev)
                for paper_id, (title, _, links) in sorted(found.items(), key=lambda item: item[1][2]):
                    log(f"{paper_id}  ({links} link{'' if links == 1 else 's'})\n    {title}")
                if not found:
                    log("There are no papers yet.")
        return 0
    if args.task not in tasks or tasks[args.task].get("made_by") == "arena":
        raise SystemExit(f"Unknown task `{args.task}`. See ./Writer/write list.")
    task = tasks[args.task]
    works_on = task.get("works_on")
    if works_on not in (None, "goal", "direction", "paper"):
        raise SystemExit(f"Task `{args.task}` works on `{works_on}`, which the writer doesn't know.")
    for kind, value in (("goal", args.goal), ("direction", args.direction), ("paper", args.paper)):
        if value and works_on != kind:
            raise SystemExit(f"Task `{args.task}` doesn't work on a {kind}; leave out --{kind}.")
        if value and not (PAPER_ID if kind == "paper" else ITEM_ID).fullmatch(value):
            raise SystemExit(f"That isn't a {kind} ID. See ./Writer/write {kind}s.")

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
    directions = directions_in(workspace, base)
    goal = direction = paper = None
    document = None
    if works_on == "goal":
        found = goals_in(workspace, base)
        goal_id = args.goal or choose([g for g, (_, solved) in found.items() if not solved], "open goal")
        if goal_id not in found:
            raise SystemExit(f"There is no goal `{goal_id}` (no Goals/{goal_id}/Goal.md). See ./Writer/write goals.")
        goal = (goal_id, workspace.committed_file(base, f"Goals/{goal_id}/Goal.md"))
        log(f"Working on goal `{goal_id}`: {found[goal_id][0]}")
    elif works_on == "direction":
        direction_id = args.direction or choose(list(directions), "direction")
        if direction_id not in directions:
            raise SystemExit(f"There is no direction `{direction_id}` (no Directions/{direction_id}.md). "
                             "See ./Writer/write directions.")
        direction = (direction_id, directions[direction_id])
        log(f"Applying direction `{direction_id}`: {goal_title(direction[1], direction_id)}")
    elif works_on == "paper":
        found = papers_in(workspace, base)
        paper_id = args.paper or choose(list(found), "paper")
        if paper_id not in found:
            raise SystemExit(f"There is no paper `{paper_id}` (no Papers/{paper_id}/_defaults.json). "
                             "See ./Writer/write papers.")
        title, version, _ = found[paper_id]
        paper = (paper_id, workspace.committed_file(base, f"Papers/{paper_id}/_defaults.json"))
        log(f"Linking paper `{paper_id}`: {title}\nDownloading it from arxiv.org.")
        document = (f"arXiv:{paper_id.replace('_', '/')}{version or ''}: {title}"[:500],
                    base64.standard_b64encode(paper_pdf(paper_id, version)).decode())
    may_change = lambda path: allowed(path, task.get("permissions", []),  # noqa: E731
                                      goal[0] if goal else None, direction[0] if direction else None,
                                      paper[0] if paper else None)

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
    system = system_prompt(args.task, task, task_prompt, goal, direction, directions,
                           handbook.for_task(reviewer_cfg["code_review"], DATA, works_on, log), paper)
    ctx = Context(workspace=workspace, sandbox=sandbox, may_change=may_change, check=check,
                  can_update_dependencies=may_change("lake-manifest.json"),
                  output_characters=cfg["agent"]["output_characters"], log=log)
    log(f"Starting the agent on task `{args.task}`.\n")
    submission = run_agent((SECRETS / "anthropic-api-key").read_text().strip(), cfg, system, args.note, ctx,
                           document)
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
    if goal:
        message += f"\nGoal: {goal[0]}"
    if direction:
        message += f"\nDirection: {direction[0]}"
    if paper:
        message += f"\nPaper: {paper[0]}"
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
