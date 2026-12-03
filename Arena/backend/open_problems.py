"""Open problems run as live slots: a few approved checks at a time, each decided either way.

Owns the checks a maintainer adds or retires on an approved open problem, the caps that keep the work
within what two maintainers can read, and the six-part result form.
It must not decide who is a maintainer or who holds a claim: the runtime passes those in.
"""

from contextlib import closing
from datetime import datetime, timezone
import re

from board import CURRENT_GOAL, GoalConflict, check_revision, checked_text, native_goal
from roadmap_progress import MAX_STEP_TITLE_CHARS, roadmap_checkpoints


# Three checks open at once, one per approach. A fourth waits until one is accepted or retired.
MAX_LIVE_CHECKS = 3
MAX_CHECK_CHARS = 1000   # a check added from a comment keeps the comment's text
# No new claims on a question while this many results wait for a maintainer.
MAX_WAITING_RESULTS = 2
# One person runs one open-problem claim at a time.
MAX_CLAIMS_PER_PERSON = 1
# Every open-problem result says these six things, each as 'Label: text'. A summary is one line of text.
RESULT_LINES = ("Claim", "Assumptions", "Artifact", "Checked", "Does not show", "Next check")
# One line per goal type, added to the brief an agent receives with its claim.
GOAL_MODE = {
    "open-problems": "Do the one check; either outcome is a result. Read the goal's ScratchPad folder and the "
                     "discussion first and don't repeat a recorded dead end. Upload Lean only if the check asks for a declaration. Report six labelled "
                     "parts in your summary, each as 'Label: text': " + ", ".join(RESULT_LINES) + ".",
    "established-results": "Pin the source: paper, equation or theorem number, conventions. State the result in Lean "
                           "before proving it. Report the exact declaration, the checks you ran, and anything that "
                           "differs from the source.",
    "library-merging": "Pin the upstream commit, licence and authors. Bring in only the modules your checkpoint "
                       "lists. Report the build result, any declaration that duplicates an existing one, and where "
                       "each file names its original authors.",
}

def is_open_problem(goal) -> bool:
    return goal.get("goal_type") == "open-problems" or "open-problems" in (goal.get("goal_types") or ())


def live_checks(conn, goal_id, revision, roadmap) -> list[dict]:
    """The roadmap's checks plus those a maintainer added, without the retired ones. Checks never depend on each other."""
    saved = {row["number"]: row for row in conn.execute(
        "SELECT * FROM open_checks WHERE goal_id = ? AND revision = ? ORDER BY number", (goal_id, revision))}
    checks = [{"checkpoint": step["checkpoint"], "title": step["title"], "description": step["description"], "depends_on": []}
              for step in roadmap_checkpoints(roadmap)]
    checks += [{"checkpoint": number, "title": row["title"], "description": row["description"], "depends_on": []}
               for number, row in saved.items() if row["title"] is not None]
    return [check for check in checks if not (saved.get(check["checkpoint"]) and saved[check["checkpoint"]]["retired_at"])]


def _approved_open_problem(board, conn, goal_id, revision):
    goal_id = checked_text(goal_id, "Goal", 128)
    check_revision(revision)
    current = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
    if current is None:
        raise KeyError(goal_id)
    if not native_goal(current) or current["goal_type"] != "open-problems":
        raise PermissionError("Only open problems take new checks.")
    if revision is None or current["revision"] != revision:
        raise GoalConflict("This open problem changed. Load its current version.")
    if not current["queued"] and not current["approved_at"]:
        raise GoalConflict("Approve this open problem before adding checks.")
    return current


def check_from_comment(text: str) -> tuple[str, str]:
    """A check's title and description from the comment a maintainer chose: its first sentence names it."""
    first = re.split(r"(?<=[.?!])\s|\n", text.strip(), maxsplit=1)[0].rstrip(".")
    if len(first) > MAX_STEP_TITLE_CHARS:
        first = first[:MAX_STEP_TITLE_CHARS - 1].rsplit(" ", 1)[0] + "…"
    return first, text.strip()


def add_check(board, goal_id, revision, title, description, *, maintainer_login, unfinished):
    """Put one approved check into a free slot. `unfinished` counts the checks not yet accepted."""
    title = checked_text(title, "Check title", MAX_STEP_TITLE_CHARS)
    description = checked_text(description, "Check", MAX_CHECK_CHARS)
    with closing(board.connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _approved_open_problem(board, conn, goal_id, revision)
        checks = live_checks(conn, current["id"], revision, current["roadmap"])
        if unfinished(checks) >= MAX_LIVE_CHECKS:
            raise GoalConflict(f"This question already has {MAX_LIVE_CHECKS} open checks. Accept or retire one first.")
        used = conn.execute("SELECT COALESCE(MAX(number), 0) FROM open_checks WHERE goal_id = ? AND revision = ?",
                            (current["id"], revision)).fetchone()[0]
        number = max(used, len(roadmap_checkpoints(current["roadmap"]))) + 1
        conn.execute("""
            INSERT INTO open_checks (goal_id, revision, number, title, description, added_by, added_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (current["id"], revision, number, title, description, maintainer_login,
              datetime.now(timezone.utc).isoformat()))
    return number


def retire_check(board, goal_id, revision, number, reason, *, maintainer_login, claimed):
    """Close a check nobody should take any more. A check with a claim or a result stays until that is settled."""
    reason = checked_text(reason, "Reason", 400)
    if type(number) is not int or number < 1:
        raise ValueError("Choose a check to retire.")
    with closing(board.connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _approved_open_problem(board, conn, goal_id, revision)
        if number not in {check["checkpoint"] for check in live_checks(conn, current["id"], revision, current["roadmap"])}:
            raise GoalConflict("This check is not open.")
        if claimed(number):
            raise GoalConflict("This check has a claim or a result. Settle that before retiring it.")
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("""
            INSERT INTO open_checks (goal_id, revision, number, retired_by, retired_at, retired_reason)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(goal_id, revision, number) DO UPDATE SET
                retired_by = excluded.retired_by, retired_at = excluded.retired_at, retired_reason = excluded.retired_reason
        """, (current["id"], revision, number, maintainer_login, now, reason))


def result_problem(summary) -> str | None:
    """Say which labelled part an open-problem result is missing, or None when all six are there, in order."""
    labels = "|".join(re.escape(label) for label in RESULT_LINES)
    parts = re.split(rf"(?:^|(?<=[\s.;]))({labels})\s*:", summary or "", flags=re.IGNORECASE)
    found = {parts[i].casefold(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    missing = [label for label in RESULT_LINES if not found.get(label.casefold())]
    if missing:
        return ("An open-problem result needs six labelled parts, each as 'Label: text': " + ", ".join(RESULT_LINES)
                + ". Missing: " + ", ".join(missing) + ".")
    return None
