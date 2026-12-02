"""Check a local Arena artifact against its published digest and optionally run Lean."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from urllib.parse import urlsplit


def digest(data):
    checksum = sha256()
    for chunk in iter(lambda: data.read(1024 * 1024), b""):
        checksum.update(chunk)
    return checksum.hexdigest()


def hex_digest(value):
    if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ValueError("A SHA-256 digest must contain 64 hexadecimal digits.")
    return value.lower()


def expected_digest(public_digest, evidence_url):
    expected = hex_digest(public_digest) if public_digest is not None else None
    if evidence_url is not None:
        url = urlsplit(evidence_url)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.password is not None or url.query or url.port not in (None, 443)
                or "\\" in evidence_url or any(c.isspace() or ord(c) < 32 for c in evidence_url)):
            raise ValueError("Use a public HTTPS evidence URL without credentials or query parameters.")
        key, sep, value = url.fragment.partition("=")
        if key == "sha256":
            published = hex_digest(value if sep else "")
            if expected is not None and expected != published:
                raise ValueError("The supplied SHA-256 and the evidence URL disagree.")
            expected = published
    if expected is None:
        raise ValueError("Supply a published SHA-256 with --sha256 or an evidence URL ending in #sha256=<digest>.")
    return expected


def trusted_setup(args):
    if args.lean is None:
        if args.lean_project or args.lean_path or args.lean_log:
            raise ValueError("Lean options require --lean and --lean-project.")
        return None
    if not args.lean.is_absolute() or not args.lean.is_file() or not os.access(args.lean, os.X_OK):
        raise ValueError("--lean must be the absolute path to an installed Lean executable.")
    if args.lean_project is None or not args.lean_project.is_dir():
        raise ValueError("Supply a trusted local directory with --lean-project.")
    if args.artifact.suffix != ".lean":
        raise ValueError("Lean checking requires a local .lean file.")
    project = args.lean_project.resolve()
    paths = [(project / path).resolve() for path in args.lean_path]
    if any(not path.is_dir() or os.pathsep in str(path) for path in paths):
        raise ValueError("Each --lean-path must name a local directory without a path-list separator.")
    # Use only the import paths selected by the reviewer.
    env = {"PATH": os.defpath, "LEAN_PATH": os.pathsep.join(str(path) for path in paths)}
    return project, env


def run_lean(args, project, env, source):
    def run(arguments, output):
        return subprocess.run(
            [str(args.lean), *arguments], cwd=project, env=env, timeout=args.timeout,
            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
        ).returncode

    result = {"status": "error", "check": "lean -E hasSorry"}
    with ExitStack() as stack:
        log = stack.enter_context(TemporaryFile())
        saved = None
        if args.lean_log is not None:
            saved = stack.enter_context(open(
                args.lean_log, "xb", opener=lambda path, flags: os.open(path, flags, 0o600),
            ))
        try:
            if run(["--version"], log) == 0:
                log.seek(0)
                result["version"] = log.read(4096).decode("utf-8", errors="replace").strip()
                log.seek(0)
                log.truncate()
                code = run(["-E", "hasSorry", f"--root={source.parent}", str(source)], log)
                result.update(status="passed" if code == 0 else "failed", exit_code=code)
        except subprocess.TimeoutExpired:
            result["status"] = "timed-out"
        except OSError:
            result["status"] = "unavailable"
        log.seek(0)
        result["log_sha256"] = digest(log)
        if saved is not None:
            log.seek(0)
            shutil.copyfileobj(log, saved)
    return result


def verify(args):
    expected = expected_digest(args.sha256, args.evidence_url)
    setup = trusted_setup(args)
    if not args.artifact.is_file():
        raise ValueError("Supply an existing local artifact file.")
    receipt = {
        "schema": "arena-evidence-check-v1",
        "goal_id": args.goal_id,
        "revision": args.revision,
        "worker_id": args.worker_id,
        "evidence_url": args.evidence_url,
        "lean": {"status": "not-run"},
    }
    with TemporaryDirectory(prefix="arena-evidence-") as scratch, args.artifact.open("rb") as original:
        if setup is None:
            observed = digest(original)
        else:
            # Hash the same private snapshot Lean will read.
            snapshot = Path(scratch) / "Evidence.lean"
            with snapshot.open("w+b") as copy:
                shutil.copyfileobj(original, copy)
                copy.seek(0)
                observed = digest(copy)
        matches = observed == expected
        receipt["integrity"] = {
            "status": "matched" if matches else "mismatch",
            "expected_sha256": expected,
            "observed_sha256": observed,
        }
        if matches and setup is not None:
            receipt["lean"] = run_lean(args, *setup, snapshot)
    passed = matches and (setup is None or receipt["lean"]["status"] == "passed")
    return receipt, 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="File already obtained by the reviewer")
    parser.add_argument("--goal-id", required=True)
    parser.add_argument("--revision", type=int, required=True)
    parser.add_argument("--worker-id", help="Arena submission ID (never the worker credential)")
    parser.add_argument("--evidence-url", help="Public artifact URL, optionally ending in #sha256=<digest>")
    parser.add_argument("--sha256", help="Expected SHA-256 from the public evidence")
    parser.add_argument("--lean", type=Path, help="Absolute path to an installed Lean binary")
    parser.add_argument("--lean-project", type=Path, help="Trusted local project or working directory")
    parser.add_argument("--lean-path", type=Path, action="append", default=[],
                        help="Directory containing built imports, relative to the trusted project")
    parser.add_argument("--lean-log", type=Path, help="Write compiler output to a new local file")
    parser.add_argument("--timeout", type=int, default=60, help="Seconds allowed per Lean invocation")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", args.goal_id):
        parser.error("Supply a valid Arena goal ID.")
    if args.worker_id is not None and not re.fullmatch(r"[0-9a-f]{24}", args.worker_id):
        parser.error("Supply a 24-character lowercase hexadecimal Arena worker ID.")
    if args.revision < 1 or args.timeout < 1:
        parser.error("Revision and timeout must be positive.")
    try:
        receipt, status = verify(args)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Evidence check could not start or save its output: {error}\n")
    print(json.dumps(receipt, indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
