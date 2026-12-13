"""Read Codex's local thread index and append-only public response events."""
import json
import os
import sqlite3
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from threading import Lock

HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
_lock = Lock()


@lru_cache(maxsize=48)
def _cursor(path, inode, child):
    return dict(offset=0, own=not child, status="idle", steps=0, posts=[], inbox=[])


def _events(path, child):
    stat = path.stat()
    state = _cursor(path, stat.st_ino, child)
    if stat.st_size < state["offset"]:
        _cursor.cache_clear()
        state = _cursor(path, stat.st_ino, child)
    with path.open("rb") as stream:
        stream.seek(state["offset"])
        for line in stream:
            if not line.endswith(b"\n"):  # wait for the next write
                break
            state["offset"] += len(line)
            if b'"response_item"' not in line and b'"event_msg"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
                continue
            item = event["payload"]
            kind = item.get("type")
            when = event.get("timestamp")
            if event["type"] == "event_msg":
                if kind == "task_started":
                    # Forks replay the parent's turns with new timestamps.
                    if (item.get("turn_attribution") or {}).get("initiating_agent_path"):
                        state["own"] = True
                    state["status"] = "working"
                elif kind == "task_complete":
                    state["status"] = "done"
                elif kind in ("turn_aborted", "task_failed", "error"):
                    state["status"] = "failed"
            elif event["type"] == "response_item" and when:
                if kind == "agent_message":
                    recipient = item.get("recipient")
                    if recipient == child or not child:
                        state["own"] = True
                        body = "".join(c.get("text", "") for c in item.get("content", [])
                                       if c.get("type") == "input_text")
                        if body.startswith(("Message Type: MESSAGE", "Message Type: NEW_TASK")):
                            text = body.partition("Payload:\n")[2].strip()
                            label = "Task assigned" if "NEW_TASK" in body[:25] else "Message sent"
                            state["inbox"].append((when, item.get("author"), text or label))
                elif state["own"] and kind in ("function_call", "custom_tool_call"):
                    state["steps"] += 1
                elif (state["own"] and kind == "message" and item.get("role") == "assistant"
                      and item.get("phase") in ("commentary", "final_answer")):
                    text = "".join(c.get("text", "") for c in item.get("content", [])
                                   if c.get("type") == "output_text")
                    if text.strip():
                        state["posts"].append((when, text))
    return state


def read(session_id=None):
    """Select one root and its direct workers, excluding system review threads."""
    db = HOME / "state_5.sqlite"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        if session_id is None:
            row = conn.execute("SELECT id FROM threads WHERE archived=0 AND source NOT LIKE '%subagent%' "
                               "ORDER BY updated_at_ms DESC LIMIT 1").fetchone()
            if not row:
                raise FileNotFoundError("No Codex sessions")
            session_id = row[0]
        rows = conn.execute("""
            SELECT id,rollout_path,agent_path,model FROM threads
            WHERE (id=? AND source NOT LIKE '%subagent%') OR
                CASE WHEN json_valid(source) THEN
                    json_extract(source,'$.subagent.thread_spawn.parent_thread_id')=? END
            ORDER BY id!=?, created_at_ms, id
        """, (session_id,) * 3).fetchall()
    members, inbox = {}, []
    with _lock:
        for uid, filename, agent, model in rows:
            path = Path(filename).resolve()
            if not path.is_relative_to(HOME / "sessions") or not path.is_file():
                continue
            agent = "/root" if uid == session_id else agent or "/root/" + uid[:12]
            data = _events(path, agent if uid != session_id else None)
            name = agent.rsplit("/", 1)[-1]
            status = data["status"]
            if status == "working" and time.time() - path.stat().st_mtime > 300:
                status = "idle"
            members[agent] = dict(id=uid, name=name, model=model or "", status=status,
                                  steps=data["steps"], posts=data["posts"].copy())
            inbox.extend((ts, sender, name, text) for ts, sender, text in data["inbox"])
    if "/root" not in members:
        raise FileNotFoundError("Codex session unavailable")
    for ts, sender, name, text in inbox:
        if sender in members:
            members[sender]["posts"].append((ts, f"@{name} {text}"))
    for member in members.values():
        member["posts"].sort()
    return session_id, list(members.values())


def recent():
    db = (HOME / "state_5.sqlite").as_uri()
    conn = sqlite3.connect(db + "?mode=ro", uri=True)
    try:
        return [r[0] for r in conn.execute(
            "SELECT id FROM threads WHERE archived=0 AND source NOT LIKE '%subagent%' "
            "ORDER BY updated_at_ms DESC LIMIT 50")]
    finally:
        conn.close()


def resolve(files):
    with closing(sqlite3.connect((HOME / "state_5.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        roots = [uid for uid, path in db.execute(
            "SELECT id,rollout_path FROM threads WHERE archived=0 AND source NOT LIKE '%subagent%'"
        ) if path in files]
    return roots[0] if len(roots) == 1 else None
