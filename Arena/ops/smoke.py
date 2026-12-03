"""Exercise Arena's native lifecycle and SQLite recovery with disposable loopback state."""

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep, time
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


ARENA = Path(__file__).resolve().parents[1]
ORIGIN = "https://arena.example.invalid"
TITLE = "Arena recovery smoke question"
PROMPT = ("Check a disposable goal after restoring its database. Restore each of the three databases from its "
          "backup and confirm that the question, its discussion and its vote read back unchanged.")
COMMENT = "This local discussion must survive recovery."
HOSTED_ACCOUNTS = {
    "proposer": "201",
    "voter-one": "202",
    "voter-two": "203",
    "drafter": "204",
    "approver": "205",
    "worker": "206",
    "changes-reviewer": "207",
    "acceptance-reviewer": "208",
}
HOSTED_MAINTAINERS = ("approver", "changes-reviewer", "acceptance-reviewer")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def server(backend, frontend, database, log, *, read_only=False, hosted=False):
    command = [sys.executable, "-B", str(backend), "--port", "0", "--database", str(database)]
    if frontend is not None:
        command += ["--frontend-dir", str(frontend)]
    if read_only:
        command += ["--public-read-only", "--public-origin", ORIGIN]
    if hosted:
        client_id = log.parent / "fixture-client-id"
        client_secret = log.parent / "fixture-client-secret"
        client_id.write_text("fixture_client", encoding="utf-8")
        client_secret.write_text("fixture_client_secret", encoding="utf-8")
        command += ["--public-origin", ORIGIN, "--github-client-id-file", str(client_id),
                    "--github-client-secret-file", str(client_secret)]
        for maintainer in HOSTED_MAINTAINERS:
            command += ["--maintainer-github-id", HOSTED_ACCOUNTS[maintainer]]
    env = os.environ.copy()
    env.pop("ARENA_GITHUB_TOKEN", None)
    # These checks use loopback only. Fail unexpected urllib upstream calls locally.
    env.update({key: "http://127.0.0.1:0" for key in
                ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")})
    env.update(no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
    with log.open("wb") as out, subprocess.Popen(command, env=env, stdout=out, stderr=out) as process:
        try:
            deadline = monotonic() + 10
            while monotonic() < deadline and process.poll() is None:
                report = log.read_text(encoding="utf-8", errors="replace")
                started = re.search(r"^Physlib Arena at (http://127\.0\.0\.1:[1-9][0-9]*)$", report, re.M)
                if started:
                    yield started[1]
                    return
                sleep(0.05)
            raise RuntimeError(f"Arena failed to start.\n{log.read_text(encoding='utf-8', errors='replace')}")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


def request(client, base, path, *, payload=None, status=200, headers=None, decode=True):
    headers = dict(headers or {})
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    try:
        response = client.open(Request(base + path, data=data, headers=headers), timeout=5)
    except HTTPError as error:
        response = error
    with response:
        body = response.read()
        require(response.status == status,
                f"{path} returned HTTP {response.status}, expected {status}: {body[:300].decode('utf-8', 'replace')}")
        return json.loads(body) if decode else body


def exercise_writes(base):
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    require(request(client, base, "/healthz").get("ok") is True, "Writable Arena health check failed.")
    access = request(client, base, "/api/access")
    require(access.get("allowed") is True and access.get("issue_writes") is False,
            "Expected local SQLite writes with GitHub issue writes disabled.")
    created = request(client, base, "/api/goals", payload={
        "title": TITLE,
        "category": "Smoke",
        "description": "Check database recovery.",
    })
    goal_id = created["created"]
    request(client, base, "/api/goals/edit-proposal", payload={
        "id": goal_id, "revision": 1, "title": TITLE, "description": PROMPT,
    })
    request(client, base, "/api/vote", payload={"kind": "goal", "id": goal_id, "value": 1})
    request(client, base, "/api/directions", payload={"goal_id": goal_id, "question_revision": 2, "text": COMMENT})
    draft_scope = {"id": goal_id, "revision": 2}
    request(client, base, "/api/goals/draft-invite", status=409, payload=draft_scope)
    supporter = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    request(supporter, base, "/api/vote", payload={"kind": "goal", "id": goal_id, "value": 1})
    draft_ticket = request(client, base, "/api/goals/draft-invite", status=201, payload=draft_scope)
    draft_auth = {"Authorization": "Bearer " + draft_ticket["pairing_code"]}
    claimed = request(client, base, "/api/goals/draft-agent", headers=draft_auth, payload={"action": "claim"})
    require(PROMPT in claimed["brief"] and COMMENT in claimed["brief"], "Draft claim has the wrong planning brief.")
    request(client, base, "/api/goals/draft-agent", headers=draft_auth, payload={
        "action": "submit", "description": PROMPT, "folder": "Mathematics",
        "roadmap": "# Approach\nRestore each database from its backup and compare what is read back.\n\n"
                   "# Steps\n1. Restore the three databases\nRestore each one and check the recovered records.\n\n"
                   "# Acceptance criteria\nRead the question, discussion, and vote after recovery.",
    })
    request(client, base, "/api/goals/edit-proposal", status=409, payload={
        "id": goal_id, "revision": 3, "title": TITLE, "description": "Attempt a post-draft edit.",
    })
    request(client, base, "/api/goals/queue", payload={"id": goal_id, "revision": 3, "queued": True})
    pairing = request(client, base, "/api/workers/invite", status=201,
                      payload={"goal_id": goal_id, "revision": 4, "owner": "Local smoke"})
    request(client, base, "/api/workers/report", payload={"name": "Local smoke", "status": "blocked",
                                                          "summary": "Disposable worker update."},
            headers={"Authorization": "Bearer " + pairing["pairing_code"]})
    request(client, base, "/api/issue-claims/invite", status=201, payload={"issue_number": 1})
    return goal_id


def check_restore(base, frontend, goal_id):
    client = build_opener(ProxyHandler({}))
    assets = [frontend / "index.html", *sorted(frontend.rglob("*.css")), *sorted(frontend.rglob("*.js"))]
    for asset in assets:
        route = "/" if asset.name == "index.html" else "/" + asset.relative_to(frontend).as_posix()
        require(request(client, base, route, decode=False) == asset.read_bytes(),
                f"Arena served incorrect bytes for {route}.")
    require(request(client, base, "/healthz").get("ok") is True, "Restored Arena health check failed.")
    access = request(client, base, "/api/access")
    require(access.get("required") is True and access.get("allowed") is False
            and access.get("issue_writes") is False and access.get("sign_in") is None,
            "Expected read-only access without GitHub sign-in.")
    request(client, base, "/auth/github/start", status=404)
    goals = request(client, base, "/api/board")["goals"]
    goal = next((item for item in goals if item["id"] == goal_id), None)
    require(goal and goal["title"] == TITLE and goal["description"] == PROMPT and goal["votes"] == 2,
            "Restored board is missing the saved goal or vote.")
    require(any(item["text"] == COMMENT for item in goal["directions"]), "Restored discussion is missing.")
    brief = request(client, base, f"/briefs/{goal_id}.txt", decode=False).decode("utf-8")
    require(PROMPT in brief, "Restored brief is missing the saved prompt.")
    error = request(client, base, "/api/vote", status=403,
                    payload={"kind": "goal", "id": goal_id, "value": -1}, headers={"Origin": ORIGIN})
    require("read-only" in error.get("error", "").lower(), "Restored write was rejected for the wrong reason.")


def check_sidecars(directory, stem, goal_id):
    for filename, query, parameters in (
            (f"{stem}-workers.sqlite3", "SELECT COUNT(*) FROM oracle_workers WHERE goal_id = ?", (goal_id,)),
            (f"{stem}-issue-claims.sqlite3", "SELECT COUNT(*) FROM issue_claim_tickets WHERE requested_number = 1", ())):
        uri = (directory / filename).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            require(connection.execute(query, parameters).fetchone() == (1,), f"Missing fixture record in {filename}.")


def hosted_sessions(database):
    # Exercise the real session lookup with one synthetic session per role.
    sessions = {role: token_urlsafe(32) for role in HOSTED_ACCOUNTS}
    with closing(sqlite3.connect(database.with_name("github-auth.sqlite3"))) as conn, conn:
        conn.executemany("INSERT INTO github_sessions VALUES (?, ?, ?, ?)", [
            (sha256(token.encode("ascii")).hexdigest(), HOSTED_ACCOUNTS[role], f"fixture-{role}", int(time()) + 300)
            for role, token in sessions.items()
        ])
    return sessions


def hosted_requests(base, sessions):
    client = build_opener(ProxyHandler({}))

    def call(path, payload=None, *, person=None, token=None, status=200, decode=True):
        headers = {"Origin": ORIGIN}
        if person is not None:
            headers["Cookie"] = "__Secure-physlib_arena_session=" + sessions[person]
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        return request(client, base, path, payload=payload, status=status, headers=headers, decode=decode)

    return call


def agent(client_file, state, *args, ticket=None, expected_exit=0):
    result = subprocess.run(
        [sys.executable, "-B", str(client_file), "--state", str(state), *args],
        input=(ticket + "\n") if ticket is not None else "", capture_output=True, text=True, timeout=25,
    )
    require(result.returncode == expected_exit, f"Portable agent {args[0]} failed: {result.stderr.strip()}")
    return json.loads(result.stdout) if expected_exit == 0 else result.stderr


def exercise_hosted(base, sessions, frontend, scratch):
    call = hosted_requests(base, sessions)
    proposer = "proposer"
    draft_path = "/api/goals/draft-agent"
    review_path = "/api/workers/review"
    vote_path = "/api/workers/evidence-vote"
    client_file = frontend / "arena-agent.py"
    require(call("/arena-agent.py", decode=False) == client_file.read_bytes(),
            "Hosted Arena served the wrong portable agent client.")
    require(call("/api/access")["allowed"] is False, "Hosted Arena must require sign-in.")
    require(call("/api/access", person=proposer)["user"]["login"] == "fixture-proposer",
            "Hosted Arena did not recognize the synthetic proposer session.")
    fields = {"title": "Enumerate four binary labels", "category": "Smoke",
              "description": "Count the configurations with an even number of positive labels."}
    call("/api/goals", fields, status=401)
    goal_id = call("/api/goals", fields, person=proposer)["created"]
    proposal = {"id": goal_id, "revision": 1}
    edited = {**proposal, **fields, "description": fields["description"] + " Treat the labels as distinguishable."}
    call("/api/goals/edit-proposal", edited, person="voter-one", status=403)
    call("/api/goals/edit-proposal", edited, person=proposer)
    call("/api/goals/edit-proposal", edited, person=proposer, status=409)
    proposal["revision"] = 2
    like = {"kind": "goal", "id": goal_id, "value": 1}
    call("/api/vote", like, person="voter-one")
    call("/api/vote", like, person="voter-one")
    call("/api/goals/draft-invite", proposal, person="drafter", status=409)
    call("/api/vote", like, person="voter-two")
    feedback = "Show the multiplicities separately for zero, two, and four positive labels."
    call("/api/directions", {"goal_id": goal_id, "question_revision": 2, "text": feedback},
         person="voter-two")
    draft_ticket = call("/api/goals/draft-invite", proposal, person="drafter", status=201)["pairing_code"]
    competing = call("/api/goals/draft-invite", proposal, person="voter-one", status=201)["pairing_code"]
    # Put a large Unicode source appendix in a valid roadmap to cover text and JSON byte limits.
    roadmap = ("# Approach\nCount subsets by size.\n\n# Steps\n1. List the allowed sizes\nAn even subset of four "
               "objects has zero, two or four elements.\n\n2. Count the subsets\nCount the subsets of each allowed "
               "size and add them.\nDepends on 1\n\n# Acceptance criteria\nGive the counts by size and their sum.\n")
    submission = {"action": "submit", "description": "Enumerate all even subsets of four labeled objects. Give the "
                  "number of subsets of each allowed size, and show that the counts add up to half of all subsets.",
                  "roadmap": roadmap, "folder": "Mathematics"}
    call(draft_path, submission, token=draft_ticket, status=409)
    claimed = call(draft_path, {"action": "claim"}, token=draft_ticket)
    require(claimed["goal_id"] == goal_id and claimed["revision"] == 2 and feedback in claimed["brief"]
            and edited["description"] in claimed["brief"], "Draft claim did not pin the edited proposal and feedback.")
    call(draft_path, {"action": "claim"}, token=competing, status=409)
    # A roadmap one character over the size limit is refused for its length, before the schema is read.
    oversized = call(draft_path, {**submission, "roadmap": roadmap + "𐐷" * (1_000_001 - len(roadmap))},
                     token=draft_ticket, status=400)
    require("1000000 characters" in oversized["error"], "The draft rejected its roadmap length for the wrong reason.")
    receipt = call(draft_path, submission, token=draft_ticket)
    require({key: receipt[key] for key in ("goal_id", "revision", "status", "folder")} ==
            {"goal_id": goal_id, "revision": 3, "status": "draft", "folder": "Mathematics"} and receipt["checkpoints"],
            "Draft did not create the next saved revision.")
    require(call(draft_path, submission, token=draft_ticket) == receipt, "Draft submit retry changed the receipt.")
    call(draft_path, {**submission, "description": "Different prompt"}, token=draft_ticket, status=409)
    draft = {"id": goal_id, "revision": 3}
    call("/api/goals/edit-proposal", {**edited, **draft}, person=proposer, status=409)
    scope = {"goal_id": goal_id, "revision": 3}
    queue = {**draft, "queued": True}
    call("/api/workers/invite", scope, person="worker", status=409)
    require(call("/api/profile", person="approver")["approvals"] == [], "Unsubmitted draft appeared in approvals.")
    call("/api/goals/submit-for-review", draft, person="drafter", status=403)
    call("/api/goals/submit-for-review", draft, person=proposer)
    approvals = call("/api/profile", person="approver")["approvals"]
    require([(entry["id"], entry["revision"]) for entry in approvals] == [(goal_id, 3)],
            "Profile did not show the submitted draft at its saved revision.")
    call("/api/goals/queue", queue, person=proposer, status=403)
    call("/api/goals/queue", {**queue, "revision": 2}, person="approver", status=409)
    call("/api/goals/queue", queue, person="approver")
    require(call("/api/profile", person="approver")["approvals"] == [], "Approved draft stayed in approvals.")

    old_brief = call(f"/briefs/{goal_id}.txt?revision=2", decode=False).decode("utf-8")
    pinned_url = f"/briefs/{goal_id}.txt?revision=3"
    pinned = call(pinned_url, decode=False).decode("utf-8")
    require(edited["description"] in old_brief and roadmap in pinned, "Saved briefs did not keep both revisions.")
    report_url = base + "/api/workers/report"

    def claim_attempt(state):
        invite = call("/api/workers/invite", scope, person="worker", status=201)
        result = agent(client_file, state, "claim", "--url", report_url, "--name", "Fixture agent",
                       "--ticket-stdin", ticket=invite["pairing_code"])
        require(result["revision"] == 3 and result["brief"] == invite["brief"] == pinned,
                "The portable agent did not receive the exact approved brief.")
        require(result["worker"]["total_steps"] == 2, "The attempt did not pin its roadmap step count.")
        return result

    call("/api/workers/invite", {**scope, "revision": 2}, person="worker", status=409)
    first_state = scratch / "agent" / "first.json"
    first = claim_attempt(first_state)
    inspected = subprocess.run([sys.executable, "-B", str(client_file), "inspect", base + pinned_url],
                               capture_output=True, text=True, timeout=25)
    require(inspected.returncode == 0 and inspected.stdout == pinned,
            f"Portable agent inspect did not return the full pinned brief: {inspected.stderr.strip()}")
    first_id = first["worker"]["id"]
    call("/api/workers/invite", scope, person="voter-one", status=409)
    call("/api/goals/queue", {**queue, "queued": False}, person=proposer, status=409)
    bad_progress = agent(client_file, first_state, "progress", "--steps-complete", "3", expected_exit=1)
    require("at most 2" in bad_progress, "The worker rejected out-of-range progress for the wrong reason.")
    progress = agent(client_file, first_state, "progress", "--steps-complete", "1", "--summary", "Listed sizes.")
    require(progress["worker"]["completed_steps"] == 1, "Valid worker progress was not saved.")
    agent(client_file, first_state, "submit", "--summary", "There are eight even subsets.")
    evidence = {**scope, "worker_id": first_id}
    call(vote_path, {**evidence, "revision": 2, "value": 1}, person="voter-one", status=409)
    call(vote_path, {**evidence, "value": -1}, person="voter-one")
    call(vote_path, {**evidence, "value": 1}, person="voter-two")
    call("/api/workers/invite", scope, person="worker", status=409)
    changes = {**evidence, "decision": "request-changes", "reason": "Add the multiplicity by size.",
               "previous_review_id": None}
    call(review_path, changes, person="worker", status=403)
    call(review_path, changes, person="changes-reviewer")
    call(review_path, changes, person="changes-reviewer")

    second_state = scratch / "agent" / "second.json"
    second = claim_attempt(second_state)
    previous = second["previous_submission"]
    require(previous["worker_id"] == first_id and previous["reason"] == changes["reason"]
            and previous["evidence_feedback"] == {"meets": 1, "needs_more": 1},
            "The replacement attempt did not inherit the earlier verdict and evidence votes.")
    second_id = second["worker"]["id"]
    require(second_id != first_id, "Retry changed the earlier attempt instead of creating a new attempt.")
    final_summary = "Size 0: 1, size 2: 6, size 4: 1. Total: 8."
    evidence_url = "https://example.com/arena-fixtures/even-subsets.txt#sha256=" + sha256(final_summary.encode()).hexdigest()
    agent(client_file, second_state, "submit", "--steps-complete", "2", "--summary", final_summary,
          "--evidence-url", evidence_url)
    final_scope = {**scope, "worker_id": second_id}
    call(vote_path, {**final_scope, "value": 1}, person="voter-two")
    accept = {**final_scope, "decision": "accept", "reason": "Independently checked each binomial coefficient.",
              "previous_review_id": None}
    call(review_path, {**accept, "previous_review_id": 1}, person="acceptance-reviewer", status=409)
    call(review_path, accept, person="acceptance-reviewer")
    call(review_path, accept, person="acceptance-reviewer")
    call("/api/workers/invite", scope, person="worker", status=409)
    return goal_id, first_id, second_id, sha256(pinned.encode("utf-8")).hexdigest(), final_summary, evidence_url


def check_hosted_restart(base, sessions, lifecycle):
    call = hosted_requests(base, sessions)
    goal_id, first_id, second_id, brief_hash, final_summary, evidence_url = lifecycle
    reports = {row["id"]: row for row in call("/api/workers")["workers"]}
    first, second = reports[first_id], reports[second_id]
    require(first["reviews"][0]["decision"] == "request-changes" and len(first["reviews"]) == 1
            and first["evidence_feedback"] == {"meets": 1, "needs_more": 1, "vote": 0},
            "The first attempt, evidence votes, or request for changes did not survive restart.")
    require(second["revision"] == 3 and second["completed_steps"] == 2
            and (second["summary"], second["evidence_url"]) == (final_summary, evidence_url)
            and second["evidence_feedback"] == {"meets": 1, "needs_more": 0, "vote": 0},
            "The final submitted evidence or votes did not survive restart.")
    review, = second["reviews"]
    require(review["decision"] == "accept" and review["reviewer_login"] == "fixture-acceptance-reviewer",
            "The independent acceptance did not survive restart.")
    revisions = call(f"/api/goals/revisions?id={goal_id}")["revisions"]
    require({row["revision"] for row in revisions} == {1, 2, 3}
            and any(row["editor_login"] == "fixture-drafter" for row in revisions if row["revision"] == 3),
            "Saved history lost the proposal, edit or credited draft.")
    brief = call(f"/briefs/{goal_id}.txt?revision=3", decode=False)
    require(sha256(brief).hexdigest() == brief_hash, "The pinned task changed after restart.")
    status = call("/api/profile", person="worker")
    require(len(status["assignments"]) == 2, "Worker profile lost the two attempts after restart.")
    call("/api/workers/invite", {"goal_id": goal_id, "revision": 3}, person="worker", status=409)


def smoke(release):
    backend = (release or ARENA / "backend") / "server.py"
    frontend = (release or ARENA) / "public"
    frontend_option = None if release else frontend
    state_cli = [sys.executable, "-B", str(ARENA / "ops" / "state.py")]
    with TemporaryDirectory(prefix="arena-smoke-") as scratch:
        directory = Path(scratch).resolve()
        database = directory / "original" / "smoke-board.sqlite3"
        with server(backend, frontend_option, database, directory / "writable.log") as base:
            goal_id = exercise_writes(base)
        backup = directory / "backup"
        restored = directory / "restored"
        subprocess.run(state_cli + ["backup", str(database), str(backup)], check=True, timeout=15, stdout=subprocess.DEVNULL)
        subprocess.run(state_cli + ["restore", str(backup), str(restored)], check=True, timeout=15, stdout=subprocess.DEVNULL)
        check_sidecars(restored, database.stem, goal_id)
        with server(backend, frontend_option, restored / database.name, directory / "read-only.log",
                    read_only=True) as base:
            check_restore(base, frontend, goal_id)
        hosted_db = directory / "hosted" / "board.sqlite3"
        with server(backend, frontend_option, hosted_db, directory / "hosted.log", hosted=True) as base:
            sessions = hosted_sessions(hosted_db)
            lifecycle = exercise_hosted(base, sessions, frontend, directory)
        with server(backend, frontend_option, hosted_db, directory / "hosted-restart.log", hosted=True) as base:
            check_hosted_restart(base, sessions, lifecycle)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, help="A prepared release containing server.py and public/.")
    args = parser.parse_args()
    try:
        smoke(args.release.resolve() if args.release is not None else None)
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"Arena smoke failed: {error}\n")
    print("Arena smoke passed: assets, local writes, SQLite recovery, read-only HTTP, and hosted native lifecycle.")


if __name__ == "__main__":
    main()
