"""The commit message names the task once: the writer adds the line, so one the agent wrote is dropped."""

import sys
import unittest
from pathlib import Path

WRITER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WRITER / "writer"))

try:
    import main
    LOADED = True
except ImportError:   # the writer's packages aren't installed here
    LOADED = False


@unittest.skipUnless(LOADED, "the writer's packages aren't installed")
class WithoutAddedLines(unittest.TestCase):
    def test_lines_the_writer_adds_are_dropped(self):
        self.assertEqual(main.without_added_lines("Task: direction\n\nProve the bound.\n\nDirection: lamb-shift"),
                         "Prove the bound.")

    def test_a_sentence_that_starts_the_same_way_stays(self):
        text = "Direction: lamb-shift (the leading logarithm).\n\nThe step proves the bound."
        self.assertEqual(main.without_added_lines(text), text)


if __name__ == "__main__":
    unittest.main()
