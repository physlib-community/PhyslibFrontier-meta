"""Export selected public Arena records to a configurable GitHub ticket branch."""

import argparse
from base64 import b64decode, b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from urllib.error import URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import urlopen


REPO = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}')
TICKET = re.compile(r'[a-zA-Z0-9_-]{1,128}')
WORKER = re.compile(r'[a-f0-9]{24}')
COMMIT = re.compile(r'[a-f0-9]{40}')
DIGEST = re.compile(r'[a-f0-9]{64}')
LOGIN = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}')
FIXTURE = re.compile(
    r'arena-(?:demo|fixture|sample|test)(?:-|$)|[a-z0-9-]+-trial-(?:proposer|author|maintainer|reviewer|volunteer)$',
    re.I,
)
PRIVATE_TEXT = re.compile(
    r'oracle_(?:pair|worker)_[A-Za-z0-9_-]{32}|oracle_retry_[A-Za-z0-9_-]{43}'
    r'|\b(?:gh[pousr]_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,})'
    r'|\b(?:Authorization\s*:\s*Bearer\s+|(?:oracle_voter|(?:physlib_)?arena_(?:session|oauth))=)\S+'
    r'|\b(?:voter|author_voter|claimant_id|reviewer_id)\s*[:=]\s*["\']?(?:github:\d+|[a-f0-9]{32})',
    re.I,
)
HEADER = re.compile(
    r'<!-- arena-export-v1 snapshot=([a-f0-9]{64}) body=([a-f0-9]{64}) '
    r'discussion=([01]) submission=([a-f0-9]{64}|-) check=([01]) -->\n'
)
REVISION_FIELDS = ('id', 'revision', 'title', 'category', 'description', 'evidence', 'roadmap', 'saved_at', 'editor_login')


class ExportError(ValueError):
    pass


def checksum(data):
    return sha256(data).hexdigest()


def fingerprint(value):
    return checksum(json.dumps(value, sort_keys=True).encode())


def credit(login):
    if isinstance(login, str) and LOGIN.fullmatch(login) and not FIXTURE.match(login):
        return f'`{login}`'
    return 'No exportable account recorded'


def exportable(login):
    return isinstance(login, str) and bool(LOGIN.fullmatch(login)) and not FIXTURE.match(login)


def coauthor_trailers(logins):
    """One Co-authored-by line per verified contributor, so GitHub counts the record as their contribution."""
    trailers = []
    for login in sorted({login for login in logins if exportable(login)}, key=str.casefold):
        # GitHub attributes a commit through the account's no-reply address, which needs its numeric ID.
        account = github(f'users/{login}', missing=True)
        if account and type(account.get('id')) is int and account.get('type') == 'User':
            current = account['login']
            trailers.append(f'Co-authored-by: {current} <{account["id"]}+{current}@users.noreply.github.com>')
    return trailers


def text_block(value):
    value = value or ''
    # Literal blocks keep ticket prose intact without creating GitHub mentions.
    length = max((len(part) for part in re.findall(r'`+', value)), default=0)
    fence = '`' * max(3, length + 1)
    return f'{fence}\n{value}\n{fence}'


def public_text(value):
    decoded = unquote(unquote(value))
    if PRIVATE_TEXT.search(decoded):
        raise ExportError('Selected content appears to contain a private credential or internal identity.')
    return value


def arena_base(value):
    url = urlsplit(value)
    loopback = url.hostname in ('localhost', '127.0.0.1', '::1')
    if (not url.hostname or url.username is not None or url.query or url.fragment
            or (url.scheme != 'https' and not (url.scheme == 'http' and loopback))):
        raise ExportError('Use an HTTPS Arena URL or HTTP loopback, including its mount prefix.')
    return value.rstrip('/'), loopback


def arena_get(base, endpoint):
    try:
        with urlopen(base + endpoint, timeout=20) as response:
            if response.url != base + endpoint:
                raise ExportError('Arena redirected the public endpoint. Use its canonical base URL.')
            return json.load(response)
    except (URLError, json.JSONDecodeError) as error:
        raise ExportError('Could not read the configured public Arena endpoint.') from error


def github(endpoint, *, method='GET', body=None, missing=False, paginate=False):
    command = ['gh', 'api', '--hostname', 'github.com', '--method', method, endpoint]
    if body is not None:
        command.extend(['--input', '-'])
    if paginate:
        command.extend(['--paginate', '--slurp'])
    try:
        result = subprocess.run(command, input=json.dumps(body) if body is not None else '',
                                text=True, capture_output=True, timeout=45, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ExportError('GitHub CLI could not complete the request. Check gh auth and retry.') from error
    if result.returncode:
        status = re.search(r'\(HTTP (\d{3})\)', result.stderr)
        status = status[1] if status else 'unknown status'
        if missing and status == '404':
            return None
        raise ExportError(f'GitHub {method} failed ({status}). Re-run to see the current record.')
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ExportError('GitHub CLI returned an invalid response. Re-run to see the current record.') from error


def receipt_lines(path, worker, artifact, artifact_digest):
    try:
        receipt = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ExportError('Could not read the independent check receipt.') from error
    identity = tuple(receipt.get(key) for key in ('goal_id', 'revision', 'worker_id'))
    integrity = receipt.get('integrity', {})
    lean = receipt.get('lean', {})
    if (receipt.get('schema') != 'arena-evidence-check-v1'
            or identity != (worker['goal_id'], worker['revision'], worker['id'])
            or receipt.get('evidence_url') not in (None, artifact)
            or artifact_digest is None or integrity.get('expected_sha256') != artifact_digest):
        raise ExportError('The check receipt does not match the submitted artifact, ticket, revision and worker.')
    checked = integrity.get('observed_sha256', '')
    integrity_status = 'matched' if checked == artifact_digest else 'mismatch'
    lean_status = lean.get('status')
    if (not DIGEST.fullmatch(checked) or integrity.get('status') != integrity_status
            or lean_status not in ('passed', 'failed', 'not-run', 'error', 'timed-out', 'unavailable')):
        raise ExportError('The independent check receipt has invalid result fields.')
    lines = [
        f'- SHA-256 check: **{integrity_status}**',
        f'- Published SHA-256: `{artifact_digest}`',
        f'- Observed SHA-256: `{checked}`',
        f'- Independent Lean check: **{lean_status}**',
    ]
    log_digest = lean.get('log_sha256')
    if isinstance(log_digest, str) and DIGEST.fullmatch(log_digest):
        lines.append(f'- Lean log SHA-256: `{log_digest}`')
    return lines


def artifact_identity(artifact, writer_repo):
    url = urlsplit(artifact)
    path = url.path.removeprefix('/').split('/')
    repository = '/'.join(path[:2])
    tail = path[2:]
    if url.netloc.lower() == 'github.com' and tail and tail[0] in ('blob', 'raw'):
        tail = tail[1:]
    elif url.netloc.lower() != 'raw.githubusercontent.com':
        tail = []
    if (url.scheme != 'https' or url.query or repository.lower() != writer_repo.lower()
            or len(tail) < 2 or not COMMIT.fullmatch(tail[0]) or not tail[-1]
            or any(part in ('', '.', '..') for part in unquote('/'.join(tail[1:])).split('/'))):
        raise ExportError('The submitted evidence must link to a commit-pinned GitHub file in the writer repository.')
    values = parse_qs(url.fragment, keep_blank_values=True).get('sha256', [])
    if values and (len(values) != 1 or not DIGEST.fullmatch(values[0])):
        raise ExportError('The submitted evidence has an invalid SHA-256 fragment.')
    return tail[0], values[0] if values else None


def submission(args, base):
    workers = arena_get(base, '/api/workers')['workers']
    worker = next((row for row in workers if (row['id'], row['goal_id'], row['revision'])
                   == (args.worker_id, args.ticket, args.revision)), None)
    if not worker or worker['status'] != 'evidence-ready' or worker.get('sample_owner') is not None:
        raise ExportError('Select a persisted, non-sample submission for this exact ticket revision.')
    artifact = worker.get('evidence_url') or ''
    commit, artifact_digest = artifact_identity(artifact, args.writer_repo)
    endpoint = f'repos/{args.writer_repo}/pulls/{args.writer_pr}'
    pull = github(endpoint)
    if pull['head']['sha'] != commit:
        pages = github(endpoint + '/commits?per_page=100', paginate=True)
        if not any(row['sha'] == commit for page in pages for row in page):
            raise ExportError('The evidence commit does not belong to the selected writer pull request.')
    repo = f'https://github.com/{args.writer_repo}'
    # Escape the Markdown autolink delimiters without changing the pinned URL's path.
    artifact_link = quote(artifact, safe=':/%#?=&+@~.!_-')
    lines = [
        '## Submitted work', '',
        f'- Arena worker: `{worker["id"]}`',
        f'- Arena contributor credit: {credit(worker.get("owner_github"))}',
        f'- Writer GitHub account: {credit(pull["user"]["login"])}',
        f'- Writer pull request: [{args.writer_repo}#{args.writer_pr}]({repo}/pull/{args.writer_pr})',
        f'- Submitted commit: [`{commit}`]({repo}/commit/{commit})',
        f'- Submitted artifact: <{artifact_link}>',
        '', text_block(worker.get('summary')), '',
    ]
    if args.check_receipt:
        lines.extend(['### Independent check receipt', '', *receipt_lines(args.check_receipt, worker, artifact,
                                                                         artifact_digest), ''])
    reviews = [row for row in worker.get('reviews', []) if not row.get('sample_reviewer')]
    lines.extend(['### Arena verdict history', ''])
    for review in reviews:
        if review['decision'] not in ('accept', 'request-changes', 'reopen'):
            raise ExportError('Unexpected Arena verdict.')
        lines.extend([f'- **{review["decision"]}** · {credit(review.get("reviewer_login"))}'
                      f' · {review["reviewed_at"]}', '', text_block(review['reason']), ''])
    if not reviews:
        lines.extend(['No independent Arena verdict recorded.', ''])
    return lines, fingerprint([worker['id'], args.writer_repo.lower(), args.writer_pr, commit])


def checkpoint_work(args, base):
    """Every claim on this ticket that produced something: a submitted result or an uploaded Lean change.

    Checkpoints are part of the ticket, so the people whose agents did them, and the maintainers who judged the
    results, are credited in the same record as the proposer and the commenters.
    """
    feed = arena_get(base, '/api/workers')
    rows = [row for row in feed['workers']
            if row['goal_id'] == args.ticket and row['revision'] <= args.revision and row.get('sample_owner') is None
            and (row['status'] == 'evidence-ready' or row.get('change'))]
    rows.sort(key=lambda row: (row.get('checkpoint') or 0, row.get('claimed_at') or ''))
    lines = ['## Checkpoint work', '']
    for row in rows:
        args.contributors.append(row.get('owner_github'))
        where = f'Checkpoint {row["checkpoint"]}' if row.get('checkpoint') is not None else 'Whole ticket'
        state = 'result submitted' if row['status'] == 'evidence-ready' else 'change uploaded, no result submitted'
        lines.extend([f'### {where} · {credit(row.get("owner_github"))}', '',
                      f'- Agent: {public_text(row.get("name") or "Unnamed")}',
                      f'- Ticket revision: `{row["revision"]}` · claimed {row.get("claimed_at") or "Unrecorded"} · {state}'])
        change = row.get('change')
        if change:
            votes = ', '.join(f'{label} {value:+d}' for label, value in (change.get('votes') or {}).items())
            lines.append(f'- Lean change: {change.get("url")} · `{change.get("sha")}` · {change.get("status")}'
                         + (f' · {votes}' if votes else ''))
        if row.get('evidence_url'):
            lines.append(f'- Evidence: <{quote(row["evidence_url"], safe=":/%#?=&+@~.!_-")}>')
        if row.get('summary'):
            lines.extend(['', text_block(row['summary'])])
        for review in row.get('reviews', []):
            if review.get('sample_reviewer') or review.get('decision') not in ('accept', 'request-changes', 'reopen'):
                continue
            args.contributors.append(review.get('reviewer_login'))
            lines.extend(['', f'- **{review["decision"]}** · {credit(review.get("reviewer_login"))}'
                              f' · {review.get("reviewed_at")}', '', text_block(review.get('reason'))])
        lines.append('')
    return lines if rows else []


def document(args):
    base, loopback = arena_base(args.arena_url)
    board = arena_get(base, '/api/board')
    ticket = next((row for row in board['goals'] if row['id'] == args.ticket), None)
    if not ticket or ticket.get('source_id') or ticket.get('source_workspace') or ticket.get('issue_number'):
        raise ExportError('Select a persisted native Arena ticket.')
    if ticket.get('sample_author'):
        raise ExportError('Sample tickets are excluded from repository exports.')
    query = urlencode({'id': args.ticket})
    history = arena_get(base, f'/api/goals/revisions?{query}')['revisions']
    revisions = sorted((row for row in history if row['revision'] <= args.revision), key=lambda row: row['revision'])
    if not revisions or revisions[-1]['revision'] != args.revision or any(
            row['id'] != args.ticket or row.get('sample_editor') for row in revisions):
        raise ExportError('The exact persisted ticket revision could not be verified.')
    byline = credit(ticket.get('author_login'))
    # Everyone whose proposal, draft, edit, approval, comment, checkpoint work or verdict is in this record.
    args.contributors = [ticket.get('author_login'), *(row.get('editor_login') for row in revisions),
                         *((row.get('approval') or {}).get('approver_login') for row in revisions)]
    snapshots = [
        {field: row.get(field) for field in REVISION_FIELDS} | {'editor_login': credit(row.get('editor_login'))}
        for row in revisions
    ]
    snapshot = fingerprint([byline, ticket.get('created_at'), snapshots])
    lines = [f'# Arena ticket `{args.ticket}`, revision {args.revision}', '',
             f'Original Arena credit: {byline}.']
    if not loopback:
        lines.append(f'Arena ticket: {base}/#roadmap/{args.ticket}')
    if ticket.get('created_at'):
        lines.append(f'Created: {ticket["created_at"]}.')
    if loopback:
        lines.append('Arena credits and decisions come from a local pilot instance; provider sign-in was not verified by this export.')
    lines.extend(['', '## Saved ticket revisions', ''])
    for row in revisions:
        lines.extend([f'### Revision {row["revision"]}', '',
                      f'Editor: {credit(row.get("editor_login"))}. Saved: {row.get("saved_at") or "Unrecorded"}.', ''])
        approval = row.get('approval')
        if approval and approval['revision'] == row['revision']:
            lines.extend([f'Arena approval: {credit(approval["approver_login"])} · {approval["approved_at"]}.', ''])
        for field, label in (('title', 'Title'), ('category', 'Category'), ('description', 'Prompt'),
                             ('roadmap', 'Roadmap'), ('evidence', 'Requested evidence')):
            lines.extend([f'**{label}**', '', text_block(row.get(field)), ''])
    if args.include_comments:
        lines.extend(['## Public ticket discussion', ''])
        comments = [
            row for row in ticket['directions']
            if not row.get('deleted') and not row.get('sample_author') and not row.get('arena_authored')
            and (row.get('question_revision') is None or row['question_revision'] <= args.revision)
        ]
        comment_ids = {row['id'] for row in comments}
        args.contributors.extend(row.get('author_login') for row in comments)
        for row in comments:
            lines.extend([f'- Comment `{row["id"]}` · {credit(row.get("author_login"))}'
                          f' · {row.get("created_at") or "Unrecorded date"}', ''])
            if row.get('question_revision') is not None:
                lines.append(f'  Ticket revision: `{row["question_revision"]}`')
            if row.get('reply_to') in comment_ids:
                lines.append(f'  Reply to: `{row["reply_to"]}`')
            if row.get('edited_at'):
                lines.append(f'  Last edited: {row["edited_at"]}')
            lines.extend(['', text_block(row['text']), ''])
    lines.extend(checkpoint_work(args, base))
    submission_key = '-'
    if args.worker_id:
        records, submission_key = submission(args, base)
        lines.extend(records)
    body = public_text('\n'.join(lines).rstrip() + '\n')
    if len(body.encode()) > 1_000_000:
        raise ExportError('The selected ticket history exceeds the GitHub record format limit. Export a smaller selection.')
    return (f'<!-- arena-export-v1 snapshot={snapshot} body={checksum(body.encode())} '
            f'discussion={int(args.include_comments)} submission={submission_key} '
            f'check={int(args.check_receipt is not None)} -->\n{body}')


def publish(args, path, body):
    endpoint = f'repos/{args.ticket_repo}/contents/{path}'
    github(f'repos/{args.ticket_repo}/branches/{quote(args.ticket_branch, safe="")}')
    current = github(f'{endpoint}?{urlencode({"ref": args.ticket_branch})}', missing=True)
    if current is not None:
        if current.get('type') != 'file' or current.get('encoding') != 'base64':
            raise ExportError('The destination is not an ordinary adapter-managed file.')
        old = b64decode(current['content']).decode()
        old_header, new_header = HEADER.match(old), HEADER.match(body)
        if not old_header or checksum(old[old_header.end():].encode()) != old_header[2]:
            raise ExportError('The destination has manual edits or belongs to another workflow.')
        if old_header[1] != new_header[1]:
            raise ExportError('Published ticket revision content differs from the selected saved revision.')
        if (old_header[3] > new_header[3] or old_header[5] > new_header[5]
                or old_header[4] not in ('-', new_header[4])):
            raise ExportError('Include the previously exported discussion, submission and check when updating this record.')
        if old == body:
            return {'status': 'unchanged', 'url': current['html_url'], 'blob_sha': current['sha']}
    message = f'Export Arena ticket {args.ticket} revision {args.revision}'
    trailers = coauthor_trailers(args.contributors)
    if trailers:
        message += '\n\n' + '\n'.join(trailers)
    payload = {'message': message,
               'branch': args.ticket_branch, 'content': b64encode(body.encode()).decode()}
    if current is not None:
        payload['sha'] = current['sha']
    result = github(endpoint, method='PUT', body=payload)
    return {'status': 'published', 'url': result['content']['html_url'], 'commit_sha': result['commit']['sha'],
            'credited': [line.split(' ')[1] for line in trailers]}


def export_one(args, path):
    body = document(args)
    if args.apply:
        return publish(args, path, body)
    return {'status': 'dry-run', 'ticket_repo': args.ticket_repo, 'ticket_branch': args.ticket_branch,
            'credit': sorted({login for login in args.contributors if exportable(login)}, key=str.casefold), 'body': body}


def sync_all(args, parser):
    """Export each native ticket once per saved revision. Safe to run again: unchanged records are left alone."""
    if not REPO.fullmatch(args.ticket_repo) or not args.ticket_branch or args.ticket_branch.startswith('-'):
        parser.error('Supply a destination branch and OWNER/REPO name.')
    args.include_comments = True
    try:
        base, _ = arena_base(args.arena_url)
        goals = arena_get(base, '/api/board')['goals']
    except ExportError as error:
        parser.exit(1, f'{error}\n')
    results = []
    for goal in goals:
        if (goal.get('sample_author') or goal.get('source_id') or goal.get('source_workspace')
                or goal.get('issue_number') or not TICKET.fullmatch(str(goal.get('id')))):
            continue
        args.ticket, args.revision = goal['id'], goal['revision']
        path = f'arena-tickets/{args.ticket}/revision-{args.revision}.md'
        try:
            result = export_one(args, path)
            result.pop('body', None)
        except ExportError as error:
            result = {'status': 'skipped', 'reason': str(error)}
        except (ValueError, KeyError, TypeError, AttributeError):
            result = {'status': 'skipped', 'reason': 'Unexpected Arena or GitHub record.'}
        results.append({'path': path, **result})
    print(json.dumps(results, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arena-url', required=True, help='Credentialless Arena base URL, including any mount prefix')
    parser.add_argument('--ticket')
    parser.add_argument('--revision', type=int)
    parser.add_argument('--all', action='store_true',
                        help='Export every native ticket at its current revision, with its discussion')
    parser.add_argument('--ticket-repo', required=True, metavar='OWNER/REPO')
    parser.add_argument('--ticket-branch', required=True, help='Existing branch that stores exported ticket records')
    parser.add_argument('--writer-repo', required=True, metavar='OWNER/REPO')
    parser.add_argument('--include-comments', action='store_true', help='Include visible discussion for the selected ticket')
    parser.add_argument('--worker-id', help='Persisted submission ID, never a bearer credential')
    parser.add_argument('--writer-pr', type=int)
    parser.add_argument('--check-receipt', type=Path, help='Local JSON receipt from review_evidence.py')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true', help='Print the exact export without writing to GitHub')
    mode.add_argument('--apply', action='store_true', help='Write only the selected revision record to the ticket branch')
    args = parser.parse_args()
    if args.all:
        if args.ticket or args.revision or args.worker_id:
            parser.error('Use --all without --ticket, --revision or --worker-id.')
        return sync_all(args, parser)
    if not args.ticket or args.revision is None:
        parser.error('Supply --ticket and --revision, or --all.')
    if (not TICKET.fullmatch(args.ticket) or args.revision < 1
            or not REPO.fullmatch(args.ticket_repo) or not REPO.fullmatch(args.writer_repo)
            or not args.ticket_branch or args.ticket_branch.startswith('-')):
        parser.error('Supply a valid ticket ID, positive revision, destination branch and OWNER/REPO names.')
    if (bool(args.worker_id) != (args.writer_pr is not None)
            or (args.worker_id and not WORKER.fullmatch(args.worker_id))
            or (args.writer_pr is not None and args.writer_pr < 1)
            or (args.check_receipt and not args.worker_id)):
        parser.error('Use a persisted --worker-id and positive --writer-pr together to attach evidence and an optional check.')
    path = f'arena-tickets/{args.ticket}/revision-{args.revision}.md'
    try:
        result = export_one(args, path)
    except ExportError as error:
        parser.exit(1, f'{error}\n')
    except (ValueError, KeyError, TypeError, AttributeError):
        parser.exit(1, 'Unexpected Arena or GitHub record. No content details were printed.\n')
    print(json.dumps({'path': path, **result}, indent=2))


if __name__ == '__main__':
    main()
