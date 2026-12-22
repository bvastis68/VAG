"""Signed turret commands (Prompt 8).

Plain English: the phone app signs every command that could make the turret MORE active (arm, test fire,
settings, clear fault) with a secret key that only the app and the turret know. The turret ignores those
commands unless the signature checks out, is fresh (30 s) and has not been seen before. So a device that
merely has MQTT access (a compromised smart plug, a guest's laptop) cannot arm the turret.

Commands that only make it SAFER (stop, disarm) are accepted unsigned, on purpose: Home Assistant, the phone
notification buttons and any future panic button must always be able to stop it.

Key: 32+ random bytes, hex, in /etc/turret/secrets.env as TURRET_CMD_KEY (same value for app and turret).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections import OrderedDict

SAFE_UNSIGNED = frozenset({"stop", "disarm"})
MAX_SKEW_S = 30.0


def _body(msg: dict) -> bytes:
    return json.dumps({k: v for k, v in msg.items() if k != "sig"}, sort_keys=True,
                      separators=(",", ":")).encode()


def load_key(hex_key: str | None) -> bytes | None:
    if not hex_key:
        return None
    try:
        key = bytes.fromhex(hex_key.strip())
    except ValueError:
        return None
    return key if len(key) >= 32 else None


def sign(key: bytes, msg: dict, now: float | None = None) -> dict:
    out = dict(msg, ts=round(now if now is not None else time.time(), 3), nonce=secrets.token_hex(12))
    out["sig"] = hmac.new(key, _body(out), hashlib.sha256).hexdigest()
    return out


class Nonces:
    """Remembers recent nonces so a captured command can't be replayed."""

    def __init__(self, size=2048):
        self.seen: OrderedDict[str, float] = OrderedDict()
        self.size = size

    def add(self, nonce: str) -> bool:
        if nonce in self.seen:
            return False
        self.seen[nonce] = time.time()
        while len(self.seen) > self.size:
            self.seen.popitem(last=False)
        return True


def verify(key: bytes | None, msg: dict, now: float, nonces: Nonces) -> tuple[bool, str]:
    """(accepted, reason). Unsigned stop/disarm are always accepted."""
    cmd = msg.get("cmd")
    if cmd in SAFE_UNSIGNED and "sig" not in msg:
        return True, "safe_unsigned"
    if key is None:
        return False, "no_cmd_key_on_turret"
    sig, ts, nonce = msg.get("sig"), msg.get("ts"), msg.get("nonce")
    if not isinstance(sig, str) or not isinstance(ts, (int, float)) or not isinstance(nonce, str):
        return False, "unsigned"
    if not hmac.compare_digest(hmac.new(key, _body(msg), hashlib.sha256).hexdigest(), sig):
        return False, "bad_signature"
    if abs(now - ts) > MAX_SKEW_S:
        return False, "stale_or_clock_wrong"
    if not nonces.add(nonce):
        return False, "replay"
    return True, "signed"
