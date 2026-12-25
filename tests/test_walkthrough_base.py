import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import kumite_walkthrough  # noqa: E402


class BaseTests(unittest.TestCase):
    def test_problem_keeps_its_message(self):
        err = kumite_walkthrough.Problem("x")
        self.assertIsInstance(err, Exception)
        self.assertEqual(str(err), "x")
        with self.assertRaises(kumite_walkthrough.Problem) as ctx:
            raise kumite_walkthrough.Problem("no tour file at p")
        self.assertEqual(str(ctx.exception), "no tour file at p")


if __name__ == "__main__":
    unittest.main()
