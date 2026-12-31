"""Server storage: free space per filesystem, unallocated disk space, and safe ONLINE expansion.

Typical case: a VM gets a 1 TB virtual disk but the installer made / only 24 GB, or someone enlarged the disk in
vSphere afterwards. Supported growth paths (all online, no reboot, nothing moved):
  partition fs  : growpart <disk> <n>  -> resize2fs <dev> | xfs_growfs <mount> | btrfs filesystem resize max <mount>
  LVM           : [growpart <disk> <n> -> pvresize <pv>] -> lvextend -r -l +100%FREE <lv>
  whole-disk fs : resize the filesystem only
Only the LAST partition on a disk can grow (free space must follow it). Device names are validated before
anything is put into a script.
"""
from __future__ import annotations

import json
import re
import shlex

MIN_GROW = 64 * 1024 ** 2          # ignore slack below 64 MiB (alignment, GPT backup header)
GPT_TAIL = 34 * 512                # backup GPT header + table at the end of the disk
_DEV = re.compile(r"^/dev/[A-Za-z0-9][A-Za-z0-9/_.+-]{0,120}$")
_MOUNT = re.compile(r"^/[^\x00-\x1f]{0,255}$")
RESIZE_TOOLS = {"ext2": "resize2fs", "ext3": "resize2fs", "ext4": "resize2fs", "xfs": "xfs_growfs", "btrfs": "btrfs"}


class StorageError(ValueError):
    pass


def gather_script(paths: list[str] | None = None, sudo: bool = False) -> str:
    """Read-only report. With sudo=True the script itself runs as root (LVM details need it)."""
    find_paths = ""
    for p in paths or []:
        if not p.startswith("/") or re.search(r"[\x00-\x1f]", p):
            continue
        find_paths += (f"p={shlex.quote(p)}; while [ ! -e \"$p\" ] && [ \"$p\" != / ]; do p=$(dirname \"$p\"); done; "
                       f"echo \"PATH|{p}|$(df -P -T \"$p\" | awk 'NR==2{{print $NF\"|\"$2}}')\"\n")
    lvm = ("vgs --noheadings --units b --nosuffix --separator '|' -o vg_name,vg_size,vg_free 2>/dev/null | sed 's/^ */VG|/'\n"
           "lvs --noheadings --units b --nosuffix --separator '|' -o lv_path,lv_dm_path,vg_name,lv_size 2>/dev/null | sed 's/^ */LV|/'\n"
           "pvs --noheadings --units b --nosuffix --separator '|' -o pv_name,vg_name,pv_size,pv_free 2>/dev/null | sed 's/^ */PV|/'"
           if sudo else "echo NOSUDO")
    return f"""echo "===LSBLK"; lsblk -J -b -o NAME,PATH,SIZE,TYPE,FSTYPE,MOUNTPOINTS,PKNAME 2>/dev/null
echo "===DF"; df -B1 -P -T -x tmpfs -x devtmpfs -x squashfs -x overlay -x efivarfs -x iso9660 2>/dev/null
echo "===PARTS"; for d in /sys/class/block/*; do [ -f "$d/partition" ] && echo "$(basename "$d") $(basename "$(readlink -f "$d/..")") $(cat "$d/partition") $(cat "$d/start") $(cat "$d/size")"; done
echo "===DISKS"; for d in /sys/block/*; do [ -e "$d/device" ] && echo "$(basename "$d") $(cat "$d/size") $(cat "$d/removable") $(cat "$d/ro")"; done
echo "===LVM"
{lvm}
echo "===TOOLS"; for t in growpart resize2fs xfs_growfs btrfs pvresize lvextend; do command -v $t >/dev/null 2>&1 && echo $t; done
echo "===PATHS"
{find_paths}echo "===END"
"""


def parse_report(text: str) -> dict:
    sec: dict[str, list[str]] = {}
    cur = None
    for line in text.splitlines():
        m = re.fullmatch(r"===([A-Z]+)", line.strip())
        if m:
            cur = m.group(1)
            sec.setdefault(cur, [])
            continue
        if cur:
            sec[cur].append(line)
    try:
        blk = json.loads("\n".join(sec.get("LSBLK", [])) or "{}").get("blockdevices", [])
    except json.JSONDecodeError:
        blk = []
    nodes: dict[str, dict] = {}

    def walk(items, parent=None):
        for n in items:
            n = dict(n)
            kids = n.pop("children", []) or []
            n["parent"] = parent
            n["mountpoints"] = [m for m in (n.get("mountpoints") or []) if m]
            nodes[n["path"]] = n
            walk(kids, n["path"])
    walk(blk)
    df = []
    for line in sec.get("DF", []):
        cols = line.split(None, 6)
        if len(cols) == 7 and cols[2].isdigit():
            df.append({"source": cols[0], "fstype": cols[1], "size": int(cols[2]), "used": int(cols[3]),
                       "avail": int(cols[4]), "mount": cols[6]})
    parts = {}
    for line in sec.get("PARTS", []):
        c = line.split()
        if len(c) == 5:
            parts[c[0]] = {"disk": c[1], "number": int(c[2]), "start": int(c[3]) * 512, "size": int(c[4]) * 512}
    disks = {}
    for line in sec.get("DISKS", []):
        c = line.split()
        if len(c) >= 2 and c[1].isdigit():
            disks[c[0]] = {"size": int(c[1]) * 512, "removable": c[2:3] == ["1"], "ro": c[3:4] == ["1"]}
    lvm = {"available": "NOSUDO" not in sec.get("LVM", []), "vgs": {}, "lvs": {}, "pvs": {}}
    for line in sec.get("LVM", []):
        c = [x.strip() for x in line.split("|")]
        if c[0] == "VG" and len(c) >= 4:
            lvm["vgs"][c[1]] = {"size": int(c[2]), "free": int(c[3])}
        elif c[0] == "LV" and len(c) >= 5:
            lvm["lvs"][c[2] or c[1]] = {"path": c[1], "dm_path": c[2], "vg": c[3], "size": int(c[4])}
        elif c[0] == "PV" and len(c) >= 5:
            lvm["pvs"][c[1]] = {"vg": c[2], "size": int(c[3]), "free": int(c[4])}
    tools = {t.strip() for t in sec.get("TOOLS", []) if t.strip()}
    paths, path_types = {}, {}
    for line in sec.get("PATHS", []):
        c = line.split("|")
        if len(c) >= 3 and c[0] == "PATH":
            paths[c[1]] = c[2]
            path_types[c[1]] = c[3] if len(c) > 3 else None
    return {"nodes": nodes, "df": df, "parts": parts, "disks": disks, "lvm": lvm, "tools": tools, "paths": paths,
            "path_types": path_types}


def _tail_free(r: dict, part_name: str) -> tuple[int, str | None]:
    """Unallocated bytes after this partition (0 + reason if another partition follows it)."""
    p = r["parts"].get(part_name)
    if not p:
        return 0, "partition details not available"
    disk = r["disks"].get(p["disk"])
    if not disk:
        return 0, "disk details not available"
    later = [q for n, q in r["parts"].items() if q["disk"] == p["disk"] and q["start"] > p["start"]]
    if later:
        return 0, "not the last partition on its disk, so it cannot grow in place"
    free = disk["size"] - (p["start"] + p["size"]) - GPT_TAIL
    return (free if free >= MIN_GROW else 0), None


def _resize_step(fstype: str, dev: str, mount: str) -> dict | None:
    if fstype in ("ext2", "ext3", "ext4"):
        return {"cmd": ["resize2fs", dev], "why": "grow the ext4 filesystem to fill the partition (online)"}
    if fstype == "xfs":
        return {"cmd": ["xfs_growfs", mount], "why": "grow the XFS filesystem (online)"}
    if fstype == "btrfs":
        return {"cmd": ["btrfs", "filesystem", "resize", "max", mount], "why": "grow the btrfs filesystem (online)"}
    return None


def analyze(r: dict) -> dict:
    nodes, tools = r["nodes"], r["tools"]
    by_name = {n["name"]: n for n in nodes.values()}
    out = []
    for d in r["df"]:
        node = nodes.get(d["source"])
        e = {"mount": d["mount"], "device": d["source"], "fstype": d["fstype"], "size": d["size"], "used": d["used"],
             "avail": d["avail"], "kind": node["type"] if node else "other", "expandable": 0, "plan": [],
             "blocked": None, "note": None}
        if not node:
            e["note"] = "not a local disk"
            out.append(e)
            continue
        steps: list[dict] = []
        grow = 0
        if node["type"] == "part":
            tail, why = _tail_free(r, node["name"])
            part = r["parts"].get(node["name"], {})
            slack = max(0, node["size"] - d["size"] - max(1024 ** 3, node["size"] // 30))   # fs smaller than partition
            if tail:
                steps.append({"cmd": ["growpart", "/dev/" + part["disk"], str(part["number"])],
                              "why": f"extend partition {part['number']} into the free space after it"})
                grow += tail
            if tail or slack:
                rs = _resize_step(d["fstype"], d["source"], d["mount"])
                if rs:
                    steps.append(rs)
                    grow += slack
                else:
                    e["blocked"] = f"{d['fstype']} cannot be grown online by this wizard"
            if not tail and why:
                e["note"] = why
        elif node["type"] == "lvm":
            if not r["lvm"]["available"]:
                e["expandable"] = None
                e["blocked"] = "LVM details need sudo - enter your sudo password and refresh"
                out.append(e)
                continue
            lv = r["lvm"]["lvs"].get(node["path"]) or next((x for x in r["lvm"]["lvs"].values() if x["path"] == node["path"]), None)
            if not lv:
                e["note"] = "logical volume not found in LVM report"
                out.append(e)
                continue
            vg_free = r["lvm"]["vgs"].get(lv["vg"], {}).get("free", 0)
            for pv_path, pv in r["lvm"]["pvs"].items():
                if pv["vg"] != lv["vg"]:
                    continue
                pv_node = nodes.get(pv_path)
                if pv_node and pv_node["type"] == "part":
                    tail, _ = _tail_free(r, pv_node["name"])
                    if tail:
                        part = r["parts"][pv_node["name"]]
                        steps += [{"cmd": ["growpart", "/dev/" + part["disk"], str(part["number"])],
                                   "why": "extend the LVM partition into the free space after it"},
                                  {"cmd": ["pvresize", pv_path], "why": "let LVM use the bigger partition"}]
                        grow += tail
            grow += vg_free
            if grow >= MIN_GROW:
                steps.append({"cmd": ["lvextend", "-r", "-l", "+100%FREE", lv["path"]],
                              "why": "give all free space in the volume group to this volume and grow its filesystem"})
        elif node["type"] == "disk":
            slack = node["size"] - d["size"] - max(1024 ** 3, node["size"] // 30)
            if slack >= MIN_GROW:
                rs = _resize_step(d["fstype"], d["source"], d["mount"])
                if rs:
                    steps.append(rs)
                    grow += slack
        if grow < MIN_GROW:
            steps, grow = [], 0
        e["expandable"], e["plan"] = grow, steps
        if steps and not e["blocked"]:
            need = {s["cmd"][0] for s in steps}
            missing = sorted(need - tools)
            if missing:
                pkg = {"growpart": "cloud-guest-utils", "resize2fs": "e2fsprogs", "xfs_growfs": "xfsprogs",
                       "pvresize": "lvm2", "lvextend": "lvm2", "btrfs": "btrfs-progs"}
                e["blocked"] = "missing tool(s): " + ", ".join(f"{m} (package {pkg.get(m, m)})" for m in missing)
        out.append(e)
    disks, unused = [], []
    for name, dk in r["disks"].items():
        n = by_name.get(name)
        if dk["removable"] or (n and n["type"] == "rom") or name.startswith(("loop", "sr", "ram", "zram")):
            continue
        ps = sorted((q for q in r["parts"].values() if q["disk"] == name), key=lambda q: q["start"])
        end = max((q["start"] + q["size"] for q in ps), default=0)
        unalloc = dk["size"] - end - (GPT_TAIL if ps else 0)
        entry = {"name": name, "path": "/dev/" + name, "size": dk["size"], "unallocated": unalloc if unalloc >= MIN_GROW else 0,
                 "partitions": [{"name": pn, "number": q["number"], "size": q["size"],
                                 "fstype": by_name.get(pn, {}).get("fstype"), "mounts": by_name.get(pn, {}).get("mountpoints", [])}
                                for pn, q in sorted(r["parts"].items(), key=lambda kv: kv[1]["start"]) if q["disk"] == name]}
        disks.append(entry)
        if not ps and not (n and (n.get("fstype") or n.get("mountpoints"))):
            unused.append({"name": name, "path": "/dev/" + name, "size": dk["size"]})
    out.sort(key=lambda f: (f["mount"] != "/", f["mount"]))
    return {"filesystems": out, "disks": disks, "unused_disks": unused, "paths": r.get("paths", {}),
            "path_types": r.get("path_types", {}),
            "lvm_checked": r["lvm"]["available"]}


def render_expand_script(f: dict) -> str:
    if f.get("blocked"):
        raise StorageError(f["blocked"])
    if not f.get("plan"):
        raise StorageError(f"{f.get('mount')} has no free space to grow into")
    lines = ["#!/bin/bash", "# VCF Download Wizzard - expand a filesystem online (ICTBIT)", "set -euo pipefail",
             'log() { echo "[storage] $*"; }', f"log {shlex.quote('Before: ' + f['mount'])}; df -h {shlex.quote(f['mount'])} || true"]
    for s in f["plan"]:
        cmd = s["cmd"]
        for a in cmd[1:]:
            if a.startswith("/dev/") and not _DEV.match(a):
                raise StorageError(f"refusing unexpected device name {a!r}")
            if a.startswith("/") and not a.startswith("/dev/") and not _MOUNT.match(a):
                raise StorageError(f"refusing unexpected path {a!r}")
        if cmd[0] not in ("growpart", "resize2fs", "xfs_growfs", "btrfs", "pvresize", "lvextend"):
            raise StorageError(f"refusing unexpected command {cmd[0]!r}")
        lines.append(f"log {shlex.quote(s['why'])}")
        if cmd[0] == "growpart":
            # growpart exits 1 with NOCHANGE when the partition already fills the disk
            lines.append(f"set +e; OUT=$({shlex.join(cmd)} 2>&1); RC=$?; set -e; echo \"$OUT\"\n"
                         f"if [ $RC -ne 0 ] && ! echo \"$OUT\" | grep -q NOCHANGE; then echo 'ERROR: growpart failed'; exit $RC; fi\n"
                         f"command -v partx >/dev/null && partx -u {shlex.quote(cmd[1])} 2>/dev/null || true")
        else:
            lines.append(shlex.join(cmd))
    lines += [f"log {shlex.quote('After: ' + f['mount'])}", f"df -h {shlex.quote(f['mount'])}", "log Done"]
    return "\n".join(lines) + "\n"


def render_rescan_script() -> str:
    """Ask the kernel to re-read disk sizes (after the disk was enlarged in vSphere / the hypervisor)."""
    return """#!/bin/bash
set -u
for f in /sys/class/block/*/device/rescan; do
  [ -w "$f" ] || continue
  d=$(basename "$(dirname "$(dirname "$f")")")
  before=$(cat "/sys/class/block/$d/size")
  echo 1 > "$f" 2>/dev/null || true
  after=$(cat "/sys/class/block/$d/size")
  if [ "$before" != "$after" ]; then echo "[storage] $d grew: $((before*512/1073741824)) GiB -> $((after*512/1073741824)) GiB"
  else echo "[storage] $d unchanged ($((after*512/1073741824)) GiB)"; fi
done
command -v pvscan >/dev/null && pvscan --cache >/dev/null 2>&1 || true
exit 0
"""
