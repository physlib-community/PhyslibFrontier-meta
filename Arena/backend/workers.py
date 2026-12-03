"""Track progress reports from agents paired to Arena goals.

Owns the workers database: pairing codes, claims (`oracle_workers`), their report history, claim retry
receipts, maintainer decisions on results, and community votes on evidence. It enforces one active
claim per checkpoint, prerequisite checkpoints, claim expiry, and that a reviewer is not the claimant.

It must not know about ticket text, approval or the queue (board.py), HTTP, or the Core server. The
runtime passes in the brief to store with a pairing and a `validate_task` callback that checks the
ticket revision is still dispatchable.
"""

from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import unquote, urlsplit

from github_auth import LOGIN as GITHUB_LOGIN


PAIRING_SECONDS = 10 * 60
ONLINE_SECONDS = 5 * 60
EVENT_LIMIT = 24
STATUSES = ('online', 'working', 'evidence-ready', 'blocked', 'done')
ACTIVE_STATUSES = ('online', 'working', 'blocked')
REPORT_FIELDS = ('name', 'status', 'summary', 'evidence_url')
UPDATE_FIELDS = (*REPORT_FIELDS, 'completed_steps')
GOAL_ID = re.compile(r'[a-zA-Z0-9_-]{1,128}')
TOKEN = re.compile(r'oracle_(pair|pick|worker)_[A-Za-z0-9_-]{32}')
RETRY_KEY = re.compile(r'oracle_retry_[A-Za-z0-9_-]{43}')
PUBLIC_HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})')
PRIVATE_SUFFIXES = ('.localhost', '.local', '.lan', '.internal', '.home', '.test', '.invalid', '.example', '.onion', '.arpa')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS worker_pairings (
    code_hash TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL,
    expires_at REAL NOT NULL,
    owner TEXT,
    owner_github TEXT,
    claimant_id TEXT,
    revision INTEGER,
    brief TEXT,
    approved_at TEXT,
    checkpoint INTEGER
);
CREATE INDEX IF NOT EXISTS worker_pairings_by_expiry ON worker_pairings(expires_at);
CREATE TABLE IF NOT EXISTS oracle_workers (
    id TEXT PRIMARY KEY,
    token_hash TEXT UNIQUE NOT NULL,
    goal_id TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    evidence_url TEXT,
    claimed_at REAL,
    updated_at REAL NOT NULL,
    owner TEXT,
    owner_github TEXT,
    claimant_id TEXT,
    revision INTEGER,
    completed_steps INTEGER,
    total_steps INTEGER,
    checkpoint INTEGER
);
CREATE INDEX IF NOT EXISTS oracle_workers_by_goal_updated ON oracle_workers(goal_id, updated_at);
CREATE TABLE IF NOT EXISTS worker_claim_retries (
    code_hash TEXT PRIMARY KEY,
    expires_at REAL NOT NULL,
    worker_id TEXT NOT NULL REFERENCES oracle_workers(id),
    approved_at TEXT,
    request_hash TEXT NOT NULL,
    response TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS worker_claim_retries_by_expiry ON worker_claim_retries(expires_at);
CREATE TABLE IF NOT EXISTS worker_updates (
    worker_id TEXT NOT NULL REFERENCES oracle_workers(id),
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    evidence_url TEXT,
    recorded_at REAL NOT NULL,
    completed_steps INTEGER
);
CREATE INDEX IF NOT EXISTS worker_updates_by_worker ON worker_updates(worker_id);
CREATE TABLE IF NOT EXISTS worker_reviews (
    id INTEGER PRIMARY KEY,
    worker_id TEXT NOT NULL REFERENCES oracle_workers(id),
    previous_review_id INTEGER REFERENCES worker_reviews(id),
    decision TEXT NOT NULL CHECK (decision IN ('accept', 'request-changes', 'reopen')),
    reason TEXT NOT NULL,
    reviewer_id TEXT NOT NULL,
    reviewer_login TEXT NOT NULL,
    reviewed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS worker_reviews_by_attempt ON worker_reviews(worker_id, id);
CREATE TABLE IF NOT EXISTS worker_evidence_votes (
    worker_id TEXT NOT NULL REFERENCES oracle_workers(id),
    voter_id TEXT NOT NULL,
    value INTEGER NOT NULL CHECK (value IN (-1, 1)),
    PRIMARY KEY (worker_id, voter_id)
);
'''


class WorkerError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _timestamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _secret(kind: str) -> str:
    return f'oracle_{kind}_{secrets.token_urlsafe(24)}'


def _digest(secret: str) -> str:
    return sha256(secret.encode('ascii')).hexdigest()


def _retry_credential(token: str, retry_key: str) -> str:
    # Both secrets are needed to reproduce this token. Only digests are persisted.
    proof = hmac.digest(retry_key.encode('ascii'), b'arena worker claim:' + token.encode('ascii'), 'sha256')
    return 'oracle_worker_' + urlsafe_b64encode(proof[:24]).decode('ascii')


def _text(value: object, label: str, limit: int, *, required: bool = False) -> str:
    if not isinstance(value, str):
        raise WorkerError(f'{label} must be text.')
    value = value.strip()
    if required and not value:
        raise WorkerError(f'Enter a {label.lower()}.')
    if len(value) > limit:
        raise WorkerError(f'{label} must be {limit} characters or fewer.')
    if any(ord(char) < 32 or ord(char) == 127 or 0xd800 <= ord(char) <= 0xdfff for char in value):
        raise WorkerError(f'{label} contains unsupported characters.')
    decoded = unquote(value)
    if TOKEN.search(decoded) or RETRY_KEY.search(decoded):
        raise WorkerError(f'{label} must not contain a worker credential.')
    return value


def _evidence_url(value: object) -> str | None:
    if value is None:
        return None
    value = _text(value, 'Evidence URL', 1500)
    if not value:
        return None
    error = 'Enter a public HTTPS evidence URL.'
    try:
        url = urlsplit(value)
        host = url.hostname or ''
        valid = (
            url.scheme == 'https' and not url.username and not url.password and '@' not in url.netloc
            and url.port in (None, 443) and len(host) <= 253 and PUBLIC_HOST.fullmatch(host)
            and not host.endswith(PRIVATE_SUFFIXES) and '\\' not in value
            and not any(char.isspace() for char in value)
        )
    except ValueError:
        raise WorkerError(error) from None
    if not valid:
        raise WorkerError(error)
    return value


def _owner(value: object) -> str | None:
    return None if value is None else _text(value, 'Human name', 80) or None


def _check_fields(payload: dict, *, pairing: bool) -> dict:
    fields = (*REPORT_FIELDS, 'owner') if pairing else UPDATE_FIELDS
    if not isinstance(payload, dict) or any(field not in fields for field in payload):
        raise WorkerError('Send valid report fields. Supply a human name only when pairing and completed steps only after claiming.')
    changes = {}
    if 'name' in payload:
        changes['name'] = _text(payload['name'], 'Worker name', 80, required=True)
    if 'status' in payload:
        if payload['status'] not in STATUSES:
            raise WorkerError(f'Choose a status from {", ".join(STATUSES)}.')
        changes['status'] = payload['status']
    if 'summary' in payload:
        changes['summary'] = _text(payload['summary'], 'Summary', 800)
    if 'evidence_url' in payload:
        changes['evidence_url'] = _evidence_url(payload['evidence_url'])
    if 'owner' in payload:
        changes['owner'] = _owner(payload['owner'])
    if 'completed_steps' in payload:
        count = payload['completed_steps']
        if type(count) is not int or count < 0:
            raise WorkerError('Completed steps must be a nonnegative integer.')
        changes['completed_steps'] = count
    return changes


def _public(worker: sqlite3.Row, now: float) -> dict:
    status = worker['status']
    active = status != 'done' if worker['revision'] is None else status in ACTIVE_STATUSES
    archived = worker['token_hash'] == f"arena-example:archived:{worker['goal_id']}:{worker['revision']}"
    claimed_at = worker['claimed_at']
    return {
        'id': worker['id'],
        'goal_id': worker['goal_id'],
        'owner': worker['owner'],
        'owner_github': worker['owner_github'],
        # Only the preview seeder can write this marker. Real worker token digests are hexadecimal.
        'sample_owner': worker['owner'] if worker['token_hash'].startswith('arena-example:') else None,
        'sample_run_in_progress': archived,
        'revision': worker['revision'],
        'checkpoint': worker['checkpoint'],
        **{field: worker[field] for field in UPDATE_FIELDS},
        'total_steps': worker['total_steps'],
        'claimed_at': _timestamp(claimed_at) if claimed_at is not None else None,
        'updated_at': _timestamp(worker['updated_at']),
        'online': active and not archived and worker['updated_at'] > now - ONLINE_SECONDS,
        # A claim lapses this long after the agent's last report.
        'claim_expires_at': (_timestamp(worker['updated_at'] + ONLINE_SECONDS)
                             if active and not archived and worker['revision'] is not None else None),
    }


def _votable_evidence(worker: sqlite3.Row) -> bool:
    return (worker['status'] == 'evidence-ready' and worker['revision'] is not None
            and not worker['token_hash'].startswith('arena-example:'))


def checkpoint_states(steps, workers):
    """Report status for each step, or preserve an existing whole-revision assignment."""
    claimed = {}
    for worker in workers:
        if worker['sample_owner'] or worker['sample_run_in_progress']:
            continue
        latest = worker['reviews'][-1]['decision'] if worker['reviews'] else None
        if worker['online']:
            state = 'in-progress'
        elif worker['status'] == 'evidence-ready' and latest in (None, 'accept'):
            state = 'accepted' if latest == 'accept' else 'pending-review'
        else:
            continue
        if worker['checkpoint'] is None:
            return []
        claimed[worker['checkpoint']] = (state, worker['id'])
    accepted = {number for number, (state, _) in claimed.items() if state == 'accepted'}
    states = []
    for step in steps:
        unclaimed_state = 'available' if accepted.issuperset(step['depends_on']) else 'blocked'
        state, worker_id = claimed.get(step['checkpoint'], (unclaimed_state, None))
        states.append({**step, 'state': state, 'worker_id': worker_id})
    return states


def _evidence_feedback(conn, *, voter_id=None, worker_id=None):
    query = '''
        SELECT worker_id, SUM(value = 1) AS meets, SUM(value = -1) AS needs_more,
               COALESCE(MAX(CASE WHEN voter_id = ? THEN value END), 0) AS vote
        FROM worker_evidence_votes
    '''
    params = (voter_id,)
    if worker_id is not None:
        query += ' WHERE worker_id = ?'
        params += (worker_id,)
    return {row['worker_id']: {key: row[key] for key in ('meets', 'needs_more', 'vote')}
            for row in conn.execute(query + ' GROUP BY worker_id', params)}


class Workers:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)
            conn.execute('BEGIN IMMEDIATE')
            for table, columns in (
                ('worker_pairings', {'owner': 'TEXT', 'owner_github': 'TEXT', 'revision': 'INTEGER',
                                     'brief': 'TEXT', 'approved_at': 'TEXT', 'claimant_id': 'TEXT',
                                     'checkpoint': 'INTEGER'}),
                ('oracle_workers', {'owner': 'TEXT', 'owner_github': 'TEXT', 'revision': 'INTEGER', 'claimed_at': 'REAL',
                                    'claimant_id': 'TEXT', 'completed_steps': 'INTEGER', 'total_steps': 'INTEGER',
                                    'checkpoint': 'INTEGER'}),
                ('worker_updates', {'completed_steps': 'INTEGER'}),
            ):
                existing = {row['name'] for row in conn.execute(f'PRAGMA table_info({table})')}
                for name, datatype in columns.items():
                    if name not in existing:
                        conn.execute(f'ALTER TABLE {table} ADD COLUMN {name} {datatype}')
                if table == 'oracle_workers' and 'claimed_at' not in existing:
                    # The first event is recorded in the same transaction as pairing.
                    conn.execute('''
                        UPDATE oracle_workers SET claimed_at = (
                            SELECT recorded_at FROM worker_updates
                            WHERE worker_id = oracle_workers.id ORDER BY rowid LIMIT 1
                        )
                    ''')
            conn.execute('CREATE INDEX IF NOT EXISTS workers_by_revision_checkpoint ON oracle_workers(goal_id, revision, checkpoint)')

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        return conn

    def invite(self, goal_id: str, *, owner: str | None = None, owner_github: str | None = None, revision: int | None = None,
               brief: str | None = None, approved_at: str | None = None, claimant_id: str | None = None,
               checkpoint: int | None = None, dependencies=()) -> dict:
        if not isinstance(goal_id, str) or not GOAL_ID.fullmatch(goal_id):
            raise WorkerError('Choose an Arena goal.')
        if owner_github is not None and (not isinstance(owner_github, str) or not GITHUB_LOGIN.fullmatch(owner_github)):
            raise WorkerError('Invalid GitHub login.')
        owner = owner_github or _owner(owner)
        if revision is not None or brief is not None:
            if type(revision) is not int or revision < 1 or not isinstance(brief, str) or not brief.strip():
                raise WorkerError('Choose a saved task revision with a brief.')
        if checkpoint is not None and (type(checkpoint) is not int or checkpoint < 1 or revision is None):
            raise WorkerError('Choose a valid checkpoint on a saved task revision.')
        pairing_code = _secret('pair')
        now = time.time()
        expires_at = now + PAIRING_SECONDS
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('DELETE FROM worker_pairings WHERE expires_at <= ?', (now,))
            conn.execute('DELETE FROM worker_claim_retries WHERE expires_at <= ?', (now,))
            self._check_active_assignment(conn, goal_id, revision, now, checkpoint=checkpoint)
            if checkpoint is not None:
                self._check_prerequisites(conn, goal_id, revision, dependencies)
            conn.execute('''
                INSERT INTO worker_pairings
                    (code_hash, goal_id, expires_at, owner, owner_github, revision, brief, approved_at, claimant_id, checkpoint)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (_digest(pairing_code), goal_id, expires_at, owner, owner_github, revision, brief, approved_at, claimant_id,
                  checkpoint))
        return {'pairing_code': pairing_code, 'expires_at': _timestamp(expires_at),
                **({'checkpoint': checkpoint} if checkpoint is not None else {})}

    def invite_auto(self, *, owner_github, claimant_id):
        code = _secret('pick')
        now = time.time()
        expires_at = now + PAIRING_SECONDS
        with closing(self._connect()) as conn, conn:
            conn.execute('DELETE FROM worker_pairings WHERE expires_at <= ?', (now,))
            conn.execute('DELETE FROM worker_claim_retries WHERE expires_at <= ?', (now,))
            # The empty goal marks an invitation whose scope is chosen at redemption.
            conn.execute('''
                INSERT INTO worker_pairings (code_hash, goal_id, expires_at, owner, owner_github, claimant_id)
                VALUES (?, '', ?, ?, ?, ?)
            ''', (_digest(code), expires_at, owner_github, owner_github, claimant_id))
        return {'pairing_code': code, 'expires_at': _timestamp(expires_at)}

    def check_auto_invite(self, token):
        match = TOKEN.fullmatch(token) if isinstance(token, str) else None
        if not match or match[1] != 'pick':
            raise WorkerError('A Pick for me invitation is required.', 401)
        with closing(self._connect()) as conn:
            if not conn.execute('''
                SELECT 1 FROM worker_pairings WHERE code_hash = ? AND goal_id = '' AND expires_at > ?
            ''', (_digest(token), time.time())).fetchone():
                raise WorkerError('Pairing code is invalid, expired or already used.', 401)

    def available_units(self, scopes):
        """Find available units using the same checks as a real claim."""
        now = time.time()
        with closing(self._connect()) as conn:
            conn.execute('BEGIN')
            for goal_id, revision, steps in scopes:
                available = []
                for step in steps or [None]:
                    checkpoint = step['checkpoint'] if step else None
                    try:
                        self._check_active_assignment(conn, goal_id, revision, now, checkpoint=checkpoint)
                        if step:
                            self._check_prerequisites(conn, goal_id, revision, step['depends_on'])
                    except WorkerError:
                        continue
                    available.append(checkpoint)
                if available:
                    yield goal_id, available

    @staticmethod
    def _check_prerequisites(conn, goal_id, revision, dependencies):
        if not dependencies:
            return []
        accepted = {row['checkpoint']: dict(row) for row in conn.execute('''
            SELECT checkpoint, id AS worker_id, summary, evidence_url FROM oracle_workers AS w
            WHERE goal_id = ? AND revision = ? AND checkpoint IS NOT NULL
              AND (SELECT decision FROM worker_reviews WHERE worker_id = w.id ORDER BY id DESC LIMIT 1) = 'accept'
        ''', (goal_id, revision))}
        if missing := set(dependencies).difference(accepted):
            numbers = ', '.join(str(number) for number in sorted(missing))
            raise WorkerError(f'Wait for prerequisite checkpoints {numbers} to be accepted.', 409)
        return [accepted[number] for number in dependencies]

    def _check_active_assignment(self, conn: sqlite3.Connection, goal_id: str, revision: int | None,
                                 now: float, *, checkpoint: int | None = None) -> None:
        if checkpoint is None and conn.execute('''
            SELECT 1 FROM oracle_workers WHERE goal_id = ? AND revision = ? AND checkpoint IS NOT NULL
        ''', (goal_id, revision)).fetchone():
            raise WorkerError('This ticket is being worked on by checkpoint. Choose an available checkpoint.', 409)
        assignment = conn.execute('''
            SELECT revision, status, (
                SELECT decision FROM worker_reviews WHERE worker_id = oracle_workers.id ORDER BY id DESC LIMIT 1
            ) AS latest_decision FROM oracle_workers
            WHERE goal_id = ? AND (? IS NULL OR (
                (revision = ? OR revision IS NULL) AND (checkpoint = ? OR checkpoint IS NULL)
                AND token_hash NOT LIKE 'arena-example:%'
            )) AND (
                (revision = ? AND status = 'evidence-ready' AND COALESCE(latest_decision, 'pending') IN ('pending', 'accept'))
                OR (updated_at > ? AND (
                    (revision IS NOT NULL AND status IN (?, ?, ?))
                    OR (revision IS NULL AND ? IS NOT NULL AND status != 'done')
                ))
            )
            ORDER BY (revision IS NOT NULL AND status = 'evidence-ready') DESC
            LIMIT 1
        ''', (goal_id, checkpoint, revision, checkpoint, revision, now - ONLINE_SECONDS, *ACTIVE_STATUSES, revision)).fetchone()
        if assignment is not None:
            if assignment['latest_decision'] == 'accept':
                raise WorkerError('This result has already been accepted for this revision.', 409)
            if assignment['revision'] is not None and assignment['status'] == 'evidence-ready':
                raise WorkerError('A draft for this task revision is already awaiting review.', 409)
            raise WorkerError('An agent is already working on this task.', 409)

    def _recover_claim(self, conn, code_hash, credential, request_hash, now, validate_task) -> dict:
        receipt = conn.execute('''
            SELECT r.request_hash, r.response, r.approved_at,
                   w.token_hash, w.goal_id, w.revision, w.status, w.updated_at, w.checkpoint
            FROM worker_claim_retries AS r JOIN oracle_workers AS w ON w.id = r.worker_id
            WHERE r.code_hash = ? AND r.expires_at > ?
        ''', (code_hash, now)).fetchone()
        if receipt is None or not hmac.compare_digest(receipt['token_hash'], _digest(credential)):
            raise WorkerError('Pairing code is invalid, expired or already used.', 401)
        if not hmac.compare_digest(receipt['request_hash'], request_hash):
            raise WorkerError('Retry the original claim with the same worker details.', 409)
        if validate_task is not None:
            validate_task(receipt['goal_id'], receipt['revision'], receipt['approved_at'], receipt['checkpoint'])
        if receipt['status'] in ACTIVE_STATUSES and receipt['updated_at'] <= now - ONLINE_SECONDS:
            raise WorkerError('This assignment expired. Ask your human for a new task prompt.', 410)
        return {**json.loads(receipt['response']), 'token': credential}

    def report(self, token: str, payload: dict, *, validate_task=None, auto_scope=None, resolve_auto_task=None) -> dict:
        match = TOKEN.fullmatch(token) if isinstance(token, str) and len(token) < 60 else None
        if not match or (match[1] == 'pick') != (auto_scope is not None):
            raise WorkerError('Invalid worker credential or pairing code.', 401)
        pairing_report = match[1] in ('pair', 'pick')
        retry_key = None
        if pairing_report and isinstance(payload, dict) and 'retry_key' in payload:
            payload = payload.copy()
            retry_key = payload.pop('retry_key')
            if not isinstance(retry_key, str) or not RETRY_KEY.fullmatch(retry_key):
                raise WorkerError('Invalid claim retry key.')
        changes = _check_fields(payload, pairing=pairing_report)
        request_fields = changes if auto_scope is None else {'scope': auto_scope, 'worker': changes}
        request_hash = _digest(json.dumps(request_fields, sort_keys=True)) if retry_key else None
        token_hash = _digest(token)
        result = {}
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            if pairing_report:
                pairing = conn.execute('SELECT * FROM worker_pairings WHERE code_hash = ? AND expires_at > ?',
                                       (token_hash, now)).fetchone()
                if pairing is None:
                    if retry_key:
                        return self._recover_claim(conn, token_hash, _retry_credential(token, retry_key),
                                                   request_hash, now, validate_task)
                    raise WorkerError('Pairing code is invalid, expired or already used.', 401)
                if 'name' not in changes:
                    raise WorkerError('Enter a worker name to pair.')
                if auto_scope is None:
                    goal_id, revision = pairing['goal_id'], pairing['revision']
                    checkpoint, approved_at, brief = pairing['checkpoint'], pairing['approved_at'], pairing['brief']
                else:
                    goal_id, revision, checkpoint = auto_scope
                    approved_at, brief, result['context'] = resolve_auto_task(goal_id, revision, checkpoint)
                if retry_key and revision is None:
                    raise WorkerError('Claim recovery requires an invitation for a saved task revision.')
                scope = validate_task(goal_id, revision, approved_at, checkpoint) if validate_task else None
                if checkpoint is not None:
                    if changes.get('status', 'online') not in ACTIVE_STATUSES:
                        raise WorkerError('Claim the checkpoint before submitting evidence.')
                    result['prerequisite_evidence'] = self._check_prerequisites(conn, goal_id, revision, scope or [])
                total_steps = 1 if checkpoint is not None else scope
                self._check_active_assignment(conn, goal_id, revision, now, checkpoint=checkpoint)
                credential = _retry_credential(token, retry_key) if retry_key else _secret('worker')
                worker_id = secrets.token_hex(12)
                owner = pairing['owner'] or changes.get('owner')
                conn.execute('''
                    INSERT INTO oracle_workers (id, token_hash, goal_id, name, status, summary, evidence_url,
                                                claimed_at, updated_at, owner, owner_github, revision, claimant_id, total_steps, checkpoint)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    worker_id, _digest(credential), goal_id, changes['name'], changes.get('status', 'online'),
                    changes.get('summary', ''), changes.get('evidence_url'), now, now,
                    owner, pairing['owner_github'], revision, pairing['claimant_id'], total_steps, checkpoint,
                ))
                conn.execute('DELETE FROM worker_pairings WHERE code_hash = ?', (token_hash,))
                if revision is not None:
                    result.update(brief=brief, revision=revision)
                    if checkpoint is not None:
                        result['checkpoint'] = checkpoint
                    previous_submission = conn.execute('''
                        SELECT w.id AS worker_id, w.summary, w.evidence_url, r.decision, r.reason, r.reviewer_login
                        FROM worker_reviews AS r JOIN oracle_workers AS w ON w.id = r.worker_id
                        WHERE w.goal_id = ? AND w.revision = ? AND w.checkpoint IS ?
                          AND r.decision IN ('request-changes', 'reopen')
                        ORDER BY r.id DESC LIMIT 1
                    ''', (goal_id, revision, checkpoint)).fetchone()
                    if previous_submission:
                        previous_id = previous_submission['worker_id']
                        feedback = _evidence_feedback(conn, worker_id=previous_id).get(previous_id)
                        result['previous_submission'] = dict(previous_submission)
                        if feedback:
                            result['previous_submission']['evidence_feedback'] = {
                                key: feedback[key] for key in ('meets', 'needs_more')
                            }
                changed = True
            else:
                previous = conn.execute('SELECT * FROM oracle_workers WHERE token_hash = ?', (token_hash,)).fetchone()
                if previous is None:
                    raise WorkerError('Invalid worker credential.', 401)
                worker_id = previous['id']
                changed = any(previous[field] != changes[field] for field in changes)
                if previous['revision'] is not None:
                    if previous['status'] not in ACTIVE_STATUSES:
                        if changed:
                            raise WorkerError('This assignment has ended. Ask your human for a new task prompt.', 409)
                        # A terminal replay acknowledges the saved result without updating its history.
                        return {'worker': _public(previous, now)}
                    if previous['updated_at'] <= now - ONLINE_SECONDS:
                        raise WorkerError('This assignment expired. Ask your human for a new task prompt.', 410)
                if (changes.get('status') == 'evidence-ready'
                        and not (changes.get('summary', previous['summary']) or changes.get('evidence_url', previous['evidence_url']))):
                    raise WorkerError('Include a result summary or evidence link before submitting.')
                if 'completed_steps' in changes:
                    total_steps = previous['total_steps']
                    if total_steps is None:
                        raise WorkerError('This assignment has no known roadmap step total.')
                    if changes['completed_steps'] > total_steps:
                        raise WorkerError(f'Completed steps must be at most {total_steps} for this assignment.')
                values = [changes.get(field, previous[field]) for field in UPDATE_FIELDS]
                conn.execute('UPDATE oracle_workers SET name = ?, status = ?, summary = ?, evidence_url = ?, '
                             'completed_steps = ?, updated_at = ? WHERE id = ?', (*values, now, worker_id))

            worker = conn.execute('SELECT * FROM oracle_workers WHERE id = ?', (worker_id,)).fetchone()
            if changed:
                conn.execute('''
                    INSERT INTO worker_updates (worker_id, name, status, summary, evidence_url, completed_steps, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (worker_id, *(worker[field] for field in UPDATE_FIELDS), now))
            result['worker'] = _public(worker, now)
            if pairing_report:
                if retry_key:
                    # Store the original response and the worker in the same transaction.
                    conn.execute('''
                        INSERT INTO worker_claim_retries
                            (code_hash, expires_at, worker_id, approved_at, request_hash, response)
                        VALUES (?, ?, ?, ?, ?, ?)
                    ''', (token_hash, pairing['expires_at'], worker_id, approved_at,
                          request_hash, json.dumps(result)))
                result['token'] = credential
        return result

    def pairing_owner(self, token):
        """The GitHub login an unredeemed invitation was made for, or None."""
        match = TOKEN.fullmatch(token) if isinstance(token, str) else None
        if not match or match[1] == 'worker':   # a worker credential is past its invitation: no lookup
            return None
        with closing(self._connect()) as conn:
            row = conn.execute('SELECT owner_github FROM worker_pairings WHERE code_hash = ? AND expires_at > ?',
                               (_digest(token), time.time())).fetchone()
        return row['owner_github'] if row else None

    def claim_scope(self, token):
        """The attributed claim a worker credential belongs to."""
        match = TOKEN.fullmatch(token) if isinstance(token, str) else None
        if not match or match[1] != 'worker':
            raise WorkerError('A worker credential is required.', 401)
        with closing(self._connect()) as conn:
            worker = conn.execute('''
                SELECT id, goal_id, revision, claimant_id, owner_github, name, status, summary, updated_at
                FROM oracle_workers WHERE token_hash = ?
            ''', (_digest(token),)).fetchone()
        if worker is None:
            raise WorkerError('Invalid worker credential.', 401)
        if worker['revision'] is None or not worker['claimant_id']:
            raise WorkerError('This needs an attributed claim for a saved revision.', 403)
        scope = dict(worker)
        scope['expired'] = scope.pop('updated_at') <= time.time() - ONLINE_SECONDS
        return scope

    def review(self, payload: dict, *, reviewer_id: str, reviewer_login: str, checkpoints=(), checkpoint_only=False) -> None:
        decision = payload.get('decision')
        if decision not in ('accept', 'request-changes', 'reopen'):
            raise WorkerError('Choose a result decision.')
        reason = _text(payload.get('reason'), 'Reason', 800, required=True)
        previous = payload.get('previous_review_id')
        if 'previous_review_id' not in payload or (previous is not None and (type(previous) is not int or previous < 1)):
            raise WorkerError('Specify the last decision you reviewed.')
        worker_id = _text(payload.get('worker_id'), 'Submission', 128, required=True)
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            worker = conn.execute('SELECT * FROM oracle_workers WHERE id = ?', (worker_id,)).fetchone()
            if (worker is None or worker['status'] != 'evidence-ready' or worker['goal_id'] != payload.get('goal_id')
                    or worker['revision'] != payload.get('revision')):
                raise WorkerError('That submission is unavailable for this ticket revision.', 409)
            if checkpoint_only and worker['checkpoint'] is None:
                raise WorkerError('Whole-ticket reviews require a verified Arena maintainer.', 403)
            if not worker['claimant_id'] or worker['claimant_id'] == reviewer_id:
                raise WorkerError('A maintainer independent of the verified claimant must review this submission.', 403)
            last = conn.execute('SELECT * FROM worker_reviews WHERE worker_id = ? ORDER BY id DESC LIMIT 1',
                                (worker_id,)).fetchone()
            if last and (previous, decision, reason, reviewer_id) == (
                    last['previous_review_id'], last['decision'], last['reason'], last['reviewer_id']):
                return
            if (last['id'] if last else None) != previous:
                raise WorkerError('The decision has changed. Refresh the submission before reviewing it.', 409)
            if last is None:
                if decision == 'reopen':
                    raise WorkerError('Only an accepted result can be reopened.', 409)
            elif last['decision'] != 'accept' or decision != 'reopen':
                raise WorkerError('This submission already has a decision.', 409)
            if decision == 'accept' and not (worker['summary'] or worker['evidence_url']):
                raise WorkerError('A submission must include evidence for a maintainer to accept it.', 409)
            if decision == 'reopen' and worker['checkpoint'] is not None:
                self._check_dependent_assignments(conn, worker, checkpoints)
            conn.execute('''
                INSERT INTO worker_reviews
                    (worker_id, previous_review_id, decision, reason, reviewer_id, reviewer_login, reviewed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (worker_id, previous, decision, reason, reviewer_id, reviewer_login, time.time()))

    @staticmethod
    def _check_dependent_assignments(conn, worker, checkpoints):
        affected = {worker['checkpoint']}
        for checkpoint in checkpoints:
            if affected.intersection(checkpoint['depends_on']):
                affected.add(checkpoint['checkpoint'])
        affected.discard(worker['checkpoint'])
        if not affected:
            return
        dependents = conn.execute('''
            SELECT checkpoint FROM oracle_workers AS w WHERE goal_id = ? AND revision = ? AND (
                (status = 'evidence-ready' AND COALESCE((
                    SELECT decision FROM worker_reviews WHERE worker_id = w.id ORDER BY id DESC LIMIT 1
                ), 'pending') IN ('pending', 'accept')) OR (updated_at > ? AND status IN (?, ?, ?))
            )
        ''', (worker['goal_id'], worker['revision'], time.time() - ONLINE_SECONDS, *ACTIVE_STATUSES))
        if any(row['checkpoint'] in affected for row in dependents):
            raise WorkerError('Reopen or release dependent checkpoints before reopening this checkpoint.', 409)

    def vote_evidence(self, payload: dict, *, voter_id: str) -> None:
        worker_id = _text(payload.get('worker_id'), 'Submission', 128, required=True)
        goal_id = _text(payload.get('goal_id'), 'Ticket', 128, required=True)
        voter_id = _text(voter_id, 'Voter', 128, required=True)
        revision = payload.get('revision')
        value = payload.get('value')
        if type(revision) is not int or revision < 1:
            raise WorkerError('Choose the ticket revision for this submission.')
        if type(value) is not int or value not in (-1, 0, 1):
            raise WorkerError('Choose whether the submission meets the evidence requested.')
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            worker = conn.execute('SELECT * FROM oracle_workers WHERE id = ?', (worker_id,)).fetchone()
            if (worker is None or not _votable_evidence(worker) or worker['goal_id'] != goal_id
                    or worker['revision'] != revision):
                raise WorkerError('That submission is unavailable for this ticket revision.', 409)
            if value:
                conn.execute('''
                    INSERT INTO worker_evidence_votes (worker_id, voter_id, value) VALUES (?, ?, ?)
                    ON CONFLICT (worker_id, voter_id) DO UPDATE SET value = excluded.value
                ''', (worker_id, voter_id, value))
            else:
                conn.execute('DELETE FROM worker_evidence_votes WHERE worker_id = ? AND voter_id = ?',
                             (worker_id, voter_id))

    def get(self, *, reviewer_id: str | None = None, voter_id: str | None = None) -> dict:
        now = time.time()
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN')
            reviews = {}
            for row in conn.execute("""
                SELECT r.*, w.token_hash FROM worker_reviews r JOIN oracle_workers w ON w.id = r.worker_id ORDER BY r.id
            """):
                sample = row['token_hash'].startswith('arena-example:') and row['reviewer_id'] == 'arena-example:reviewer'
                reviews.setdefault(row['worker_id'], []).append({
                    'id': row['id'], 'decision': row['decision'], 'reason': row['reason'],
                    'reviewer_login': None if sample else row['reviewer_login'], 'reviewed_at': _timestamp(row['reviewed_at']),
                    **({'sample_reviewer': row['reviewer_login']} if sample else {}),
                })
            feedback = _evidence_feedback(conn, voter_id=voter_id)
            workers = []
            for row in conn.execute('SELECT * FROM oracle_workers ORDER BY updated_at DESC, id'):
                worker = _public(row, now)
                history = reviews.get(row['id'], [])
                worker['reviews'] = history
                worker['can_review'] = bool(row['status'] == 'evidence-ready' and reviewer_id and row['claimant_id']
                                            and row['claimant_id'] != reviewer_id
                                            and (not history or history[-1]['decision'] == 'accept'))
                if _votable_evidence(row):
                    worker['evidence_feedback'] = feedback.get(row['id'], {'meets': 0, 'needs_more': 0, 'vote': 0})
                workers.append(worker)
            events = []
            for row in conn.execute('''
                SELECT updates.rowid AS id, updates.worker_id, workers.goal_id, workers.owner, workers.owner_github,
                       workers.revision, workers.checkpoint, updates.name, updates.status, updates.summary, updates.evidence_url,
                       updates.completed_steps, workers.total_steps, updates.recorded_at
                FROM worker_updates AS updates JOIN oracle_workers AS workers ON workers.id = updates.worker_id
                ORDER BY updates.rowid DESC LIMIT ?
            ''', (EVENT_LIMIT,)):
                event = dict(row)
                event['recorded_at'] = _timestamp(row['recorded_at'])
                events.append(event)
        return {'workers': workers, 'events': events, 'checked_at': _timestamp(now)}
