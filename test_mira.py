import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mira


class Tests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch

        env = patch.dict("os.environ", {"GROQ_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        mira.DB = Path(temp.name) / "test.db"
        mira.init()

    def ask(self, t):
        return mira.turn("A", t)

    def test_edit(self):
        self.assertIn("How many", self.ask("book tomorrow for two nights"))
        self.assertIn("9000", self.ask("three guests under 5000"))
        self.assertIn("13500", self.ask("make it three nights"))
        self.assertIn("confirmed", self.ask("confirm"))
        self.assertIn("no pending", self.ask("confirm"))

    def test_inventory(self):
        for x in "AB":
            mira.turn(x, "Suite tomorrow for two nights for 4 guests")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda x: mira.turn(x, "confirm"), "AB"))
        self.assertEqual(sum("confirmed" in a for a in results), 1)
        self.assertIn("no longer", " ".join(results))

    def test_ticket(self):
        self.ask("extra towels")
        self.assertIn("No saved", self.ask("status"))
        self.ask("confirm")
        self.assertIn("Housekeeping", self.ask("status"))
        self.assertIn("No saved", mira.turn("B", "status"))

    def test_faq(self):
        self.assertIn("Wi-Fi", self.ask("Breakfast and Wi-Fi"))
        self.assertIn("7 to 10 AM", self.ask("Breakfast and Wi-Fi"))
        self.assertIn("2 PM", self.ask("what time is check-in"))

    def test_dates(self):
        self.assertIn("valid date", self.ask("2027-02-30"))
        self.assertIn("arrive", self.ask("2020-05-01"))

    def test_budget(self):
        self.assertIn("No match", self.ask("tomorrow two nights 3 guests under 4500"))
        self.assertIn("Deluxe", self.ask("remove budget"))

    def test_emergency(self):
        self.ask("extra towels")
        self.assertIn("cannot call", self.ask("fire in my room"))
        self.assertIn("no pending", self.ask("yes"))

    def test_cancel(self):
        self.ask("book tomorrow 2 nights 2 guests")
        self.ask("cancel booking")
        self.assertIn("no pending", self.ask("confirm"))

    def test_unknown(self):
        self.assertIn("verified", self.ask("Do you have a helipad?"))


if __name__ == "__main__":
    unittest.main()
