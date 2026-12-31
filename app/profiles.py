"""Server-side memory of the wizard (per VM + user), so nothing has to be typed twice.

Stored in $DATA_DIR/profiles.json (a Kubernetes PersistentVolume in production):
  * connection: host, port, username, trusted SSH host-key fingerprint
  * settings:   tool folder, depot store, proxy (no password), CEIP choice, depot web server settings
  * ui:         last download filters and wizard position
  * secrets:    the Broadcom activation code / download token - encrypted with Fernet (AES-128-CBC + HMAC)

The VM password is never stored. The encryption key comes from $VCFW_SECRET_KEY (a Kubernetes Secret) or is
generated once into $DATA_DIR/secret.key (0600). A saved code is only handed to a session after that session
has logged in to the same VM as the same user over SSH.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("vcfw.profiles")

SETTINGS_KEYS = {"tool_folder", "depot_store", "proxy_server", "proxy_user", "proxy_https", "ceip", "depot_web",
                 "repo", "export", "cleanup", "release_boms", "bundle_index"}
UI_MAX_BYTES = 64 * 1024


def profile_id(host: str, port: int, username: str) -> str:
    return f"{username.strip().lower()}@{host.strip().lower()}:{int(port)}"


class ProfileStore:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        self.path = os.path.join(data_dir, "profiles.json")
        self._lock = threading.Lock()
        self.persistent = True
        try:
            os.makedirs(data_dir, mode=0o700, exist_ok=True)
            if not os.access(data_dir, os.W_OK):
                raise PermissionError(data_dir)
        except OSError as exc:
            log.warning("profile store %s not writable (%s) - settings are kept in memory only", data_dir, exc)
            self.persistent = False
        self._fernet = Fernet(self._load_key())
        self._data = self._read()

    # ------------------------------------------------------------ storage
    def _load_key(self) -> bytes:
        env = os.environ.get("VCFW_SECRET_KEY", "").strip()
        if env:
            return env.encode()
        kp = os.path.join(self.dir, "secret.key")
        if self.persistent:
            try:
                with open(kp, "rb") as f:
                    return f.read().strip()
            except FileNotFoundError:
                key = Fernet.generate_key()
                fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(key)
                return key
        return Fernet.generate_key()

    def _read(self) -> dict:
        if self.persistent and os.path.exists(self.path):
            try:
                with open(self.path) as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("profiles"), dict):
                    return data
            except (OSError, json.JSONDecodeError) as exc:
                log.error("could not read %s: %s - starting empty", self.path, exc)
        return {"version": 1, "profiles": {}, "last": None}

    def _write(self) -> None:
        if not self.persistent:
            return
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self._data, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def _profile(self, pid: str) -> dict:
        p = self._data["profiles"].get(pid)
        if p is None:
            raise KeyError(pid)
        return p

    # ------------------------------------------------------------ public API
    def remember_connection(self, host: str, port: int, username: str, fingerprint: str | None) -> str:
        pid = profile_id(host, port, username)
        with self._lock:
            p = self._data["profiles"].setdefault(pid, {"settings": {}, "ui": {}, "secrets": {}})
            p.update(id=pid, host=host.strip(), port=int(port), username=username.strip(), updated=time.time())
            if fingerprint:
                p["fingerprint"] = fingerprint
            self._data["last"] = pid
            self._write()
        return pid

    def get(self, pid: str) -> dict | None:
        with self._lock:
            p = self._data["profiles"].get(pid)
            return json.loads(json.dumps(p)) if p else None

    def last(self) -> dict | None:
        pid = self._data.get("last")
        return self.public(pid) if pid else None

    def public(self, pid: str) -> dict | None:
        p = self.get(pid)
        if not p:
            return None
        st = p.get("settings", {})
        return {"id": pid, "host": p["host"], "port": p["port"], "username": p["username"], "label": p.get("label"),
                "fingerprint": p.get("fingerprint"), "has_credential": bool(p.get("secrets", {}).get("credential")),
                "credential_kind": p.get("secrets", {}).get("kind"), "updated": p.get("updated"),
                "summary": {"tool_folder": st.get("tool_folder"), "depot_store": st.get("depot_store"),
                            "repo_url": (st.get("repo") or {}).get("url")}}

    def set_label(self, pid: str, label: str | None) -> None:
        with self._lock:
            p = self._profile(pid)
            if label:
                p["label"] = label.strip()[:80]
            else:
                p.pop("label", None)
            self._write()

    def list_public(self) -> list[dict]:
        ids = sorted(self._data["profiles"], key=lambda k: -self._data["profiles"][k].get("updated", 0))
        return [self.public(i) for i in ids]

    def update_settings(self, pid: str, settings: dict) -> dict:
        with self._lock:
            p = self._profile(pid)
            for k, v in settings.items():
                if k in SETTINGS_KEYS:
                    if v in (None, ""):
                        p["settings"].pop(k, None)
                    else:
                        p["settings"][k] = v
            p["updated"] = time.time()
            self._write()
            return dict(p["settings"])

    def set_ui(self, pid: str, ui: dict) -> dict:
        if len(json.dumps(ui)) > UI_MAX_BYTES:
            raise ValueError("ui state too large")
        with self._lock:
            p = self._profile(pid)
            p["ui"] = {**p.get("ui", {}), **ui}
            if len(json.dumps(p["ui"])) > UI_MAX_BYTES:
                raise ValueError("ui state too large")
            self._write()
            return dict(p["ui"])

    def set_secret(self, pid: str, kind: str, value: str) -> None:
        with self._lock:
            p = self._profile(pid)
            p["secrets"] = {"kind": kind, "credential": self._fernet.encrypt(value.encode()).decode()}
            self._write()

    def get_secret(self, pid: str) -> tuple[str, str] | None:
        p = self.get(pid)
        sec = (p or {}).get("secrets") or {}
        if not sec.get("credential"):
            return None
        try:
            return sec["kind"], self._fernet.decrypt(sec["credential"].encode()).decode()
        except InvalidToken:
            log.warning("saved credential for %s cannot be decrypted (key changed?) - ignoring it", pid)
            return None

    def clear_secret(self, pid: str) -> None:
        with self._lock:
            p = self._data["profiles"].get(pid)
            if p:
                p["secrets"] = {}
                self._write()

    def delete(self, pid: str) -> None:
        with self._lock:
            self._data["profiles"].pop(pid, None)
            if self._data.get("last") == pid:
                self._data["last"] = None
            self._write()
