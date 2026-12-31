"""Depot inventory and cleanup of old packages.

Layout written by vcf-download-tool:  <store>/PROD/COMP/<COMPONENT>/<files>   (binaries + artifacts)
                                       <store>/PROD/metadata, PROD/vsan/hcl, umds-patch-store  (managed by the tool)
File names carry the component version and build, e.g. VMware-VCSA-all-9.1.2.0100-26005978.iso or
nsx-unified-appliance-9.1.2.0.25929667.ova. A *package* = one component + build (all files sharing the build).
Files without a version (manifests, compatibility data, bundle-<n>.tar) are support files: shown, never auto-removed.

Removal: packages with a known bundle ID go through `vcf-download-tool binaries cleanup --id=...` (keeps the tool's
own bookkeeping consistent); whatever is still on disk afterwards is deleted directly.
"""
from __future__ import annotations

import re
import shlex
import time

q = shlex.quote
_VER = re.compile(r"(?<![\d.])(\d+\.\d+\.\d+(?:\.\d+)?)[.-](\d{6,9})(?!\d)")
_INCOMPLETE = re.compile(r"\.(part|partial|tmp|download|crdownload|inprogress)$", re.I)
_SAFE_REL = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+@=,-]*(/[A-Za-z0-9_][A-Za-z0-9_.+@=,-]*)+$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9-]{1,80}$")
MANAGED = ["PROD/metadata", "PROD/vsan/hcl", "umds-patch-store", "PROD/COMP/Compatibility"]

DEFAULT_RULES = {
    "keep_versions": 2,          # newest N versions of every component stay
    "min_age_days": 14,          # nothing downloaded in the last N days is removed
    "remove_incomplete": True,   # leftover partial / empty downloads
    "protect_releases": [],      # VCF releases whose packages always stay, e.g. ["9.1.2"]
    "never_clean": [],           # components that are never cleaned, e.g. ["VCFDT"]
    "pinned": [],                # "COMPONENT|build" packages the user marked keep
}


class InventoryError(ValueError):
    pass


def scan_script(store: str) -> str:
    return f"""s={q(store)}; [ -d "$s" ] || {{ echo MISSING; exit 0; }}
echo "TOTAL=$(du -sk "$s" 2>/dev/null | cut -f1)"
for d in {' '.join(MANAGED)}; do [ -d "$s/$d" ] && echo "SEC=$(du -sk "$s/$d" | cut -f1) $d"; done
[ -d "$s/PROD/COMP" ] && cd "$s/PROD/COMP" && find . -mindepth 2 -type f -not -path './Compatibility/*' \\
   -printf 'F\\t%s\\t%T@\\t%P\\n' 2>/dev/null | head -50000
true
"""


def _vkey(version: str, build: str) -> tuple:
    return tuple(int(x) for x in version.split(".")) + (int(build),)


def parse_scan(text: str) -> dict:
    if text.strip() == "MISSING":
        return {"exists": False, "total_kb": 0, "sections": [], "components": []}
    total, sections, comps = 0, [], {}
    for line in text.splitlines():
        if line.startswith("TOTAL="):
            total = int(line[6:] or 0)
        elif line.startswith("SEC="):
            kb, path = line[4:].split(" ", 1)
            sections.append({"path": path, "kb": int(kb)})
        elif line.startswith("F\t"):
            try:
                _, size, mtime, rel = line.split("\t", 3)
            except ValueError:
                continue
            name, _, fname = rel.partition("/")
            c = comps.setdefault(name, {"name": name, "packages": {}, "other_files": [], "bytes": 0})
            f = {"path": rel, "size": int(size), "mtime": float(mtime)}
            c["bytes"] += f["size"]
            m = _VER.search(fname.rsplit("/", 1)[-1])
            if not m or "/" in fname and fname.split("/")[0] in ("lcm", "obtu", "Compatibility"):
                c["other_files"].append(f)
                continue
            p = c["packages"].setdefault(m.group(2), {"component": name, "version": m.group(1), "build": m.group(2),
                                                      "files": [], "bytes": 0, "mtime": 0.0, "incomplete": False})
            p["files"].append(f)
            p["bytes"] += f["size"]
            p["mtime"] = max(p["mtime"], f["mtime"])
            if _INCOMPLETE.search(fname) or f["size"] == 0:
                p["incomplete"] = True
    out = []
    for c in sorted(comps.values(), key=lambda x: x["name"]):
        c["packages"] = sorted(c["packages"].values(), key=lambda p: _vkey(p["version"], p["build"]), reverse=True)
        out.append(c)
    return {"exists": True, "total_kb": total, "sections": sections, "components": out}


def index_from_table(table: dict) -> dict[str, str]:
    """{"COMPONENT|build": bundle id} from a parsed `binaries list` / `artifacts list` table."""
    cols = table.get("columns") or []
    idc = next((c for c in cols if re.fullmatch(r"(bundle\s*)?id", c, re.I)), None)
    cc = next((c for c in cols if re.fullmatch(r"component", c, re.I)), None)
    vc = next((c for c in cols if re.fullmatch(r"version", c, re.I)), None)
    out = {}
    if not (idc and cc and vc):
        return out
    for r in table.get("rows") or []:
        m = re.search(r"(\d{6,9})$", (r.get(vc) or "").strip())
        if m and r.get(idc) and r.get(cc):
            out[f"{r[cc].strip()}|{m.group(1)}"] = r[idc].strip()
    return out


def plan(rep: dict, rules: dict | None = None, boms: dict | None = None, ids: dict | None = None,
         now: float | None = None, active_download: bool = False) -> dict:
    r = {**DEFAULT_RULES, **(rules or {})}
    now = now or time.time()
    keep_n = max(1, int(r["keep_versions"] or 1))
    min_age = max(0, int(r["min_age_days"] or 0)) * 86400
    pinned = set(r["pinned"] or [])
    never = set(r["never_clean"] or [])
    protected: dict[str, list[str]] = {}
    for rel in r["protect_releases"] or []:
        for key in (boms or {}).get(rel, []):
            protected.setdefault(key, []).append(rel)
    ids = ids or {}
    rm_bytes = rm_pk = keep_bytes = 0
    for c in rep.get("components", []):
        complete_rank = 0
        for p in c["packages"]:
            key = f"{c['name']}|{p['build']}"
            p["key"], p["bundle_id"] = key, ids.get(key)
            age_days = int((now - p["mtime"]) // 86400)
            p["age_days"] = age_days
            if p["incomplete"]:
                if not r["remove_incomplete"]:
                    act, why = "keep", "incomplete download (removal switched off)"
                elif active_download:
                    act, why = "keep", "incomplete - a download is running right now"
                else:
                    act, why = "remove", "incomplete download (partial or empty file)"
            else:
                complete_rank += 1
                if key in pinned:
                    act, why = "keep", "pinned by you"
                elif c["name"] in never:
                    act, why = "keep", f"{c['name']} is never cleaned"
                elif key in protected:
                    act, why = "keep", "part of VCF " + ", ".join(protected[key])
                elif complete_rank <= keep_n:
                    act, why = "keep", "newest version" if complete_rank == 1 else f"one of the {keep_n} newest versions"
                elif now - p["mtime"] < min_age:
                    act, why = "keep", f"downloaded {age_days} days ago (less than {r['min_age_days']})"
                else:
                    act, why = "remove", f"older than the {keep_n} newest version{'s' if keep_n > 1 else ''}"
            p["action"], p["reason"] = act, why
            if act == "remove":
                rm_bytes += p["bytes"]
                rm_pk += 1
            else:
                keep_bytes += p["bytes"]
        keep_bytes += sum(f["size"] for f in c["other_files"])
    rep["rules"] = r
    rep["summary"] = {"remove_bytes": rm_bytes, "remove_packages": rm_pk, "keep_bytes": keep_bytes,
                      "packages": sum(len(c["packages"]) for c in rep.get("components", []))}
    return rep


def render_cleanup_script(store: str, packages: list[dict], tool_bin: str | None = None) -> str:
    if not store.startswith("/") or re.search(r"[\x00-\x1f]", store):
        raise InventoryError("bad depot folder")
    files, ids = [], []
    for p in packages:
        for f in p["files"]:
            rel = f["path"]
            if not _SAFE_REL.match(rel) or ".." in rel.split("/") or rel.startswith("Compatibility/"):
                raise InventoryError(f"refusing to remove {rel!r}")
            files.append(rel)
        if p.get("bundle_id"):
            if not _SAFE_ID.match(p["bundle_id"]):
                raise InventoryError(f"bad bundle id {p['bundle_id']!r}")
            ids.append(p["bundle_id"])
    if not files:
        raise InventoryError("nothing selected")
    comp = f"{store.rstrip('/')}/PROD/COMP"
    lines = ["set -uo pipefail", f"COMP={q(comp)}", f"STORE={q(store)}",
             'BEFORE=$(du -sk "$STORE" | cut -f1)',
             f'echo "Removing {len(packages)} package(s), {len(files)} file(s) from $COMP"']
    if ids and tool_bin:
        lines += ['echo "===== Step 1 of 2: vcf-download-tool binaries cleanup (known bundle IDs)"',
                  f"{q(tool_bin)} binaries cleanup --depot-store={q(store)} --id={q(','.join(ids))} </dev/null "
                  '|| echo "WARNING: the tool cleanup failed - removing the files directly instead"',
                  'echo "===== Step 2 of 2: removing remaining files"']
    n = len(files)
    for i, rel in enumerate(files, 1):
        lines.append(f'if [ -e "$COMP"/{q(rel)} ]; then rm -f -- "$COMP"/{q(rel)} && echo "[{i}/{n}] removed {rel}" '
                     f'|| {{ echo "ERROR: could not remove {rel}"; FAIL=1; }}; fi')
    lines += ['find "$COMP" -mindepth 1 -type d -empty -delete 2>/dev/null || true',
              'AFTER=$(du -sk "$STORE" | cut -f1)',
              'echo "Freed $(( (BEFORE-AFTER)/1024 )) MB (depot is now $((AFTER/1024)) MB)"',
              'exit ${FAIL:-0}']
    return "\n".join(lines) + "\n"
