"""The signed-in contributor's Arena work, attributed by verified GitHub ID."""
from contextlib import closing

from board import native_goal


def contributor_profile(board, workers, user, *, maintainer):
    with closing(board.connect()) as conn:
        conn.execute("BEGIN")
        titles = dict(conn.execute("SELECT id, title FROM goals WHERE COALESCE(source_id, '') = ''"))
        tasks = [dict(row) for row in conn.execute("""
            SELECT g.id, g.title, r.saved_at AS date FROM goals AS g
            LEFT JOIN goal_revisions AS r ON r.goal_id = g.id AND r.revision = 1
            WHERE g.author_voter = ? AND COALESCE(g.source_id, '') = '' ORDER BY g.rowid DESC
        """, (user.voter,))]
        approvals = [dict(row) for row in conn.execute("""
            SELECT goal_id AS id, revision, approved_at AS date FROM goal_approvals
            WHERE approver_github_id = ?
        """, (user.id,))]

    with closing(workers._connect()) as conn:
        conn.execute("BEGIN")
        claims = [dict(row) for row in conn.execute("""
            SELECT goal_id AS id, name, revision, status,
                   strftime('%Y-%m-%dT%H:%M:%fZ', claimed_at, 'unixepoch') AS date
            FROM oracle_workers WHERE claimant_id = ? ORDER BY claimed_at DESC, id
        """, (user.id,))]
        reviews = [dict(row) for row in conn.execute("""
            SELECT w.goal_id AS id, w.revision, r.decision,
                   strftime('%Y-%m-%dT%H:%M:%fZ', r.reviewed_at, 'unixepoch') AS date
            FROM worker_reviews AS r JOIN oracle_workers AS w ON w.id = r.worker_id
            WHERE r.reviewer_id = ?
        """, (user.id,))]
    reviews.extend({**row, "decision": "approve"} for row in approvals)
    reviews.sort(key=lambda row: row["date"], reverse=True)

    def titled(records):
        return [{**row, "title": titles[row["id"]]} for row in records if row["id"] in titles]

    result = {
        "login": user.login, "role": "Maintainer" if maintainer else "Contributor",
        "tasks": tasks, "assignments": titled(claims), "reviews": titled(reviews),
    }
    if maintainer:
        # The inbox contains submitted revisions the maintainer can approve.
        board_view = board.get(user.voter, hosted=True, is_maintainer=True)
        result["approvals"] = [{"id": g["id"], "title": g["title"], "revision": g["revision"],
                                "date": g["review_submitted_at"]}
                               for g in sorted(board_view["goals"], key=lambda g: -g["votes"])
                               if g["can_approve"] and g["review_submitted_at"]]
        approved = {(goal["id"], goal["revision"]): goal["title"] for goal in board_view["goals"]
                    if native_goal(goal) and goal["queued"] and goal["approval"] and not goal["sample_author"]}
        pending_reviews = []
        if approved:
            for worker in workers.get(reviewer_id=user.id)["workers"]:
                key = (worker["goal_id"], worker["revision"])
                if (key in approved and worker["can_review"] and not worker["reviews"]
                        and not worker["sample_owner"] and not worker["sample_run_in_progress"]):
                    pending_reviews.append({"id": key[0], "title": approved[key], "revision": key[1],
                                            "date": worker["updated_at"],
                                            **({"checkpoint": worker["checkpoint"]} if worker["checkpoint"] is not None else {})})
        result["pending_reviews"] = pending_reviews
    return result
