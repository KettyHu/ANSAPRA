"""JSON persistence for the adaptive engine.

The rest of ANSAPRA already stores users in a JSON file, so the adaptive layer
does the same instead of introducing a database the host cannot back up.
Layout::

    data/adaptive/papers/<paper_id>.json    unitised paper (source of truth)
    data/adaptive/users/<user_key>.json     theta, mastery, Elo, bandit stats
    data/adaptive/events/<user_key>.jsonl   append-only interaction log

Writes are atomic (temp file + os.replace) and guarded by one process lock.
"""

import hashlib
import json
import os
import threading
import time

_LOCK = threading.RLock()


def user_key(raw):
    raw = (raw or "anonymous").strip().lower()
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


class Store:
    def __init__(self, root=None):
        base = root or os.path.join(os.getcwd(), "data", "adaptive")
        self.root = base
        self.papers_dir = os.path.join(base, "papers")
        self.users_dir = os.path.join(base, "users")
        self.events_dir = os.path.join(base, "events")
        for path in (self.papers_dir, self.users_dir, self.events_dir):
            os.makedirs(path, exist_ok=True)

    # ------------------------------------------------------------------ io
    @staticmethod
    def _read(path, default):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return default

    @staticmethod
    def _write(path, payload):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp, path)

    # --------------------------------------------------------------- paper
    def paper_path(self, paper_id):
        safe = "".join(c for c in str(paper_id) if c.isalnum() or c in "-_")[:32]
        return os.path.join(self.papers_dir, safe + ".json")

    def save_paper(self, paper):
        with _LOCK:
            self._write(self.paper_path(paper["paper_id"]), paper)
        return paper["paper_id"]

    def load_paper(self, paper_id):
        return self._read(self.paper_path(paper_id), None)

    # ---------------------------------------------------------------- user
    def user_path(self, key):
        return os.path.join(self.users_dir, user_key(key) + ".json")

    def load_user(self, key):
        return self._read(self.user_path(key), None)

    def save_user(self, key, state):
        with _LOCK:
            state["updated"] = time.time()
            self._write(self.user_path(key), state)

    # -------------------------------------------------------------- events
    def append_event(self, key, event):
        path = os.path.join(self.events_dir, user_key(key) + ".jsonl")
        row = dict(event)
        row.setdefault("ts", time.time())
        with _LOCK:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def recent_events(self, key, limit=50):
        path = os.path.join(self.events_dir, user_key(key) + ".jsonl")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()[-limit:]
        except (FileNotFoundError, OSError):
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out