import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from queuewatch.app import create_app
from queuewatch.snapshot_file import load_snapshot


class SnapshotFileTest(unittest.TestCase):
    def test_api_reads_snapshot_without_modifying_file(self):
        payload = {"workers": [{"name": "w1", "status": "online", "queues": ["email"]}],
                   "queues": [{"name": "email", "depth": 2}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            original = path.read_bytes()
            with TestClient(create_app(load_snapshot(path))) as client:
                self.assertEqual(client.get("/workers").json(), payload["workers"])
                self.assertEqual(client.get("/queues").json(), payload["queues"])
            self.assertEqual(path.read_bytes(), original)

    def test_invalid_inputs_are_rejected(self):
        cases = [b'not json', b'{"workers":[],"queues":[{"name":"q","depth":-1}]}',
                 b'{"workers":[],"queues":[{"name":"q","depth":true}]}',
                 b'{"workers":[],"queues":[],"extra":1}', b'{}']
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            for data in cases:
                with self.subTest(data=data):
                    path.write_bytes(data)
                    with self.assertRaises(ValidationError):
                        load_snapshot(path)
            with self.assertRaises(FileNotFoundError):
                load_snapshot(path.parent / "missing.json")

    def test_ambiguous_names_are_rejected(self):
        worker = {"name": "w", "status": "online", "queues": ["q"]}
        queue = {"name": "q", "depth": 1}
        cases = [
            {"workers": [worker, worker], "queues": []},
            {"workers": [], "queues": [queue, queue]},
            {"workers": [{**worker, "queues": [""]}], "queues": []},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            for payload in cases:
                with self.subTest(payload=payload):
                    path.write_text(json.dumps(payload), encoding="utf-8")
                    with self.assertRaises(ValidationError):
                        load_snapshot(path)

    def test_environment_configures_default_app(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text('{"workers":[],"queues":[{"name":"q","depth":4}]}')
            with patch.dict("os.environ", {"QUEUEWATCH_SNAPSHOT": str(path)}):
                result = subprocess.run([sys.executable, "-c", "from queuewatch.app import app; from fastapi.testclient import TestClient; print(TestClient(app).get('/queues').json())"], capture_output=True, text=True, check=True)
            self.assertIn("'depth': 4", result.stdout)
