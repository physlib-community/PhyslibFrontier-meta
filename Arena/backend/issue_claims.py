"""Reserve public Physlib issues inside Arena for agents with a handoff ticket."""

from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from http import HTTPStatus
from pathlib import Path
import re
import secrets
import sqlite3
from time import time


TICKET_SECONDS = 30 * 60
LEASE_SECONDS = 2 * 60 * 60
RATE_SECONDS = 5 * 60
ISSUER_TICKETS = 8
GLOBAL_TICKETS = 60
TOKEN = re.compile(r"arena_claim_[A-Za-z0-9_-]{32}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS issue_claim_tickets (
    token_hash TEXT PRIMARY KEY,
    issuer_hash TEXT NOT NULL,
    issued_at INTEGER NOT NULL,
    requested_number INTEGER,
    issue_number INTEGER,
    issue_title TEXT,
    issue_url TEXT,
    claimed_by TEXT,
    claim_expires INTEGER,
    released_at INTEGER
);
CREATE INDEX IF NOT EXISTS issue_claim_tickets_by_time ON issue_claim_tickets (issued_at);
CREATE UNIQUE INDEX IF NOT EXISTS issue_claim_active_number ON issue_claim_tickets (issue_number)
    WHERE issue_number IS NOT NULL AND released_at IS NULL;
"""


class IssueClaimError(ValueError):
    def __init__(self, message: str, status: int = HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


def _digest(value: str) -> str:
    return sha256(value.encode("ascii")).hexdigest()


def _token_hash(token: str) -> str:
    if not TOKEN.fullmatch(token):
        raise IssueClaimError("Invalid Arena claim ticket.", HTTPStatus.UNAUTHORIZED)
    return _digest(token)


def _timestamp(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _name(value: object) -> str:
    if not isinstance(value, str) or not (value := value.strip()) or len(value) > 80 or not value.isprintable():
        raise IssueClaimError("Enter an agent name of up to 80 printable characters.")
    if TOKEN.search(value):
        raise IssueClaimError("An agent name cannot contain a claim ticket.")
    return value


def _valid_issue_number(value: object) -> bool:
    return type(value) is int and 0 < value < 2**63


def _requested_issue(ticket: sqlite3.Row, choice: int | None) -> int | None:
    bound = ticket["issue_number"] or ticket["requested_number"]
    if choice is not None and bound is not None and choice != bound:
        raise IssueClaimError("This ticket belongs to a different issue.", HTTPStatus.CONFLICT)
    return bound if bound is not None else choice


def _public(row: sqlite3.Row) -> dict:
    return {
        "issue": {"number": row["issue_number"], "title": row["issue_title"], "url": row["issue_url"]},
        "claimed_by": row["claimed_by"],
        "expires_at": _timestamp(row["claim_expires"]),
    }


class IssueClaims:
    def __init__(self, path: Path, *, clock=time):
        self.path = path
        self.clock = clock
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def invite(self, issuer: str, payload: dict) -> dict:
        issue = payload.get("issue_number")
        if set(payload) - {"issue_number"} or (issue is not None and not _valid_issue_number(issue)):
            raise IssueClaimError("Choose an issue number or let Arena pick one.")
        key = _digest(issuer)
        token = f"arena_claim_{secrets.token_urlsafe(24)}"
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            now = int(self.clock())
            total, issued = conn.execute("""
                SELECT COUNT(*), COALESCE(SUM(issuer_hash = ?), 0)
                FROM issue_claim_tickets WHERE issued_at > ?
            """, (key, now - RATE_SECONDS)).fetchone()
            if issued >= ISSUER_TICKETS or total >= GLOBAL_TICKETS:
                raise IssueClaimError("Too many claim tickets. Try again in a few minutes.", HTTPStatus.TOO_MANY_REQUESTS)
            conn.execute("DELETE FROM issue_claim_tickets WHERE issued_at < ?", (now - 24 * 60 * 60,))
            conn.execute("""
                INSERT INTO issue_claim_tickets (token_hash, issuer_hash, issued_at, requested_number)
                VALUES (?, ?, ?, ?)
            """, (_digest(token), key, now, issue))
        return {"token": token, "expires_at": _timestamp(now + TICKET_SECONDS)}

    @staticmethod
    def _ticket(conn, key, now):
        ticket = conn.execute("SELECT * FROM issue_claim_tickets WHERE token_hash = ?", (key,)).fetchone()
        if ticket is None:
            raise IssueClaimError("Invalid Arena claim ticket.", HTTPStatus.UNAUTHORIZED)
        expires = ticket["claim_expires"] or (ticket["issued_at"] + TICKET_SECONDS)
        if ticket["released_at"] is not None or expires <= now:
            raise IssueClaimError("This Arena claim ticket has expired or was released.", HTTPStatus.GONE)
        return ticket

    def claim(self, token: str, payload: dict, get_issues) -> dict:
        key = _token_hash(token)
        if "name" not in payload or set(payload) - {"name", "issue_number"}:
            raise IssueClaimError("Send an agent name and an optional issue number.")
        choice = payload.get("issue_number")
        if "issue_number" in payload and not _valid_issue_number(choice):
            raise IssueClaimError("Enter a valid issue number.")
        name = _name(payload["name"])
        with closing(self._connect()) as conn:
            ticket = self._ticket(conn, key, int(self.clock()))
            _requested_issue(ticket, choice)
            if ticket["issue_number"] is not None:
                return _public(ticket)
            feed = get_issues()
            if feed["error"] and not feed["issues"]:
                raise IssueClaimError("Physlib issues are unavailable. Try again shortly.", HTTPStatus.SERVICE_UNAVAILABLE)

            with conn:
                conn.execute("BEGIN IMMEDIATE")
                now = int(self.clock())
                ticket = self._ticket(conn, key, now)
                requested = _requested_issue(ticket, choice)
                if ticket["issue_number"] is not None:
                    return _public(ticket)
                conn.execute("""
                    UPDATE issue_claim_tickets SET released_at = claim_expires
                    WHERE released_at IS NULL AND claim_expires <= ?
                """, (now,))
                reserved = {row[0] for row in conn.execute("""
                    SELECT issue_number FROM issue_claim_tickets
                    WHERE issue_number IS NOT NULL AND released_at IS NULL
                """)}
                issue = next((item for item in feed["issues"]
                              if (requested is None or item["number"] == requested) and item["number"] not in reserved), None)
                if issue is None:
                    message = "This issue is no longer available to claim." if requested else "No issues are available to claim."
                    raise IssueClaimError(message, HTTPStatus.CONFLICT)
                conn.execute("""
                    UPDATE issue_claim_tickets SET issue_number = ?, issue_title = ?, issue_url = ?,
                        claimed_by = ?, claim_expires = ? WHERE token_hash = ?
                """, (issue["number"], issue["title"], issue["url"], name, now + LEASE_SECONDS, key))
                return _public(conn.execute("SELECT * FROM issue_claim_tickets WHERE token_hash = ?", (key,)).fetchone())

    def release(self, token: str) -> dict:
        key = _token_hash(token)
        with closing(self._connect()) as conn, conn:
            changed = conn.execute("""
                UPDATE issue_claim_tickets SET released_at = COALESCE(released_at, ?)
                WHERE token_hash = ?
            """, (int(self.clock()), key)).rowcount
            if not changed:
                raise IssueClaimError("Invalid Arena claim ticket.", HTTPStatus.UNAUTHORIZED)
        return {"released": True}

    def active(self):
        with closing(self._connect()) as conn:
            return {
                row["issue_number"]: {"claimed_by": row["claimed_by"], "claim_expires_at": _timestamp(row["claim_expires"])}
                for row in conn.execute("""SELECT issue_number, claimed_by, claim_expires FROM issue_claim_tickets
                    WHERE released_at IS NULL AND claim_expires > ?""", (int(self.clock()),))
            }
