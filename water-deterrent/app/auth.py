"""Sign-in for the phone app: scrypt password hashes, server-side sessions, lock-out after failed tries.

Stdlib only. Users live in a JSON file (chmod 600) managed with manage.py; passwords are never stored.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

ROLES = ("owner", "family")      # family: watch, history, STOP and disarm. owner: everything.
MIN_PASSWORD = 10
_N, _R, _P = 2 ** 14, 8, 1       # scrypt cost: ~50 ms on a Pi 5 (estimate)


def hash_password(pw: str, salt: bytes | None = None) -> dict:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return {"salt": salt.hex(), "hash": h.hex(), "n": _N, "r": _R, "p": _P}


def check_password(rec: dict, pw: str) -> bool:
    h = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(rec["salt"]), n=rec["n"], r=rec["r"], p=rec["p"],
                       dklen=32)
    return hmac.compare_digest(h.hex(), rec["hash"])


_DUMMY = hash_password("not-a-real-password")


class Users:
    def __init__(self, path):
        self.path = Path(path)

    def load(self) -> dict:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text())

    def save(self, users: dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(users, f, indent=1)
        os.replace(tmp, self.path)

    def set(self, name: str, password: str, role: str):
        if role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
        users = self.load()
        users[name] = dict(hash_password(password), role=role)
        self.save(users)

    def delete(self, name: str):
        users = self.load()
        users.pop(name, None)
        self.save(users)

    def verify(self, name: str, password: str) -> str | None:
        """Role if the password is right, else None. Same work either way (no user-exists timing leak)."""
        rec = self.load().get(name)
        ok = check_password(rec or _DUMMY, password)
        return rec["role"] if (rec and ok) else None


class Sessions:
    def __init__(self, ttl_s: float = 12 * 3600, idle_s: float = 3600):
        self.ttl, self.idle = ttl_s, idle_s
        self.lock = threading.Lock()
        self.s: dict[str, dict] = {}

    def create(self, user: str, role: str, now: float | None = None) -> str:
        now = now or time.time()
        tok = secrets.token_urlsafe(32)
        with self.lock:
            self.s[tok] = {"user": user, "role": role, "created": now, "seen": now}
        return tok

    def get(self, tok: str | None, now: float | None = None) -> dict | None:
        now = now or time.time()
        if not tok:
            return None
        with self.lock:
            sess = self.s.get(tok)
            if sess is None:
                return None
            if now - sess["created"] > self.ttl or now - sess["seen"] > self.idle:
                del self.s[tok]
                return None
            sess["seen"] = now
            return dict(sess)

    def drop(self, tok: str | None):
        with self.lock:
            self.s.pop(tok, None)

    def drop_user(self, user: str):
        with self.lock:
            for k in [k for k, v in self.s.items() if v["user"] == user]:
                del self.s[k]


class Limiter:
    """5 wrong passwords in 15 min (per user name, and per address) locks that key for 15 min."""

    def __init__(self, max_fail=5, window_s=900, lock_s=900):
        self.max, self.window, self.lock_s = max_fail, window_s, lock_s
        self.fails: dict[str, list[float]] = {}
        self.locked_until: dict[str, float] = {}
        self.lock = threading.Lock()

    def locked(self, key: str, now: float | None = None) -> float:
        now = now or time.time()
        with self.lock:
            return max(0.0, self.locked_until.get(key, 0.0) - now)

    def fail(self, key: str, now: float | None = None):
        now = now or time.time()
        with self.lock:
            f = [t for t in self.fails.get(key, []) if now - t < self.window] + [now]
            self.fails[key] = f
            if len(f) >= self.max:
                self.locked_until[key] = now + self.lock_s
                self.fails[key] = []

    def ok(self, key: str):
        with self.lock:
            self.fails.pop(key, None)
