"""Exercise Arena and its SQLite recovery with disposable loopback state."""

import argparse
from contextlib import closing, contextmanager
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


ARENA = Path(__file__).resolve().parents[1]
ORIGIN = "https://arena.example.invalid"
TITLE = "Arena recovery smoke question"
PROMPT = "Check a disposable goal after restoring its database."
COMMENT = "This local discussion must survive recovery."


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def server(backend, frontend, database, log, *, read_only=False):
    command = [sys.executable, "-B", str(backend), "--port", "0", "--database", str(database)]
    if frontend is not None:
        command += ["--frontend-dir", str(frontend)]
    if read_only:
        command += ["--public-read-only", "--public-origin", ORIGIN]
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
        require(response.status == status, f"{path} returned HTTP {response.status}, expected {status}.")
        body = response.read()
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
        "action": "submit", "description": PROMPT,
        "roadmap": "# Steps\n1. Restore the three databases and check the recovered records.\n\n"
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
    assets = [frontend / "index.html", frontend / "styles.css", *sorted(frontend.rglob("*.js"))]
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, help="A prepared release containing server.py and public/.")
    args = parser.parse_args()
    try:
        smoke(args.release.resolve() if args.release is not None else None)
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"Arena smoke failed: {error}\n")
    print("Arena smoke passed: assets, local writes, SQLite recovery, and read-only HTTP.")


if __name__ == "__main__":
    main()
