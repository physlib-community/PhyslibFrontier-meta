"""Build an isolated read-only preview fixture in a new directory."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from board import ARENA_SEED_AUTHOR, Board
from workers import Workers


def seed(directory, roadmaps):
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    board = Board(directory / "board.sqlite3")
    workers = Workers(directory / "board-workers.sqlite3")
    for key, ticket in roadmaps.items():
        owner = ARENA_SEED_AUTHOR
        with closing(board.connect()) as conn, conn:
            conn.execute("""
                INSERT INTO goals (id, title, category, description, evidence, author_voter, source_label, source_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (key, ticket["title"], ticket["category"], ticket["broad"], "", owner,
                  ticket["source"]["title"], ticket["source"]["url"]))
            board._save_revision(conn, key, None)
        board.add_direction(owner, key, ticket["discussion"][0], question_revision=1,
                            kind="feasibility" if key == "preview-null-cone" else "prompt")
        roadmap = "\n\n".join(
            f"{number}. {task['title']}\n{task['output']}"
            + ("\nDepends on " + ", ".join(map(str, task["depends"])) if task["depends"] else "")
            for number, task in enumerate(ticket["tasks"], 1)
        )
        board.edit_goal(owner, key, ticket["title"], ticket["category"], ticket["question"], ticket["evidence"],
                        queued=key in ("preview-amps", "preview-compactification"), revision=1, roadmap=roadmap)
        for number, comment in enumerate(ticket["discussion"][1:]):
            board.add_direction(owner, key, comment, question_revision=2,
                                kind="feasibility" if number == 0 else "discussion")
        if key == "preview-compactification":
            invitation = workers.invite(key, revision=2, brief=ticket["question"], owner="Example contributor")
            workers.report(invitation["pairing_code"], {"name": "Example agent", "status": "blocked",
                           "summary": "Illustrative report: waiting for the character-table convention before comparing multiplicities."})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory for sample state")
    seed(parser.parse_args().directory, json.load(sys.stdin))
