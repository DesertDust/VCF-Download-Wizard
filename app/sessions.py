"""In-memory session store.

VM credentials are used once to open the SSH connection and are never stored.
Tool credentials (activation code / token / sudo password) live only in this
process' memory for the lifetime of the browser session and are wiped on
logout, idle timeout or pod restart.
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

from .tool import ToolService


@dataclass
class Session:
    id: str
    remote: object
    tool: ToolService
    host: str
    username: str
    created: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    lock: threading.RLock = field(default_factory=threading.RLock)
    # secrets kept in memory only
    depot_credential: str | None = None
    depot_credential_kind: str | None = None     # "activation" | "token"
    sudo_password: str | None = None
    proxy_password: str | None = None
    # non-secret preferences
    settings: dict = field(default_factory=dict)
    depot_id: str | None = None
    profile_id: str | None = None           # server-side profile (VM + user)
    credential_remembered: bool = False

    def wipe(self) -> None:
        self.depot_credential = None
        self.depot_credential_kind = None
        self.sudo_password = None
        self.proxy_password = None
        try:
            self.remote.close()
        except Exception:  # noqa: BLE001
            pass


class SessionStore:
    def __init__(self, idle_timeout: float = 1800, max_sessions: int = 50):
        self.idle_timeout = idle_timeout
        self.max_sessions = max_sessions
        self._s: dict[str, Session] = {}
        self._lock = threading.Lock()

    def create(self, remote, tool: ToolService, host: str, username: str) -> Session:
        self.reap()
        with self._lock:
            if len(self._s) >= self.max_sessions:
                oldest = min(self._s.values(), key=lambda s: s.last_seen)
                self._s.pop(oldest.id).wipe()
            sid = secrets.token_urlsafe(32)
            s = Session(id=sid, remote=remote, tool=tool, host=host, username=username)
            self._s[sid] = s
            return s

    def get(self, sid: str | None) -> Session | None:
        if not sid:
            return None
        with self._lock:
            s = self._s.get(sid)
            if s and time.time() - s.last_seen > self.idle_timeout:
                self._s.pop(sid, None)
                s.wipe()
                return None
            if s:
                s.last_seen = time.time()
            return s

    def destroy(self, sid: str | None) -> None:
        with self._lock:
            s = self._s.pop(sid or "", None)
        if s:
            s.wipe()

    def reap(self) -> int:
        now = time.time()
        with self._lock:
            dead = [k for k, s in self._s.items() if now - s.last_seen > self.idle_timeout]
            gone = [self._s.pop(k) for k in dead]
        for s in gone:
            s.wipe()
        return len(gone)

    def count(self) -> int:
        return len(self._s)

    def close_all(self) -> None:
        with self._lock:
            items = list(self._s.values())
            self._s.clear()
        for s in items:
            s.wipe()
