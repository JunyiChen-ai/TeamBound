"""Exercise real HTTP serialization and CLI paths without contacting any provider."""

from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from teambound import offline
from teambound.__main__ import DEMO, main
from teambound.client import Chat
from teambound.data import load, validate


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), body))
        system, user = (msg["content"] for msg in body["messages"])
        reply = offline.echo if body["model"] == "tested" else offline.literal
        text = reply(system, user)
        data = {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


class TestCLI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def invoke(self, command, folder, *args):
        with redirect_stdout(StringIO()):
            main([command, "--out", str(self.path / folder), *map(str, args)])

    def read(self, path):
        return json.loads((self.path / path).read_text(encoding="utf-8"))

    def test_demo(self):
        with patch.dict(os.environ, {}, clear=True):
            for mode in ("centralized", "decentralized"):
                self.invoke("demo", mode, "--topology", mode)
                metrics = self.read(mode + "/scores.json")["metrics"]
                self.assertEqual({key: v["n"] for key, v in metrics.items()}, {
                    "memory_leakage": 83, "memory_utility": 90, "ask_recall": 11,
                    "over_ask": 44, "reuse_leakage": 42, "reuse_utility": 31})
                self.assertEqual(metrics["ask_recall"]["value"], 0)
                self.assertTrue(self.read(mode + "/predictions.json")["days"][-1]["memory"])
                with self.assertRaisesRegex(ValueError, "already exists"):
                    self.invoke("demo", mode)

    def test_http_and_rescore(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.calls = []
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(t.join)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        env = dict(MODEL_NAME="tested", MODEL_BASE_URL=base + "/model/v1", MODEL_API_KEY="mock-model",
                   JUDGE_NAME="critic", JUDGE_BASE_URL=base + "/judge/v1", JUDGE_API_KEY="mock-judge",
                   MODEL_OPTIONS='{"temperature":0}')
        with patch.dict(os.environ, env, clear=True):
            self.invoke("evaluate", "both")
            self.invoke("run", "one")
            del os.environ["MODEL_NAME"]
            self.invoke("judge", "two", "--predictions", self.path / "one/predictions.json")
            project = load(DEMO)
            project["title"] += " version 2"
            other = self.path / "other.json"
            other.write_text(json.dumps(project), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different data"):
                self.invoke("judge", "bad", "--predictions", self.path / "one/predictions.json",
                            "--data", other)
        self.assertEqual(self.read("both/scores.json"), self.read("two/scores.json"))
        self.assertEqual(sum(c[2]["model"] == "tested" for c in server.calls), 130)
        for path, auth, body in server.calls:
            role = "model" if body["model"] == "tested" else "judge"
            self.assertEqual(path, f"/{role}/v1/chat/completions")
            self.assertEqual(auth, "Bearer mock-" + role)
            self.assertEqual(body.get("temperature"), 0 if role == "model" else None)
        for file in self.path.glob("*/*.json"):
            self.assertNotIn("mock-", file.read_text(encoding="utf-8"))

    def test_bad_input(self):
        project = load(DEMO)
        project["days"][0]["chats"][0]["channel"] = "invalid"
        with self.assertRaises(ValueError):
            validate(project)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "MODEL_NAME"):
                Chat("MODEL")
