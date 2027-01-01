"""Sort the FAILED packages of a download run by cause. vcf-download-tool reports all of them the same way (FAILED
row, exit code 1); only the cause tells them apart:

  licensing    Broadcom refuses the package to this activation code - depot "403 Forbidden / Access forbidden:
               insufficient permission" (vdt.log only), registry DENIED / UNAUTHORIZED.   -> "Licensing Missing"
  unavailable  The registry does not have the image: MANIFEST_UNKNOWN / NAME_UNKNOWN ("The named manifest is not
               known to the registry"). Broadcom-side: the path/tag in the release manifest is not published (yet)
               or moved (KB 380745/451356 pattern). Entitled packages get this too - e.g. Contour and Harbor, which the
               9.1.2 BOM lists as part of VCF and VVF - so it is NOT a licensing answer.   -> "Not published by Broadcom"
  error        network, disk, TLS, timeouts, checksums, rate limits... -> a real failure
Neither licensing nor unavailable can be fixed on this server, so a run that failed only for them counts as done.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .vcfdt.parsers import strip_ansi

UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_UUID = re.compile(UUID)
_STEP = re.compile(r"^===== Step (\d+) of (\d+):", re.M)
_BLOCK = re.compile(r"^\[([A-Z0-9_]+)\]:\s+Failed to (?:pull|download)\b")
# registry/depot answers that mean "not entitled"
_LICENSE_CAUSE = re.compile(r"\bDENIED\b|UNAUTHORIZED|403 Forbidden|Access forbidden|insufficient permission|"
                            r"not entitled", re.I)
# the registry does not have it (Broadcom-side), whoever asks
_UNAVAILABLE_CAUSE = re.compile(r"MANIFEST_UNKNOWN|NAME_UNKNOWN|manifest unknown|not known to the registry", re.I)
# causes that are clearly NOT about entitlement
_OTHER_CAUSE = re.compile(r"timeout|timed out|connection (refused|reset)|no such host|unknownhost|network is unreachable|"
                          r"no space|x509|certificate|tls handshake|\bEOF\b|TOOMANYREQUESTS|\b5\d\d\b|"
                          r"checksum|permission denied", re.I)
_FORBIDDEN_LINE = re.compile(rf"\bid ({UUID})\b.*(?:Access forbidden|insufficient permission|403 Forbidden)", re.I)
_VDT_TS = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?[+-]\d{4})")

RESULT_VERSION = 3            # bump when analyse() learns something new: cached result.json files get redone

# filters used on the VM so only the interesting part of huge logs travels over SSH
CONSOLE_NOISE = r"Download Progress|Downloading OCI images|still in progress|imgpkg (tag list|describe) failed"
VDT_FORBIDDEN_GREP = r"for id [0-9a-fA-F-]{36} with error (Access forbidden|.*403 Forbidden)"


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.split("|")]


def parse_tables(text: str) -> tuple[list[dict], list[dict]]:
    """(packages announced with an ID, summary rows with a Status) from vcf-download-tool's borderless pipe tables."""
    todo, summary = [], []
    header: list[str] | None = None
    for raw in strip_ansi(text).splitlines():
        line = raw.rstrip()
        if "|" not in line:
            if header and line.strip() and not re.fullmatch(r"-+", line.strip()):
                header = None
            continue
        cells = _cells(line)
        if cells[0] in ("ID", "Component"):
            header = cells
            continue
        if not header or len(cells) < len(header) - 1:
            continue
        row = dict(zip(header, cells + [""] * (len(header) - len(cells))))
        if "ID" in header and _UUID.fullmatch(row.get("ID", "")):
            todo.append({"id": row["ID"], "component": row.get("Component", ""),
                         "name": row.get("Component Full Name", ""), "version": row.get("Version", ""),
                         "type": row.get("Type", "") or row.get("Image Type", "")})
        elif "Status" in header and row.get("Component") and not re.match(r"^\d+ [A-Z_]+$", row["Component"]):
            summary.append({"component": row["Component"], "name": row.get("Component Full Name", ""),
                            "version": row.get("Version", ""), "type": row.get("Type", "") or row.get("Image Type", ""),
                            "status": row["Status"].upper()})
    return todo, summary


def _cause(block: str) -> str:
    if _LICENSE_CAUSE.search(block):
        return "licensing"
    if _UNAVAILABLE_CAUSE.search(block):
        return "unavailable"
    if _OTHER_CAUSE.search(block):
        return "error"
    return "unknown"          # e.g. "imgpkg ... Exit code: 1. Output:" with nothing after it


def console_causes(text: str) -> dict[str, list[str]]:
    """component -> ["licensing" | "unavailable" | "error" | "unknown", ...], one per '[COMPONENT]: Failed to ...'
    block on the console."""
    out: dict[str, list[str]] = {}
    comp, buf = None, []

    def flush():
        if comp:
            out.setdefault(comp, []).append(_cause("\n".join(buf)))

    for line in strip_ansi(text).splitlines():
        m = _BLOCK.match(line)
        if m:
            flush()
            comp, buf = m.group(1), [line]
        elif comp and (line.startswith("[") or line.startswith("=====") or line.startswith("ERROR:")):
            flush()
            comp, buf = None, []
        elif comp:
            buf.append(line)
    flush()
    return out


def forbidden_ids(vdt_lines: str, ids: set[str] | None = None, since: float | None = None) -> set[str]:
    """Bundle IDs the depot refused with 403 (vdt.log lines), optionally only this job's IDs and lines after `since`."""
    found = set()
    for line in (vdt_lines or "").splitlines():
        m = _FORBIDDEN_LINE.search(line)
        if not m:
            continue
        if since is not None:
            ts = _VDT_TS.match(line)
            if ts:
                try:
                    if datetime.strptime(ts.group(1), "%Y-%m-%dT%H:%M:%S.%f%z").timestamp() < since - 5:
                        continue
                except ValueError:
                    pass
        if ids is None or m.group(1) in ids:
            found.add(m.group(1))
    return found


def _iso(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def analyse(console: str, vdt_lines: str, *, ids: list[str] | None = None, exit_code: int | None = None,
            step_rc: dict[int, int] | None = None, total_steps: int = 1, started: str | None = None) -> dict:
    """Sort a finished download job's failed packages into licensing_missing, unavailable and failed_packages.

    done_with_notes = the run failed, but only because of licensing / unavailable packages: the job counts as done.
    """
    job_ids = set(ids or [])
    forbidden = forbidden_ids(vdt_lines, job_ids or None, _iso(started))
    text = strip_ansi(console or "")
    marks = list(_STEP.finditer(text))
    if marks:
        total_steps = max(total_steps, int(marks[0].group(2)))
        segs = {int(m.group(1)): text[m.start():(marks[i + 1].start() if i + 1 < len(marks) else len(text))]
                for i, m in enumerate(marks)}
    else:
        segs = {1: text}

    todo_all: dict[str, dict] = {}
    licensing: dict[str, dict] = {}
    unavailable: dict[str, dict] = {}
    problems: list[dict] = []
    downloaded: set[str] = set()
    bad_steps = []
    for n in range(1, total_steps + 1):
        seg = segs.get(n)
        if seg is None:
            if exit_code not in (None, 0):
                bad_steps.append(n)                     # never ran: an earlier step stopped the job (pre-1.3.2 jobs)
            continue
        todo, summary = parse_tables(seg)
        for t in todo:
            todo_all[t["id"]] = t
        causes = console_causes(seg)
        by_key = {}
        for t in todo:
            by_key.setdefault((t["component"], t["version"], t["type"]), t)
            by_key.setdefault((t["component"], t["version"], ""), t)
        for r in summary:
            if r["status"] in ("SUCCESS", "ALREADY_DOWNLOADED"):
                pkg = by_key.get((r["component"], r["version"], r["type"])) or by_key.get((r["component"], r["version"], ""))
                if pkg:
                    downloaded.add(pkg["id"])
        failed = [r for r in summary if r["status"] == "FAILED"]
        step_notes = 0
        for r in failed:
            pkg = by_key.get((r["component"], r["version"], r["type"])) or by_key.get((r["component"], r["version"], ""))
            cs = causes.get(r["component"]) or []
            # registry answers are per component, not per package: any real error wins; a block with an empty cause
            # (imgpkg "Output:" with nothing after it) follows the explicit answers of the same component
            entry = {"id": pkg["id"] if pkg else None, "component": r["component"], "name": r["name"] or
                     (pkg or {}).get("name", ""), "version": r["version"], "type": r["type"]}
            key = entry["id"] or f'{r["component"]}|{r["version"]}|{r["type"]}'
            if (pkg is not None and pkg["id"] in forbidden) or ("licensing" in cs and "error" not in cs):
                licensing[key] = entry
                step_notes += 1
            elif "unavailable" in cs and "error" not in cs:
                unavailable[key] = entry
                step_notes += 1
            else:
                problems.append(entry)
        rc = (step_rc or {}).get(n)
        if rc is None and n == max(segs) and exit_code not in (None, 0):
            rc = exit_code                              # old jobs: the last step that ran is the one that failed
        if rc not in (None, 0) and not (failed and step_notes == len(failed)):
            bad_steps.append(n)
    # forbidden IDs that never reached a summary table (e.g. the run was cut short) still deserve the label
    for i in forbidden:
        if i in todo_all and not any(e["id"] == i for e in licensing.values()):
            t = todo_all[i]
            licensing[i] = {k: t[k] for k in ("id", "component", "name", "version", "type")}
    for k in set(licensing) & set(unavailable):
        unavailable.pop(k)
    order = lambda e: (e["component"], e["version"])  # noqa: E731
    lic_list = sorted(licensing.values(), key=order)
    una_list = sorted(unavailable.values(), key=order)
    return {"licensing_missing": lic_list, "unavailable": una_list, "failed_packages": problems,
            "failed_steps": bad_steps, "downloaded_ids": sorted(downloaded - set(licensing) - set(unavailable)),
            "v": RESULT_VERSION,
            "done_with_notes": bool(exit_code not in (None, 0) and (lic_list or una_list) and not bad_steps
                                    and not problems)}
