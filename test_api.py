import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import mira
from app import app


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for change in (
            patch.object(mira, "DB", Path(tmp.name) / "demo.sqlite3"),
            patch.dict(os.environ, {"GROQ_API_KEY": ""}),
        ):
            change.start()
            self.addCleanup(change.stop)
        self.owner = str(uuid4())
        self.client = TestClient(app, base_url="http://127.0.0.1:8000")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def send(self, msg, path="chat", ref=""):
        res = self.client.post(
            "/api/" + path, json={"owner": self.owner, "msg": msg, "ref": ref}
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_static(self):
        for path in [
            "/",
            "/static/app.js",
            "/static/style.css",
            "/docs",
            "/openapi.json",
        ]:
            self.assertEqual(self.client.get(path).status_code, 200)
        for path in ["/.env", "/static/.env", "/demo.sqlite3", "/app.py"]:
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertFalse(self.client.get("/api/health").json()["groq_configured"])

    def test_visit(self):
        q = "When will the housekeeper come for cleaning the room?"
        self.assertIn("active housekeeping", self.send(q)["answer"])
        self.send("yes")
        self.send("confirm")
        ref = self.send("", "desk")["jobs"][0][0]
        self.send("ETA 20", "desk", ref)
        self.assertIn("20 minutes", self.send(q)["answer"])
        self.send("Resolved", "desk", ref)
        self.assertIn("active housekeeping", self.send(q)["answer"])

    def test_validation(self):
        self.assertEqual(
            self.client.post(
                "/api/chat", json={"owner": self.owner, "msg": "  "}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/desk",
                headers={"Origin": "https://example.org"},
                json={"owner": self.owner},
            ).status_code,
            403,
        )

    @patch("concierge.urlopen")
    def test_unknown_question(self, call):
        os.environ["GROQ_API_KEY"] = "example"
        call.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"Take a walking tour."}}]}'
        )
        self.assertEqual(
            self.send("What can I do in Jaipur?")["answer"], "Take a walking tour."
        )
        self.assertNotIn("example", self.client.get("/api/health").text)
