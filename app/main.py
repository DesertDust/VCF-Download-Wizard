"""VCF Download Wizard - FastAPI application.

Copyright (c) ICTBIT. All rights reserved. Proprietary - see LICENSE.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import shlex
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Callable

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import __version__, licensing, storage
from . import depot_inventory as dinv
from .depot_web import DepotWebConfig, DepotWebError, render_nginx_conf, render_setup_script
from .profiles import SETTINGS_KEYS, ProfileStore
from .repo import RepoConfig, RepoError, render_export_script, render_repo_script, render_setup_sh, setup_sh_path
from .remote import RemoteError, SSHRemote, scan_host_key
from .sessions import Session, SessionStore
from .tool import ToolError, ToolService
from .vcfdt.builder import BuildError, build_command, build_raw
from .vcfdt import solutions
from .vcfdt.catalog import CATALOG, catalog_dict
from .vcfdt.parsers import explain, parse_release_versions, strip_ansi

APP_NAME = "VCF Download Wizard"
COOKIE = "vcfw_sid"
STATIC = Path(__file__).parent / "static"
log = logging.getLogger("vcfw")
audit = logging.getLogger("vcfw.audit")
q = shlex.quote

_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_FILENAME = re.compile(r"^[A-Za-z0-9._-]{1,200}$")
# new folder names: letters, digits, space . _ - + @ ; no slash, no leading '-' (option injection), not . / ..
_DIRNAME = re.compile(r"^(?!-)(?!\.{1,2}$)[A-Za-z0-9 ._+@-]{1,255}$")


# ------------------------------------------------------------------ models
class ScanIn(BaseModel):
    host: str
    port: int = 22


class LoginIn(BaseModel):
    host: str
    port: int = 22
    username: str
    password: str | None = None
    private_key: str | None = None
    key_passphrase: str | None = None
    fingerprint: str | None = None
    use_password_for_sudo: bool = True


class FolderIn(BaseModel):
    folder: str


class ExtractIn(BaseModel):
    tarball: str
    dest: str


class CredIn(BaseModel):
    kind: str = Field(pattern="^(activation|token)$")
    value: str
    remember: bool = True


class RunIn(BaseModel):
    command: str
    values: dict = {}
    background: bool | None = None
    title: str | None = None


class RawIn(BaseModel):
    path: list[str]
    values: dict = {}
    secret_names: list[str] = []
    background: bool = False


class DownloadIn(BaseModel):
    kind: str = Field(default="binaries", pattern="^(binaries|artifacts)$")
    ids: list[str]
    depot_store: str | None = None


class BatchItem(BaseModel):
    type: str = Field(pattern="^(binaries|artifacts|esx|metadata)$")
    ids: list[str] = []
    force: bool = False


class BatchIn(BaseModel):
    items: list[BatchItem]
    title: str | None = Field(default=None, max_length=120)
    expected_bytes: int | None = Field(default=None, ge=0, le=100 * 1024 ** 4)   # from the list sizes (estimate)


class LabelIn(BaseModel):
    label: str | None = Field(default=None, max_length=80)


class ExportIn(BaseModel):
    source: str
    dest: str
    include_apache: bool = True
    include_tool: bool = False        # pack the VCF Download Tool into the zip
    include_setup: bool = True        # save setup .sh next to the zip (and inside it): deploy without the Wizard


class RepoIn(BaseModel):
    server_name: str
    ip: str
    web_root: str = "/var/www/html"
    mode: str = "https-basic"
    username: str = "vcfdepot"
    port: int | None = None
    zip_path: str | None = None
    basic_password: str | None = None
    sudo_password: str | None = None
    cert_pem: str | None = None
    key_pem: str | None = None
    regenerate_cert: bool = False
    dry_run: bool = False


class CleanupRulesIn(BaseModel):
    keep_versions: int | None = Field(default=None, ge=1, le=20)
    min_age_days: int | None = Field(default=None, ge=0, le=3650)
    remove_incomplete: bool | None = None
    protect_releases: list[Annotated[str, StringConstraints(pattern=r"^\d+\.\d+(\.\d+){0,2}$")]] | None = \
        Field(default=None, max_length=20)
    never_clean: list[Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]{1,64}$")]] | None = \
        Field(default=None, max_length=100)
    pinned: list[Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]{1,64}\|\d{6,9}$")]] | None = \
        Field(default=None, max_length=2000)


class CleanupReleasesIn(BaseModel):
    releases: list[Annotated[str, StringConstraints(pattern=r"^\d+\.\d+(\.\d+){0,2}$")]] = Field(max_length=10)


class CleanupStartIn(BaseModel):
    keys: list[Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}\|\d{6,9}$")]] = \
        Field(min_length=1, max_length=2000)
    store: str | None = None
    sudo_password: str | None = None


class StorageIn(BaseModel):
    mount: str | None = None
    sudo_password: str | None = None
    dry_run: bool = False


class DepotWebIn(BaseModel):
    server_name: str
    ip: str
    depot_root: str
    mode: str = "https-basic"
    username: str = "vcfdepot"
    port: int | None = None
    basic_password: str | None = None
    sudo_password: str | None = None
    cert_pem: str | None = None
    key_pem: str | None = None
    regenerate_cert: bool = False


class CaIn(BaseModel):
    pem: str
    alias: str = "vcfw-proxy-ca"


# ------------------------------------------------------------------ app factory
def _default_factory(**kw):
    return SSHRemote(**kw)


def _default_data_dir() -> str:
    """~/.vcf-wizard-data; keeps using the pre-1.2 misspelled ~/.vcf-wizzard-data if only that exists."""
    new = os.path.join(os.path.expanduser("~"), ".vcf-wizard-data")
    old = os.path.join(os.path.expanduser("~"), ".vcf-wizzard-data")
    return old if os.path.isdir(old) and not os.path.exists(new) else new


def create_app(remote_factory: Callable | None = None, scan: Callable | None = None,
               idle_timeout: float | None = None, data_dir: str | None = None) -> FastAPI:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    store = SessionStore(idle_timeout=idle_timeout or float(os.environ.get("SESSION_IDLE_SECONDS", "1800")))
    profiles = ProfileStore(data_dir or os.environ.get("DATA_DIR")
                            or _default_data_dir())

    @asynccontextmanager
    async def lifespan(_app):
        yield
        store.close_all()  # wipe in-memory secrets and close SSH sessions on shutdown

    app = FastAPI(title=APP_NAME, version=__version__, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    factory = remote_factory or _default_factory
    scanner = scan or scan_host_key
    secure_cookie = os.environ.get("COOKIE_SECURE", "auto")
    app.state.store = store

    # ---------------------------------------------------------- middleware
    @app.middleware("http")
    async def security(request: Request, call_next):
        if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("x-wizard") != "1":
                return JSONResponse({"detail": "missing anti-CSRF header"}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.path.startswith("/api/") or request.url.path == "/":
            resp.headers["Cache-Control"] = "no-store"
        elif request.url.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache"      # revalidate (ETag) so a redeploy is picked up at once
        return resp

    @app.exception_handler(ToolError)
    async def _tool_err(_, exc: ToolError):
        return JSONResponse({"detail": str(exc), "tarballs": exc.tarballs}, status_code=400)

    @app.exception_handler(BuildError)
    async def _build_err(_, exc: BuildError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(DepotWebError)
    async def _dw_err(_, exc: DepotWebError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(RemoteError)
    async def _remote_err(_, exc: RemoteError):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    # ---------------------------------------------------------- helpers
    def sess(request: Request) -> Session:
        s = store.get(request.cookies.get(COOKIE))
        if not s:
            raise HTTPException(401, "Not connected - log in to a VM first")
        return s

    def save_settings(s: Session) -> None:
        """Settings live on the server (profile store), keyed by VM + user."""
        if s.profile_id:
            profiles.update_settings(s.profile_id, {k: s.settings.get(k) for k in SETTINGS_KEYS})

    def load_settings(s: Session) -> None:
        p = profiles.get(s.profile_id) if s.profile_id else None
        s.settings = dict((p or {}).get("settings") or {})
        if s.settings:
            return
        # one-time migration from the old per-VM ~/.vcf-wizard/settings.json
        raw = s.remote.read_bytes(f"{s.tool.workdir}/settings.json")
        try:
            data = json.loads(raw or b"{}")
            s.settings = {k: v for k, v in data.items() if k in SETTINGS_KEYS}
        except json.JSONDecodeError:
            s.settings = {}
        if s.settings:
            save_settings(s)

    def session_view(s: Session) -> dict:
        p = profiles.get(s.profile_id) if s.profile_id else None
        return {
            "host": s.host, "username": s.username, "connected_at": s.created, "profile_id": s.profile_id,
            "label": (p or {}).get("label"),
            "tool": s.tool.info_dict(), "settings": s.settings, "depot_id": s.depot_id,
            "credential": {"set": bool(s.depot_credential), "kind": s.depot_credential_kind,
                           "remembered": s.credential_remembered},
            "ui": (p or {}).get("ui", {}),
            "sudo_password_in_memory": bool(s.sudo_password),
            "proxy_password_in_memory": bool(s.proxy_password),
        }

    def inject(cmd, values: dict, s: Session) -> dict:
        v = {k: val for k, val in (values or {}).items()}
        names = {o.name for o in cmd.options}
        code_opt, tok_opt = "depot-download-activation-code-file", "depot-download-token-file"
        has_auth = names & {code_opt, tok_opt}
        if has_auth and not (v.get(code_opt) or v.get(tok_opt)):
            if not s.depot_credential:
                raise HTTPException(400, "No activation code / download token set - complete the Authentication step")
            if s.depot_credential_kind == "activation" and code_opt in names:
                v[code_opt] = s.depot_credential
            elif s.depot_credential_kind == "token" and tok_opt in names:
                v[tok_opt] = s.depot_credential
            elif s.depot_credential_kind == "token":
                raise HTTPException(400, f"'{cmd.key}' only accepts an activation code (download tokens are not "
                                         "supported) - register the software depot ID and enter the activation code")
            else:
                v[code_opt] = s.depot_credential
        if "depot-store" in names and not v.get("depot-store") and s.settings.get("depot_store"):
            opt = cmd.option("depot-store")
            # `depot ...` commands accept --depot-store OR --depot-file, so only auto-fill required ones
            if opt.required or not cmd.key.startswith("depot "):
                v["depot-store"] = s.settings["depot_store"]
        if "proxy-server" in names and not v.get("proxy-server") and s.settings.get("proxy_server"):
            v["proxy-server"] = s.settings["proxy_server"]
            if s.settings.get("proxy_https"):
                v["proxy-https"] = True
            if s.settings.get("proxy_user"):
                v["proxy-user"] = s.settings["proxy_user"]
                if s.proxy_password:
                    v["proxy-user-password-file"] = s.proxy_password
        if "ceip" in names and not v.get("ceip") and s.settings.get("ceip") in ("ENABLE", "DISABLE"):
            v["ceip"] = s.settings["ceip"]
        return v

    def run_or_start(s: Session, cmd, values: dict, background: bool | None, title: str | None):
        built = build_command(cmd, inject(cmd, values, s), secret_dir="/pending")
        bg = cmd.long_running if background is None else background
        audit.info("host=%s user=%s run=%s bg=%s", s.host, s.username, built.display, bg)
        if bg:
            jid = s.tool.start_job(built, title=title or cmd.key, key=cmd.key)
            return {"job_id": jid, "display": built.display}
        res = s.tool.run(built)
        if res.get("rc"):
            res["hint"] = explain(res.get("output", ""))
        elif cmd.key in ("binaries list", "artifacts list") and res.get("table"):
            learn_bundle_ids(s, dinv.index_from_table(res["table"]))
        return res

    def learn_bundle_ids(s: Session, found: dict[str, str]) -> None:
        """Remember COMPONENT|build -> bundle id from list output, so cleanup can use the tool's own cleanup."""
        if not found:
            return
        idx = dict(s.settings.get("bundle_index") or {})
        if all(idx.get(k) == v for k, v in found.items()):
            return
        idx.update(found)
        s.settings["bundle_index"] = dict(list(idx.items())[-5000:])
        save_settings(s)

    def run_sudo_script(s: Session, script: str, files: dict[str, str], sudo_password: str | None,
                        run_dir: str, timeout: float = 1800) -> dict:
        s.tool._mkprivate(run_dir)
        try:
            for p, c in files.items():
                s.remote.write_file(p, c, 0o600)
            s.remote.write_file(f"{run_dir}/setup.sh", script, 0o700)
            pw = sudo_password or s.sudo_password
            check = s.remote.run("sudo -n true 2>/dev/null && echo yes || echo no", timeout=20).out.strip()
            if check == "yes":
                r = s.remote.run(f"sudo -n bash {q(run_dir + '/setup.sh')} 2>&1", timeout=timeout)
            elif pw:
                r = s.remote.run(f"sudo -S -p '' bash {q(run_dir + '/setup.sh')} 2>&1", timeout=timeout,
                                 stdin=(pw + "\n").encode())
            else:
                raise HTTPException(400, "sudo needs a password - enter the sudo password for this VM")
            return {"rc": r.rc, "output": strip_ansi(r.out + r.err)}
        finally:
            s.remote.run(f"rm -rf {q(run_dir)}", timeout=30)

    # ---------------------------------------------------------- public endpoints
    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/ready")
    def ready():
        return {"status": "ready", "sessions": store.count()}

    @app.get("/api/meta")
    def meta():
        return {"name": APP_NAME, "version": __version__, "vendor": "ICTBIT", "vendor_url": "https://www.ictbit.com",
                "catalog": catalog_dict(),
                "registration_portal": "https://vcf.broadcom.com/"}

    @app.post("/api/ssh/scan")
    def ssh_scan(body: ScanIn):
        try:
            return scanner(body.host.strip(), body.port)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"Cannot reach SSH on {body.host}:{body.port} - {exc}") from exc

    @app.post("/api/session")
    def login(body: LoginIn, response: Response, request: Request):
        if not body.password and not body.private_key:
            raise HTTPException(400, "Enter a password or a private key")
        if not body.fingerprint:
            raise HTTPException(400, "Host key fingerprint is required - check and confirm the host key first")
        remote = factory(host=body.host.strip(), port=body.port, username=body.username.strip(),
                         password=body.password, private_key=body.private_key,
                         key_passphrase=body.key_passphrase, expected_fingerprint=body.fingerprint)
        tool = ToolService(remote)
        try:
            tool.migrate_workdir()
        except Exception:                       # never block a login on housekeeping
            log.warning("workdir migration failed on %s", body.host, exc_info=True)
        s = store.create(remote, tool, body.host.strip(), body.username.strip())
        if body.use_password_for_sudo and body.password:
            s.sudo_password = body.password
        audit.info("login host=%s user=%s", s.host, s.username)
        try:
            s.profile_id = profiles.remember_connection(body.host, body.port, body.username, body.fingerprint)
            load_settings(s)
            tool.ceip_choice = s.settings.get("ceip")
            saved = profiles.get_secret(s.profile_id)   # only released after a successful SSH login as this user
            if saved:
                s.depot_credential_kind, s.depot_credential = saved
                s.credential_remembered = True
            tool.purge_stale_secrets()
            if s.settings.get("tool_folder"):
                try:
                    tool.locate(s.settings["tool_folder"])
                except ToolError:
                    pass
            env = tool.env_report()
        except Exception:
            store.destroy(s.id)  # don't leave an orphaned SSH session behind
            raise
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        if secure_cookie in ("true", "false"):
            secure = secure_cookie == "true"
        response.set_cookie(COOKIE, s.id, httponly=True, samesite="strict", secure=secure, path="/")
        return {**session_view(s), "env": env}

    # ---------------------------------------------------------- session endpoints
    @app.get("/api/session")
    def get_session(request: Request):
        return session_view(sess(request))

    @app.delete("/api/session")
    def logout(request: Request, response: Response):
        sid = request.cookies.get(COOKIE)
        s = store.get(sid)
        if s:
            audit.info("logout host=%s user=%s", s.host, s.username)
        store.destroy(sid)
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/settings")
    def get_settings(request: Request):
        return sess(request).settings

    @app.put("/api/settings")
    def put_settings(request: Request, body: dict = Body(...)):
        s = sess(request)
        for k, v in body.items():
            if k == "proxy_password":
                s.proxy_password = v or None
                continue
            if k not in SETTINGS_KEYS:
                raise HTTPException(400, f"unknown setting {k}")
            if k == "depot_store" and v and not str(v).startswith("/"):
                raise HTTPException(400, "depot store must be an absolute path")
            if k == "ceip" and v not in (None, "", "ENABLE", "DISABLE"):
                raise HTTPException(400, "ceip must be ENABLE or DISABLE")
            s.settings[k] = v
        s.tool.ceip_choice = s.settings.get("ceip")
        save_settings(s)
        return {**s.settings, "proxy_password_in_memory": bool(s.proxy_password)}

    # ---------------------------------------------------------- server-side memory
    @app.get("/api/profiles/last")
    def last_profile():
        """Pre-fills the connect form (VM, port, user, trusted host key). Never returns secrets."""
        return {"profile": profiles.last()}

    @app.get("/api/profiles")
    def list_profiles():
        return {"profiles": profiles.list_public(), "persistent": profiles.persistent}

    @app.delete("/api/profiles/{pid}")
    def forget_profile(pid: str):
        profiles.delete(pid)
        audit.info("profile-forgotten id=%s", pid)
        return {"ok": True}

    @app.put("/api/profiles/{pid}/label")
    def label_profile(pid: str, body: LabelIn):
        try:
            profiles.set_label(pid, body.label)
        except KeyError as exc:
            raise HTTPException(404, "unknown server") from exc
        return profiles.public(pid)

    @app.put("/api/ui-state")
    def put_ui_state(request: Request, body: dict = Body(...)):
        s = sess(request)
        try:
            return profiles.set_ui(s.profile_id, body)
        except ValueError as exc:
            raise HTTPException(413, str(exc)) from exc

    @app.get("/api/env")
    def env(request: Request):
        return sess(request).tool.env_report()

    # ---------------------------------------------------------- tool
    @app.post("/api/tool/locate")
    def locate(body: FolderIn, request: Request):
        s = sess(request)
        info = s.tool.locate(body.folder)
        s.settings["tool_folder"] = info.root
        if s.settings.get("ceip") in ("ENABLE", "DISABLE"):
            s.tool.set_ceip(s.settings["ceip"])
        save_settings(s)
        return {"tool": s.tool.info_dict()}

    @app.get("/api/tool/browse")
    def browse(request: Request, path: str = "~"):
        s = sess(request)
        if re.search(r"[\x00-\x1f]", path):
            raise HTTPException(400, "bad path")
        p = path if path.startswith("/") else s.remote.home
        r = s.remote.run(f"cd {q(p)} 2>/dev/null && pwd && ls -1Ap 2>/dev/null | head -500", timeout=20)
        lines = r.out.splitlines()
        if not lines:
            raise HTTPException(404, "folder not found")
        return {"path": lines[0], "entries": lines[1:]}

    @app.post("/api/fs/mkdir")
    def fs_mkdir(request: Request, body: dict = Body(...)):
        """Create ONE new folder inside an existing folder (used by the folder browser's 'New folder')."""
        s = sess(request)
        parent, name = str(body.get("parent", "")), str(body.get("name", ""))
        if not parent.startswith("/") or re.search(r"[\x00-\x1f]", parent):
            raise HTTPException(400, "parent must be an absolute path")
        if not _DIRNAME.match(name) or name.strip() != name:
            raise HTTPException(400, "Folder name may contain letters, digits, spaces and . _ - + @ "
                                     "(no '/', not starting with '-', not '.' or '..')")
        path = f"{parent.rstrip('/')}/{name}"
        r = s.remote.run(f"test -d {q(parent)} || {{ echo 'parent folder not found'; exit 3; }}; "
                         f"test -e {q(path)} && {{ echo 'already exists'; exit 4; }}; mkdir -- {q(path)} 2>&1",
                         timeout=20)
        if r.rc == 3:
            raise HTTPException(404, f"{parent}: folder not found")
        if r.rc == 4:
            raise HTTPException(409, f"{path} already exists")
        if r.rc != 0:
            if "ermission denied" not in r.output:
                raise HTTPException(400, r.output.strip() or "mkdir failed")
            # e.g. under /var/www: create with sudo and hand it to the SSH user
            run_dir = f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}"
            script = f"set -e; mkdir -- {q(path)}; chown {q(s.username)}: {q(path)}\n"
            res = run_sudo_script(s, script, {}, body.get("sudo_password") or s.sudo_password, run_dir, timeout=60)
            if res["rc"] != 0:
                raise HTTPException(403, f"No permission to create {path} (sudo failed: {res['output'].strip()})")
        audit.info("mkdir host=%s path=%s", s.host, path)
        return {"path": path}

    @app.post("/api/tool/extract")
    def extract(body: ExtractIn, request: Request):
        s = sess(request)
        root = s.tool.extract(body.tarball, body.dest)
        info = s.tool.locate(root)
        s.settings["tool_folder"] = info.root
        save_settings(s)
        return {"tool": s.tool.info_dict()}

    @app.post("/api/tool/upload")
    def upload(request: Request, dest: str = Form(...), file: UploadFile = File(...)):
        s = sess(request)
        name = os.path.basename(file.filename or "")
        if not _FILENAME.match(name) or not dest.startswith("/"):
            raise HTTPException(400, "invalid file name or destination (absolute path required)")
        r = s.remote.run(f"mkdir -p {q(dest)}", timeout=20)
        if r.rc != 0:
            raise HTTPException(400, r.output)
        target = f"{dest.rstrip('/')}/{name}"
        n = s.remote.write_stream(target, file.file, 0o644)
        audit.info("upload host=%s file=%s bytes=%d", s.host, target, n)
        return {"path": target, "bytes": n}

    @app.get("/api/tool/help")
    def tool_help(request: Request, cmd: str = ""):
        return sess(request).tool.help(cmd.split())

    @app.get("/api/tool/help-tree")
    def tool_help_tree(request: Request):
        return sess(request).tool.help_tree()

    @app.post("/api/tool/ceip")
    def ceip(request: Request, body: dict = Body(...)):
        s = sess(request)
        value = body.get("value")
        s.tool.set_ceip(value)
        s.settings["ceip"] = value
        save_settings(s)
        return {"ceip": value}

    # ---------------------------------------------------------- authentication
    @app.post("/api/auth/depot-id")
    def depot_id(request: Request):
        s = sess(request)
        res = s.tool.generate_depot_id()
        s.depot_id = res.get("depot_id")
        if not s.depot_id:
            res["hint"] = explain(res.get("output", ""))
        audit.info("depot-id host=%s id=%s created=%s", s.host, s.depot_id, res.get("created"))
        return res

    @app.post("/api/auth/credentials")
    def set_cred(body: CredIn, request: Request):
        s = sess(request)
        v = body.value.strip()
        if not v or "\n" in v or len(v) > 4096:
            raise HTTPException(400, "Enter the activation code / token as a single line")
        s.depot_credential, s.depot_credential_kind = v, body.kind
        if body.remember and s.profile_id:
            profiles.set_secret(s.profile_id, body.kind, v)
            s.credential_remembered = True
        else:
            profiles.clear_secret(s.profile_id) if s.profile_id else None
            s.credential_remembered = False
        audit.info("credential-set host=%s kind=%s remembered=%s", s.host, body.kind, s.credential_remembered)
        return {"set": True, "kind": body.kind, "remembered": s.credential_remembered}

    @app.delete("/api/auth/credentials")
    def clear_cred(request: Request):
        s = sess(request)
        s.depot_credential = s.depot_credential_kind = None
        s.credential_remembered = False
        if s.profile_id:
            profiles.clear_secret(s.profile_id)
        return {"set": False}

    @app.post("/api/auth/verify")
    def verify(request: Request):
        s = sess(request)
        cmd = CATALOG["releases list"]
        res = run_or_start(s, cmd, {}, False, None)
        ok = res["rc"] == 0 and not re.search(
            r"(?i)(authentication failed|unauthori[sz]ed|invalid (activation|token)|fail to parse)", res["output"])
        return {"ok": ok, **res, "hint": None if ok else (explain(res["output"]) or res.get("hint"))}

    # ---------------------------------------------------------- run commands
    @app.get("/api/catalog")
    def catalog():
        return catalog_dict()

    releases_cache: dict = {}

    @app.get("/api/releases")
    def releases(request: Request):
        """VCF versions Broadcom offers (`releases list`), newest first. Cached per session for 30 minutes."""
        s = sess(request)
        key = (s.host, s.username, s.depot_credential_kind)
        c = releases_cache.get(key)
        if c and time.time() - c["t"] < 1800:
            return {"versions": c["versions"], "cached": True}
        res = run_or_start(s, CATALOG["releases list"], {}, False, None)
        versions = parse_release_versions(res.get("output") or "") if res.get("rc") == 0 else []
        if versions:
            releases_cache[key] = {"t": time.time(), "versions": versions}
        return {"versions": versions, "rc": res.get("rc"),
                "hint": None if versions else (explain(res.get("output") or "") or res.get("hint"))}

    @app.get("/api/solutions")
    def solutions_list():
        """Licences (VCF, VVF, add-ons), solutions (what a package is for) and the component -> (solution, licence)
        map taken from Broadcom's Bill of Materials."""
        return solutions.catalog()

    @app.post("/api/run")
    def run(body: RunIn, request: Request):
        s = sess(request)
        cmd = CATALOG.get(body.command)
        if not cmd:
            raise HTTPException(404, f"unknown command {body.command}")
        return run_or_start(s, cmd, body.values, body.background, body.title)

    @app.post("/api/run-raw")
    def run_raw(body: RawIn, request: Request):
        s = sess(request)
        values = dict(body.values)
        secret_names = set(body.secret_names)
        if s.depot_credential and body.path:
            live = {o["name"] for o in s.tool.help(body.path).get("options", [])}
            code_opt, tok_opt = "depot-download-activation-code-file", "depot-download-token-file"
            want = code_opt if s.depot_credential_kind == "activation" else tok_opt
            if want in live and not (values.get(code_opt) or values.get(tok_opt)):
                values[want] = s.depot_credential
                secret_names.add(want)
        built = build_raw(body.path, values, secret_names, secret_dir="/pending")
        audit.info("host=%s user=%s run-raw=%s bg=%s", s.host, s.username, built.display, body.background)
        if body.background:
            return {"job_id": s.tool.start_job(built, title=" ".join(body.path) + " (advanced)",
                                               key=" ".join(body.path)), "display": built.display}
        return s.tool.run(built)

    @app.post("/api/downloads/start")
    def start_downloads(body: DownloadIn, request: Request):
        s = sess(request)
        if not body.ids or not all(_ID.match(i) for i in body.ids):
            raise HTTPException(400, "select at least one valid bundle ID")
        cmd = CATALOG[f"{body.kind} download"]
        values = {"id": ",".join(body.ids)}
        if body.depot_store:
            values["depot-store"] = body.depot_store
        if not (values.get("depot-store") or s.settings.get("depot_store")):
            raise HTTPException(400, "Set the depot store folder first (Depot step)")
        return run_or_start(s, cmd, values, True, f"Download {len(body.ids)} {body.kind} bundle(s)")

    @app.post("/api/downloads/batch")
    def start_batch(body: BatchIn, request: Request):
        """Several downloads in one go (e.g. install bundles + upgrade bundles + ESX + metadata) as ONE job:
        steps run in order on the VM; a failing step does not skip the next ones."""
        s = sess(request)
        if not body.items:
            raise HTTPException(400, "choose at least one thing to download")
        if not s.settings.get("depot_store"):
            raise HTTPException(400, "Choose the download folder first")
        built, ids, parts = [], [], []
        for it in body.items:
            if it.type in ("binaries", "artifacts"):
                if not it.ids or not all(_ID.match(i) for i in it.ids):
                    raise HTTPException(400, "select at least one valid bundle ID")
                cmd, values = CATALOG[f"{it.type} download"], {"id": ",".join(it.ids)}
                ids += it.ids
                parts.append(f"{len(it.ids)} {'bundle' if it.type == 'binaries' else 'artifact'}"
                             f"{'s' if len(it.ids) > 1 else ''}")
            elif it.type == "esx":
                cmd, values = CATALOG["esx download"], ({"force": True} if it.force else {})
                parts.append("ESX patches")
            else:
                cmd, values = CATALOG["metadata download"], {}
                parts.append("metadata")
            built.append(build_command(cmd, inject(cmd, values, s), secret_dir="/pending"))
        title = body.title or ("Download " + ", ".join(parts))
        audit.info("host=%s user=%s batch=%s", s.host, s.username, " ; ".join(b.display for b in built))
        store = s.settings["depot_store"]
        kb = s.remote.run(f"du -sk {q(store)} 2>/dev/null | cut -f1", timeout=120).out.strip()
        meta = {"ids": ids, "store": store, "expected_bytes": body.expected_bytes,
                "start_kb": int(kb) if kb.isdigit() else 0}
        # keep_going: the downloads are independent - one package Broadcom refuses must not skip ESX/metadata
        jid = s.tool.start_job(built, title=title, key="download-batch", meta=meta, keep_going=True)
        return {"job_id": jid, "title": title, "steps": len(built)}

    @app.get("/api/jobs/{jid}/transfer")
    def job_transfer(jid: str, request: Request):
        """How much a download job has written so far: growth of the download folder since the job started."""
        s = sess(request)
        meta = s.tool.job_meta(jid)
        store = meta.get("store") or s.settings.get("depot_store")
        if not store:
            raise HTTPException(400, "this job has no download folder")
        r = s.remote.run(f"du -sk {q(store)} 2>/dev/null | cut -f1; df -Pk {q(store)} 2>/dev/null | awk 'NR==2{{print $4}}'",
                         timeout=120).out.split()
        now_kb = int(r[0]) if r and r[0].isdigit() else 0
        free_kb = int(r[1]) if len(r) > 1 and r[1].isdigit() else 0
        start_kb = int(meta.get("start_kb") or now_kb)
        return {"store": store, "expected_bytes": meta.get("expected_bytes"),
                "done_bytes": max(0, now_kb - start_kb) * 1024, "free_bytes": free_kb * 1024, "now": time.time()}

    @app.get("/api/depot/inventory")
    def depot_inventory(request: Request):
        """What is already in the download folder: components (PROD/COMP/<name>) with files and sizes, the other
        depot sections, and the bundle IDs of downloads that finished successfully."""
        s = sess(request)
        store = s.settings.get("depot_store")
        if not store:
            raise HTTPException(400, "Choose the download folder first")
        r = s.remote.run(f"""s={q(store)}; [ -d "$s" ] || {{ echo MISSING; exit 0; }}
echo "TOTAL=$(du -sk "$s" 2>/dev/null | cut -f1)"
for d in PROD/metadata PROD/vsan/hcl umds-patch-store; do [ -d "$s/$d" ] && echo "SEC=$(du -sk "$s/$d" | cut -f1) $d"; done
[ -d "$s/PROD/COMP" ] && cd "$s/PROD/COMP" && find . -mindepth 2 -type f -printf 'F=%s %P\n' 2>/dev/null | head -20000
true""", timeout=300)
        if r.out.strip() == "MISSING":
            return {"exists": False, "store": store, "components": [], "sections": [], "downloaded_ids": [],
                    "total_kb": 0}
        comps: dict[str, dict] = {}
        sections, total = [], 0
        for line in r.out.splitlines():
            if line.startswith("TOTAL="):
                total = int(line[6:] or 0)
            elif line.startswith("SEC="):
                kb, path = line[4:].split(" ", 1)
                sections.append({"path": path, "kb": int(kb)})
            elif line.startswith("F="):
                size, rel = line[2:].split(" ", 1)
                name, _, fname = rel.partition("/")
                c = comps.setdefault(name, {"name": name, "files": [], "bytes": 0})
                c["files"].append(fname)
                c["bytes"] += int(size)
        done, unlicensed, unavailable = _id_history(s, store)
        return {"exists": True, "store": store, "total_kb": total, "sections": sections,
                "components": sorted(comps.values(), key=lambda c: c["name"]), "downloaded_ids": sorted(done),
                "unlicensed_ids": sorted(unlicensed), "unavailable_ids": sorted(unavailable)}

    def _id_history(s: Session, store: str) -> tuple[set[str], set[str], set[str]]:
        """(bundle IDs downloaded into this folder, IDs Broadcom refused to this account = Licensing Missing,
        IDs whose images Broadcom's registry does not have = Not published), replaying download jobs oldest first
        so a later success wins over an older refusal."""
        done, unlicensed, unavailable = set(), set(), set()
        for j in reversed(s.tool.list_jobs(limit=100)):
            if not re.search(r"download|binaries|artifacts", j.get("key") or ""):
                continue
            if j.get("exit_code") not in (None, 0) and j.get("result_v") != licensing.RESULT_VERSION:
                try:
                    j.update(s.tool.job_outcome(j["id"], dict(j)))
                except (ToolError, RemoteError):
                    pass
            if j.get("state") not in ("succeeded", "failed"):
                continue
            lic = {p["id"] for p in j.get("licensing_missing") or [] if p.get("id")}
            una = {p["id"] for p in j.get("unavailable") or [] if p.get("id")}
            tried = set(j.get("ids") or [])
            unlicensed = (unlicensed - tried) | lic
            unavailable = (unavailable - tried) | una
            # only downloads that wrote to THIS folder (jobs before 1.3 did not record it: the file check covers them)
            if (j.get("store") or "").rstrip("/") == store.rstrip("/"):
                if j.get("state") == "succeeded":
                    done = (done | tried) - lic - una
                else:   # a failed job still downloaded some packages: the summary table says which
                    done |= set(j.get("downloaded_ids") or [])
        return done, unlicensed, unavailable

    # ---------------------------------------------------------- depot inventory + cleanup of old packages
    def _inv_store(s: Session, store: str | None) -> str:
        store = (store or s.settings.get("depot_store") or "").strip()
        if not store:
            raise HTTPException(400, "Choose the download folder first")
        if not store.startswith("/") or re.search(r"[\x00-\x1f]", store):
            raise HTTPException(400, "Enter a full path, starting with /")
        return store.rstrip("/") or "/"

    def _inv_plan(s: Session, store: str) -> dict:
        rep = dinv.parse_scan(s.remote.run(dinv.scan_script(store), timeout=300).out)
        active = any(j.get("state") in ("running", "starting") and re.search(r"download|binaries|artifacts", j.get("key") or "")
                     for j in s.tool.list_jobs(limit=30))
        rep = dinv.plan(rep, s.settings.get("cleanup"), boms=s.settings.get("release_boms"),
                                   ids=s.settings.get("bundle_index"), active_download=active)
        rep["store"] = store
        rep["can_check_releases"] = bool(s.tool.info and s.depot_credential)
        return rep

    @app.get("/api/depot/packages")
    def depot_packages(request: Request, store: str | None = None):
        """Inventory of the depot as packages (component + version) with what the cleanup rules would do."""
        s = sess(request)
        return _inv_plan(s, _inv_store(s, store))

    @app.put("/api/depot/cleanup/rules")
    def cleanup_rules(body: CleanupRulesIn, request: Request):
        s = sess(request)
        rules = {**dinv.DEFAULT_RULES, **(s.settings.get("cleanup") or {}),
                 **{k: v for k, v in body.model_dump().items() if v is not None}}
        s.settings["cleanup"] = rules
        save_settings(s)
        return {"rules": rules}

    @app.post("/api/depot/cleanup/releases")
    def cleanup_releases(body: CleanupReleasesIn, request: Request):
        """Protect whole VCF releases: ask Broadcom (binaries list, all patch levels) which packages belong to them."""
        s = sess(request)
        boms = dict(s.settings.get("release_boms") or {})
        errors = {}
        for rel in body.releases:
            if rel in boms:
                continue
            res = run_or_start(s, CATALOG["binaries list"], {"vcf-version": rel, "latest": "false"}, False, None)
            if res.get("rc"):
                errors[rel] = (res.get("hint") or {}).get("title") or "could not list the release"
                continue
            idx = dinv.index_from_table(res.get("table") or {})
            boms[rel] = sorted(idx)
        s.settings["release_boms"] = {k: v for k, v in boms.items() if k in body.releases or k in
                                      (s.settings.get("cleanup") or {}).get("protect_releases", [])}
        rules = {**dinv.DEFAULT_RULES, **(s.settings.get("cleanup") or {}),
                 "protect_releases": [r for r in body.releases if r in boms]}
        s.settings["cleanup"] = rules
        save_settings(s)
        return {"boms": {k: boms[k] for k in body.releases if k in boms}, "errors": errors, "rules": rules}

    @app.post("/api/depot/cleanup/start")
    def cleanup_start(body: CleanupStartIn, request: Request):
        """Remove the chosen packages (any package the user ticked - the rules only preselect)."""
        s = sess(request)
        store = _inv_store(s, body.store)
        rep = _inv_plan(s, store)
        by_key = {p["key"]: p for c in rep["components"] for p in c["packages"]}
        missing = [k for k in body.keys if k not in by_key]
        if missing:
            raise HTTPException(400, f"not in the depot (refresh the inventory): {', '.join(missing[:5])}")
        pkgs = [by_key[k] for k in body.keys]
        writable = s.remote.run(f"test -w {q(store + '/PROD/COMP')} && echo yes || echo no", timeout=20).out.strip() == "yes"
        tool_bin = None
        if writable and s.tool.info:
            tool_bin = f"{s.tool.info.root}/bin/vcf-download-tool"
            try:
                s.tool.ensure_ceip()
            except Exception:
                tool_bin = None
        try:
            script = dinv.render_cleanup_script(store, pkgs, tool_bin=tool_bin)
        except dinv.InventoryError as exc:
            raise HTTPException(400, str(exc)) from exc
        sudo, secrets = (None, {}) if writable else _sudo_mode(s, body.sudo_password)
        mb = sum(p["bytes"] for p in pkgs) // (1024 * 1024)
        audit.info("cleanup host=%s store=%s packages=%s", s.host, store, ",".join(body.keys))
        jid = s.tool.start_script_job(script, title=f"Clean up {len(pkgs)} old package(s) (~{mb} MB)", key="cleanup",
                                      secrets=secrets, sudo=sudo)
        return {"job_id": jid}

    # ---------------------------------------------------------- server storage (free space, expand disk)
    def _has_sudo(s: Session, pw: str | None) -> bool:
        if pw or s.sudo_password:
            return True
        return s.remote.run("sudo -n true 2>/dev/null && echo yes || echo no", timeout=20).out.strip() == "yes"

    def _storage(s: Session, pw: str | None = None, paths: list[str] | None = None) -> dict:
        """Read as the SSH user; only LVM details need root, so sudo is used only when an LVM volume is mounted."""
        paths = [p for p in (paths or []) if p] or [p for p in (s.settings.get("depot_store"),) if p]
        rep = storage.parse_report(s.remote.run(storage.gather_script(paths, sudo=False), timeout=90).out)
        uses_lvm = any((rep["nodes"].get(d["source"]) or {}).get("type") == "lvm" for d in rep["df"])
        if uses_lvm and _has_sudo(s, pw):
            res = run_sudo_script(s, storage.gather_script(paths, sudo=True), {}, pw,
                                  f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}", timeout=90)
            if "===END" in res["output"]:
                rep = storage.parse_report(res["output"])
            elif not pw and s.sudo_password:
                s.sudo_password = None    # sudo rejected the login password: never retry it (PAM lockout)
        return storage.analyze(rep)

    @app.get("/api/system/storage")
    def system_storage(request: Request, paths: list[str] | None = Query(default=None)):
        """Free space per filesystem, unallocated disk space and what can be expanded (read-only)."""
        return _storage(sess(request), paths=paths)

    @app.post("/api/system/storage/rescan")
    def system_storage_rescan(body: StorageIn, request: Request):
        """After enlarging the virtual disk in vSphere: make the kernel see the new size, then report."""
        s = sess(request)
        if not _has_sudo(s, body.sudo_password):
            raise HTTPException(400, "sudo needs a password - enter the sudo password for this server")
        res = run_sudo_script(s, storage.render_rescan_script(), {}, body.sudo_password,
                              f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}", timeout=120)
        audit.info("storage-rescan host=%s rc=%s", s.host, res["rc"])
        return {"rc": res["rc"], "output": res["output"], "storage": _storage(s, body.sudo_password)}

    @app.post("/api/system/storage/expand")
    def system_storage_expand(body: StorageIn, request: Request):
        """Grow a filesystem online into the free disk space (growpart / pvresize / lvextend / resize2fs ...)."""
        s = sess(request)
        rep = _storage(s, body.sudo_password)
        f = next((x for x in rep["filesystems"] if x["mount"] == body.mount), None)
        if not f:
            raise HTTPException(404, f"no filesystem mounted at {body.mount}")
        try:
            script = storage.render_expand_script(f)
        except storage.StorageError as exc:
            raise HTTPException(400, str(exc)) from exc
        if body.dry_run:
            return {"script": script, "filesystem": f}
        if not _has_sudo(s, body.sudo_password):
            raise HTTPException(400, "sudo needs a password - enter the sudo password for this server")
        audit.info("storage-expand host=%s mount=%s plan=%s", s.host, f["mount"],
                   " ; ".join(" ".join(x["cmd"]) for x in f["plan"]))
        res = run_sudo_script(s, script, {}, body.sudo_password, f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}",
                              timeout=600)
        return {"rc": res["rc"], "output": res["output"], "storage": _storage(s, body.sudo_password)}

    # ---------------------------------------------------------- export / repo (air-gapped)
    @app.post("/api/export/start")
    def export_start(body: ExportIn, request: Request):
        s = sess(request)
        tool_root = None
        if body.include_tool:
            info = s.tool.info
            tool_root = (info.root or info.folder) if info else s.settings.get("tool_folder")
            if not tool_root:
                raise HTTPException(400, "The VCF Download Tool is not set up on this server - set it up first, "
                                         "or untick “Include the VCF Download Tool”")
        try:
            setup = render_setup_sh({"script_name": setup_sh_path(body.dest.strip()).rsplit("/", 1)[-1]},
                                    __version__) if body.include_setup else None
            script = render_export_script(body.source.strip(), body.dest.strip(), body.include_apache,
                                          tool_root=tool_root, setup_script=setup)
        except RepoError as exc:
            raise HTTPException(400, str(exc)) from exc
        s.settings["export"] = {"source": body.source.strip(), "dest": body.dest.strip(),
                                "include_apache": body.include_apache, "include_tool": body.include_tool,
                                "include_setup": body.include_setup}
        save_settings(s)
        audit.info("export host=%s src=%s dest=%s", s.host, body.source, body.dest)
        jid = s.tool.start_script_job(script, title=f"Export {body.source.strip()} as zip", key="export",
                                      meta={"zip": body.dest.strip(),
                                            "setup_sh": setup_sh_path(body.dest.strip()) if body.include_setup else None})
        return {"job_id": jid}

    def _sudo_mode(s: Session, pw: str | None) -> tuple[str, dict]:
        if s.remote.run("sudo -n true 2>/dev/null && echo yes || echo no", timeout=20).out.strip() == "yes":
            return "nopasswd", {}
        pw = pw or s.sudo_password
        if not pw:
            raise HTTPException(400, "sudo needs a password - enter the sudo password for this server")
        return "password", {"sudo-password": pw}

    @app.post("/api/repo/start")
    def repo_start(body: RepoIn, request: Request):
        """Air-gapped repository: install Apache (offline from the export if needed), unpack the export into the
        web folder and publish it as a VCF offline depot. Runs as a background job with sudo."""
        s = sess(request)
        cfg = RepoConfig(server_name=body.server_name.strip(), ip=body.ip.strip(), web_root=body.web_root.strip(),
                         mode=body.mode, username=body.username.strip(), port=body.port,
                         zip_path=(body.zip_path or "").strip() or None, custom_cert=bool(body.cert_pem and body.key_pem))
        try:
            cfg.validate()
        except RepoError as exc:
            raise HTTPException(400, str(exc)) from exc
        if cfg.mode == "https-basic" and not body.basic_password:
            raise HTTPException(400, "Choose a password for VCF to log in to the depot")
        script = render_repo_script(cfg, secret_dir="$SECRETS")   # job secrets dir, removed when the job ends
        if body.regenerate_cert:
            script = script.replace("set -euo pipefail", "set -euo pipefail\nREGENERATE_CERT=1", 1)
        if body.dry_run:
            return {"script": script, "url": cfg.url}
        mode, secrets = _sudo_mode(s, body.sudo_password)
        if body.basic_password:
            secrets["basic-auth-password"] = body.basic_password
        if cfg.custom_cert:
            secrets["server.crt"], secrets["server.key"] = body.cert_pem, body.key_pem
        s.settings["repo"] = {"server_name": cfg.server_name, "ip": cfg.ip, "web_root": cfg.web_root, "mode": cfg.mode,
                              "username": cfg.username, "port": cfg.port, "zip_path": cfg.zip_path, "url": cfg.url,
                              "applied": False}
        save_settings(s)
        audit.info("repo-start host=%s url=%s zip=%s", s.host, cfg.url, cfg.zip_path)
        jid = s.tool.start_script_job(script, title=f"Set up offline depot {cfg.url}", key="repo", secrets=secrets,
                                      sudo=mode, meta={"url": cfg.url})
        return {"job_id": jid, "url": cfg.url}

    @app.post("/api/repo/script")
    def repo_script(body: RepoIn, request: Request):
        """The setup as a standalone .sh (same steps as "Install & publish"), pre-filled with this form, to run
        with sudo on a server the Wizard cannot reach. Secrets are NOT included: the script asks for the password
        (or --password-file) and takes --cert/--key files."""
        sess(request)
        cfg = RepoConfig(server_name=body.server_name.strip(), ip=body.ip.strip(), web_root=body.web_root.strip(),
                         mode=body.mode, username=body.username.strip(), port=body.port,
                         zip_path=(body.zip_path or "").strip() or None)
        try:
            cfg.validate()
        except RepoError as exc:
            raise HTTPException(400, str(exc)) from exc
        name = "setup-offline-depot.sh"
        script = render_setup_sh({"server_name": cfg.server_name, "ip": cfg.ip, "web_root": cfg.web_root,
                                  "mode": cfg.mode, "username": cfg.username, "port": cfg.port or "",
                                  "zip_path": cfg.zip_path, "folder_only": not cfg.zip_path, "script_name": name},
                                 __version__)
        return Response(script, media_type="text/x-shellscript",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/repo/result/{jid}")
    def repo_result(jid: str, request: Request):
        """Certificate + URL printed by a finished repo job (for the summary screen)."""
        s = sess(request)
        st = s.tool.job_status(jid)
        size = st.get("log_size") or 0
        out = s.tool.job_log(jid, max(0, size - 64 * 1024), 64 * 1024)["data"]
        cert = None
        if "-----CERT-----" in out:
            cert = out.split("-----CERT-----", 1)[1].split("-----END-CERT-----", 1)[0].strip() or None
        url = re.search(r"DEPOT_URL=(\S+)", out)
        fp = re.search(r"CERT_SHA256=(\S+)", out)
        check = re.search(r"answered HTTP (\d+) \(expected (\d+)\)", out)
        if st["state"] == "succeeded" and (s.settings.get("repo") or {}).get("url") == (url.group(1) if url else None):
            s.settings["repo"]["applied"] = True
            save_settings(s)
        return {"state": st["state"], "url": url.group(1) if url else None, "certificate_pem": cert,
                "certificate_sha256": fp.group(1) if fp else None,
                "check": {"got": check.group(1), "expected": check.group(2)} if check else None}

    @app.put("/api/fs/upload-raw")
    async def upload_raw(request: Request, dir: str, name: str):
        """Stream a (possibly huge) file straight to the VM over SFTP - nothing is spooled in the pod."""
        s = sess(request)
        if not dir.startswith("/") or re.search(r"[\x00-\x1f]", dir) or not _FILENAME.match(name) or name in (".", ".."):
            raise HTTPException(400, "bad folder or file name")
        path = dir.rstrip("/") + "/" + name
        import asyncio
        import queue
        import threading
        chunks: queue.Queue = queue.Queue(maxsize=16)

        class _Reader:
            buf, eof = b"", False

            def read(self, n: int) -> bytes:
                while len(self.buf) < n and not self.eof:
                    c = chunks.get()
                    if c is None:
                        self.eof = True
                        break
                    self.buf += c
                out, self.buf = self.buf[:n], self.buf[n:]
                return out

        result: dict = {}
        reader = _Reader()

        def worker():
            try:
                result["bytes"] = s.remote.write_stream(path + ".part", reader, 0o644)
            except Exception as exc:  # noqa: BLE001
                result["error"] = str(exc)
                while not reader.eof and chunks.get() is not None:   # drain so the producer never blocks
                    pass

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        loop = asyncio.get_running_loop()
        async for c in request.stream():
            if c:
                await loop.run_in_executor(None, chunks.put, c)
        await loop.run_in_executor(None, chunks.put, None)
        await loop.run_in_executor(None, t.join)
        if "error" in result:
            s.remote.run(f"rm -f {q(path + '.part')}", timeout=20)
            raise HTTPException(400, f"upload failed: {result['error']}")
        r = s.remote.run(f"mv -f {q(path + '.part')} {q(path)}", timeout=30)
        if r.rc != 0:
            raise HTTPException(400, r.output)
        audit.info("upload host=%s path=%s bytes=%s", s.host, path, result["bytes"])
        return {"path": path, "bytes": result["bytes"]}

    @app.get("/api/fs/download")
    def fs_download(request: Request, path: str):
        """Stream an export zip (or the setup .sh saved next to it) from the VM to the browser."""
        s = sess(request)
        if not path.startswith("/") or not path.lower().endswith((".zip", "-setup.sh")) or \
                re.search(r"[\x00-\x1f]", path):
            raise HTTPException(400, "only .zip exports and their -setup.sh can be downloaded")
        size = s.remote.run(f"stat -c %s {q(path)}", timeout=20)
        if size.rc != 0:
            raise HTTPException(404, "file not found")

        def gen():
            off, step = 0, 4 * 1024 * 1024
            while True:
                b = s.remote.read_bytes(path, off, step)
                if not b:
                    break
                off += len(b)
                yield b
        fname = path.rsplit("/", 1)[1]
        return StreamingResponse(gen(), media_type="application/zip" if path.lower().endswith(".zip") else
                                 "text/x-shellscript",
                                 headers={"Content-Disposition": f'attachment; filename="{fname}"',
                                          "Content-Length": size.out.strip()})

    # ---------------------------------------------------------- jobs
    @app.get("/api/jobs")
    def jobs(request: Request):
        return {"jobs": sess(request).tool.list_jobs()}

    @app.get("/api/jobs/{jid}")
    def job(jid: str, request: Request):
        s = sess(request)
        st = s.tool.job_outcome(jid)
        if st["state"] in ("failed", "lost"):
            tail = s.tool.job_log(jid, max(0, (st.get("log_size") or 0) - 8192))["data"]
            st["hint"] = explain(tail)
        return st

    @app.get("/api/jobs/{jid}/log")
    def job_log(jid: str, request: Request, offset: int = 0):
        return sess(request).tool.job_log(jid, offset)

    @app.post("/api/jobs/{jid}/cancel")
    def job_cancel(jid: str, request: Request):
        s = sess(request)
        s.tool.cancel_job(jid)
        audit.info("cancel host=%s job=%s", s.host, jid)
        return {"ok": True}

    @app.delete("/api/jobs/{jid}")
    def job_delete(jid: str, request: Request):
        sess(request).tool.delete_job(jid)
        return {"ok": True}

    @app.get("/api/tool/logs")
    def tool_logs(request: Request, name: str = "", offset: int = -65536):
        s = sess(request)
        info = s.tool._require()
        if name and not _FILENAME.match(name):
            raise HTTPException(400, "bad log name")
        # 9.1.2 writes <root>/log/vdt.log; older builds used logs/ (also esximage.log there)
        bases = [f"{info.root}/log", f"{info.root}/logs", f"{info.bin_dir}/log", f"{info.bin_dir}/logs"]
        r = s.remote.run("for d in " + " ".join(q(b) for b in bases) + "; do "
                         "for f in \"$d\"/*; do [ -f \"$f\" ] && printf '%s\\n' \"$f\"; done; done 2>/dev/null", timeout=20)
        found = {}
        for line in r.out.splitlines():
            if line.strip():
                found.setdefault(line.rsplit("/", 1)[1], line.strip())
        files = sorted(found)
        if not name or name not in found:
            name = "vdt.log" if "vdt.log" in found else (files[0] if files else name)
        path = found.get(name)
        data = ""
        if path:
            size = int(s.remote.run(f"stat -c %s {q(path)}", timeout=10).out.strip() or 0)
            start = max(0, size + offset) if offset < 0 else offset
            data = strip_ansi(s.remote.read_bytes(path, start, 512 * 1024).decode(errors="replace"))
        return {"files": files, "name": name, "data": data}

    # ---------------------------------------------------------- depot store + web server
    @app.get("/api/depot/usage")
    def depot_usage(request: Request, store_path: str | None = None):
        s = sess(request)
        p = store_path or s.settings.get("depot_store")
        if not p:
            raise HTTPException(400, "depot store not set")
        return s.tool.depot_usage(p)

    @app.post("/api/depot/create")
    def depot_create(request: Request, body: dict = Body(...)):
        s = sess(request)
        p = str(body.get("path", ""))
        if not p.startswith("/") or re.search(r"[\x00-\x1f]", p):
            raise HTTPException(400, "absolute path required")
        r = s.remote.run(f"mkdir -p {q(p)} 2>&1 && test -w {q(p)}", timeout=20)
        if r.rc != 0:
            sudo_pw = body.get("sudo_password") or s.sudo_password
            run_dir = f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}"
            script = (f"set -e; mkdir -p {q(p)}; chown {q(s.username)}: {q(p)}; chmod 2775 {q(p)}; "
                      f"echo created {q(p)}\n")
            res = run_sudo_script(s, script, {}, sudo_pw, run_dir, timeout=60)
            if res["rc"] != 0:
                raise HTTPException(400, f"Could not create {p}: {res['output']}")
        s.settings["depot_store"] = p
        save_settings(s)
        return s.tool.depot_usage(p)

    def _dw_cfg(body: DepotWebIn, s: Session) -> DepotWebConfig:
        return DepotWebConfig(server_name=body.server_name.strip(), ip=body.ip.strip(),
                              depot_root=body.depot_root.strip(), mode=body.mode, username=body.username.strip(),
                              owner=s.username, custom_cert=bool(body.cert_pem and body.key_pem), port=body.port)

    @app.post("/api/depot-web/preview")
    def dw_preview(body: DepotWebIn, request: Request):
        s = sess(request)
        c = _dw_cfg(body, s)
        return {"nginx_conf": render_nginx_conf(c), "url": c.url}

    @app.post("/api/depot-web/apply")
    def dw_apply(body: DepotWebIn, request: Request):
        s = sess(request)
        c = _dw_cfg(body, s)
        if c.mode == "https-basic" and not body.basic_password:
            raise HTTPException(400, "Enter a password for the depot basic-auth user")
        run_dir = f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}"
        sd = f"{run_dir}/secrets"
        s.tool._mkprivate(sd)
        files = {}
        if body.basic_password:
            files[f"{sd}/basic-auth-password"] = body.basic_password
        if c.custom_cert:
            files[f"{sd}/server.crt"] = body.cert_pem
            files[f"{sd}/server.key"] = body.key_pem
        script = render_setup_script(c, secret_dir=sd)
        if body.regenerate_cert:
            script = script.replace("set -euo pipefail", "set -euo pipefail\nREGENERATE_CERT=1", 1)
        audit.info("depot-web-apply host=%s url=%s mode=%s", s.host, c.url, c.mode)
        res = run_sudo_script(s, script, files, body.sudo_password, run_dir)
        out = res["output"]
        cert = out.split("-----CERT-----", 1)[1].strip() if "-----CERT-----" in out else None
        fp = re.search(r"CERT_SHA256=(\S+)", out)
        if res["rc"] == 0:  # only remember a configuration that actually got applied
            s.settings["depot_web"] = {"server_name": c.server_name, "ip": c.ip, "depot_root": c.depot_root,
                                       "mode": c.mode, "username": c.username, "port": c.port, "url": c.url}
            if not s.settings.get("depot_store"):
                s.settings["depot_store"] = c.depot_root
            save_settings(s)
        return {"rc": res["rc"], "output": out.split("-----CERT-----")[0], "url": c.url,
                "certificate_pem": cert, "certificate_sha256": fp.group(1) if fp else None,
                "username": c.username if c.mode == "https-basic" else None}

    @app.post("/api/depot-web/test")
    def dw_test(request: Request, body: dict = Body(default={})):
        s = sess(request)
        dw = s.settings.get("depot_web") or {}
        url = dw.get("url")
        if not url:
            raise HTTPException(400, "depot web server not configured")
        r = s.remote.run(f"curl -sk -o /dev/null -w '%{{http_code}}' {q(url + '/')} ; echo; "
                         f"curl -sk -o /dev/null -w '%{{http_code}}' {q(url + '/PROD/COMP/')}", timeout=30)
        codes = r.out.split()
        return {"url": url, "root_status": codes[0] if codes else None,
                "comp_status": codes[1] if len(codes) > 1 else None}

    # ---------------------------------------------------------- proxy CA
    @app.post("/api/proxy/ca")
    def proxy_ca(body: CaIn, request: Request):
        s = sess(request)
        info = s.tool._require()
        if "BEGIN CERTIFICATE" not in body.pem or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", body.alias):
            raise HTTPException(400, "paste a PEM certificate; alias may contain letters, digits, . _ -")
        run_dir = f"{s.tool.workdir}/tmp/{uuid.uuid4().hex}"
        s.tool._mkprivate(run_dir)
        try:
            s.remote.write_file(f"{run_dir}/ca.pem", body.pem, 0o600)
            r = s.remote.run(f"""root={q(info.root)}
kt=$(find "$root" -type f -name keytool -path '*bin*' 2>/dev/null | head -1)
ca=$(find "$root" -type f -name cacerts 2>/dev/null | head -1)
[ -z "$kt" ] && kt=$(command -v keytool)
[ -z "$kt" ] || [ -z "$ca" ] && {{ echo "keytool or cacerts not found under $root"; exit 2; }}
"$kt" -importcert -noprompt -trustcacerts -alias {q(body.alias)} -file {q(run_dir + '/ca.pem')} \
  -keystore "$ca" -storepass changeit 2>&1""", timeout=60)
        finally:
            s.remote.run(f"rm -rf {q(run_dir)}", timeout=20)
        return {"rc": r.rc, "output": r.output}

    # ---------------------------------------------------------- static UI
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/favicon.ico")
    def favicon():
        return FileResponse(STATIC / "brand" / "favicon.svg", media_type="image/svg+xml")

    return app


app = create_app() if os.environ.get("VCFW_NO_AUTOAPP") != "1" else None
