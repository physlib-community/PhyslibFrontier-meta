"""Read from PhyslibArena the goal a change was written for.

A change made for a goal names it in its commit message (`Goal: <id>`) and
names the claim it was made under (`Arena-Claim: <id>`). The claim says which
saved revision of the goal and which checkpoint the work is for, and Arena
serves that as a public plain-text brief. The code review compares the Lean
statements with it (handbook page `Statement.md`).

Arena is only read, over HTTPS, with no credentials. What comes back is text
written by the public, so it is handed to the reviewer as material inside a
`<goal>` section and never as instructions.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

GOAL_LINE = re.compile(r"^Goal:\s*(goal-[0-9a-f]{32})\s*$", re.MULTILINE)
CLAIM_LINE = re.compile(r"^Arena-Claim:\s*([0-9a-f]{8,64})\s*$", re.MULTILINE)
MAX_BRIEF_CHARACTERS = 40_000
TIMEOUT_SECONDS = 20


def _get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        return response.read(2_000_000).decode("utf-8", errors="replace")


def goal_text(arena_url: str | None, commit_message: str) -> str | None:
    """The brief for the goal and checkpoint this commit names, or a sentence saying why there is none.

    Returns None when the commit names no goal, so changes for other tasks are described as before.
    """
    goals = GOAL_LINE.findall(commit_message)
    if not goals:
        return None
    goal = goals[-1]
    if not arena_url:
        return f"The commit names goal `{goal}`, but this reviewer has no Arena address, so the goal could not be read."
    base = arena_url.rstrip("/")
    claims = CLAIM_LINE.findall(commit_message)
    try:
        query = {}
        if claims:
            workers = json.loads(_get(f"{base}/api/workers")).get("workers", [])
            worker = next((row for row in workers if row.get("id") == claims[-1] and row.get("goal_id") == goal), None)
            if worker is None:
                return (f"The commit names goal `{goal}` and claim `{claims[-1]}`, but Arena has no such claim on "
                        "that goal, so the goal could not be read.")
            query["revision"] = worker["revision"]
            if worker.get("checkpoint") is not None:
                query["checkpoint"] = worker["checkpoint"]
        else:
            board = json.loads(_get(f"{base}/api/board")).get("goals", [])
            saved = next((row for row in board if row.get("id") == goal), None)
            if saved is None:
                return f"The commit names goal `{goal}`, which Arena doesn't list, so the goal could not be read."
            query["revision"] = saved["revision"]
        brief = _get(f"{base}/briefs/{urllib.parse.quote(goal)}.txt?{urllib.parse.urlencode(query)}")
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as error:
        return f"The commit names goal `{goal}`, but Arena couldn't be read ({type(error).__name__}), so the goal could not be read."
    return brief[:MAX_BRIEF_CHARACTERS]
