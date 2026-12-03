import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from board import Board
from contribution_lines import ticket_contributions


class ContributionLinesTests(unittest.TestCase):
    def test_votes_comments_proposals_and_roadmap_edits_count_as_lines(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        board = Board(Path(directory.name) / 'board.sqlite3')
        fields = ('Ticket', 'Physics', 'Count states', 'Check')
        goal = board.propose('github:1', *fields, author_login='proposer')
        board.vote('github:2', 'goal', goal, 1, voter_login='voter')
        board.vote('sample-voter', 'goal', goal, 1)
        board.add_direction('github:2', goal, 'A comment.', author_login='voter')
        board.edit_goal('github:1', goal, *fields, revision=1, roadmap='1. First step.\n\n2. Second step.',
                        editor_login='drafter')
        people = {entry['login']: entry for entry in ticket_contributions(board)}
        self.assertEqual(people['proposer']['lines'], 5)
        self.assertEqual((people['voter']['votes'], people['voter']['comments'], people['voter']['lines']), (1, 1, 3))
        self.assertEqual((people['drafter']['roadmap'], people['drafter']['lines']), (2, 2))
        self.assertEqual(people['drafter']['goal_id'], goal)
        self.assertEqual(set(people), {'proposer', 'voter', 'drafter'})


if __name__ == '__main__':
    unittest.main()
