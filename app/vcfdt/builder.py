"""Build a vcf-download-tool argv from catalog + GUI values.

Security properties:
* values are validated per option kind (enum membership, version syntax, no control chars);
* argv is a list - callers quote it with shlex.join before it reaches a remote shell;
* SECRET options never appear in argv: the value is mapped to a file path inside
  `secret_dir`, and returned in `secret_files` for the caller to write with mode 0600
  and delete after the run.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

from .catalog import ENUM, FLAG, MULTI, PATH, SECRET, TEXT, VERSION, Command

TOOL = "vcf-download-tool"
_VER = r"\d+(?:\.\d+){1,3}"
VERSION_RE = re.compile(rf"^{_VER}(?:\.\.{_VER})?$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class BuildError(ValueError):
    pass


@dataclass
class BuiltCommand:
    argv: list[str]
    secret_files: dict[str, str] = field(default_factory=dict)

    @property
    def display(self) -> str:
        return shlex.join([TOOL, *self.argv])


def _is_empty(v) -> bool:
    return v is None or v is False or (isinstance(v, str) and v.strip() == "") or (isinstance(v, list) and not v)


def _clean(name: str, v) -> str:
    if not isinstance(v, (str, int, float)):
        raise BuildError(f"--{name}: expected a single value")
    s = str(v).strip()
    if _CTRL.search(s):
        raise BuildError(f"--{name}: control characters / newlines are not allowed")
    return s


def build_command(cmd: Command, values: dict, secret_dir: str) -> BuiltCommand:
    values = dict(values or {})
    extra = values.pop("_extra", "") or ""
    known = {o.name for o in cmd.options}
    unknown = set(values) - known
    if unknown:
        raise BuildError(f"unknown option(s) for '{cmd.key}': {', '.join(sorted(unknown))}")

    argv: list[str] = list(cmd.path)
    secrets: dict[str, str] = {}
    used_filter = False

    for opt in cmd.options:
        v = values.get(opt.name)
        if _is_empty(v):
            if opt.required:
                raise BuildError(f"--{opt.name} is required for '{cmd.key}'")
            continue
        if opt.name in cmd.filter_names:
            used_filter = True
        if opt.kind == FLAG:
            if v is not True and str(v).lower() not in ("true", "on", "1", "yes"):
                raise BuildError(f"--{opt.name}: expected true/false")
            argv.append(opt.flag)
        elif opt.kind == MULTI:
            items = v if isinstance(v, list) else [x for x in re.split(r"[,\s]+", str(v)) if x]
            for item in items:
                argv += [opt.flag, _clean(opt.name, item)]
        elif opt.kind == SECRET:
            s = str(v)
            if "\n" in s.strip() or "\r" in s.strip():
                raise BuildError(f"--{opt.name}: value must be a single line")
            path = f"{secret_dir.rstrip('/')}/{opt.name}.txt"
            secrets[path] = s.strip() + "\n"
            argv += [opt.flag, path]
        else:
            s = _clean(opt.name, v)
            if opt.kind == ENUM and s not in opt.choices:
                raise BuildError(f"--{opt.name}: '{s}' is not one of {', '.join(opt.choices)}")
            if opt.kind == VERSION and not VERSION_RE.match(s):
                raise BuildError(f"--{opt.name}: '{s}' is not a version like 9.1, 9.1.0, 9.1.0.0 or 9.0..9.1")
            if opt.kind == PATH and not s.startswith(("/", "~")):
                raise BuildError(f"--{opt.name}: use an absolute path on the VM")
            if opt.kind not in (ENUM, VERSION, PATH, TEXT):  # pragma: no cover - catalog sanity
                raise BuildError(f"unsupported option kind {opt.kind}")
            argv += [opt.flag, s]

    if cmd.needs_filter and not used_filter:
        raise BuildError(f"'{cmd.key}' needs at least one filter option (e.g. --sku, --vcf-version, --type)")

    argv += list(cmd.fixed_args)
    if extra.strip():
        if _CTRL.search(extra.replace("\n", " ")):
            raise BuildError("extra arguments contain control characters")
        try:
            argv += shlex.split(extra.replace("\n", " "))
        except ValueError as exc:
            raise BuildError(f"extra arguments: {exc}") from exc
    return BuiltCommand(argv=argv, secret_files=secrets)


def build_raw(path: list[str], values: dict[str, object], secret_names: set[str], secret_dir: str) -> BuiltCommand:
    """Build a command from the dynamically parsed --help (Advanced mode).

    `values` maps long option name -> value (True for flags). Names in `secret_names`
    are written to files like catalog SECRET options.
    """
    argv = list(path)
    secrets: dict[str, str] = {}
    for name, v in values.items():
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*", name):
            raise BuildError(f"invalid option name {name!r}")
        if _is_empty(v):
            continue
        flag = "--" + name
        if v is True:
            argv.append(flag)
        elif name in secret_names:
            p = f"{secret_dir.rstrip('/')}/{name}.txt"
            secrets[p] = str(v).strip() + "\n"
            argv += [flag, p]
        else:
            argv += [flag, _clean(name, v)]
    for part in path:
        if not re.fullmatch(r"[a-z][a-z-]*", part):
            raise BuildError(f"invalid command word {part!r}")
    return BuiltCommand(argv=argv, secret_files=secrets)
