"""The signed-in contributor's Arena work, attributed by verified GitHub ID.

Owns the `contributor_profiles` table (the optional background a contributor saves) and the profile
payload for `GET /api/profile`. It reads tickets and approvals from the board database and claims and
reviews from the workers database, and writes neither.

It must not know about HTTP or sessions. The caller passes the verified user.
"""
from contextlib import closing
import json
import time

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
        "details": profile_details(board, user),
        "choices": {**{key: [list(choice) for choice in choices] for key, choices in PROFILE_CHOICES.items()},
                    "country": sorted(COUNTRIES)},
        "tasks": tasks, "assignments": titled(claims), "reviews": titled(reviews),
    }
    if maintainer:
        # The inbox contains the drafts this maintainer can sign off on.
        board_view = board.get(user.voter, hosted=True, is_maintainer=True)
        result["approvals"] = [{"id": g["id"], "title": g["title"], "revision": g["revision"],
                                "date": g["updated_at"]}
                               for g in sorted(board_view["goals"], key=lambda g: -g["votes"])
                               if g["can_approve"] and g["roadmap"].strip()]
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


# What a contributor may say about their background. Every part is optional.
PROFILE_CHOICES = {
    # arXiv archives, including mathematics and computer science.
    "fields": (("astro-ph", "Astrophysics"), ("cond-mat", "Condensed Matter"),
               ("gr-qc", "General Relativity and Quantum Cosmology"), ("hep-ex", "High Energy Physics - Experiment"),
               ("hep-lat", "High Energy Physics - Lattice"), ("hep-ph", "High Energy Physics - Phenomenology"),
               ("hep-th", "High Energy Physics - Theory"), ("math-ph", "Mathematical Physics"),
               ("nlin", "Nonlinear Sciences"), ("nucl-ex", "Nuclear Experiment"), ("nucl-th", "Nuclear Theory"),
               ("physics", "Physics"), ("quant-ph", "Quantum Physics"), ("math", "Mathematics"),
               ("cs", "Computer Science")),
    "career_stage": (("undergrad", "Undergrad"), ("masters", "Master’s"), ("phd", "PhD"), ("postdoc", "Postdoc"),
                     ("faculty", "Faculty"), ("research-staff", "Research staff"), ("industry", "Industry")),
    "lean": (("new", "New to Lean"), ("some", "Some Lean"), ("experienced", "Experienced with Lean"),
             ("mathlib", "Mathlib contributor"), ("physlib", "Physlib contributor")),
}
PROFILE_SCHEMA = """
CREATE TABLE IF NOT EXISTS contributor_profiles (
    github_id TEXT PRIMARY KEY,
    details TEXT NOT NULL,
    updated_at REAL NOT NULL
)
"""
# ISO 3166-1 two-letter codes. The page shows their names.
COUNTRIES = frozenset("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU ID IE IL IM IN IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split())
EMPTY_DETAILS = {"fields": [], "career_stage": "", "lean": [], "country": ""}
MANY = ("fields", "lean")   # the groups where several chips may be chosen


def profile_details(board, user):
    with closing(board.connect()) as conn, conn:
        conn.execute(PROFILE_SCHEMA)
        row = conn.execute("SELECT details FROM contributor_profiles WHERE github_id = ?", (user.id,)).fetchone()
    saved = json.loads(row["details"]) if row else {}
    details = {key: saved[key] if isinstance(saved.get(key), type(empty)) else empty for key, empty in EMPTY_DETAILS.items()}
    # A choice that has since left the list is not shown, so the next save cannot be refused for it.
    for key in MANY:
        allowed = {value for value, _ in PROFILE_CHOICES[key]}
        details[key] = [value for value in details[key] if value in allowed]
    return details


def save_profile_details(board, user, payload):
    """Replace the signed-in contributor's background. Unknown keys and values are refused, not dropped."""
    if not isinstance(payload, dict) or payload.keys() - EMPTY_DETAILS.keys():
        raise ValueError("Send only the profile fields.")
    details = dict(EMPTY_DETAILS)
    for key in MANY:
        chosen = payload.get(key, [])
        allowed = {value for value, _ in PROFILE_CHOICES[key]}
        if not isinstance(chosen, list) or any(not isinstance(value, str) or value not in allowed for value in chosen):
            raise ValueError(f"Choose {key} from the list.")
        details[key] = sorted(set(chosen))
    stage = payload.get("career_stage", "")
    if stage != "" and stage not in {choice for choice, _ in PROFILE_CHOICES["career_stage"]}:
        raise ValueError("Choose career stage from the list.")
    details["career_stage"] = stage
    country = payload.get("country", "")
    if country != "" and (not isinstance(country, str) or country not in COUNTRIES):
        raise ValueError("Choose a country from the list.")
    details["country"] = country
    with closing(board.connect()) as conn, conn:
        conn.execute(PROFILE_SCHEMA)
        conn.execute("""
            INSERT INTO contributor_profiles (github_id, details, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(github_id) DO UPDATE SET details = excluded.details, updated_at = excluded.updated_at
        """, (user.id, json.dumps(details), time.time()))
    return details
