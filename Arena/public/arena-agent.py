#!/usr/bin/env python3
"""Draft a Physlib Arena roadmap, or claim and report on an assignment."""
import argparse
from contextlib import contextmanager
import fcntl
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import warnings


CREDENTIAL = re.compile(r"oracle_(?:(?:pair|pick|worker)_[\w-]{32}|retry_[\w-]{43})", re.ASCII)
PAIRING_CODE = re.compile(r"oracle_pair_[A-Za-z0-9_-]{32}")
PICK_CODE = re.compile(r"oracle_pick_[A-Za-z0-9_-]{32}")
WORKER_TOKEN = re.compile(r"oracle_worker_[A-Za-z0-9_-]{32}")
GOAL_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
BRIEF_PATH = re.compile(r"/briefs/[A-Za-z0-9_-]+\.txt\Z")
BRIEF_REVISION = re.compile(r"revision=[1-9][0-9]{0,18}(?:&checkpoint=[1-9][0-9]{0,8})?\Z")
ROADMAP_QUERY = re.compile(r"revision=[1-9][0-9]{0,18}&view=roadmap\Z")
ROADMAP_HEADINGS = ["Approach", "Steps", "Acceptance criteria"]
MAX_DRAFT_CHARS = 20_000
DRAFT_TIMEOUT_SECONDS = 300
ACTIVE = ("online", "working", "blocked")
TERMINAL = ("evidence-ready", "done")
WORKER_FIELDS = (
    "id", "goal_id", "revision", "checkpoint", "name", "status", "owner", "owner_github",
    "summary", "evidence_url", "completed_steps", "total_steps", "claimed_at", "updated_at", "online",
)
CLAIM_FIELDS = ("brief", "revision", "checkpoint", "prerequisite_evidence", "previous_submission", "frontier", "context")
REJECTIONS = {400, 401, 403, 404, 409, 410}
PICK_ATTEMPTS = 3
MAX_RESPONSE = 2 * 1024 * 1024
# Arena accepts a one-million-character roadmap. Each non-BMP character can
# occupy 12 bytes in an escaped JSON claim response, plus the brief's metadata.
MAX_BRIEF_RESPONSE = 12 * 1_000_000 + 96 * 1024


class AgentError(Exception):
    pass


class Rejected(AgentError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(f"Arena returned HTTP {status}. {message}")


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PrivateArguments(argparse.ArgumentParser):
    def error(self, message):
        super().error(redact(message))


def endpoint(value, *, kind="report"):
    try:
        url = urlsplit(value)
        if kind == "roadmap":
            expected = BRIEF_PATH.search(url.path) and ROADMAP_QUERY.fullmatch(url.query)
        elif kind == "brief":
            expected = BRIEF_PATH.search(url.path) and ("?" not in value or BRIEF_REVISION.fullmatch(url.query))
        else:
            expected = url.path.endswith(f"/api/workers/{kind}") and "?" not in value
        if (expected and url.hostname and url.port != 0 and "@" not in url.netloc
                and not any(c in value for c in ("#", "\\"))
                and not any(c.isspace() or not c.isprintable() for c in value)
                and not CREDENTIAL.search(unquote(value))
                and (url.scheme == "https" or
                     (url.scheme == "http" and url.hostname in ("127.0.0.1", "::1")))):
            return url
    except ValueError:
        pass
    label = {"brief": "public task brief", "roadmap": "revision-pinned roadmap brief", "report": "report",
             "auto": "Pick for me"}[kind]
    raise AgentError(f"Use an HTTPS Arena {label} URL, or a loopback HTTP URL for local tests.")


def redact(text):
    decoded = unquote(text)
    return CREDENTIAL.sub("[private Arena credential]", decoded) if CREDENTIAL.search(decoded) else text


def safe_display(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {redact(key): safe_display(item) for key, item in value.items()}
    if isinstance(value, list):
        return [safe_display(item) for item in value]
    return value


def public_text(value, label, limit):
    value = value.strip()
    if not value or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise AgentError(f"{label} must be a single line of 1–{limit} characters.")
    if CREDENTIAL.search(unquote(value)):
        raise AgentError(f"Remove the Arena credential from {label.lower()} before posting.")
    return value


def open_arena(req, scheme, content_type, *, limit=MAX_RESPONSE):
    # Local tests should stay on loopback even if the user's shell sets a proxy.
    proxy = ProxyHandler({}) if scheme == "http" else ProxyHandler()
    opener = build_opener(proxy, NoRedirects())
    opener.addheaders = [("User-Agent", "PhyslibArena/1.0 (+https://physcode.org/arena/)")]
    try:
        with opener.open(req, timeout=15) as response:
            if response.headers.get_content_type() != content_type:
                raise AgentError("Arena returned an unexpected content type.")
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise AgentError("Arena returned a response that exceeded the client limit.")
            return raw
    except HTTPError as error:
        with error:
            message = "Check the Arena URL and try again."
            if error.code in REJECTIONS:
                try:
                    detail = json.loads(error.read(4096)).get("error")
                    if isinstance(detail, str):
                        message = "".join(c if c.isprintable() else " " for c in redact(detail))
                except (AttributeError, ValueError, OSError, http.client.HTTPException):
                    pass
            if 300 <= error.code < 400:
                message = "The Arena URL redirected. The client stopped at the original URL."
            raise Rejected(error.code, message) from None
    except (URLError, OSError, http.client.HTTPException, ValueError):
        raise AgentError("No usable response arrived from Arena. Check the connection before trying again.") from None


def post_json(url, token, body, *, kind="report"):
    scheme = endpoint(url, kind=kind).scheme
    req = Request(url, data=json.dumps(body).encode("utf-8"), headers={
        "Content-Type": "application/json", "Accept": "application/json", "Authorization": f"Bearer {token}",
    })
    limit = MAX_BRIEF_RESPONSE if PAIRING_CODE.fullmatch(token) or body.get("action") == "claim" else MAX_RESPONSE
    try:
        result = json.loads(open_arena(req, scheme, "application/json", limit=limit))
    except (ValueError, RecursionError):
        raise AgentError("Arena returned an invalid response.") from None
    if not isinstance(result, dict):
        raise AgentError("Arena returned an unexpected response.")
    return result


def report(url, token, body, *, kind="report"):
    result = post_json(url, token, body, kind=kind)
    if not isinstance(result.get("worker"), dict):
        raise AgentError("Arena returned an unexpected report response.")
    return result


def inspect_brief(url, *, kind="brief"):
    scheme = endpoint(url, kind=kind).scheme
    req = Request(url, headers={"Accept": "text/plain"})
    try:
        text = redact(open_arena(req, scheme, "text/plain", limit=MAX_BRIEF_RESPONSE).decode("utf-8"))
    except UnicodeError:
        raise AgentError("Arena returned a brief that was not UTF-8 text.") from None
    return "".join(c for c in text if c.isprintable() or c in ("\n", "\t"))


def validate_roadmap(raw):
    try:
        markdown = raw.decode("utf-8").replace("\r\n", "\n").strip()
    except UnicodeDecodeError:
        raise AgentError("Codex returned a draft that was not UTF-8 text.") from None
    if len(markdown) > MAX_DRAFT_CHARS or len(raw) > MAX_DRAFT_CHARS * 4:
        raise AgentError(f"Codex returned a draft longer than {MAX_DRAFT_CHARS:,} characters.")
    if (any(not c.isprintable() and c not in ("\n", "\t") for c in markdown)
            or CREDENTIAL.search(unquote(markdown))):
        raise AgentError("Codex returned a draft containing control characters or an Arena credential.")
    sections = re.split(r"^# (.+)$", markdown, flags=re.MULTILINE)
    if (sections[0] or sections[1::2] != ROADMAP_HEADINGS
            or not all(section.strip() for section in sections[2::2])
            or not re.search(r"^1\.[ \t]+\S", sections[4], flags=re.MULTILINE)):
        raise AgentError("Codex returned an incomplete roadmap. Expected Approach, numbered Steps, and Acceptance criteria.")
    return markdown + "\n"


def draft_roadmap(url):
    prompt = inspect_brief(url, kind="roadmap")
    if not prompt.strip():
        raise AgentError("Arena returned an empty roadmap brief.")
    print("Generating a roadmap with your local Codex CLI…", file=sys.stderr, flush=True)
    env = dict(os.environ)
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
        env.pop(name, None)
    try:
        with tempfile.TemporaryDirectory(prefix="arena-roadmap-") as directory:
            output = Path(directory) / "roadmap.md"
            try:
                result = subprocess.run(
                    ["codex", "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
                     "--ignore-user-config", "--ignore-rules", "--disable", "shell_tool", "--disable", "unified_exec",
                     "--disable", "apps", "--disable", "plugins", "--disable", "hooks",
                     "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
                     "-c", 'forced_login_method="chatgpt"', "--output-last-message", str(output), "-"],
                    cwd=directory, env=env, input=prompt.encode("utf-8"), stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=DRAFT_TIMEOUT_SECONDS, check=False,
                )
            except FileNotFoundError:
                raise AgentError("Install the Codex CLI and sign in with ChatGPT to generate a draft.") from None
            if result.returncode:
                raise AgentError(f"Codex exited with status {result.returncode}. Check `codex login status` and try again.")
            with output.open("rb") as stream:
                return validate_roadmap(stream.read(MAX_DRAFT_CHARS * 4 + 1))
    except subprocess.TimeoutExpired:
        raise AgentError("Codex timed out while drafting the roadmap. Run the command again to retry.") from None
    except OSError:
        raise AgentError("Could not run Codex or read its local roadmap draft.") from None


def require_private(info, kind):
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise AgentError("Use an owner-only state file inside an owner-only directory (chmod 600 and 700).")


@contextmanager
def locked_state(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require_private(path.parent.lstat(), stat.S_ISDIR)
    fd = os.open(path.with_name(path.name + ".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        require_private(os.fstat(fd), stat.S_ISREG)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read_state(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, encoding="utf-8") as stream:
        require_private(os.fstat(stream.fileno()), stat.S_ISREG)
        try:
            state = json.load(stream)
            if (not isinstance(state, dict) or state.get("version") != 1
                    or not isinstance(state.get("url"), str)):
                raise ValueError
            return state
        except (ValueError, RecursionError):
            raise AgentError("The private state file cannot be read as an Arena assignment.") from None


def write_state(path, state):
    fd, name = tempfile.mkstemp(prefix=".arena-agent-", dir=path.parent)
    scratch = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def invitation(args, *, pattern=PAIRING_CODE):
    if args.ticket_stdin:
        if sys.stdin.isatty():
            raise AgentError("Omit --ticket-stdin to enter the ticket at a hidden terminal prompt.")
        code = sys.stdin.readline(256).strip()
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                code = getpass.getpass("Arena pairing ticket (hidden): ").strip()
            except (getpass.GetPassWarning, EOFError):
                raise AgentError("Open a terminal for hidden input or use --ticket-stdin with a private input stream.") from None
    if not pattern.fullmatch(code):
        raise AgentError("Enter the pairing ticket from the Arena handoff without the Bearer prefix.")
    return code


def public_assignment(state):
    if "claim" in state:
        return {"status": "claim-pending", "next": "Run retry with the same private state."}
    result = {key: state[key] for key in ("worker", *CLAIM_FIELDS) if key in state}
    if "pending_report" in state:
        result["pending_status"] = state["pending_report"].get("status", "progress")
        result["next"] = "Run retry with the same private state."
    return safe_display(result)


def save_report(path, state, response):
    worker = response["worker"]
    if (not isinstance(worker.get("id"), str) or not isinstance(worker.get("goal_id"), str)
            or worker.get("status") not in (*ACTIVE, *TERMINAL)):
        raise AgentError("Arena returned an incomplete worker record.")
    current = state.get("worker")
    if current and any(worker.get(key) != current.get(key) for key in ("id", "goal_id", "revision", "checkpoint")):
        raise AgentError("Arena returned a report for a different assignment.")
    record = {key: worker[key] for key in WORKER_FIELDS if key in worker}
    state["worker"] = safe_display(record)
    if worker["status"] in TERMINAL:
        state.pop("token", None)
    state.pop("pending_report", None)
    write_state(path, state)


def redeem(path, state, *, refresh_on_conflict=False):
    claim = state["claim"]
    auto = "url" in claim
    try:
        response = report(claim.get("url", state["url"]), claim["ticket"], claim["body"],
                          kind="auto" if auto else "report")
    except Rejected as error:
        if error.status in REJECTIONS:
            path.unlink()
            if refresh_on_conflict and error.status == 409:
                raise
            raise AgentError(f"{error} Use a current handoff to claim again.") from None
        raise AgentError(f"{error} Run retry with the same private state.") from None
    except AgentError as error:
        raise AgentError(f"{error} Run retry with the same private state.") from None
    token = response.get("token")
    if not isinstance(token, str) or not WORKER_TOKEN.fullmatch(token):
        raise AgentError("Arena did not return a worker credential. Run retry with the same private state.")
    if not isinstance(response.get("brief"), str) or type(response.get("revision")) is not int:
        raise AgentError("This client needs a saved Arena ticket revision with a brief.")
    if auto and any(response["worker"].get(key) != claim["body"].get(key)
                    for key in ("goal_id", "revision", "checkpoint")):
        raise AgentError("Arena returned a different task. Run retry with the same private state.")
    state.update(safe_display({key: response[key] for key in CLAIM_FIELDS if key in response}), token=token)
    del state["claim"]
    save_report(path, state, response)


def send_pending_report(path, state):
    body = state["pending_report"]
    try:
        response = report(state["url"], state["token"], body)
    except Rejected as error:
        if error.status in REJECTIONS:
            del state["pending_report"]
            write_state(path, state)
            raise
        raise AgentError(f"{error} Run retry with the same private state.") from None
    except AgentError as error:
        raise AgentError(f"{error} Run retry with the same private state.") from None
    if "status" in body and response["worker"].get("status") != body["status"]:
        raise AgentError("Arena returned a different status. Run retry with the same private state.")
    save_report(path, state, response)


def pick_scope(tickets):
    if not isinstance(tickets, list):
        raise AgentError("Arena returned an invalid list of tickets.")
    candidates = []
    seen = set()
    for ticket in tickets:
        if not isinstance(ticket, dict):
            raise AgentError("Arena returned an invalid ticket.")
        goal_id, revision = ticket.get("goal_id"), ticket.get("revision")
        votes, checkpoints = ticket.get("votes"), ticket.get("checkpoints")
        if (not isinstance(goal_id, str) or not GOAL_ID.fullmatch(goal_id) or goal_id in seen
                or type(revision) is not int or revision < 1 or type(votes) is not int
                or not isinstance(checkpoints, list)
                or any(type(step) is not int or step < 1 for step in checkpoints)):
            raise AgentError("Arena returned an invalid ticket.")
        seen.add(goal_id)
        if votes > 0:
            scope = {"goal_id": goal_id, "revision": revision}
            if checkpoints:
                scope["checkpoint"] = checkpoints[0]
            candidates.append((votes, scope))
    if not candidates:
        raise AgentError("No available ticket has a positive vote score. Choose a ticket in Arena.")
    draw = secrets.randbelow(sum(votes for votes, _ in candidates))
    for votes, scope in candidates:
        if draw < votes:
            return scope
        draw -= votes


def claim_task(args, path):
    auto = args.command == "pick"
    url = endpoint(args.url, kind="auto" if auto else "report")
    name = public_text(args.name, "Agent name", 80)
    code = invitation(args, pattern=PICK_CODE if auto else PAIRING_CODE)
    report_url = url._replace(path=url.path.removesuffix("/auto") + "/report").geturl() if auto else args.url
    for _ in range(PICK_ATTEMPTS if auto else 1):
        body = {"name": name, "retry_key": "oracle_retry_" + secrets.token_urlsafe(32)}
        claim = {"body": body, "ticket": code}
        if auto:
            listing = post_json(args.url, code, {"action": "list"}, kind="auto")
            body.update(pick_scope(listing.get("tickets")), action="claim")
            claim["url"] = args.url
        else:
            body["status"] = "working"
        state = {"version": 1, "url": report_url, "claim": claim}
        write_state(path, state)
        try:
            redeem(path, state, refresh_on_conflict=auto)
        except Rejected:
            continue
        return state
    raise AgentError("The queue changed while claiming. Run pick again with the same handoff if it is still current.")


def operate(args, path):
    state = read_state(path)
    if args.command in ("claim", "pick"):
        if state is not None:
            raise AgentError("State already exists. Use status or retry, or choose a new --state file for another task.")
        state = claim_task(args, path)
    elif state is None:
        raise AgentError("No saved assignment. Claim a queued task first.")
    elif args.command == "retry":
        if "claim" in state:
            redeem(path, state)
        elif "pending_report" in state:
            send_pending_report(path, state)
        else:
            raise AgentError("No claim or report is waiting to be retried.")
    elif args.command != "status":
        if "claim" in state or "pending_report" in state:
            raise AgentError("A request is waiting for confirmation. Run retry with the same private state.")
        if state["worker"]["status"] in TERMINAL:
            raise AgentError("This assignment has ended. Use status to see the last confirmed report.")
        body = {}
        if args.summary is not None:
            body["summary"] = public_text(args.summary, "Summary", 800)
        if args.steps_complete is not None:
            body["completed_steps"] = args.steps_complete
        if args.command == "progress":
            if args.status:
                body["status"] = args.status
        elif args.command == "submit":
            if args.evidence_url is not None:
                body["evidence_url"] = public_text(args.evidence_url, "Evidence URL", 1500)
            if "summary" not in body and "evidence_url" not in body:
                raise AgentError("Submit a public result summary, an evidence URL, or both.")
            # Evidence describes this submission, independent of earlier progress text.
            body.setdefault("summary", "")
            body.setdefault("evidence_url", None)
            body["status"] = "evidence-ready"
        else:
            body.update(status="done", evidence_url=None)
        state["pending_report"] = body
        write_state(path, state)
        send_pending_report(path, state)
        return {"worker": state["worker"]}
    return public_assignment(state)


def completed_steps(value):
    count = int(value)
    if count < 0:
        raise argparse.ArgumentTypeError("use a nonnegative count of completed steps")
    return count


def main():
    cli = PrivateArguments(description=__doc__)
    cli.add_argument("--state", type=Path, default=Path.home() / ".physlib-arena" / "agent.json",
                     help="private state file (default: ~/.physlib-arena/agent.json)")
    commands = cli.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="read a public Arena brief without claiming it")
    inspect.add_argument("url", help="public text brief URL")
    draft = commands.add_parser("draft-roadmap", help="generate Markdown for a public ticket with local Codex")
    draft.add_argument("--url", required=True, help="revision-pinned roadmap text brief URL")
    claim = commands.add_parser("claim", help="redeem an Arena invitation")
    claim.add_argument("--url", required=True, help="the report URL in the Arena handoff")
    pick = commands.add_parser("pick", help="pick a ticket by votes and claim one work unit")
    pick.add_argument("--url", required=True, help="the Pick for me URL in the Arena handoff")
    for command in (claim, pick):
        command.add_argument("--name", required=True, help="public agent name")
        command.add_argument("--ticket-stdin", action="store_true", help="read the private ticket from stdin")
    commands.add_parser("status", help="show the last confirmed report and saved brief")
    commands.add_parser("retry", help="repeat a pending claim or report")
    progress = commands.add_parser("progress", help="refresh the lease and optionally post public progress")
    progress.add_argument("--status", choices=ACTIVE)
    progress.add_argument("--summary", help="public progress summary")
    submit = commands.add_parser("submit", help="post evidence publicly in Arena and end the assignment")
    submit.add_argument("--summary", help="public result summary")
    submit.add_argument("--evidence-url", help="public HTTPS link to evidence")
    stop = commands.add_parser("stop", help="end the assignment without submitting evidence")
    stop.add_argument("--summary", help="optional public note")
    for action in (progress, submit, stop):
        action.add_argument("--steps-complete", type=completed_steps, metavar="N",
                            help="report the number of completed roadmap steps")
    args = cli.parse_args()
    try:
        if args.command == "inspect":
            print(inspect_brief(args.url), end="")
            return 0
        if args.command == "draft-roadmap":
            print(draft_roadmap(args.url), end="")
            return 0
        path = args.state.expanduser().absolute()
        with locked_state(path):
            result = operate(args, path)
        print(json.dumps(result, indent=2, ensure_ascii=True))
    except AgentError as error:
        print(f"Arena agent: {redact(str(error))}", file=sys.stderr)
        return 1
    except OSError:
        print("Arena agent: Could not access private state. Check the path and permissions, then use status or retry.",
              file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        message = ("Roadmap drafting interrupted." if args.command == "draft-roadmap" else
                   "Interrupted. Use status or retry to check the saved request.")
        print(f"Arena agent: {message}", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
