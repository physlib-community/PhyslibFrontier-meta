#!/usr/bin/env python3
"""Show a private GitHub library's real PRs in a local, read-only Arena.

Run with the same local gh login that can read the repository:
  python3 Arena/ops/local_frontier_preview.py --repo OWNER/REPO --path Frontier

Open the printed Activity URL. Restart to refresh the snapshot. Optionally pass
--board FILE to view tickets from a read-only copy of a local rehearsal board.
"""
import argparse
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from state import snapshot

ARENA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ARENA / "backend"))
from board import Board
from frontier_activity import DAYS, SHA, FrontierLibrary
from server import make_handler


class PrivatePreview(FrontierLibrary):
    """Read GitHub once before serving. Only normalised PR records reach the UI."""

    def __init__(self, repository, path):
        super().__init__(f"{repository}:{path}")
        self.revisions = {}
        source, _ = self.github_get("", "{full_name, visibility}")
        if source["visibility"] != "private" or source["full_name"].casefold() != repository.casefold():
            raise ValueError("Choose the full name of a private GitHub repository.")
        now = datetime.now(timezone.utc)
        pulls, limited = self.pull_requests(now - timedelta(days=DAYS))
        if pulls:
            latest, _ = self.github_get(self.list_query, "map({number,head:.head.sha,base:.base.sha,updated_at})")
            after = {row["number"]: (row["head"], row["base"], row["updated_at"]) for row in latest}
        for pull in pulls:
            number = pull["number"]
            if self.revisions[number] != after.get(number):
                raise ValueError("A PR changed while reading its files. Restart the preview to refresh.")
            sha = self.revisions[number][0]
            if not SHA.fullmatch(sha):
                raise ValueError("GitHub returned an invalid PR head.")
            pull["head_sha"] = sha
        self.state = {"state": "ready", "repository": repository, "path": path,
                      "repository_url": f"https://github.com/{repository}", "commits": [],
                      "pulls": pulls, "pulls_limited": limited, "checked_at": now.isoformat()}

    def github_get(self, suffix, projection):
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", "--include",
             f"repos/{self.repository}{suffix}", "--jq", projection],
            capture_output=True, text=True, timeout=40, check=False)
        if result.returncode:
            raise ValueError("GitHub read failed. Check gh authentication and repository access.")
        headers, separator, body = result.stdout.partition("\n\n")
        if not separator:
            raise ValueError("GitHub returned an unreadable response.")
        more = any(line.lower().startswith("link:") and 'rel="next"' in line.lower()
                   for line in headers.splitlines())
        return json.loads(body), more

    def fetch(self, suffix):
        # These two projections are the only authenticated data reads during
        # normalization. In particular gh never passes patches or PR bodies on.
        if suffix.startswith("/pulls?"):
            self.list_query = suffix
            rows, more = self.github_get(suffix, "map({number,title,user:{login:.user.login},"
                                         "updated_at,merged_at,state,draft,head:.head.sha,base:.base.sha})")
            self.revisions = {row["number"]: (row["head"], row["base"], row["updated_at"]) for row in rows}
            return rows, more
        return self.github_get(suffix, "map({filename,additions})")

    def get(self):
        return self.state


def local_handler(board, library):
    arena = make_handler(Board(board), frontend_dir=ARENA / "public", preview_writes=False,
                         frontier_library=library)

    class LoopbackArena(arena):
        def parse_request(self):
            if not super().parse_request():
                return False
            host = f"127.0.0.1:{self.server.server_port}"
            if (self.headers.get_all("Host") != [host]
                    or self.headers.get("Origin", f"http://{host}") != f"http://{host}"
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                self.send_error(403)
                return False
            if self.command not in {"GET", "HEAD"}:
                self.send_error(405)
                return False
            return True

        def end_headers(self):
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            super().end_headers()

    return LoopbackArena


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", required=True, metavar="OWNER/REPO")
    parser.add_argument("--path", required=True, help="Lean file or subtree used to filter PR changes.")
    parser.add_argument("--board", type=Path, help="Existing local Arena board SQLite database.")
    parser.add_argument("--port", type=int, default=0, help="Loopback port (default: choose an available port).")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 to 65535.")
    try:
        library = PrivatePreview(args.repo, args.path)
        with TemporaryDirectory(prefix="arena-pilot-") as temporary:
            board = Path(temporary) / "board.sqlite3"
            if args.board:
                snapshot(args.board, board, "goals")
                worker = args.board.with_name(args.board.stem + "-workers.sqlite3")
                if worker.exists():
                    snapshot(worker, board.with_name("board-workers.sqlite3"), "oracle_workers")
            with ThreadingHTTPServer(("127.0.0.1", args.port), local_handler(board, library)) as server:
                print(f"http://127.0.0.1:{server.server_port}/#activity", flush=True)
                server.serve_forever()
    except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{error}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
