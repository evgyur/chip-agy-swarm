"""Read-only projection of a Prime Local root and its direct workers."""

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(os.environ.get("PRIME_AGENT_CODING_AGENT_DIR", Path.home() / ".local/share/prime-local/agent")).expanduser()


def _rows(path):
    if not path.is_file() or path.is_symlink():
        return
    with path.open("rb") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                continue  # Concurrent append.
            if isinstance(row, dict):
                yield row


def _member(path, name):
    member = dict(id=path.stem, name=name, model="", steps=0, posts=[], status="idle")
    for row in _rows(path):
        kind = row.get("type")
        if kind == "session_info" and name != "root" and row.get("name"):
            member["name"] = row["name"]
        elif kind == "model_change":
            member["model"] = row.get("modelId", "")
        elif kind == "message":
            msg = row.get("message") or {}
            if msg.get("role") == "user":
                member["status"] = "working"
            if msg.get("role") != "assistant":
                continue
            member["steps"] += 1
            member["model"] = msg.get("model") or member["model"]
            member["status"] = {"stop": "done", "error": "failed", "aborted": "idle"}.get(
                msg.get("stopReason"), "working"
            )
            blocks = msg.get("content") or []
            text = blocks if isinstance(blocks, str) else "\n".join(
                b["text"] for b in blocks if b.get("type") == "text" and b.get("text")
            )
            if text.strip() and row.get("timestamp"):
                member["posts"].append((row["timestamp"], text.strip()))
    if member["status"] == "working" and time.time() - path.stat().st_mtime > 300:
        member["status"] = "idle"
    return member


def read(session_id=None):
    sessions = BASE / "sessions"
    if session_id is None:
        latest = max(sessions.glob("*.jsonl"), key=lambda p: p.stat().st_mtime_ns, default=None)
        if latest is None:
            raise FileNotFoundError("No Prime Local sessions")
        session_id = latest.stem
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", session_id):
        raise ValueError("Invalid Prime session ID")
    root = sessions / f"{session_id}.jsonl"
    if not root.is_file() or root.is_symlink():
        raise FileNotFoundError("Unknown Prime Local session")
    artifacts = BASE / "session-artifacts" / session_id
    members = {session_id: _member(root, "root")}
    inboxes = [(artifacts / "inbox.jsonl", "root")]
    terminal = {}
    for path in sorted(artifacts.glob("sub-*/*.jsonl")):
        header = next(_rows(path), {})
        if header.get("type") != "session" or header.get("id") != path.stem:
            continue
        child = _member(path, path.parent.name)
        members[path.stem] = child
        terminal[path.stem] = path.stat().st_mtime * 1000
        inboxes.append((artifacts / "session-artifacts" / path.stem / "inbox.jsonl", child["name"]))
    for inbox, target in inboxes:
        for row in _rows(inbox):
            if row.get("kind") != "message":
                continue
            if target == "root" and row.get("class") in ("child-exited","child-failed"):
                meta = row.get("meta") or {}
                if not isinstance(meta, dict):
                    continue
                names = [uid for uid in terminal if members[uid]["name"] in
                         (row.get("sender"), meta.get("sessionName"))]
                uid = meta.get("childId")
                if uid not in terminal and len(names) == 1:
                    uid = names[0]
                at = row.get("arrivedAtMs")
                if uid in terminal and isinstance(at,(int,float)) and at >= terminal[uid]:
                    terminal[uid] = at
                    members[uid]["status"] = "failed" if row["class"]=="child-failed" else "done"
                continue
            if row.get("class") != "agent-message":
                continue
            meta = row.get("meta")
            if not isinstance(meta, dict) or not isinstance(meta.get("from"), dict):
                continue
            sender = members.get(meta["from"].get("sessionId"))
            if sender and row.get("text") and row.get("arrivedAtMs"):
                stamp = datetime.fromtimestamp(row["arrivedAtMs"] / 1000, timezone.utc)
                sender["posts"].append((stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                                        f"@{target} {row['text']}"))
    for member in members.values():
        member["posts"].sort()
    return session_id, list(members.values())


def recent():
    paths = (BASE / "sessions").glob("*.jsonl")
    return [p.stem for p in sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:50]]


def resolve(files):
    roots = [Path(p).stem for p in files if Path(p).parent == BASE / "sessions"]
    return roots[0] if len(roots) == 1 else None
