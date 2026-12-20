import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import mira


class AI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mira.DB = tmp.name + "/test.db"
        mira.init()
        env = patch.dict(os.environ, {"GROQ_API_KEY": "mock-secret"})
        env.start()
        self.addCleanup(env.stop)

    def ask(self, q):
        return mira.turn("test", q)

    def test_cleaning(self):
        q = "When will housekeeper come for cleaning the room?"
        self.assertIn("active housekeeping", self.ask(q))
        self.assertIn("No saved", self.ask("status"))
        self.ask(q)
        self.assertIn("confirm", self.ask("yes"))
        self.assertIn("ticket", self.ask("confirm"))
        self.assertIn("hasn’t added", self.ask(q))
        with sqlite3.connect(mira.DB) as c:
            c.execute("INSERT INTO estimates SELECT ref,1600 FROM jobs")
        with patch("mira.time.time", return_value=1000):
            self.assertIn("10 minutes", self.ask(q))
            self.assertIn("don’t see", mira.turn("other", q))
        self.assertIn("passed", self.ask(q))

    def test_towels_are_not_cleaning(self):
        self.ask("extra towels")
        self.ask("confirm")
        self.assertIn("don’t see", self.ask("when is my room getting cleaned?"))

    @patch("concierge.urlopen")
    def test_ai(self, call):
        call.return_value.__enter__.return_value.read.return_value = json.dumps(
            {"choices": [{"message": {"content": "Pack light layers."}}]}
        )
        for q in [
            "What should I pack for Jaipur?",
            "Explain what a concierge does",
            "What can I do in Jaipur tomorrow?",
            "Ask Mira how to use hotel Wi-Fi safely",
            "What is usually included in room cleaning?",
        ]:
            self.assertEqual(self.ask(q), "Pack light layers.", q)
        self.assertNotIn(b"mock-secret", call.call_args.args[0].data)
        self.assertIn("No saved", self.ask("status"))

    @patch("concierge.urlopen")
    def test_bad_key(self, call):
        call.side_effect = HTTPError("", 401, "unauthorized", {}, None)
        self.assertIn("401", mira.respond("test", "What should I pack?")[1])

    @patch("concierge.urlopen")
    def test_private(self, call):
        self.assertIn("personal", self.ask("Ask Mira my passport number"))
        call.assert_not_called()
