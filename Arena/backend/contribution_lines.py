"""Contribution lines: one number per person for everything they did on Arena tickets.

Owns the weights and the per-person tally read from the board's tables. It must not know
about the Lean library: merged Lean lines are added by the caller (Recent Activity), which
has the library's changes.

A person is counted only under a verified GitHub login, so sample accounts are left out.
"""
from contextlib import closing
from difflib import unified_diff

# One upvote or endorsement counts as one line, a comment as two, a proposal as five.
# A roadmap draft or edit counts the lines it adds; merged Lean counts the lines it adds.
VOTE_LINES = 1
COMMENT_LINES = 2
PROPOSAL_LINES = 5


def _added_lines(before: str, after: str) -> int:
    """Non-blank lines of `after` that a line diff against `before` reports as added."""
    diff = unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
    return sum(1 for line in diff if line.startswith("+") and not line.startswith("+++") and line[1:].strip())


def ticket_contributions(board) -> list[dict]:
    """Per verified login: votes, comments, proposals and roadmap lines, with the latest dated ticket touched."""
    people: dict[str, dict] = {}

    def person(login):
        return people.setdefault(login.lower(), {
            "login": login, "votes": 0, "comments": 0, "proposals": 0, "roadmap": 0,
            "latest": None, "goal_id": None, "title": None})

    def touch(entry, date, goal_id, title):
        if date and (entry["latest"] is None or date > entry["latest"]):
            entry.update(latest=date, goal_id=goal_id, title=title)

    with closing(board.connect()) as conn:
        titles = {row["id"]: row["title"] for row in conn.execute("SELECT id, title FROM goals")}
        logins = {row["voter"]: row["login"] for row in conn.execute("SELECT voter, login FROM verified_voter_logins")}
        # A vote names a goal, a comment, or one saved roadmap ("<goal id>@<revision>"). Older votes have no time.
        comment_goals = {row["id"]: row["goal_id"] for row in conn.execute("SELECT id, goal_id FROM directions")}
        for row in conn.execute("SELECT kind, target_id, voter, voted_at FROM votes WHERE value = 1 "
                                "UNION ALL SELECT 'roadmap', target_id, voter, voted_at FROM roadmap_endorsements"):
            if row["voter"] not in logins:
                continue
            entry = person(logins[row["voter"]])
            entry["votes"] += 1
            goal_id = {"direction": comment_goals.get(row["target_id"]),
                       "roadmap": row["target_id"].rpartition("@")[0]}.get(row["kind"], row["target_id"])
            if goal_id in titles:
                touch(entry, row["voted_at"], goal_id, titles[goal_id])
        for row in conn.execute("SELECT goal_id, author_login, created_at FROM directions "
                                "WHERE deleted = 0 AND author_login IS NOT NULL"):
            entry = person(row["author_login"])
            entry["comments"] += 1
            touch(entry, row["created_at"], row["goal_id"], titles.get(row["goal_id"]))
        previous = {}
        for row in conn.execute("SELECT goal_id, revision, description, roadmap, saved_at, editor_login "
                                "FROM goal_revisions ORDER BY goal_id, revision"):
            text = f"{row['description']}\n{row['roadmap']}"
            before = previous.get(row["goal_id"])
            previous[row["goal_id"]] = text
            if not row["editor_login"] or row["goal_id"] not in titles:
                continue
            entry = person(row["editor_login"])
            if before is None:
                entry["proposals"] += 1
            else:
                entry["roadmap"] += _added_lines(before, text)
            touch(entry, row["saved_at"], row["goal_id"], titles[row["goal_id"]])
    for entry in people.values():
        entry["lines"] = (VOTE_LINES * entry["votes"] + COMMENT_LINES * entry["comments"]
                          + PROPOSAL_LINES * entry["proposals"] + entry["roadmap"])
    return sorted((entry for entry in people.values() if entry["lines"]),
                  key=lambda entry: (-entry["lines"], entry["login"].lower()))
