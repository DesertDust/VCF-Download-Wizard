"""Remote execution backends.

`SSHRemote` talks to the target VM with paramiko. `LocalRemote` runs the same
shell commands locally and is used by the test-suite (and could be used when the
app runs directly on the depot VM).
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import socket
import subprocess
from dataclasses import dataclass

import paramiko


class RemoteError(RuntimeError):
    pass


@dataclass
class Result:
    rc: int
    out: str
    err: str = ""

    @property
    def output(self) -> str:
        return self.out + (("\n" + self.err) if self.err.strip() else "")


class LocalRemote:
    def __init__(self, home: str):
        os.makedirs(home, exist_ok=True)
        self.home = home
        self.username = os.environ.get("USER", "local")
        self.host = "localhost"

    def run(self, command: str, timeout: float = 120, stdin: bytes | None = None) -> Result:
        try:
            p = subprocess.run(["bash", "-c", command], input=stdin, capture_output=True, timeout=timeout,
                               env={**os.environ, "HOME": self.home})
        except subprocess.TimeoutExpired:
            return Result(124, "", f"timed out after {timeout}s")
        return Result(p.returncode, p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace"))

    def write_file(self, path: str, data: str | bytes, mode: int = 0o600) -> None:
        b = data.encode() if isinstance(data, str) else data
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(b)
        os.chmod(path, mode)

    def write_stream(self, path: str, fileobj, mode: int = 0o644) -> int:
        n = 0
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "wb") as f:
            while chunk := fileobj.read(1024 * 1024):
                f.write(chunk)
                n += len(chunk)
        return n

    def read_bytes(self, path: str, offset: int = 0, limit: int = 256 * 1024) -> bytes:
        try:
            with open(path, "rb") as f:
                f.seek(offset)
                return f.read(limit)
        except FileNotFoundError:
            return b""

    def close(self) -> None:
        pass


def host_key_fingerprint(key: paramiko.PKey) -> str:
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def scan_host_key(host: str, port: int = 22, timeout: float = 8) -> dict:
    """Fetch the server host key without authenticating (trust-on-first-use prompt)."""
    sock = socket.create_connection((host, port), timeout=timeout)
    t = paramiko.Transport(sock)
    try:
        t.start_client(timeout=timeout)
        key = t.get_remote_server_key()
        return {"type": key.get_name(), "fingerprint": host_key_fingerprint(key)}
    finally:
        t.close()


class _PinnedKeyPolicy(paramiko.MissingHostKeyPolicy):
    def __init__(self, expected: str | None):
        self.expected = expected
        self.seen: str | None = None

    def missing_host_key(self, client, hostname, key):
        self.seen = host_key_fingerprint(key)
        if self.expected and self.seen != self.expected:
            raise RemoteError(f"Host key mismatch for {hostname}: got {self.seen}, expected {self.expected}")


class SSHRemote:
    """Credentials are only used for this connection and are never stored."""

    def __init__(self, host: str, port: int, username: str, password: str | None = None,
                 private_key: str | None = None, key_passphrase: str | None = None,
                 expected_fingerprint: str | None = None, timeout: float = 15):
        self.host, self.port, self.username = host, port, username
        self._client = paramiko.SSHClient()
        policy = _PinnedKeyPolicy(expected_fingerprint)
        self._client.set_missing_host_key_policy(policy)
        pkey = None
        if private_key:
            pkey = _load_pkey(private_key, key_passphrase)
        try:
            self._client.connect(host, port=port, username=username, password=password or None, pkey=pkey,
                                 timeout=timeout, banner_timeout=timeout, auth_timeout=timeout,
                                 allow_agent=False, look_for_keys=False)
        except paramiko.AuthenticationException as exc:
            raise RemoteError("Authentication failed - check username/password/key") from exc
        except (OSError, paramiko.SSHException) as exc:
            raise RemoteError(f"SSH connection to {host}:{port} failed: {exc}") from exc
        self.fingerprint = policy.seen
        import threading
        self._sftp_lock = threading.Lock()
        transport = self._client.get_transport()
        transport.set_keepalive(30)
        self._sftp = self._client.open_sftp()
        self.home = self.run("printf %s \"$HOME\"").out.strip() or f"/home/{username}"

    def run(self, command: str, timeout: float = 120, stdin: bytes | None = None) -> Result:
        try:
            chan_in, chan_out, chan_err = self._client.exec_command(command, timeout=timeout)
            chan_out.channel.set_combine_stderr(True)  # avoid stderr-window deadlock on chatty commands
            if stdin is not None:
                chan_in.write(stdin)
                chan_in.flush()
            chan_in.channel.shutdown_write()
            out = chan_out.read().decode(errors="replace")
            err = chan_err.read().decode(errors="replace")
            rc = chan_out.channel.recv_exit_status()
            return Result(rc, out, err)
        except socket.timeout:
            return Result(124, "", f"timed out after {timeout}s")
        except paramiko.SSHException as exc:
            raise RemoteError(f"SSH error: {exc}") from exc

    def write_file(self, path: str, data: str | bytes, mode: int = 0o600) -> None:
        b = data.encode() if isinstance(data, str) else data
        with self._sftp_lock, self._sftp.open(path, "wb") as f:
            self._sftp.chmod(path, mode)  # restrict before writing content
            f.write(b)

    def write_stream(self, path: str, fileobj, mode: int = 0o644) -> int:
        n = 0
        sftp = self._client.open_sftp()  # dedicated channel: big uploads must not block log polling
        try:
            with sftp.open(path, "wb") as f:
                f.set_pipelined(True)
                while chunk := fileobj.read(1024 * 1024):
                    f.write(chunk)
                    n += len(chunk)
            sftp.chmod(path, mode)
        finally:
            sftp.close()
        return n

    def read_bytes(self, path: str, offset: int = 0, limit: int = 256 * 1024) -> bytes:
        try:
            with self._sftp_lock, self._sftp.open(path, "rb") as f:
                f.seek(offset)
                return f.read(limit)
        except (FileNotFoundError, IOError):
            return b""

    def close(self) -> None:
        try:
            self._sftp.close()
        finally:
            self._client.close()


def _load_pkey(text: str, passphrase: str | None) -> paramiko.PKey:
    last: Exception | None = None
    for cls in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return cls.from_private_key(io.StringIO(text), password=passphrase or None)
        except Exception as exc:  # noqa: BLE001 - try next key type
            last = exc
    raise RemoteError(f"Could not load private key: {last}")
