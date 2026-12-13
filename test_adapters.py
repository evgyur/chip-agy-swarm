import json
from pathlib import Path
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch

from adapters import prime, codex


class Logs(TestCase):
    def test_codex_partial_and_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.jsonl"
            p.write_text('{"type":"response_item","payload":null}\n{"type":"event_msg",')
            self.assertEqual(codex._events(p,None)["status"],"idle")
            with p.open("a") as out:
                out.write('"payload":{"type":"task_started"}}\n')
            self.assertEqual(codex._events(p,None)["status"],"working")

    def test_prime_exit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(prime,"BASE",Path(tmp)):
            root = Path(tmp)/"sessions"
            root.mkdir()
            (root/"a.jsonl").write_text('{}\n')
            artifacts = Path(tmp)/"session-artifacts/a"
            child = artifacts/"sub-test"
            child.mkdir(parents=True)
            (child/"w.jsonl").write_text('{"type":"session","id":"w"}\n{"type":"message","message":{"role":"user"}}\n')
            for kind,status in [("child-exited","done"), ("child-failed","failed")]:
                event = {"kind":"message","class":kind,"meta":{"childId":"w"},"arrivedAtMs":time.time()*1000+100}
                (artifacts/"inbox.jsonl").write_text('{"kind":"message","class":"agent-message","meta":null}\n'+json.dumps(event))
                self.assertEqual(prime.read("a")[1][1]["status"],status)
