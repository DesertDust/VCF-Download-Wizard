"""High-level operations on the VCF Download Tool installed on the remote VM."""
from __future__ import annotations

import json
import re
import shlex
import time
import uuid
from dataclasses import asdict, dataclass

from . import licensing
from .vcfdt.builder import BuiltCommand
from .vcfdt.parsers import parse_depot_id, parse_help, parse_registration_url, parse_table, parse_version, strip_ansi

_JOB_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$")
q = shlex.quote


class ToolError(RuntimeError):
    def __init__(self, msg: str, tarballs: list[str] | None = None):
        super().__init__(msg)
        self.tarballs = tarballs or []


@dataclass
class ToolInfo:
    folder: str
    bin_dir: str
    binary: str
    version: str | None
    root: str


JOB_SCRIPT = """#!/bin/bash
# VCF Download Wizard job wrapper (secrets are removed when the job ends)
set -u
JOB={job}
echo $$ > "$JOB/pid"
CHILD=""
finish() {{ rm -rf "$JOB/secrets"; }}
on_term() {{
  echo "[VCF Download Wizard] job cancelled by user" >> "$JOB/output.log"
  [ -n "$CHILD" ] && kill -TERM "$CHILD" 2>/dev/null
  echo cancelled > "$JOB/state"; echo 143 > "$JOB/exit_code"; exit 143
}}
trap finish EXIT
trap on_term TERM INT HUP
cd {bin_dir} || {{ echo "cannot cd to tool folder" >> "$JOB/output.log"; echo 127 > "$JOB/exit_code"; exit 127; }}
date -u +%Y-%m-%dT%H:%M:%SZ > "$JOB/started"
{command} </dev/null >> "$JOB/output.log" 2>&1 &
CHILD=$!
wait "$CHILD"
RC=$?
echo "$RC" > "$JOB/exit_code"
date -u +%Y-%m-%dT%H:%M:%SZ > "$JOB/finished"
"""


def _apply_result(st: dict, res: dict) -> None:
    st["result_v"] = res.get("v", 1)
    st["licensing_missing"] = res.get("licensing_missing") or []
    st["unavailable"] = res.get("unavailable") or []
    st["failed_packages"] = res.get("failed_packages") or []
    st["done_with_notes"] = bool(res.get("done_with_notes"))
    st["downloaded_ids"] = res.get("downloaded_ids") or []
    st["failed_steps"] = res.get("failed_steps") or []
    if st["done_with_notes"] and st["state"] == "failed":
        st["state"] = "succeeded"      # only unlicensed / unpublished packages failed: nothing to fix here


class ToolService:
    def __init__(self, remote, workdir: str | None = None):
        self.remote = remote
        self.workdir = workdir or f"{remote.home.rstrip('/')}/.vcf-wizard"
        self.info: ToolInfo | None = None
        self._help_cache: dict[str, dict] = {}
        # CEIP: the real tool asks "Do you want to enable CEIP(Y/N)?" on first use and crashes with
        # NoSuchElementException when stdin is closed. We make sure a decision is persisted before every run.
        self.ceip_choice: str | None = None
        self._ceip_ok_for: str | None = None

    def migrate_workdir(self) -> None:
        """Releases before 1.2.0 used ~/.vcf-wizzard (misspelled). Move it once and leave a symlink, so absolute
        paths inside jobs that are still running keep working. Never touches an existing new workdir."""
        old = self.workdir[: -len(".vcf-wizard")] + ".vcf-wizzard" if self.workdir.endswith("/.vcf-wizard") else None
        if not old:
            return
        self.remote.run(f"if [ -d {q(old)} ] && [ ! -L {q(old)} ] && [ ! -e {q(self.workdir)} ]; then "
                        f"mv {q(old)} {q(self.workdir)} && ln -s .vcf-wizard {q(old)}; fi", timeout=30)

    def ensure_ceip(self) -> None:
        """Persist a CEIP decision in <root>/conf/telemetry/telemetry.flag if the tool has none yet.

        Uses the user's saved choice, else DISABLE (privacy-preserving). An existing ENABLE/DISABLE is kept.
        Works for every command, including those without a --ceip option (e.g. `configuration generate`).
        """
        info = self._require()
        if self._ceip_ok_for == info.root:
            return
        value = self.ceip_choice if self.ceip_choice in ("ENABLE", "DISABLE") else "DISABLE"
        flag = f"{info.root}/conf/telemetry/telemetry.flag"
        r = self._sh(f"grep -qE '=(ENABLE|DISABLE)' {q(flag)} 2>/dev/null || "
                     f"{{ mkdir -p {q(info.root + '/conf/telemetry')} && "
                     f"printf 'obtu.telemetry.config=%s\\n' {q(value)} > {q(flag)}; }}", timeout=20)
        if r.rc != 0:
            raise ToolError(f"Could not record the CEIP choice in {flag}: {r.output}")
        self._ceip_ok_for = info.root

    # ------------------------------------------------------------ helpers
    def _sh(self, cmd: str, timeout: float = 120, stdin: bytes | None = None):
        return self.remote.run(cmd, timeout=timeout, stdin=stdin)

    def _require(self) -> ToolInfo:
        if not self.info:
            raise ToolError("Tool folder not set - choose the VCF Download Tool folder first")
        return self.info

    def _mkprivate(self, path: str) -> None:
        r = self._sh(f"umask 077 && mkdir -p {q(path)} && chmod 700 {q(path)}")
        if r.rc != 0:
            raise ToolError(f"cannot create {path}: {r.output}")

    def _write_secrets(self, built: BuiltCommand, secret_dir: str) -> BuiltCommand:
        """Re-home secret files into `secret_dir` and write them with 0600."""
        argv = list(built.argv)
        files = {}
        for old_path, content in built.secret_files.items():
            new_path = f"{secret_dir}/{old_path.rsplit('/', 1)[-1]}"
            argv = [new_path if a == old_path else a for a in argv]
            files[new_path] = content
        if files:
            self._mkprivate(secret_dir)
            for p, c in files.items():
                self.remote.write_file(p, c, 0o600)
        return BuiltCommand(argv=argv, secret_files=files)

    # ------------------------------------------------------------ tool discovery
    def locate(self, folder: str) -> ToolInfo:
        folder = (folder or "").strip()
        if not folder or re.search(r"[\x00-\x1f]", folder):
            raise ToolError("Enter the folder where the VCF Download Tool was extracted")
        if folder.endswith((".tar.gz", ".tgz")):
            # user picked the archive itself: extract it next to itself and use the result
            if self._sh(f"test -f {q(folder)}", timeout=10).rc != 0:
                raise ToolError(f"Archive {folder} not found on the VM")
            folder = self.extract(folder, folder.rsplit("/", 1)[0] or "/")
        script = f"""
f={q(folder)}
case "$f" in "~"*) f="$HOME${{f#\\~}}";; esac
if [ -f "$f" ] && [ "$(basename "$f")" = vcf-download-tool ]; then b="$f";
elif [ -x "$f/bin/vcf-download-tool" ]; then b="$f/bin/vcf-download-tool";
elif [ -x "$f/vcf-download-tool" ]; then b="$f/vcf-download-tool";
else
  c=$(find "$f" -maxdepth 3 -type f -name vcf-download-tool -path '*/bin/*' 2>/dev/null | sort | tail -1)
  [ -n "$c" ] && b="$c"
fi
if [ -z "${{b:-}}" ]; then
  if [ ! -e "$f" ]; then echo "NOTFOUND"; exit 3; fi
  echo "NOTOOL"; find "$f" -maxdepth 2 -type f -name 'vcf-download-tool*.tar.gz' 2>/dev/null | sort; exit 4
fi
chmod u+x "$b" "$(dirname "$b")"/* 2>/dev/null
echo "BIN=$(readlink -f "$b")"
echo "ROOT=$(readlink -f "$(dirname "$b")/..")"
"""
        r = self._sh(script, timeout=30)
        if r.rc == 3:
            raise ToolError(f"Folder {folder} not found on the VM")
        if r.rc == 4:
            tars = [l for l in r.out.splitlines()[1:] if l.strip()]
            raise ToolError("No vcf-download-tool binary in this folder"
                            + (" - a tool archive was found, extract it first" if tars else ""), tarballs=tars)
        if r.rc != 0:
            raise ToolError(f"Could not inspect folder: {r.output}")
        kv = dict(l.split("=", 1) for l in r.out.splitlines() if "=" in l)
        binary = kv["BIN"]
        bin_dir = binary.rsplit("/", 1)[0]
        v = self._sh(f"cd {q(bin_dir)} && ./vcf-download-tool --version </dev/null 2>&1", timeout=120)
        version = parse_version(v.out + v.err) or parse_version(binary)
        if v.rc != 0 and not version:
            raise ToolError(f"Tool found but failed to start (Java/permissions?):\n{strip_ansi(v.output)[-2000:]}")
        self.info = ToolInfo(folder=folder, bin_dir=bin_dir, binary=binary, version=version, root=kv.get("ROOT", bin_dir))
        self._help_cache.clear()
        return self.info

    def extract(self, tarball: str, dest: str) -> str:
        if not tarball.endswith((".tar.gz", ".tgz")):
            raise ToolError("Only .tar.gz archives are supported")
        r = self._sh(f"mkdir -p {q(dest)} && tar -xzf {q(tarball)} -C {q(dest)} && "
                     f"tar -tzf {q(tarball)} | head -1 | cut -d/ -f1", timeout=900)
        if r.rc != 0:
            raise ToolError(f"Extraction failed: {r.output}")
        top = r.out.strip().splitlines()[-1] if r.out.strip() else ""
        return f"{dest.rstrip('/')}/{top}" if top else dest

    def env_report(self) -> dict:
        """Facts about the VM useful for the wizard (disk, OS, java, sudo)."""
        r = self._sh("""
. /etc/os-release 2>/dev/null; echo "OS=${PRETTY_NAME:-unknown}"
echo "KERNEL=$(uname -r)"; echo "USER=$(id -un)"; echo "HOSTNAME=$(hostname -f 2>/dev/null || hostname)"
echo "IPS=$(hostname -I 2>/dev/null)"
command -v java >/dev/null && echo "JAVA=$(java -version 2>&1 | head -1)"
sudo -n true 2>/dev/null && echo SUDO=nopasswd || echo SUDO=password
command -v nginx >/dev/null && echo NGINX=yes || echo NGINX=no
command -v tmux >/dev/null && echo TMUX=yes || echo TMUX=no
""", timeout=30)
        return dict(l.split("=", 1) for l in r.out.splitlines() if "=" in l)

    # ------------------------------------------------------------ sync runs
    def run(self, built: BuiltCommand, timeout: float = 600) -> dict:
        info = self._require()
        self.ensure_ceip()
        run_dir = f"{self.workdir}/tmp/{uuid.uuid4().hex}"
        try:
            final = self._write_secrets(built, f"{run_dir}/secrets")
            cmd = f"cd {q(info.bin_dir)} && ./vcf-download-tool {shlex.join(final.argv)} </dev/null 2>&1"
            started = time.time()
            r = self._sh(cmd, timeout=timeout)
            out = strip_ansi(r.out + r.err)
            return {"rc": r.rc, "output": out, "display": final.display, "table": parse_table(out),
                    "seconds": round(time.time() - started, 1)}
        finally:
            self._sh(f"rm -rf {q(run_dir)}", timeout=30)

    def help(self, words: list[str]) -> dict:
        info = self._require()
        for w in words:
            if not re.fullmatch(r"[a-z][a-z-]*", w):
                raise ToolError(f"invalid command word {w!r}")
        key = " ".join(words)
        if key not in self._help_cache:
            r = self._sh(f"cd {q(info.bin_dir)} && ./vcf-download-tool {shlex.join(words)} --help </dev/null 2>&1",
                         timeout=120)
            parsed = parse_help(r.out + r.err)
            parsed["raw"] = strip_ansi(r.out + r.err)
            self._help_cache[key] = parsed
        return self._help_cache[key]

    def help_tree(self) -> dict:
        """Walk `--help` for every group and sub-command of the installed tool."""
        tree = {}
        for group in self.help([]).get("commands", []):
            gh = self.help([group])
            subs = gh.get("commands", [])
            tree[group] = {"help": gh, "subcommands": {}}
            for sub in subs:
                sh = self.help([group, sub])
                tree[group]["subcommands"][sub] = {"help": sh, "subcommands": {
                    s2: self.help([group, sub, s2]) for s2 in sh.get("commands", [])}}
        return tree

    def generate_depot_id(self) -> dict:
        """Return the Software Depot ID, creating one only if none exists yet.

        Never regenerates: on 9.1.2 'configuration generate' with an existing ID asks
        'Confirm Software depot ID regeneration. Current activation code will be invalidated (Y/N)?'.
        So: 'configuration get --software-depot-id' first (9.1.2+), generate only when it has no ID.
        """
        from .vcfdt.catalog import get_command
        from .vcfdt.builder import build_command, build_raw
        res = self.run(build_raw(["configuration", "get"], {"software-depot-id": True}, set(), secret_dir="/x"))
        depot_id = parse_depot_id(res["output"]) if res["rc"] == 0 else None
        created = False
        if not depot_id:
            res = self.run(build_command(get_command("configuration generate"), {}, secret_dir="/x"))
            depot_id = parse_depot_id(res["output"]) if "regeneration" not in res["output"].lower() else None
            created = bool(depot_id)
        res["depot_id"] = depot_id
        res["created"] = created
        res["registration_url"] = parse_registration_url(res["output"]) or "https://vcf.broadcom.com/"
        return res

    def set_ceip(self, value: str) -> None:
        info = self._require()
        if value not in ("ENABLE", "DISABLE"):
            raise ToolError("CEIP must be ENABLE or DISABLE")
        d = f"{info.root}/conf/telemetry"
        r = self._sh(f"mkdir -p {q(d)} && printf 'obtu.telemetry.config=%s\\n' {q(value)} > {q(d + '/telemetry.flag')}")
        if r.rc != 0:
            raise ToolError(r.output)
        self.ceip_choice = value
        self._ceip_ok_for = info.root

    # ------------------------------------------------------------ background jobs
    def _job_dir(self, jid: str) -> str:
        if not _JOB_ID.match(jid or ""):
            raise ToolError("invalid job id")
        return f"{self.workdir}/jobs/{jid}"

    def _new_job(self) -> tuple[str, str]:
        jid = time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:8]
        jdir = self._job_dir(jid)
        self._mkprivate(jdir)
        return jid, jdir

    def _launch(self, jid: str, jdir: str, meta: dict, cwd: str, command: str, first_log: str) -> str:
        self.remote.write_file(f"{jdir}/job.json", json.dumps(meta), 0o600)
        self.remote.write_file(f"{jdir}/run.sh", JOB_SCRIPT.format(job=q(jdir), bin_dir=q(cwd), command=command),
                               0o700)
        self.remote.write_file(f"{jdir}/output.log", first_log, 0o600)
        r = self._sh(f"cd {q(jdir)} && (setsid bash ./run.sh >/dev/null 2>&1 </dev/null &) ; echo started")
        if r.rc != 0:
            raise ToolError(f"could not start job: {r.output}")
        return jid

    def start_job(self, built: BuiltCommand | list[BuiltCommand], title: str, key: str = "",
                  meta: dict | None = None, keep_going: bool = False) -> str:
        """Run one tool command - or several in order - detached on the VM.

        Several steps stop at the first failure, unless keep_going: then every step runs (independent downloads,
        e.g. ESX patches must not be skipped because Broadcom refused one artifact), each step's exit code is
        written to $JOB/step_rc and the job's exit code is the first non-zero one."""
        info = self._require()
        self.ensure_ceip()
        steps = built if isinstance(built, list) else [built]
        if not steps:
            raise ToolError("nothing to run")
        jid, jdir = self._new_job()
        finals = [self._write_secrets(b, f"{jdir}/secrets" + (f"/{i}" if len(steps) > 1 else ""))
                  for i, b in enumerate(steps, 1)]
        if len(finals) == 1:
            command = "./vcf-download-tool " + shlex.join(finals[0].argv)
            first = f"$ {finals[0].display}\n"
        else:
            parts = []
            for i, f in enumerate(finals, 1):
                banner = f"===== Step {i} of {len(finals)}: {f.display}"
                run = f"echo {q(banner)} && ./vcf-download-tool {shlex.join(f.argv)}"
                parts.append(f'{run}; r=$?; echo "{i} $r" >> "$JOB/step_rc"; [ "$RC" = 0 ] && RC=$r'
                             if keep_going else run)
            command = ("( RC=0; " + "; ".join(parts) + '; exit "$RC" )') if keep_going else \
                "( " + " && ".join(parts) + " )"
            first = "".join(f"# step {i}: {f.display}\n" for i, f in enumerate(finals, 1))
        m = {"id": jid, "title": title, "key": key, "display": " ; ".join(f.display for f in finals),
             "created": time.time(), "bin_dir": info.bin_dir, "tool_version": info.version, "steps": len(finals),
             "keep_going": keep_going, **(meta or {})}
        return self._launch(jid, jdir, m, info.bin_dir, command, first)

    def start_script_job(self, script: str, title: str, key: str = "script", secrets: dict[str, str] | None = None,
                         sudo: str | None = None, meta: dict | None = None) -> str:
        """Run a bash script detached on the VM (export, repo setup...). No tool needed.

        The script sees $SECRETS (0700 dir with 0600 files, removed when the job ends) and $JOBDIR.
        sudo: None = run as the SSH user, "nopasswd" = sudo -n, "password" = sudo -S fed from $SECRETS/sudo-password.
        """
        jid, jdir = self._new_job()
        sd = f"{jdir}/secrets"
        self._mkprivate(sd)
        for name, content in (secrets or {}).items():
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name):
                raise ToolError("bad secret name")
            self.remote.write_file(f"{sd}/{name}", content if content.endswith("\n") else content + "\n", 0o600)
        self.remote.write_file(f"{jdir}/task.sh", script, 0o700)
        env = f"SECRETS={q(sd)} JOBDIR={q(jdir)}"
        if sudo is None:
            command = f"env {env} bash ./task.sh"
        elif sudo == "nopasswd":
            command = f"sudo -n env {env} bash ./task.sh"
        elif sudo == "password":
            if "sudo-password" not in (secrets or {}):
                raise ToolError("sudo password missing")
            command = f"( sudo -S -p '' env {env} bash ./task.sh < {q(sd + '/sudo-password')} )"
        else:
            raise ToolError("bad sudo mode")
        m = {"id": jid, "title": title, "key": key, "display": title, "created": time.time(), **(meta or {})}
        return self._launch(jid, jdir, m, jdir, command, f"# {title}\n")

    def job_status(self, jid: str) -> dict:
        jdir = self._job_dir(jid)
        r = self._sh(f"""cd {q(jdir)} 2>/dev/null || {{ echo MISSING; exit 0; }}
pid=$(cat pid 2>/dev/null)
alive=no; [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && alive=yes
# read the result only AFTER the liveness check: a job ending in between must not look "lost"
ec=$(cat exit_code 2>/dev/null); st=$(cat state 2>/dev/null)
echo "PID=$pid"; echo "EC=$ec"; echo "ST=$st"; echo "ALIVE=$alive"
echo "SIZE=$(stat -c %s output.log 2>/dev/null || echo 0)"
echo "STARTED=$(cat started 2>/dev/null)"; echo "FINISHED=$(cat finished 2>/dev/null)"
[ -f result.json ] && echo "RESULT=$(tr -d '\\n' < result.json)"
""", timeout=30)
        if r.out.strip() == "MISSING":
            raise ToolError("job not found")
        kv = dict(l.split("=", 1) for l in r.out.splitlines() if "=" in l)
        ec = kv.get("EC", "")
        if kv.get("ST") == "cancelled":
            state = "cancelled"
        elif ec != "":
            state = "succeeded" if ec == "0" else "failed"
        elif kv.get("ALIVE") == "yes":
            state = "running"
        elif not kv.get("PID"):
            state = "starting"
        else:
            state = "lost"
            # wrapper died without its EXIT trap (SIGKILL/OOM/reboot): make sure no secret stays behind
            self._sh(f"rm -rf {q(jdir)}/secrets", timeout=20)
        out = {"id": jid, "state": state, "exit_code": int(ec) if ec.lstrip("-").isdigit() else None,
               "log_size": int(kv.get("SIZE") or 0), "started": kv.get("STARTED") or None,
               "finished": kv.get("FINISHED") or None}
        if kv.get("RESULT"):
            try:
                _apply_result(out, json.loads(kv["RESULT"]))
            except json.JSONDecodeError:
                pass
        return out

    def job_outcome(self, jid: str, st: dict | None = None) -> dict:
        """Status of a job plus, for finished downloads, which packages Broadcom does not license to this account
        ("Licensing Missing"). Those are not errors: a job that failed only because of them counts as done.
        Worked out once from the job log + vdt.log and cached in the job folder (result.json)."""
        st = st or self.job_status(jid)
        if st["state"] not in ("succeeded", "failed") or st.get("result_v") == licensing.RESULT_VERSION:
            return st
        jdir = self._job_dir(jid)
        try:
            meta = self.job_meta(jid)
        except ToolError:
            return st
        if not re.search(r"download|binaries|artifacts|esx|metadata", meta.get("key") or "") or not meta.get("bin_dir"):
            return st
        log_dir = meta["bin_dir"].rstrip("/").rsplit("/", 1)[0] + "/log"
        r = self._sh(f"""cd {q(jdir)} 2>/dev/null || exit 0
echo '@@CONSOLE'; grep -avE {q(licensing.CONSOLE_NOISE)} output.log 2>/dev/null | tail -c 4000000
echo '@@STEPRC'; cat step_rc 2>/dev/null
echo '@@VDT'
for f in {q(log_dir)}/vdt.*.tar.gz; do [ -f "$f" ] && [ "$f" -nt started ] && tar -xzOf "$f" 2>/dev/null | grep -ahE {q(licensing.VDT_FORBIDDEN_GREP)}; done
grep -ahE {q(licensing.VDT_FORBIDDEN_GREP)} {q(log_dir)}/vdt.log 2>/dev/null
true""", timeout=180)
        parts = re.split(r"^@@(CONSOLE|STEPRC|VDT)\n?", r.out, flags=re.M)
        sec = dict(zip(parts[1::2], parts[2::2]))
        step_rc = {}
        for line in sec.get("STEPRC", "").splitlines():
            a = line.split()
            if len(a) == 2 and a[0].isdigit() and a[1].lstrip("-").isdigit():
                step_rc[int(a[0])] = int(a[1])
        res = licensing.analyse(sec.get("CONSOLE", ""), sec.get("VDT", ""), ids=meta.get("ids"),
                                exit_code=st.get("exit_code"), step_rc=step_rc, total_steps=int(meta.get("steps") or 1),
                                started=st.get("started"))
        self.remote.write_file(f"{jdir}/result.json", json.dumps(res) + "\n", 0o600)
        _apply_result(st, res)
        return st

    def job_log(self, jid: str, offset: int = 0, limit: int = 256 * 1024) -> dict:
        jdir = self._job_dir(jid)
        data = self.remote.read_bytes(f"{jdir}/output.log", max(0, int(offset)), limit)
        return {"data": strip_ansi(data.decode(errors="replace")), "next_offset": max(0, int(offset)) + len(data)}

    def cancel_job(self, jid: str) -> None:
        jdir = self._job_dir(jid)
        self._sh(f"pid=$(cat {q(jdir)}/pid 2>/dev/null) && [ -n \"$pid\" ] && kill -TERM -- -\"$pid\" 2>/dev/null "
                 f"|| kill -TERM \"$pid\" 2>/dev/null; true")

    def job_meta(self, jid: str) -> dict:
        raw = self.remote.read_bytes(f"{self._job_dir(jid)}/job.json")
        if not raw:
            raise ToolError("job not found")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ToolError("job record is damaged") from exc

    def list_jobs(self, limit: int = 50) -> list[dict]:
        r = self._sh(f"""cd {q(self.workdir)}/jobs 2>/dev/null || exit 0
for d in $(ls -1 | sort -r | head -n {int(limit)}); do [ -f "$d/job.json" ] && cat "$d/job.json" && echo; done""",
                     timeout=30)
        jobs = []
        for line in r.out.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    meta = json.loads(line)
                except json.JSONDecodeError:
                    continue
                try:
                    meta.update(self.job_status(meta["id"]))
                except ToolError:
                    continue
                jobs.append(meta)
        return jobs

    def purge_stale_secrets(self, tmp_max_age_min: int = 120) -> None:
        """Delete secrets of finished or lost jobs, plus leftovers of interrupted sync runs.

        - tmp/ run dirs are only removed when older than `tmp_max_age_min`, so in-flight runs of
          other concurrent sessions for the same VM user are untouched.
        - job secrets are removed when the job has an exit_code OR its wrapper process is gone
          (SIGKILL / OOM / reboot never reach the EXIT trap).
        """
        self._sh(f"""find {q(self.workdir)}/tmp -mindepth 1 -maxdepth 1 -mmin +{int(tmp_max_age_min)} \\
  -exec rm -rf {{}} + 2>/dev/null
for d in {q(self.workdir)}/jobs/*/; do
  [ -d "$d/secrets" ] || continue
  if [ -f "$d/exit_code" ]; then rm -rf "$d/secrets"; continue; fi
  pid=$(cat "$d/pid" 2>/dev/null)
  if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then rm -rf "$d/secrets"; fi
done; true""", timeout=30)

    def delete_job(self, jid: str) -> None:
        st = self.job_status(jid)
        if st["state"] in ("running", "starting"):
            raise ToolError("cancel the job before deleting it")
        self._sh(f"rm -rf {q(self._job_dir(jid))}")

    def depot_usage(self, store: str) -> dict:
        if not store.startswith("/") or re.search(r"[\x00-\x1f]", store):
            raise ToolError("depot store must be an absolute path")
        r = self._sh(f"""s={q(store)}; [ -d "$s" ] || {{ echo MISSING; exit 0; }}
df -Pk "$s" | awk 'NR==2{{print "DF="$2","$3","$4}}'
du -sk "$s" 2>/dev/null | awk '{{print "TOTAL="$1}}'
cd "$s" && find . -mindepth 1 -maxdepth 3 -type d -print0 2>/dev/null | xargs -0 -r du -sk 2>/dev/null | sort -k2""",
                     timeout=300)
        if r.out.strip() == "MISSING":
            return {"exists": False}
        dirs, kv = [], {}
        for l in r.out.splitlines():
            if "=" in l and l.split("=", 1)[0] in ("DF", "TOTAL"):
                k, v = l.split("=", 1)
                kv[k] = v
            elif "\t" in l:
                kb, p = l.split("\t", 1)
                dirs.append({"path": p.lstrip("./"), "kb": int(kb)})
        size, used, avail = (int(x) for x in kv.get("DF", "0,0,0").split(","))
        return {"exists": True, "fs_kb": size, "fs_used_kb": used, "fs_avail_kb": avail,
                "total_kb": int(kv.get("TOTAL", 0)), "dirs": dirs}

    def info_dict(self) -> dict | None:
        return asdict(self.info) if self.info else None
