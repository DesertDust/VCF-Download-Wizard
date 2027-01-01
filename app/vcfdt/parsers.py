"""Parsers for vcf-download-tool console output.

The tool's exact output format varies between builds, so every parser is
tolerant and the GUI always shows the raw output next to the parsed view.
"""
from __future__ import annotations

import re

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_OPT = re.compile(
    r"^\s*(?P<req>\*\s+)?(?:\\\*\s+)?(?:(?P<short>-[A-Za-z]),\s*)?(?P<long>--[A-Za-z0-9][\w-]*)"
    r"(?P<val>=<[^>]*>|=\S*|\s<[^>]+>)?(?:\s+(?P<desc>\S.*))?$"
)
_GROUP = re.compile(r"^(\[[A-Z_]+\].*|[A-Z][^:]{2,60}:)\s*$")
_CHOICES = re.compile(r"Valid values:\s*([A-Za-z0-9_, |]+)")
_SECRET_HINT = re.compile(r"(password|token|activation-code)", re.I)
_VERSION = re.compile(r"(?<![\d.])(\d+\.\d+\.\d+\.\d+(?:\.\d+)*)(?![\d.])")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_DEPOT_ID = re.compile(r"(?i)depot[\s_-]*id\s*[:=]\s*\n?\s*([A-Za-z0-9]+(?:-[A-Za-z0-9]+){3,})")
_REGISTER_URL = re.compile(r"https://vcf\.broadcom\.com/\S*register\S*?(?=[.,;)]?(?:\s|$))")


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text or "")


def parse_version(text: str) -> str | None:
    m = _VERSION.search(strip_ansi(text))
    return m.group(1) if m else None


_REL_LINE = re.compile(r"^\s*(\d+\.\d+\.\d+(?:\.\d+)?)\s*$")


def version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.\-+]", v))


def parse_release_versions(text: str) -> list[str]:
    """VCF versions printed by `releases list` (no --vcf-version), newest first.

    The tool prints them as bare lines after "Successfully downloaded unified release manifest file." (9.0-9.1):
        9.1.2.0
        9.1.1.0
    Older/newer builds may print a table with a Version column; both are read."""
    text = strip_ansi(text)
    vers = {m.group(1) for line in text.splitlines() if (m := _REL_LINE.match(line))}
    t = parse_table(text)
    col = next((c for c in t["columns"] if re.fullmatch(r"(?i)(vcf\s*)?(release\s*)?version", c.strip())), None)
    if col:
        vers |= {str(r.get(col, "")).strip() for r in t["rows"] if _REL_LINE.match(str(r.get(col, "")))}
    return sorted(vers, key=version_key, reverse=True)


def parse_depot_id(text: str) -> str | None:
    """Real 9.1.2: '... use this Software depot ID: <uuid>'. Only an ID-shaped token (UUID or
    dash-separated groups) is accepted - never a plain word from a prompt."""
    t = strip_ansi(text)
    m = _UUID.search(t)
    if m:
        return m.group(0)
    m = _DEPOT_ID.search(t)
    return m.group(1) if m else None


def parse_registration_url(text: str) -> str | None:
    m = _REGISTER_URL.search(strip_ansi(text))
    return m.group(0) if m else None


def parse_help(text: str) -> dict:
    """Parse picocli-style help into {usage, description, options[], commands[]}."""
    lines = strip_ansi(text).splitlines()
    options: list[dict] = []
    commands: list[str] = []
    usage, desc_lines = "", []
    group = "Options"
    cur: dict | None = None
    section = None
    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            cur = None
            if section == "commands":
                section = None
            continue
        if stripped.lower().startswith("usage:"):
            section = "usage"
            usage = stripped[6:].strip()
            continue
        if section == "usage" and not stripped.startswith("-") and not stripped.lower().startswith(
                ("description:", "commands:")) and not _OPT.match(line) and usage == "":
            usage = stripped
            continue
        if stripped.lower() == "description:":
            section = "description"
            continue
        if stripped.lower() == "commands:":
            section = "commands"
            continue
        if section == "commands":
            m = re.match(r"^\s+([a-z][\w-]*)(\s{2,}.*)?$", line)
            if m:
                commands.append(m.group(1))
                continue
            section = None
        m = _OPT.match(line)
        if m and (raw.startswith(" ") or raw.startswith("*") or raw.startswith("-") or raw.startswith("\\")):
            section = "options"
            name = m.group("long")[2:]
            val = m.group("val")
            cur = {
                "name": name, "short": m.group("short"), "takes_value": bool(val),
                "metavar": (val or "").strip(" =<>") or None, "required_in_group": bool(m.group("req")),
                "help": (m.group("desc") or "").strip(), "group": group,
                "secret": bool(name.endswith("-file") and _SECRET_HINT.search(name)),
                "choices": [],
            }
            if name not in ("help", "version"):
                options.append(cur)
            continue
        if _GROUP.match(stripped) and not raw.startswith(" "):
            group = stripped.rstrip(":").strip()
            cur = None
            section = "options"
            continue
        if cur is not None and raw.startswith(" "):
            cur["help"] = (cur["help"] + " " + stripped).strip()
            continue
        if section == "description":
            desc_lines.append(stripped)
    for o in options:
        cm = _CHOICES.search(o["help"])
        if cm:
            o["choices"] = [c.strip() for c in re.split(r"[,|]", cm.group(1)) if c.strip()]
    return {"usage": usage, "description": " ".join(desc_lines), "options": options, "commands": commands}


def _split_pipe(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_table(text: str) -> dict:
    """Extract the first table (ASCII box or column-aligned) from tool output."""
    lines = [l.rstrip() for l in strip_ansi(text).splitlines()]

    # ASCII box / pipe table
    pipe = [l for l in lines if l.strip().startswith("|") and l.strip().endswith("|")]
    if len(pipe) >= 2:
        header = _split_pipe(pipe[0])
        rows = []
        for l in pipe[1:]:
            cells = _split_pipe(l)
            if cells == header:
                continue
            cells += [""] * (len(header) - len(cells))
            rows.append(dict(zip(header, cells)))
        return {"columns": header, "rows": rows}

    # Borderless pipe table (vcf-download-tool 9.1.2):  "ID | Component | ... | Type" with "-----" rulers
    # and a trailing "N elements" line. Header = first line with >=1 " | " that is followed by a ruler.
    for i, l in enumerate(lines):
        if " | " not in l or i + 1 >= len(lines) or not re.fullmatch(r"\s*-{3,}\s*", lines[i + 1]):
            continue
        header = [c.strip() for c in l.split("|")]
        if not all(header):
            continue
        rows = []
        for body in lines[i + 2:]:
            if re.fullmatch(r"\s*-{3,}\s*", body) or not body.strip():
                if rows:
                    break
                continue
            if "|" not in body:
                break
            cells = [c.strip() for c in body.split("|")]
            cells += [""] * (len(header) - len(cells))
            rows.append(dict(zip(header, cells[:len(header)])))
        return {"columns": header, "rows": rows}

    # Column aligned with a dashed underline row
    for i in range(1, len(lines)):
        dash = lines[i]
        if dash.strip() and re.fullmatch(r"[\s-]+", dash) and dash.count("-") >= 2 and len(dash.split()) >= 2:
            starts = [m.start() for m in re.finditer(r"-+", dash)]
            header_line = lines[i - 1]
            return _slice_rows(header_line, starts, lines[i + 1:])

    # Header detected by well-known column names, split by 2+ spaces
    for i, l in enumerate(lines):
        if re.match(r"^\s*(Component|Name|Bundle|Release|Product|Version)\b", l) and len(re.split(r"\s{2,}", l.strip())) >= 2:
            starts = [m.start() for m in re.finditer(r"(?:(?<=\s\s)|^)\S", l)]
            return _slice_rows(l, starts, lines[i + 1:])
    return {"columns": [], "rows": []}


def _slice_rows(header_line: str, starts: list[int], body: list[str]) -> dict:
    def cut(line: str) -> list[str]:
        out = []
        for j, s in enumerate(starts):
            e = starts[j + 1] if j + 1 < len(starts) else None
            out.append(line[s:e].strip() if e else line[s:].strip())
        return out

    cols = cut(header_line)
    rows = []
    for l in body:
        if not l.strip():
            if rows:
                break
            continue
        if re.fullmatch(r"[\s\-=+]+", l):
            continue
        rows.append(dict(zip(cols, cut(l))))
    return {"columns": cols, "rows": rows}


# ------------------------------------------------------------------ plain-language error hints
_HINTS = [
    (r"(?i)software depot id regeneration",
     "This tool already has a Software Depot ID",
     "The wizard keeps the existing ID, because generating a new one would invalidate your current activation code. "
     "Use the ID shown in step 3 (Broadcom access)."),
    (r"CEIP\(Y/N\)|NoSuchElementException: No line found",
     "The tool stopped to ask about CEIP",
     "The VCF Download Tool asks once whether to join Broadcom's Customer Experience Improvement Program (CEIP). "
     "Choose Enable or Disable in step 2 (Download tool) and try again."),
    (r"(?i)fail to parse depot access activation code|invalid activation code|activation code.*(invalid|expired)",
     "Broadcom did not accept the activation code",
     "Copy the activation code again from vcf.broadcom.com (Software Depot Registrations) and paste it in step 3. "
     "Make sure it belongs to the Software Depot ID shown in step 3."),
    (r"(?i)authentication failed|unauthori[sz]ed|401|invalid (download )?token",
     "Broadcom rejected the login (activation code / token)",
     "Enter a valid activation code in step 3 (Broadcom access)."),
    (r"(?i)unknownhost|name or service not known|temporary failure in name resolution|connection timed out|"
     r"connect timed out|network is unreachable|no route to host|connection refused",
     "The VM cannot reach Broadcom on the internet",
     "Check DNS and outbound HTTPS (443) from the VM, or set a proxy in step 4 (Download folder)."),
    (r"(?i)no space left on device|not enough (disk )?space",
     "The disk is full",
     "Free up space or choose a download folder on a bigger disk in step 4. VCF downloads need hundreds of GB."),
    (r"(?i)accessdeniedexception|permission denied|operation not permitted",
     "Permission denied on the VM",
     "The SSH user cannot write there. Pick another folder, or let the wizard create it with sudo in step 4."),
    (r"(?i)pkix path building failed|unable to find valid certification path",
     "A proxy or firewall is intercepting HTTPS",
     "Import your proxy's CA certificate in step 4 (Proxy settings) so the tool trusts it."),
]


def explain(output: str) -> dict | None:
    """Translate known vcf-download-tool failures into {title, fix} a non-expert can act on."""
    text = strip_ansi(output or "")
    for pattern, title, fix in _HINTS:
        if re.search(pattern, text):
            return {"title": title, "fix": fix}
    return None
