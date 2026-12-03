import tempfile
import unittest
from pathlib import Path

from arena_profile import profile_details, save_profile_details
from board import Board
from github_auth import GithubUser


class ProfileDetailsTests(unittest.TestCase):
    def test_background_is_optional_validated_and_private_to_its_account(self):
        with tempfile.TemporaryDirectory() as folder:
            board = Board(Path(folder) / "board.sqlite3")
            ada, emmy = GithubUser("11", "ada"), GithubUser("12", "emmy")
            self.assertEqual(profile_details(board, ada), {"fields": [], "career_stage": "", "lean": [], "country": ""})
            saved = save_profile_details(board, ada, {"fields": ["hep-th", "cs"], "lean": ["some", "physlib"], "country": "DE"})
            self.assertEqual(saved, {"fields": ["cs", "hep-th"], "career_stage": "", "lean": ["physlib", "some"], "country": "DE"})
            self.assertEqual(profile_details(board, ada), saved)
            self.assertEqual(profile_details(board, emmy)["fields"], [])
            self.assertEqual(save_profile_details(board, ada, {})["fields"], [])   # everything can be cleared
            for bad in ({"fields": ["alchemy"]}, {"career_stage": "emperor"}, {"country": "Atlantis"}, {"display_name": "Ada"}, []):
                with self.assertRaises(ValueError):
                    save_profile_details(board, ada, bad)


if __name__ == "__main__":
    unittest.main()
