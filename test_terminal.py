"""PTY smoke test. Stub only the interactive CLI, use synthetic session data."""
import os
import sqlite3
from pathlib import Path
import pty
import select
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent


class Popup(unittest.TestCase):
    def exercise(self, source, app):
        with tempfile.TemporaryDirectory() as tmp:
            sessions = Path(tmp) / "sessions"
            sessions.mkdir()
            (sessions / "demo.jsonl").write_text('{"type":"session","id":"demo"}\n')
            db = sqlite3.connect(Path(tmp) / "state_5.sqlite")
            db.execute("CREATE TABLE threads(id,rollout_path,agent_path,model,source,archived,updated_at_ms,created_at_ms)")
            db.execute("INSERT INTO threads VALUES ('demo', ?, '/root', 'test', 'cli', 0, 1, 1)",
                       (str(sessions / "demo.jsonl"),))
            db.commit()
            db.close()
            stub = Path(tmp) / app
            stub.write_text('#!/bin/sh\necho CHAT_READY\nread line\n')
            stub.chmod(0o700)
            pid, fd = pty.fork()
            if pid == 0:
                os.environ.update(CODEX_HOME=tmp, PRIME_AGENT_CODING_AGENT_DIR=tmp,
                                  PATH=tmp+":"+os.environ["PATH"], TERM="xterm-256color")
                os.execv(HERE/"swarm", ["swarm", source])
            def expect(word):
                end = time.monotonic()+5
                data = b""
                while time.monotonic() < end:
                    if select.select([fd], [], [], .1)[0]:
                        try:
                            data += os.read(fd, 65536)
                        except OSError:
                            break
                        if word in data:
                            return
                self.fail(f"Missing {word!r} in {len(data)} terminal bytes")
            try:
                expect(b"CHAT_READY")
                os.write(fd,b"\x1bb")
                expect(source.upper().encode())
                os.write(fd,b"3")
                expect("◆".encode())
                os.write(fd,b"\x1b")
                expect(b"CHAT_READY")
                os.write(fd,b"\r")
            finally:
                os.close(fd)
                os.waitpid(pid,0)

    def test_codex(self):
        self.exercise("codex","codex")

    def test_prime(self):
        self.exercise("prime","prime-local")


if __name__ == "__main__":
    unittest.main()
