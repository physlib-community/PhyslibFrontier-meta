"""Persistent goals, human directions, and votes for the Arena board.

Owns the board database: tickets (`goals`), their saved revisions and approvals, draft pairing tickets,
discussion (`directions`), votes, roadmap endorsements, and verified upvoter logins. Every rule about who
may edit, draft, approve or queue a ticket is decided here, and `Board.get` reports those rules to the
browser as capability flags.

It must not know about HTTP, sessions or cookies, agent claims and results (workers.py), or the Core
server. Callers pass in the voter key, the verified login, whether the server is hosted, and a
`goal_locked` callback that says whether an agent holds a ticket revision.
"""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import re
import secrets
import time
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from github_auth import LOGIN as GITHUB_LOGIN
from roadmap_progress import draft_problems, roadmap_acceptance_criteria, roadmap_checkpoints


ARENA_SEED_AUTHOR = "preview-author"
ARENA_DEMO_PROPOSAL_AUTHOR = 'arena-preview:open-proposal'
MAX_ROADMAP_CHARS = 1_000_000
MAX_EVIDENCE_CHARS = 2500
# A ticket states its goal briefly, so people can weigh it against the others. The detail goes in the roadmap.
MAX_PROMPT_CHARS = 600
DRAFT_UPVOTES_REQUIRED = 2
DRAFT_INVITE_SECONDS = 10 * 60
DRAFT_CLAIM_SECONDS = 30 * 60
DRAFT_PAIRING_CODE = re.compile(r'oracle_pair_[A-Za-z0-9_-]{32}')
ARENA_CREDENTIAL = re.compile(r'oracle_(?:(?:pair|pick|worker)_[A-Za-z0-9_-]{32}|retry_[A-Za-z0-9_-]{43})')
DIRECTION_KINDS = ('discussion', 'prompt', 'feasibility')
FEEDBACK_KINDS = ('roadmap', 'evidence')
NATIVE_GOAL_TYPES = ('open-problems', 'established-results', 'library-merging')
# The top-level Physlib folders a drafted ticket can name as the home of its work.
PHYSLIB_FOLDERS = frozenset({
    'ClassicalFieldTheory', 'ClassicalMechanics', 'CondensedMatter', 'Cosmology', 'Electromagnetism',
    'FluidDynamics', 'LatticeQFT', 'Mathematics', 'Meta', 'Optics',
    'Particles', 'ProbabilisticTheory', 'QFT', 'QuantumInfo', 'QuantumMechanics', 'Relativity',
    'SpaceAndTime', 'StatisticalMechanics', 'StringTheory', 'Thermodynamics', 'Units',
})
UNCHANGED = object()
# A link someone posts must name a public host: the same rule workers.py applies to evidence links.
PUBLIC_HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})')
PRIVATE_SUFFIXES = ('.localhost', '.local', '.lan', '.internal', '.home', '.test', '.invalid', '.example', '.onion', '.arpa')
REFERENCE_LABEL = 'Reference'   # the label of a link the proposer gave


SCHEMA = '''
CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    goal_type TEXT,
    description TEXT NOT NULL,
    evidence TEXT NOT NULL,
    roadmap TEXT NOT NULL DEFAULT '',
    source_label TEXT,
    source_url TEXT,
    source_id TEXT,
    source_workspace INTEGER NOT NULL DEFAULT 0 CHECK (source_workspace IN (0, 1)),
    prs TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'accepted')),
    author_voter TEXT,
    author_login TEXT,
    issue_number INTEGER CHECK (issue_number > 0),
    queued INTEGER NOT NULL DEFAULT 0 CHECK (queued IN (0, 1)),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1)
);
CREATE TABLE IF NOT EXISTS directions (
    id TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL REFERENCES goals(id),
    text TEXT NOT NULL,
    author_voter TEXT,
    author_login TEXT,
    created_at TEXT,
    edited_at TEXT,
    reply_to TEXT REFERENCES directions(id),
    deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1)),
    question_revision INTEGER,
    kind TEXT NOT NULL DEFAULT 'discussion' CHECK (kind IN ('discussion', 'prompt', 'feasibility')),
    feedback_kind TEXT CHECK (feedback_kind IN ('roadmap', 'evidence'))
);
-- Open problems: checks a maintainer added to, or retired from, one approved revision. See open_problems.py.
CREATE TABLE IF NOT EXISTS open_checks (
    goal_id TEXT NOT NULL REFERENCES goals(id),
    revision INTEGER NOT NULL,
    number INTEGER NOT NULL CHECK (number >= 1),
    title TEXT,          -- NULL when the row only retires a check written in the roadmap
    description TEXT,
    added_by TEXT,
    added_at TEXT,
    retired_by TEXT,
    retired_at TEXT,
    retired_reason TEXT,
    PRIMARY KEY (goal_id, revision, number)
);
-- One row per proposal or comment posted, kept for an hour: the posting limit must not forget a deleted comment.
CREATE TABLE IF NOT EXISTS posting_log (
    voter TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('proposal', 'comment')),
    posted_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goal_revisions (
    goal_id TEXT NOT NULL REFERENCES goals(id),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    goal_type TEXT,
    description TEXT NOT NULL,
    evidence TEXT NOT NULL,
    roadmap TEXT NOT NULL DEFAULT '',
    source_label TEXT,
    source_url TEXT,
    source_id TEXT,
    issue_number INTEGER CHECK (issue_number > 0),
    queued INTEGER NOT NULL CHECK (queued IN (0, 1)),
    saved_at TEXT,
    editor_login TEXT,
    sample_editor TEXT,
    review_submitted_at TEXT,
    PRIMARY KEY (goal_id, revision)
);
CREATE TABLE IF NOT EXISTS goal_approvals (
    goal_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    approver_github_id TEXT NOT NULL,
    approver_login TEXT NOT NULL,
    approved_at TEXT NOT NULL,
    PRIMARY KEY (goal_id, revision),
    FOREIGN KEY (goal_id, revision) REFERENCES goal_revisions(goal_id, revision)
);
CREATE TABLE IF NOT EXISTS goal_draft_tickets (
    code_hash TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    volunteer_login TEXT,
    expires_at REAL NOT NULL,
    brief TEXT,
    submitted_revision INTEGER,
    submission_hash TEXT,
    FOREIGN KEY (goal_id, revision) REFERENCES goal_revisions(goal_id, revision)
);
CREATE INDEX IF NOT EXISTS goal_draft_tickets_by_proposal ON goal_draft_tickets (goal_id, revision);
CREATE INDEX IF NOT EXISTS goal_draft_tickets_by_expiry ON goal_draft_tickets (expires_at);
CREATE TABLE IF NOT EXISTS votes (
    kind TEXT NOT NULL CHECK (kind IN ('goal', 'direction')),
    target_id TEXT NOT NULL,
    voter TEXT NOT NULL,
    value INTEGER NOT NULL DEFAULT 1 CHECK (value IN (-1, 1)),
    voted_at TEXT,
    PRIMARY KEY (kind, target_id, voter)
);
CREATE TABLE IF NOT EXISTS source_votes (
    source_id TEXT NOT NULL,
    voter TEXT NOT NULL,
    value INTEGER NOT NULL CHECK (value IN (-1, 1)),
    PRIMARY KEY (source_id, voter)
);
CREATE TABLE IF NOT EXISTS verified_voter_logins (
    voter TEXT PRIMARY KEY,
    login TEXT NOT NULL
);
'''

SNAPSHOT_GOAL_REVISION = '''
    INSERT INTO goal_revisions (goal_id, revision, title, category, goal_type, description, evidence, roadmap,
                                source_label, source_url, source_id, issue_number, queued, saved_at, editor_login)
    SELECT id, revision, title, category, goal_type, description, evidence, roadmap, source_label, source_url,
           source_id, issue_number, queued, ?, ?
    FROM goals
'''

CURRENT_APPROVAL_JOIN = '''
    LEFT JOIN goal_approvals AS approval
        ON approval.goal_id = goals.id AND approval.revision = goals.revision
'''

CURRENT_GOAL = '''
    SELECT goals.*, saved.revision AS saved_revision, saved.review_submitted_at,
           approval.approver_login, approval.approved_at
    FROM goals LEFT JOIN goal_revisions AS saved
        ON saved.goal_id = goals.id AND saved.revision = goals.revision
''' + CURRENT_APPROVAL_JOIN + ' WHERE goals.id = ?'


def sample_author(voter: str | None, verified_login: str | None) -> str | None:
    if not voter or verified_login:
        return None
    namespace, separator, handle = voter.partition(':')
    if namespace != ARENA_SEED_AUTHOR:
        return None
    if not separator:
        return 'arena-demo'
    return handle if GITHUB_LOGIN.fullmatch(handle) else None


def draft_expiry(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def checked_text(value: str, name: str, limit: int, *, optional: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f'{name} must be text.')
    value = value.strip()
    if not value and not optional:
        raise ValueError(f'Enter {name.lower()}.')
    if len(value) > limit:
        raise ValueError(f'{name} must be {limit} characters or fewer.')
    return value


def goal_fields(title: str, category: str, description: str, evidence: str, *, source_backed: bool) -> tuple[str, str, str, str]:
    return (
        checked_text(title, 'Goal title', 160),
        checked_text(category, 'Category', 64),
        checked_text(description, 'Prompt', MAX_PROMPT_CHARS, optional=source_backed),
        checked_text(evidence, 'Evidence', MAX_EVIDENCE_CHARS, optional=True),
    )


def check_queued(queued: bool) -> None:
    if type(queued) is not bool:
        raise ValueError('Choose whether to queue this goal.')


def check_ready(description: str, evidence: str) -> None:
    if not description.strip() or not evidence.strip():
        raise ValueError('Add a description and evidence before queuing this goal.')


def check_revision(revision: int | None) -> None:
    if revision is not None and (type(revision) is not int or not 1 <= revision <= 2**63 - 1):
        raise ValueError('Choose a valid goal revision.')


def approval_required(row: sqlite3.Row, hosted: bool) -> bool:
    return hosted and not row['source_id'] and row['issue_number'] is None


def queued_for_dispatch(row: sqlite3.Row, needs_approval: bool) -> bool:
    return bool(row['queued'] and (not needs_approval or row['approved_at'] is not None))


def checked_reference(value) -> str | None:
    """The optional link a proposer gives beside the proposal: a paper, a library, a page. HTTPS only."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    value = checked_text(value, 'Reference link', 500).strip()
    error = 'Give the reference as one public https:// link.'
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ''
        public = (parsed.scheme == 'https' and not parsed.username and not parsed.password
                  and parsed.port in (None, 443) and PUBLIC_HOST.fullmatch(host) and not host.endswith(PRIVATE_SUFFIXES)
                  and '\\' not in value and not any(char.isspace() for char in value))
    except ValueError:
        raise ValueError(error) from None
    if not public:
        raise ValueError(error)
    return value


def live_checks(conn, goal_id, revision, roadmap) -> list[dict]:
    '''The roadmap's checks plus those a maintainer added, without the retired ones. Checks never depend on each other.'''
    saved = {row['number']: row for row in conn.execute(
        'SELECT * FROM open_checks WHERE goal_id = ? AND revision = ? ORDER BY number', (goal_id, revision))}
    checks = [{'checkpoint': step['checkpoint'], 'title': step['title'], 'description': step['description'], 'depends_on': []}
              for step in roadmap_checkpoints(roadmap)]
    checks += [{'checkpoint': number, 'title': row['title'], 'description': row['description'], 'depends_on': []}
               for number, row in saved.items() if row['title'] is not None]
    return [check for check in checks if not (saved.get(check['checkpoint']) and saved[check['checkpoint']]['retired_at'])]


def native_goal(row: sqlite3.Row) -> bool:
    return not row['source_id'] and row['issue_number'] is None and not row['source_workspace']


def can_draft_proposal(row: sqlite3.Row) -> bool:
    return (native_goal(row) and row['saved_revision'] is not None and row['status'] == 'proposed' and not row['queued']
            and not row['roadmap'].strip() and row['review_submitted_at'] is None and row['approved_at'] is None)


def can_edit_proposal(row: sqlite3.Row, voter: str | None, *, hosted: bool) -> bool:
    return voter is not None and (row['author_voter'] == voter
                                  or (not hosted and row['author_voter'] == ARENA_DEMO_PROPOSAL_AUTHOR))


def unapproved_native_draft(row: sqlite3.Row) -> bool:
    """A draft the proposer or a maintainer may still correct: saved with a roadmap and not yet approved."""
    return (native_goal(row) and row['saved_revision'] is not None and row['status'] == 'proposed'
            and bool(row['roadmap'].strip()) and not row['queued'] and row['approved_at'] is None)


def can_edit_native_draft(row: sqlite3.Row, voter: str | None, *, hosted: bool) -> bool:
    return can_edit_proposal(row, voter, hosted=hosted) or (voter is not None and not hosted
           and sample_author(row['author_voter'], row['author_login']) is not None)


def approval_details(row: sqlite3.Row) -> dict | None:
    if row['approved_at'] is None:
        return None
    return {'revision': row['revision'], 'approver_login': row['approver_login'],
            'approved_at': row['approved_at']}


def upvoter_names(logins: str | None) -> list[str]:
    if not logins:
        return []
    names = {name.casefold(): name for name in logins.split(',')}
    return [names[key] for key in sorted(names)]


def vote_time() -> str:
    """The UTC time stored with a vote or endorsement."""
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def record_upvoter(conn: sqlite3.Connection, voter: str, login: str | None) -> None:
    if login is None:
        return
    github_id = voter.removeprefix('github:')
    if (github_id == voter or not github_id.isascii() or not github_id.isdecimal() or github_id.startswith('0')
            or not isinstance(login, str) or not GITHUB_LOGIN.fullmatch(login)):
        raise ValueError('A verified GitHub identity is required to show who upvoted.')
    conn.execute('''
        INSERT INTO verified_voter_logins (voter, login) VALUES (?, ?)
        ON CONFLICT(voter) DO UPDATE SET login = excluded.login
    ''', (voter, login))


def dispatch_fields(row: sqlite3.Row) -> dict:
    return {
        'id': row['id'],
        'title': row['title'],
        'category': row['category'],
        'description': row['description'],
        'evidence': row['evidence'],
        'roadmap': row['roadmap'],
        'source': {'label': row['source_label'], 'url': row['source_url']} if row['source_url'] else None,
        'source_id': row['source_id'],
        'issue_number': row['issue_number'],
        'revision': row['revision'],
    }


class GoalConflict(ValueError):
    """A goal is unavailable for dispatch or has changed since it was read."""


class TooManyPosts(ValueError):
    """One account has posted more in the last hour than the board accepts."""


# A person rarely needs more than this in an hour; a script flooding the board does.
PROPOSALS_PER_HOUR = 5
COMMENTS_PER_HOUR = 30


def check_posting_rate(conn, voter: str, *, proposal: bool) -> None:
    """Refuse a post past the hourly limit, and record this one. Runs inside the caller's transaction."""
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=1)).isoformat(timespec='milliseconds')
    kind, limit = ('proposal', PROPOSALS_PER_HOUR) if proposal else ('comment', COMMENTS_PER_HOUR)
    conn.execute('DELETE FROM posting_log WHERE posted_at <= ?', (since,))
    posted = conn.execute('SELECT COUNT(*) FROM posting_log WHERE voter = ? AND kind = ?', (voter, kind)).fetchone()[0]
    if posted >= limit:
        raise TooManyPosts(f'You have posted {limit} {kind}s in the last hour. Try again later.')
    conn.execute('INSERT INTO posting_log (voter, kind, posted_at) VALUES (?, ?, ?)',
                 (voter, kind, now.isoformat(timespec='milliseconds')))


class DraftTicketError(ValueError):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def ensure_direction_feedback(conn, columns):
    if 'feedback_kind' not in columns:
        # Keep the legacy kind constraint so older clients can still read the discussion.
        conn.execute("ALTER TABLE directions ADD COLUMN feedback_kind TEXT "
                     "CHECK (feedback_kind IN ('roadmap', 'evidence'))")
    conn.execute('''
                CREATE INDEX IF NOT EXISTS directions_discussion_by_revision ON directions (goal_id, question_revision)
                WHERE deleted = 0 AND reply_to IS NULL
    ''')


class Board:
    def __init__(self, database: Path):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn, conn:
            conn.executescript(SCHEMA)
            conn.execute('BEGIN IMMEDIATE')
            if not any(column['name'] == 'value' for column in conn.execute('PRAGMA table_info(votes)')):
                # Every legacy row was an upvote.
                conn.execute('ALTER TABLE votes ADD COLUMN value INTEGER NOT NULL DEFAULT 1 CHECK (value IN (-1, 1))')
            goal_columns = {column['name'] for column in conn.execute('PRAGMA table_info(goals)')}
            if 'author_voter' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN author_voter TEXT')
            if 'author_login' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN author_login TEXT')
            if 'issue_number' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN issue_number INTEGER CHECK (issue_number > 0)')
            if 'source_id' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN source_id TEXT')
                conn.execute("UPDATE goals SET source_id = 'issue-' || issue_number WHERE issue_number IS NOT NULL")
            if 'source_workspace' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN source_workspace INTEGER NOT NULL DEFAULT 0 '
                             'CHECK (source_workspace IN (0, 1))')
            conn.execute('CREATE INDEX IF NOT EXISTS goals_by_source ON goals (source_id)')
            if 'queued' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN queued INTEGER NOT NULL DEFAULT 0 CHECK (queued IN (0, 1))')
            if 'revision' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1)')
            if 'roadmap' not in goal_columns:
                conn.execute("ALTER TABLE goals ADD COLUMN roadmap TEXT NOT NULL DEFAULT ''")
            if 'goal_type' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN goal_type TEXT')
            if 'folder' not in goal_columns:
                conn.execute('ALTER TABLE goals ADD COLUMN folder TEXT')
            direction_columns = {column['name'] for column in conn.execute('PRAGMA table_info(directions)')}
            for column in ('author_voter', 'author_login', 'created_at', 'edited_at'):
                if column not in direction_columns:
                    conn.execute(f'ALTER TABLE directions ADD COLUMN {column} TEXT')
            if 'reply_to' not in direction_columns:
                conn.execute('ALTER TABLE directions ADD COLUMN reply_to TEXT REFERENCES directions(id)')
            if 'deleted' not in direction_columns:
                conn.execute('ALTER TABLE directions ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1))')
            conn.execute('CREATE INDEX IF NOT EXISTS directions_by_parent ON directions (reply_to)')
            if 'question_revision' not in direction_columns:
                conn.execute('ALTER TABLE directions ADD COLUMN question_revision INTEGER')
            if 'kind' not in direction_columns:
                conn.execute("ALTER TABLE directions ADD COLUMN kind TEXT NOT NULL DEFAULT 'discussion' "
                             "CHECK (kind IN ('discussion', 'prompt', 'feasibility'))")
            ensure_direction_feedback(conn, direction_columns)
            revision_columns = {column['name'] for column in conn.execute('PRAGMA table_info(goal_revisions)')}
            if 'sample_editor' not in revision_columns:
                conn.execute('ALTER TABLE goal_revisions ADD COLUMN sample_editor TEXT')
            if 'editor_login' not in revision_columns:
                conn.execute('ALTER TABLE goal_revisions ADD COLUMN editor_login TEXT')
            if 'roadmap' not in revision_columns:
                conn.execute("ALTER TABLE goal_revisions ADD COLUMN roadmap TEXT NOT NULL DEFAULT ''")
            conn.execute('CREATE TABLE IF NOT EXISTS roadmap_endorsements ('
                         'target_id TEXT NOT NULL, voter TEXT NOT NULL, voted_at TEXT, PRIMARY KEY (target_id, voter))')
            # Votes cast before the time was kept stay undated.
            for table in ('votes', 'roadmap_endorsements'):
                if not any(column['name'] == 'voted_at' for column in conn.execute(f'PRAGMA table_info({table})')):
                    conn.execute(f'ALTER TABLE {table} ADD COLUMN voted_at TEXT')
            if 'review_submitted_at' not in revision_columns:
                conn.execute('ALTER TABLE goal_revisions ADD COLUMN review_submitted_at TEXT')
            if 'goal_type' not in revision_columns:
                conn.execute('ALTER TABLE goal_revisions ADD COLUMN goal_type TEXT')
            # The current text is all that older boards can recover. Its original save time is unknown.
            conn.execute(SNAPSHOT_GOAL_REVISION + '''
                WHERE NOT EXISTS (
                    SELECT 1 FROM goal_revisions
                    WHERE goal_id = goals.id AND revision = goals.revision
                )
            ''', (None, None))

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        return conn

    def has_sample_data(self) -> bool:
        fixture_voters = f'{ARENA_SEED_AUTHOR}:*'
        with closing(self.connect()) as conn:
            return bool(conn.execute('''
                SELECT EXISTS (
                    SELECT 1 FROM goals WHERE author_login IS NULL
                        AND (author_voter IN (?, ?) OR author_voter GLOB ?)
                ) OR EXISTS (
                    SELECT 1 FROM directions WHERE deleted = 0 AND author_login IS NULL
                        AND (author_voter = ? OR author_voter GLOB ?)
                )
            ''', (ARENA_SEED_AUTHOR, ARENA_DEMO_PROPOSAL_AUTHOR, fixture_voters,
                  ARENA_SEED_AUTHOR, fixture_voters)).fetchone()[0])

    def get(self, voter: str | None = None, *, goal_locked=None, hosted=False, is_maintainer=False,
            events=False) -> dict:
        if voter is not None:
            voter = checked_text(voter, 'Voter', 128)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN')
            counts = conn.execute('''
                SELECT kind, target_id, SUM(value) AS total, SUM(value = 1) AS upvotes,
                    COALESCE(MAX(CASE WHEN votes.voter = ? THEN value END), 0) AS personal,
                    GROUP_CONCAT(DISTINCT verified_voter_logins.login) AS upvoter_logins
                FROM votes LEFT JOIN verified_voter_logins
                    ON votes.kind = 'goal' AND votes.value = 1 AND votes.voter = verified_voter_logins.voter
                -- Only positive legacy comment votes represent likes.
                WHERE votes.kind = 'goal' OR votes.value = 1
                GROUP BY kind, target_id
            ''', (voter,)).fetchall()
            tallies = {
                (row['kind'], row['target_id']): {
                    'votes': row['total'], 'vote': row['personal'], 'voted': row['personal'] == 1,
                }
                for row in counts
            }
            for row in conn.execute('SELECT target_id, COUNT(*) AS total, SUM(voter = ?) AS personal '
                                    'FROM roadmap_endorsements GROUP BY target_id', (voter,)):
                tallies[('roadmap', row['target_id'])] = {'votes': row['total'], 'vote': int(bool(row['personal'])),
                                                           'voted': bool(row['personal'])}
            upvotes = {row['target_id']: row['upvotes'] for row in counts if row['kind'] == 'goal'}
            upvoters = {row['target_id']: upvoter_names(row['upvoter_logins']) for row in counts if row['kind'] == 'goal'}
            no_votes = {'votes': 0, 'vote': 0, 'voted': False}
            directions = {}
            for row in conn.execute('SELECT * FROM directions ORDER BY rowid'):
                can_edit = voter is not None and row['author_voter'] == voter
                reactions = tallies.get(('direction', row['id']), no_votes)
                author_login = None if row['deleted'] else row['author_login']
                sample = None if row['deleted'] else sample_author(row['author_voter'], author_login)
                directions.setdefault(row['goal_id'], []).append({
                    'id': row['id'],
                    'text': row['text'],
                    'author_login': author_login,
                    'sample_author': sample,
                    'arena_authored': sample is not None,
                    'created_at': row['created_at'],
                    'edited_at': row['edited_at'],
                    'reply_to': row['reply_to'],
                    'deleted': bool(row['deleted']),
                    'question_revision': row['question_revision'],
                    'kind': row['feedback_kind'] or row['kind'],
                    'can_edit': can_edit,
                    'can_delete': can_edit,
                    'likes': reactions['votes'],
                    'liked': reactions['voted'],
                    **reactions,
                })
            draft_contributors = {}
            for draft in conn.execute('''
                SELECT goals.id, goals.author_voter, goals.author_login, draft.editor_login, draft.sample_editor
                FROM goals JOIN goal_revisions AS draft ON draft.goal_id = goals.id
                JOIN goal_revisions AS proposal
                    ON proposal.goal_id = goals.id AND proposal.revision = draft.revision - 1
                WHERE COALESCE(goals.source_id, '') = '' AND goals.issue_number IS NULL AND goals.source_workspace = 0
                    AND trim(proposal.roadmap, char(9, 10, 13, 32)) = ''
                    AND trim(draft.roadmap, char(9, 10, 13, 32)) <> ''
                ORDER BY draft.revision
            '''):
                login, sample = draft['editor_login'], draft['sample_editor']
                if login and GITHUB_LOGIN.fullmatch(login):
                    draft_contributors.setdefault(draft['id'], []).append({'author_login': login, 'sample_author': None})
                elif (not login and sample and GITHUB_LOGIN.fullmatch(sample)
                      and sample_author(draft['author_voter'], draft['author_login'])):
                    draft_contributors.setdefault(draft['id'], []).append({'author_login': None, 'sample_author': sample})
            draft_assignments = {
                row['goal_id']: {'author_login': row['volunteer_login'], 'expires_at': draft_expiry(row['expires_at'])}
                for row in conn.execute('''
                    SELECT draft.goal_id, draft.volunteer_login, draft.expires_at
                    FROM goal_draft_tickets AS draft JOIN goals
                        ON goals.id = draft.goal_id AND goals.revision = draft.revision
                    WHERE draft.expires_at > ? AND draft.brief IS NOT NULL AND draft.submitted_revision IS NULL
                ''', (time.time(),))
            }
            status_events = self._status_events(conn) if events else None   # only the board page shows them
            goals = []
            for row in conn.execute('''
                SELECT goals.*, initial.saved_at AS created_at, saved.revision AS saved_revision, saved.review_submitted_at,
                       saved.saved_at AS updated_at,
                       approval.approver_login, approval.approved_at
                FROM goals LEFT JOIN goal_revisions AS initial
                    ON initial.goal_id = goals.id AND initial.revision = 1
                LEFT JOIN goal_revisions AS saved
                    ON saved.goal_id = goals.id AND saved.revision = goals.revision
            ''' + CURRENT_APPROVAL_JOIN + ' ORDER BY goals.rowid'):
                owns_goal = voter is not None and row['author_voter'] == voter
                can_draft = can_draft_proposal(row)
                needs_approval = approval_required(row, hosted)
                queued = queued_for_dispatch(row, needs_approval)
                locked = goal_locked is not None and goal_locked(row['id'], row['revision'])
                can_edit_community = (voter is not None and (queued or row['source_workspace'])
                                      and goal_locked is not None and not locked)
                can_approve = needs_approval and is_maintainer and not owns_goal and not queued
                proposer = can_edit_proposal(row, voter, hosted=hosted)
                can_manage_queue = owns_goal
                if needs_approval:
                    can_manage_queue = (owns_goal or is_maintainer) and not locked if queued else can_approve
                goals.append({
                    **dispatch_fields(row),
                    'folder': row['folder'],   # the Physlib folder; set with the first draft, outside saved revisions
                    **({'goal_types': [row['goal_type']]} if row['goal_type'] else {}),
                    **(open_problem := self._open_problem_fields(conn, row)),
                    'prs': json.loads(row['prs']),
                    'status': row['status'],
                    'queued': queued,
                    'source_workspace': bool(row['source_workspace']),
                    'author_login': row['author_login'],
                    'sample_author': None if row['source_id'] else sample_author(row['author_voter'], row['author_login']),
                    'draft_contributors': draft_contributors.get(row['id'], []),
                    # Upvotes say the question is worth asking. Endorsements say this roadmap is the way to answer it.
                    'roadmap_endorsements': tallies.get(('roadmap', f"{row['id']}@{row['revision']}"), no_votes)['votes'],
                    'roadmap_endorsed': tallies.get(('roadmap', f"{row['id']}@{row['revision']}"), no_votes)['voted'],
                    'draft_assignment': draft_assignments.get(row['id']) if can_draft else None,
                    'created_at': row['created_at'],
                    'can_edit': (can_draft and proposer if native_goal(row) else owns_goal or can_edit_community),
                    'can_edit_draft': not locked and (
                        (unapproved_native_draft(row) and can_edit_native_draft(row, voter, hosted=hosted))
                        or (needs_approval and is_maintainer and unapproved_native_draft(row))),
                    'can_draft': can_draft,
                    'can_return_to_proposal': proposer and self._proposal_before_draft(conn, row) is not None,
                    'can_volunteer_draft': (can_draft and upvotes.get(row['id'], 0) >= DRAFT_UPVOTES_REQUIRED
                                            and row['id'] not in draft_assignments),
                    'can_manage_queue': can_manage_queue,
                    'approval_required': needs_approval,
                    'can_approve': can_approve,
                    # A maintainer keeps an approved open problem supplied with checks.
                    'can_manage_checks': bool(is_maintainer and queued and 'checks' in open_problem),
                    'updated_at': row['updated_at'],
                    'approval': approval_details(row),
                    'upvotes': upvotes.get(row['id'], 0),
                    'upvoters': upvoters.get(row['id'], []),
                    **tallies.get(('goal', row['id']), no_votes),
                    'directions': directions.get(row['id'], []),
                    **({'events': sorted(status_events.get(row['id'], []), key=lambda event: event['at'])}
                       if events else {}),
                })
        return {'goals': goals, 'draft_upvotes_required': DRAFT_UPVOTES_REQUIRED}

    @staticmethod
    def _status_events(conn) -> dict[str, list[dict]]:
        """Per goal, the dated moments its status changed, for the thin markers between comments."""
        events: dict[str, list[dict]] = {}

        def add(goal_id, at, label, note=None):
            if at:
                events.setdefault(goal_id, []).append({'at': at, 'label': label, **({'note': note} if note else {})})

        before: dict[str, str] = {}
        for row in conn.execute('SELECT goal_id, revision, roadmap, saved_at FROM goal_revisions ORDER BY goal_id, revision'):
            roadmap, earlier = row['roadmap'].strip(), before.get(row['goal_id'])
            before[row['goal_id']] = roadmap
            if row['revision'] > 1 and roadmap and roadmap != earlier:
                add(row['goal_id'], row['saved_at'], 'Roadmap edited' if earlier else 'Roadmap drafted')
        for row in conn.execute('SELECT goal_id, approved_at FROM goal_approvals'):
            add(row['goal_id'], row['approved_at'], 'Roadmap approved')
        for row in conn.execute('SELECT goal_id, number, title, added_at, retired_at, retired_reason FROM open_checks'):
            if row['title'] is not None:
                add(row['goal_id'], row['added_at'], f"Check {row['number']} added")
            add(row['goal_id'], row['retired_at'], f"Check {row['number']} retired", row['retired_reason'])
        return events

    def comment_text(self, goal_id: str, comment_id: str) -> str:
        """The text of one live comment on this goal."""
        with closing(self.connect()) as conn:
            row = conn.execute('SELECT text FROM directions WHERE id = ? AND goal_id = ? AND deleted = 0',
                               (comment_id, goal_id)).fetchone()
        if row is None:
            raise KeyError(comment_id)
        return row['text']

    def roadmap_feedback(self, goal_id: str, revision: int) -> list[dict]:
        """The discussion an agent drafting or revising this revision must address.

        Comments made on this revision come first, then those on earlier revisions, each most-liked first. A comment
        is never dropped because the ticket was edited after it was posted; `revision` says which version it read.
        """
        goal_id = checked_text(goal_id, 'Goal', 128)
        check_revision(revision)
        with closing(self.connect()) as conn:
            return self._roadmap_feedback(conn, goal_id, revision)

    @staticmethod
    def _roadmap_feedback(conn, goal_id: str, revision: int) -> list[dict]:
        rows = conn.execute('''
            SELECT d.id, COALESCE(d.feedback_kind, d.kind) AS kind, d.text, d.question_revision AS revision, (
                SELECT COUNT(*) FROM votes
                WHERE kind = 'direction' AND target_id = d.id AND value = 1
            ) AS likes
            FROM directions AS d
            WHERE d.goal_id = ? AND d.deleted = 0 AND d.reply_to IS NULL
                AND (d.question_revision IS NULL OR d.question_revision <= ?)
            ORDER BY COALESCE(d.question_revision = ?, 0) DESC, likes DESC, d.rowid LIMIT 12
        ''', (goal_id, revision, revision)).fetchall()
        return [dict(row) for row in rows]

    def question_activity(self) -> dict:
        """Latest public records for native questions; older boards can lack timestamps."""
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT r.goal_id, r.title, 'revision' AS kind, r.revision AS target,
                       r.saved_at AS recorded_at, NULL AS excerpt, 0 AS edited
                FROM goal_revisions r JOIN goals g ON g.id = r.goal_id
                WHERE COALESCE(g.source_id, '') = ''
                UNION ALL
                SELECT d.goal_id, g.title, 'comment', d.id,
                       COALESCE(d.edited_at, d.created_at), substr(d.text, 1, 180),
                       d.edited_at IS NOT NULL
                FROM directions d JOIN goals g ON g.id = d.goal_id
                WHERE d.deleted = 0 AND COALESCE(g.source_id, '') = ''
                ORDER BY recorded_at DESC, goal_id, kind, target DESC LIMIT 21
            """).fetchall()
        return {"records": [dict(row) for row in rows[:20]], "has_more": len(rows) > 20}

    def revisions(self, goal_id: str) -> list[dict]:
        """Return the saved prompt, roadmap, and queue state at each known revision, newest first."""
        goal_id = checked_text(goal_id, 'Goal', 128)
        with closing(self.connect()) as conn:
            rows = conn.execute('''
                SELECT saved.goal_id AS id, saved.*, goals.author_voter AS goal_author, approval.approver_login, approval.approved_at
                FROM goal_revisions AS saved JOIN goals ON goals.id = saved.goal_id
                LEFT JOIN goal_approvals AS approval
                    ON approval.goal_id = saved.goal_id AND approval.revision = saved.revision
                WHERE saved.goal_id = ? ORDER BY saved.revision DESC
            ''', (goal_id,)).fetchall()
        if not rows:
            raise KeyError(goal_id)
        return [
            {**dispatch_fields(row), 'goal_type': row['goal_type'], 'queued': bool(row['queued'] or row['approved_at']),
             'saved_at': row['saved_at'],
             'editor_login': row['editor_login'],
             'sample_editor': row['sample_editor'] if (
                 not row['source_id'] and sample_author(row['goal_author'], row['editor_login'])
                 and row['sample_editor'] and GITHUB_LOGIN.fullmatch(row['sample_editor'])
             ) else None,
             'approval': approval_details(row)}
            for row in rows
        ]

    @staticmethod
    def _save_revision(conn: sqlite3.Connection, goal_id: str, editor_login: str | None,
                       *, promoted_by: str | None = None) -> None:
        if promoted_by is not None and editor_login is not None:
            # Earlier queued revisions include the preserved state of preexisting queued goals.
            vote = conn.execute('''
                INSERT INTO votes (kind, target_id, voter, value, voted_at)
                SELECT 'goal', ?, ?, 1, ? WHERE NOT EXISTS (
                    SELECT 1 FROM goal_revisions WHERE goal_id = ? AND queued = 1
                )
                ON CONFLICT(kind, target_id, voter) DO UPDATE SET
                    voted_at = CASE WHEN votes.value = excluded.value THEN votes.voted_at ELSE excluded.voted_at END,
                    value = excluded.value
            ''', (goal_id, promoted_by, vote_time(), goal_id))
            if vote.rowcount:
                record_upvoter(conn, promoted_by, editor_login)
        saved_at = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        conn.execute(SNAPSHOT_GOAL_REVISION + ' WHERE id = ?', (saved_at, editor_login, goal_id))

    def dispatchable_goal(self, goal_id: str, revision: int | None = None, *, hosted=False,
                          require_revision=False) -> dict:
        """Return the current approved text for a queued goal, without board discussion."""
        goal_id = checked_text(goal_id, 'Goal', 128)
        check_revision(revision)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN')
            row = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
            if row is None:
                raise KeyError(goal_id)
            needs_approval = approval_required(row, hosted)
            if needs_approval and require_revision and revision is None:
                raise ValueError('Choose the approved goal revision before dispatching.')
            if not queued_for_dispatch(row, needs_approval):
                raise GoalConflict('This goal needs maintainer approval before dispatch.' if needs_approval
                                   else 'This goal is not queued for agents.')
            if revision is not None and row['revision'] != revision:
                raise GoalConflict('This goal changed. Load the latest revision before copying.')
            fields = self._reviewed_goal(conn, row) if needs_approval else dispatch_fields(row)
            return {**fields, 'approval': approval_details(row) if needs_approval else None,
                    **self._open_problem_fields(conn, row)}

    def open_problem_ids(self) -> set[str]:
        with closing(self.connect()) as conn:
            return {row['id'] for row in conn.execute("SELECT id FROM goals WHERE goal_type = 'open-problems'")}

    def goal_type(self, goal_id: str) -> str | None:
        with closing(self.connect()) as conn:
            row = conn.execute('SELECT goal_type FROM goals WHERE id = ?', (goal_id,)).fetchone()
        return row['goal_type'] if row else None

    @staticmethod
    def _open_problem_fields(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
        """An open problem's checks are its live slots, not the fixed list in its roadmap."""
        if row['goal_type'] != 'open-problems' or not native_goal(row):
            return {'goal_type': row['goal_type']}
        return {'goal_type': row['goal_type'],
                'checks': live_checks(conn, row['id'], row['revision'], row['roadmap'])}

    @staticmethod
    def _revision_fields(conn: sqlite3.Connection, goal_id: str, revision: int) -> dict | None:
        saved = conn.execute('''
            SELECT goal_id AS id, * FROM goal_revisions WHERE goal_id = ? AND revision = ?
        ''', (goal_id, revision)).fetchone()
        return dispatch_fields(saved) if saved is not None else None

    def saved_revision(self, goal_id: str, revision: int) -> dict | None:
        check_revision(revision)
        with closing(self.connect()) as conn:
            return self._revision_fields(conn, goal_id, revision)

    @staticmethod
    def _reviewed_goal(conn: sqlite3.Connection, current: sqlite3.Row) -> dict:
        saved = Board._revision_fields(conn, current['id'], current['revision'])
        if saved is None or saved != dispatch_fields(current):
            raise GoalConflict('The goal no longer matches its saved revision.')
        return saved

    def vote(self, voter: str, kind: str, id: str, voted: int | bool, *, voter_login: str | None = None) -> dict:
        voter = checked_text(voter, 'Voter', 128)
        id = checked_text(id, 'Vote target', 128)
        if kind == 'direction' and (type(voted) not in (int, bool) or voted not in (0, 1)):
            raise ValueError('Choose whether to like this comment.')
        if kind == 'roadmap' and (type(voted) not in (int, bool) or voted not in (0, 1)):
            raise ValueError('Choose whether to endorse this roadmap.')
        if kind not in ('goal', 'direction', 'roadmap') or type(voted) not in (int, bool) or voted not in (-1, 0, 1):
            raise ValueError('Choose an upvote, downvote, or no vote for a goal or comment.')
        value = int(voted)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if kind == 'goal':
                target = conn.execute('SELECT 1 FROM goals WHERE id = ?', (id,)).fetchone()
            elif kind == 'roadmap':
                # An endorsement is for one saved roadmap: "<goal id>@<revision>". An edit starts the count again.
                goal_id, _, revision = id.rpartition('@')
                target = conn.execute("SELECT 1 FROM goals WHERE id = ? AND CAST(revision AS TEXT) = ? AND TRIM(roadmap) != ''",
                                      (goal_id, revision)).fetchone()
                if target is None:
                    if conn.execute('SELECT 1 FROM goals WHERE id = ?', (goal_id,)).fetchone() is None:
                        raise KeyError(id)
                    raise GoalConflict('This roadmap has changed. Load the current draft before endorsing it.')
                if value:
                    conn.execute('INSERT OR IGNORE INTO roadmap_endorsements (target_id, voter, voted_at) VALUES (?, ?, ?)',
                                 (id, voter, vote_time()))
                else:
                    conn.execute('DELETE FROM roadmap_endorsements WHERE target_id = ? AND voter = ?', (id, voter))
                total = conn.execute('SELECT COUNT(*) FROM roadmap_endorsements WHERE target_id = ?', (id,)).fetchone()[0]
                return {'id': id, 'votes': total, 'vote': value, 'voted': value == 1,
                        'endorsements': total, 'endorsed': value == 1}
            else:
                target = conn.execute('SELECT 1 FROM directions WHERE id = ? AND deleted = 0', (id,)).fetchone()
            if target is None:
                raise KeyError(id)
            if value:
                conn.execute('''
                    INSERT INTO votes (kind, target_id, voter, value, voted_at) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(kind, target_id, voter) DO UPDATE SET
                        voted_at = CASE WHEN votes.value = excluded.value THEN votes.voted_at ELSE excluded.voted_at END,
                        value = excluded.value
                ''', (kind, id, voter, value, vote_time()))
                if kind == 'goal' and value == 1:
                    record_upvoter(conn, voter, voter_login)
            else:
                conn.execute('DELETE FROM votes WHERE kind = ? AND target_id = ? AND voter = ?', (kind, id, voter))
            total = conn.execute('''
                SELECT COALESCE(SUM(value), 0) FROM votes
                WHERE kind = ? AND target_id = ? AND (kind = 'goal' OR value = 1)
            ''', (kind, id)).fetchone()[0]
        result = {'id': id, 'votes': total, 'vote': value, 'voted': value == 1}
        if kind == 'direction':
            result.update(likes=total, liked=value == 1)
        return result

    @staticmethod
    def _source_goal(conn: sqlite3.Connection, source_id: str) -> sqlite3.Row | None:
        return conn.execute('SELECT id FROM goals WHERE source_id = ? ORDER BY rowid LIMIT 1', (source_id,)).fetchone()

    def propose(self, voter: str, title: str, category: str, description: str, evidence: str,
                *, issue: tuple[int, str, str] | None = None, source: tuple[str, str, str] | None = None,
                queued: bool = False, author_login: str | None = None, source_workspace: bool = False,
                roadmap: str = '', goal_type: str | None = None, reference=None, hosted=False, is_maintainer=False) -> str:
        voter = checked_text(voter, 'Voter', 128)
        goal_id = f'goal-{uuid4().hex}'
        fields = goal_fields(title, category, description, evidence, source_backed=issue is not None or source is not None)
        roadmap = checked_text(roadmap, 'Roadmap', MAX_ROADMAP_CHARS, optional=True)
        if goal_type is not None and goal_type not in NATIVE_GOAL_TYPES:
            raise ValueError('Choose a valid goal type.')
        check_queued(queued)
        if queued:
            if hosted and issue is None and source is None:
                raise PermissionError('A maintainer must approve the saved goal before queuing it.')
            check_ready(fields[2], fields[3])
        issue_number, source_label, source_url = issue if issue is not None else (None, None, None)
        if issue is None and source is None and (reference := checked_reference(reference)):
            source_label, source_url = REFERENCE_LABEL, reference
        source_id = f'issue-{issue_number}' if issue_number is not None else None
        if source is not None:
            task_id, source_label, source_url = source
            task_id = checked_text(task_id, 'Task source', 512)
            if source_id is not None and source_id != task_id:
                raise ValueError('The issue and task source must identify the same Physlib issue.')
            source_id = task_id
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            existing = self._source_goal(conn, source_id) if source_id is not None else None
            if source_id is None and not is_maintainer:   # maintainers are not limited
                check_posting_rate(conn, voter, proposal=True)
            if source_workspace:
                if source_id is None or queued or author_login is not None:
                    raise ValueError('An official task workspace starts from an unqueued source.')
                if existing is not None:
                    return existing['id']
            conn.execute('''
                INSERT INTO goals (id, title, category, description, evidence, roadmap, author_voter,
                                   issue_number, source_id, source_label, source_url, queued, author_login, source_workspace, goal_type)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (goal_id, *fields, roadmap, voter, issue_number, source_id, source_label,
                  source_url, queued, author_login, source_workspace, goal_type))
            if source_id is not None and existing is None:
                conn.execute('''
                    INSERT INTO votes (kind, target_id, voter, value)
                    SELECT 'goal', ?, voter, value FROM source_votes WHERE source_id = ?
                ''', (goal_id, source_id))
                conn.execute('DELETE FROM source_votes WHERE source_id = ?', (source_id,))
            self._save_revision(conn, goal_id, author_login, promoted_by=voter if queued else None)
        return goal_id

    @staticmethod
    def _check_current_revision(row: sqlite3.Row, revision: int | None) -> None:
        if revision is not None and row['revision'] != revision:
            raise GoalConflict('This goal changed. Load the latest revision before saving.')

    def edit_proposal(self, voter: str, goal_id: str, revision: int, title: str, description: str,
                      *, editor_login: str | None = None, hosted: bool = False,
                      category=UNCHANGED, goal_type=UNCHANGED, reference=UNCHANGED) -> None:
        voter = checked_text(voter, 'Voter', 128)
        goal_id = checked_text(goal_id, 'Goal', 128)
        check_revision(revision)
        if revision is None:
            raise ValueError('Choose the proposal revision to edit.')
        title = checked_text(title, 'Goal title', 160)
        description = checked_text(description, 'Proposal', MAX_PROMPT_CHARS)
        if category is not UNCHANGED:
            category = checked_text(category, 'Category', 64)
        if goal_type is not UNCHANGED and goal_type is not None and goal_type not in NATIVE_GOAL_TYPES:
            raise ValueError('Choose a valid goal type.')
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            current = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
            if current is None:
                raise KeyError(goal_id)
            if not can_edit_proposal(current, voter, hosted=hosted):
                raise PermissionError('Only the proposer can edit the proposal.')
            self._check_current_revision(current, revision)
            if not can_draft_proposal(current):
                raise GoalConflict('This ticket can only be edited during Proposal.')
            self._reviewed_goal(conn, current)
            next_category = current['category'] if category is UNCHANGED else category
            next_type = current['goal_type'] if goal_type is UNCHANGED else goal_type
            link = current['source_url'] if reference is UNCHANGED else checked_reference(reference)
            fields = (title, description, next_category, next_type, link)
            previous = (current['title'], current['description'], current['category'], current['goal_type'],
                        current['source_url'])
            if fields != previous:
                conn.execute('''
                    UPDATE goals SET title = ?, description = ?, category = ?, goal_type = ?, source_url = ?,
                                     source_label = ?, revision = revision + 1 WHERE id = ?
                ''', (*fields, REFERENCE_LABEL if link else None, goal_id))
                self._save_revision(conn, goal_id, editor_login)

    @staticmethod
    def _proposal_before_draft(conn, current):
        if (not native_goal(current) or current['status'] != 'proposed' or current['queued']
                or current['approved_at'] is not None or not current['roadmap'].strip()):
            return None
        return conn.execute('''
            SELECT description, evidence, roadmap FROM goal_revisions
            WHERE goal_id = ? AND revision < ? AND queued = 0 AND review_submitted_at IS NULL
                AND trim(roadmap, char(9, 10, 13, 32)) = ''
            ORDER BY revision DESC LIMIT 1
        ''', (current['id'], current['revision'])).fetchone()

    def return_to_proposal(self, voter: str, goal_id: str, revision: int, *,
                           editor_login: str | None = None, hosted: bool = False) -> None:
        goal_id = checked_text(goal_id, 'Goal', 128)
        check_revision(revision)
        if revision is None:
            raise ValueError('Choose the current draft revision.')
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            current = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
            if current is None:
                raise KeyError(goal_id)
            if not can_edit_proposal(current, voter, hosted=hosted):
                raise PermissionError('Only the proposer can return this draft to Proposal.')
            self._check_current_revision(current, revision)
            proposal = self._proposal_before_draft(conn, current)
            if proposal is None:
                raise GoalConflict('Only an unapproved draft can return to Proposal.')
            conn.execute('''
                UPDATE goals SET description = ?, evidence = ?, roadmap = ?, revision = revision + 1 WHERE id = ?
            ''', (proposal['description'], proposal['evidence'], proposal['roadmap'], goal_id))
            self._save_revision(conn, goal_id, editor_login)

    @classmethod
    def _draftable_proposal(cls, conn, goal_id: str, revision: int) -> dict:
        current = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
        if current is None:
            raise KeyError(goal_id)
        cls._check_current_revision(current, revision)
        if not can_draft_proposal(current):
            raise GoalConflict('This ticket is no longer open for its first draft.')
        return cls._reviewed_goal(conn, current)

    @staticmethod
    def _require_unclaimed_draft(conn, goal_id: str, revision: int, now: float) -> None:
        if conn.execute('''
            SELECT 1 FROM goal_draft_tickets
            WHERE goal_id = ? AND revision = ? AND brief IS NOT NULL AND submitted_revision IS NULL AND expires_at > ?
        ''', (goal_id, revision, now)).fetchone():
            raise GoalConflict('An agent is already drafting this proposal revision.')

    @staticmethod
    def _require_draft_support(conn, goal_id: str) -> None:
        upvotes, = conn.execute('''
            SELECT COUNT(*) FROM votes WHERE kind = 'goal' AND target_id = ? AND value = 1
        ''', (goal_id,)).fetchone()
        if upvotes < DRAFT_UPVOTES_REQUIRED:
            raise GoalConflict(f'A proposal needs at least {DRAFT_UPVOTES_REQUIRED} upvotes before an agent can draft it.')

    @classmethod
    def _save_first_draft(cls, conn, goal, description, roadmap, editor_login) -> None:
        evidence = goal['evidence']
        if not evidence.strip():
            evidence = roadmap_acceptance_criteria(roadmap)
            if not 0 < len(evidence) <= MAX_EVIDENCE_CHARS:
                raise ValueError('Add one top-level # Acceptance criteria section with up to '
                                 f'{MAX_EVIDENCE_CHARS:,} characters of criteria before saving the draft.')
        conn.execute('''
            UPDATE goals SET description = ?, roadmap = ?, evidence = ?, revision = revision + 1 WHERE id = ?
        ''', (description, roadmap, evidence, goal['id']))
        cls._save_revision(conn, goal['id'], editor_login)

    def invite_draft(self, goal_id: str, revision: int, *, volunteer_login: str | None = None) -> dict:
        goal_id = checked_text(goal_id, 'Goal', 128)
        check_revision(revision)
        if revision is None:
            raise ValueError('Choose the proposal revision to draft.')
        code = 'oracle_pair_' + secrets.token_urlsafe(24)
        code_hash = sha256(code.encode('ascii')).hexdigest()
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            expires = now + DRAFT_INVITE_SECONDS
            self._draftable_proposal(conn, goal_id, revision)
            self._require_unclaimed_draft(conn, goal_id, revision, now)
            self._require_draft_support(conn, goal_id)
            conn.execute('DELETE FROM goal_draft_tickets WHERE expires_at <= ?', (now,))
            conn.execute('''
                INSERT INTO goal_draft_tickets (code_hash, goal_id, revision, volunteer_login, expires_at)
                VALUES (?, ?, ?, ?, ?)
            ''', (code_hash, goal_id, revision, volunteer_login, expires))
        return {'pairing_code': code, 'expires_at': draft_expiry(expires)}

    @staticmethod
    def _draft_receipt(goal_id, revision, folder, roadmap) -> dict:
        # Echo what Arena parsed, so the agent can confirm the checkpoints it meant.
        return {'goal_id': goal_id, 'revision': revision, 'status': 'draft', 'folder': folder,
                'checkpoints': [{key: step[key] for key in ('checkpoint', 'title', 'depends_on')}
                                for step in roadmap_checkpoints(roadmap)]}

    def draft_agent(self, token: str, payload: dict, *, build_brief) -> dict:
        if not isinstance(token, str) or not DRAFT_PAIRING_CODE.fullmatch(token):
            raise DraftTicketError('A valid Arena draft ticket is required.', 401)
        action = payload.get('action')
        if action == 'claim' and payload.keys() == {'action'}:
            submission_hash = None
        elif action == 'submit' and payload.keys() == {'action', 'description', 'roadmap', 'folder'}:
            folder = payload['folder']
            if not isinstance(folder, str) or folder not in PHYSLIB_FOLDERS:
                raise ValueError('Choose the Physlib folder this work belongs in: ' + ', '.join(sorted(PHYSLIB_FOLDERS)) + '.')
            description = checked_text(payload['description'], 'Prompt', MAX_PROMPT_CHARS)
            roadmap = checked_text(payload['roadmap'], 'Roadmap', MAX_ROADMAP_CHARS)
            if ARENA_CREDENTIAL.search(unquote(description)) or ARENA_CREDENTIAL.search(unquote(roadmap)):
                raise ValueError('Remove Arena credentials before publishing the draft.')
            submission_hash = sha256(json.dumps((description, roadmap, folder)).encode('ascii')).hexdigest()
        else:
            raise ValueError('Send a claim, or submit the prompt, roadmap and Physlib folder from a claimed draft ticket.')
        code_hash = sha256(token.encode('ascii')).hexdigest()
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            ticket = conn.execute('SELECT * FROM goal_draft_tickets WHERE code_hash = ?', (code_hash,)).fetchone()
            if ticket is None:
                raise DraftTicketError('This Arena draft ticket is invalid.', 401)
            if ticket['expires_at'] <= now:
                raise DraftTicketError('This Arena draft ticket has expired. Ask for a new handoff.', 410)
            goal_id, revision = ticket['goal_id'], ticket['revision']
            if ticket['submitted_revision'] is not None:
                if submission_hash == ticket['submission_hash']:
                    return self._draft_receipt(goal_id, ticket['submitted_revision'], folder, roadmap)
                raise GoalConflict('This Arena draft ticket has already been submitted.')
            goal = self._draftable_proposal(conn, goal_id, revision)
            brief, expires = ticket['brief'], ticket['expires_at']
            if action == 'claim':
                if brief is None:
                    self._require_unclaimed_draft(conn, goal_id, revision, now)
                    self._require_draft_support(conn, goal_id)
                    brief = build_brief(goal, self._roadmap_feedback(conn, goal_id, revision))
                    expires = now + DRAFT_CLAIM_SECONDS
                    conn.execute('UPDATE goal_draft_tickets SET brief = ?, expires_at = ? WHERE code_hash = ?',
                                 (brief, expires, code_hash))
                return {'goal_id': goal_id, 'revision': revision, 'brief': brief, 'expires_at': draft_expiry(expires)}
            if brief is None:
                raise GoalConflict('Claim this proposal draft before submitting it.')
            goal_type = conn.execute('SELECT goal_type FROM goals WHERE id = ?', (goal_id,)).fetchone()['goal_type']
            problems = draft_problems(description, roadmap, goal_type)
            if problems:
                raise ValueError('The draft was not saved. ' + ' '.join(problems))
            self._save_first_draft(conn, goal, description, roadmap, ticket['volunteer_login'])
            conn.execute('UPDATE goals SET folder = ? WHERE id = ?', (folder, goal_id))
            conn.execute('UPDATE goal_draft_tickets SET submitted_revision = ?, submission_hash = ? WHERE code_hash = ?',
                         (revision + 1, submission_hash, code_hash))
            return self._draft_receipt(goal_id, revision + 1, folder, roadmap)

    def edit_goal(self, voter: str, goal_id: str, title: str, category: str, description: str, evidence: str,
                  *, queued: bool | None = None, revision: int | None = None, goal_locked=None,
                  editor_login: str | None = None, roadmap: str | None = None, hosted=False, source_backed_only=False,
                  is_maintainer=False) -> None:
        voter = checked_text(voter, 'Voter', 128)
        goal_id = checked_text(goal_id, 'Goal', 128)
        if roadmap is not None:
            roadmap = checked_text(roadmap, 'Roadmap', MAX_ROADMAP_CHARS, optional=True)
        check_revision(revision)
        if queued is not None:
            check_queued(queued)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            current = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
            if current is None:
                raise KeyError(goal_id)
            editing_draft = source_backed_only and native_goal(current)
            moderating = False
            if editing_draft:
                # The proposer or a maintainer may correct a draft until a maintainer approves it.
                moderating = (is_maintainer and approval_required(current, hosted) and unapproved_native_draft(current)
                              and not can_edit_native_draft(current, voter, hosted=hosted))
                locked = goal_locked is not None and goal_locked(goal_id, current['revision'])
                if locked:
                    raise GoalConflict('An agent is working on this draft.')
                if moderating:
                    pass
                elif not unapproved_native_draft(current):
                    raise GoalConflict('This prompt and roadmap can only be edited before a maintainer approves the draft.')
                elif not can_edit_native_draft(current, voter, hosted=hosted):
                    raise PermissionError('Only the proposer or a maintainer can edit this draft.')
                if queued or title != current['title'] or category != current['category']:
                    raise ValueError('Edit the prompt, answer criteria, and roadmap here.')
                if roadmap == '':
                    raise ValueError('Enter a roadmap for this draft.')
                if roadmap is not None and roadmap_checkpoints(current['roadmap']) and not roadmap_checkpoints(roadmap):
                    raise ValueError("Keep the numbered steps under '# Steps': 1, 2, 3 in order, each at the start of a line.")
            fields = goal_fields(title, category, description, evidence, source_backed=bool(current['source_id']))
            needs_approval = approval_required(current, hosted)
            is_queued = queued_for_dispatch(current, needs_approval)
            next_queued = is_queued if queued is None else queued
            owns_goal = editing_draft or current['author_voter'] == voter
            if not owns_goal:
                if not (is_queued or current['source_workspace']) or goal_locked is None:
                    raise PermissionError('Only the author can edit this draft.')
                if next_queued != is_queued:
                    raise PermissionError('Only the author can pause or queue this goal.')
            if (not owns_goal or (needs_approval and is_queued)) and goal_locked is not None and not moderating:
                if goal_locked(goal_id, current['revision']):
                    raise GoalConflict('An agent is working on this goal.')
            if (editing_draft or needs_approval or is_queued or current['source_workspace']) and revision is None:
                raise ValueError('Choose the current goal revision before saving.')
            self._check_current_revision(current, revision)
            if needs_approval and next_queued and not is_queued:
                raise PermissionError('A maintainer must approve the saved goal before queuing it.')
            if is_queued and not next_queued:
                if needs_approval:
                    raise GoalConflict('The queue status changed. Load the current revision before saving.')
                raise ValueError('Use Pause to remove this goal from the queue.')
            if next_queued and not needs_approval:
                check_ready(fields[2], fields[3])
            previous_fields = (current['title'], current['category'], current['description'], current['evidence'])
            next_roadmap = current['roadmap'] if roadmap is None else roadmap
            if fields != previous_fields or next_roadmap != current['roadmap'] or next_queued != is_queued:
                if needs_approval:
                    next_queued = False
                conn.execute('''
                    UPDATE goals SET title = ?, category = ?, description = ?, evidence = ?, roadmap = ?,
                        queued = ?, revision = revision + 1
                    WHERE id = ?
                ''', (*fields, next_roadmap, next_queued, goal_id))
                promoter = voter if next_queued and not is_queued else None
                self._save_revision(conn, goal_id, editor_login, promoted_by=promoter)

    def set_goal_queued(self, voter: str, goal_id: str, queued: bool, *, revision: int | None = None,
                        editor_login: str | None = None, hosted=False, maintainer_id: str | None = None,
                        goal_locked=None) -> None:
        voter = checked_text(voter, 'Voter', 128)
        goal_id = checked_text(goal_id, 'Goal', 128)
        check_queued(queued)
        check_revision(revision)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            current = conn.execute(CURRENT_GOAL, (goal_id,)).fetchone()
            if current is None:
                raise KeyError(goal_id)
            needs_approval = approval_required(current, hosted)
            owns_goal = current['author_voter'] == voter
            if needs_approval:
                if queued and (maintainer_id is None or owns_goal):
                    raise PermissionError('A maintainer other than the author must approve this goal.')
                if not queued and not owns_goal and maintainer_id is None:
                    raise PermissionError('Only the author or a maintainer can pause this goal.')
                if revision is None:
                    raise ValueError('Choose the current goal revision before changing the queue.')
            elif not owns_goal:
                raise PermissionError('Only the author can pause or queue this goal.')
            self._check_current_revision(current, revision)
            is_queued = queued_for_dispatch(current, needs_approval)
            if queued:
                check_ready(current['description'], current['evidence'])
            if queued == is_queued:
                return
            if needs_approval and queued:
                self._reviewed_goal(conn, current)
                conn.execute('''
                    INSERT INTO goal_approvals (goal_id, revision, approver_github_id, approver_login, approved_at)
                    VALUES (?, ?, ?, ?, ?)
                ''', (goal_id, revision, maintainer_id, editor_login,
                      datetime.now(timezone.utc).isoformat(timespec='milliseconds')))
                conn.execute('UPDATE goals SET queued = 1 WHERE id = ?', (goal_id,))
                return
            if needs_approval and goal_locked is not None and goal_locked(goal_id, current['revision']):
                raise GoalConflict('An agent is working on this goal.')
            conn.execute('UPDATE goals SET queued = ?, revision = revision + 1 WHERE id = ?', (queued, goal_id))
            self._save_revision(conn, goal_id, editor_login, promoted_by=voter if queued else None)

    def add_direction(self, voter: str, goal_id: str, text: str, *, author_login: str | None = None,
                      question_revision: int | None = None, kind: str = 'discussion', reply_to: str | None = None, is_maintainer: bool = False) -> str:
        check_revision(question_revision)
        if kind not in (*DIRECTION_KINDS, *FEEDBACK_KINDS):
            raise ValueError('Choose a valid comment type.')
        feedback_kind = kind if kind in FEEDBACK_KINDS else None
        if feedback_kind and question_revision is None:
            raise ValueError('Choose the ticket revision this feedback addresses.')
        voter = checked_text(voter, 'Voter', 128)
        goal_id = checked_text(goal_id, 'Goal', 128)
        text = checked_text(text, 'Comment', 1000)
        if reply_to is not None:
            reply_to = checked_text(reply_to, 'Parent comment', 128)
        direction_id = f'direction-{uuid4().hex}'
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if reply_to is not None and not conn.execute(
                'SELECT 1 FROM directions WHERE id = ? AND goal_id = ? AND deleted = 0', (reply_to, goal_id)
            ).fetchone():
                raise ValueError('That comment is unavailable on this ticket.')
            if conn.execute('SELECT 1 FROM goals WHERE id = ?', (goal_id,)).fetchone() is None:
                raise KeyError(goal_id)
            if not is_maintainer:   # maintainers are not limited
                check_posting_rate(conn, voter, proposal=False)
            if question_revision is not None and not conn.execute(
                'SELECT 1 FROM goal_revisions WHERE goal_id = ? AND revision = ?', (goal_id, question_revision)
            ).fetchone():
                raise ValueError('That question revision is unavailable.')
            conn.execute('''
                INSERT INTO directions (id, goal_id, text, author_voter, author_login, created_at,
                                        question_revision, kind, feedback_kind, reply_to)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (direction_id, goal_id, text, voter, author_login,
                  datetime.now(timezone.utc).isoformat(), question_revision,
                  'discussion' if feedback_kind else kind, feedback_kind, reply_to))
        return direction_id

    def edit_direction(self, voter: str, direction_id: str, text: str) -> None:
        voter = checked_text(voter, 'Voter', 128)
        direction_id = checked_text(direction_id, 'Comment', 128)
        text = checked_text(text, 'Comment', 1000)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            # Likes were given to the old words. A rewritten comment starts again, so it can't inherit a place at
            # the top of an agent's brief.
            conn.execute('''
                DELETE FROM votes WHERE kind = 'direction' AND target_id = ?
                    AND EXISTS (SELECT 1 FROM directions WHERE id = ? AND author_voter = ? AND text != ?)
            ''', (direction_id, direction_id, voter, text))
            result = conn.execute('''
                UPDATE directions
                SET edited_at = CASE WHEN text != ? THEN ? ELSE edited_at END, text = ?
                WHERE id = ? AND author_voter = ?
            ''', (text, datetime.now(timezone.utc).isoformat(), text, direction_id, voter))
            if not result.rowcount:
                if conn.execute('SELECT 1 FROM directions WHERE id = ? AND deleted = 0', (direction_id,)).fetchone() is None:
                    raise KeyError(direction_id)
                raise PermissionError('Only the author can edit this comment.')

    def delete_direction(self, voter: str, direction_id: str) -> None:
        voter = checked_text(voter, 'Voter', 128)
        direction_id = checked_text(direction_id, 'Comment', 128)
        with closing(self.connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            result = conn.execute('''
                UPDATE directions SET deleted = 1, text = '', author_voter = NULL, author_login = NULL,
                                      edited_at = NULL, created_at = NULL
                WHERE id = ? AND author_voter = ?
            ''', (direction_id, voter))
            if not result.rowcount:
                if conn.execute('SELECT 1 FROM directions WHERE id = ? AND deleted = 0', (direction_id,)).fetchone() is None:
                    raise KeyError(direction_id)
                raise PermissionError('Only the author can delete this comment.')
            conn.execute("DELETE FROM votes WHERE kind = 'direction' AND target_id = ?", (direction_id,))
            # Keep the thread's shape until its last reply is gone.
            current = direction_id
            while current is not None:
                leaf = conn.execute('''
                    SELECT reply_to FROM directions WHERE id = ? AND deleted = 1
                        AND NOT EXISTS (SELECT 1 FROM directions WHERE reply_to = ?)
                ''', (current, current)).fetchone()
                if leaf is None:
                    break
                conn.execute('DELETE FROM directions WHERE id = ?', (current,))
                current = leaf['reply_to']
