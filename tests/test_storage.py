"""Server storage: free space, unallocated disk space, safe online expansion plans."""
import json
import subprocess
from pathlib import Path

import pytest

from app import storage

FIX = Path(__file__).parent / "fixtures"
GiB = 1024 ** 3


def report(text):
    return storage.analyze(storage.parse_report(text))


def fs(rep, mount):
    return next(f for f in rep["filesystems"] if f["mount"] == mount)


def build(lsblk, df, parts, disks, lvm="NOSUDO", tools="growpart\nresize2fs\nxfs_growfs\npvresize\nlvextend"):
    return "\n".join(["===LSBLK", json.dumps({"blockdevices": lsblk}), "===DF",
                      "Filesystem Type 1-blocks Used Available Capacity Mounted on", df, "===PARTS", parts,
                      "===DISKS", disks, "===LVM", lvm, "===TOOLS", tools, "===END"])


# ------------------------------------------------------------------ the real VM (1 TiB disk, 24 GB root)
def test_real_vm_root_can_grow_into_999_gib():
    rep = report((FIX / "storage_vm_1tb_ext4.txt").read_text())
    root = fs(rep, "/")
    assert root["device"] == "/dev/sda2" and root["fstype"] == "ext4"
    assert root["avail"] == 2756739072
    assert 998 * GiB < root["expandable"] < 1000 * GiB
    assert [s["cmd"] for s in root["plan"]] == [["growpart", "/dev/sda", "2"], ["resize2fs", "/dev/sda2"]]
    assert root["blocked"] is None
    disk = next(d for d in rep["disks"] if d["name"] == "sda")
    assert disk["size"] == 1024 * GiB and 998 * GiB < disk["unallocated"] < 1000 * GiB
    assert not any(d["name"] == "sr0" for d in rep["disks"])           # DVD drive is not storage
    efi = fs(rep, "/boot/efi")
    assert efi["expandable"] == 0 and efi["plan"] == []                 # sda1 is not the last partition


def test_expand_script_is_valid_bash_and_tolerates_nochange():
    rep = report((FIX / "storage_vm_1tb_ext4.txt").read_text())
    sh = storage.render_expand_script(fs(rep, "/"))
    assert "growpart /dev/sda 2" in sh and "resize2fs /dev/sda2" in sh
    assert "NOCHANGE" in sh                                              # growpart rc 1 = already full size
    subprocess.run(["bash", "-n"], input=sh.encode(), check=True)


# ------------------------------------------------------------------ Ubuntu server default: LVM with VG free space
def lvm_text(vg_free=100 * GiB, tail=0):
    disk = 500 * GiB
    p3_start, p3_size = 4405248, (disk - tail) // 512 - 4405248 - 34
    lsblk = [{"name": "sda", "path": "/dev/sda", "size": disk, "type": "disk", "fstype": None, "mountpoints": [None],
              "pkname": None, "children": [
                  {"name": "sda1", "path": "/dev/sda1", "size": 1 << 20, "type": "part", "fstype": None, "mountpoints": [None], "pkname": "sda"},
                  {"name": "sda2", "path": "/dev/sda2", "size": 2 * GiB, "type": "part", "fstype": "ext4", "mountpoints": ["/boot"], "pkname": "sda"},
                  {"name": "sda3", "path": "/dev/sda3", "size": p3_size * 512, "type": "part", "fstype": "LVM2_member", "mountpoints": [None], "pkname": "sda",
                   "children": [{"name": "ubuntu--vg-ubuntu--lv", "path": "/dev/mapper/ubuntu--vg-ubuntu--lv", "size": 100 * GiB,
                                 "type": "lvm", "fstype": "ext4", "mountpoints": ["/"], "pkname": "sda3"}]}]}]
    df = "/dev/mapper/ubuntu--vg-ubuntu--lv ext4 105088212992 20000000000 79700000000 21% /\n/dev/sda2 ext4 2040373248 200000000 1700000000 11% /boot"
    parts = "sda1 sda 1 2048 2048\nsda2 sda 2 4096 4194304\nsda3 sda 3 %d %d" % (p3_start, p3_size)
    lvm = (f"VG|ubuntu-vg|{p3_size * 512}|{vg_free}\n"
           f"LV|/dev/ubuntu-vg/ubuntu-lv|/dev/mapper/ubuntu--vg-ubuntu--lv|ubuntu-vg|{100 * GiB}\n"
           f"PV|/dev/sda3|ubuntu-vg|{p3_size * 512}|{vg_free}")
    return build(lsblk, df, parts, f"sda {disk // 512} 0 0", lvm)


def test_lvm_root_uses_free_space_in_the_volume_group():
    root = fs(report(lvm_text()), "/")
    assert root["kind"] == "lvm" and root["expandable"] == 100 * GiB
    assert [s["cmd"] for s in root["plan"]] == [["lvextend", "-r", "-l", "+100%FREE", "/dev/ubuntu-vg/ubuntu-lv"]]


def test_lvm_after_disk_was_enlarged_grows_partition_pv_then_lv():
    root = fs(report(lvm_text(vg_free=0, tail=200 * GiB)), "/")
    assert 199 * GiB < root["expandable"] <= 200 * GiB
    assert [s["cmd"][0] for s in root["plan"]] == ["growpart", "pvresize", "lvextend"]
    assert root["plan"][0]["cmd"] == ["growpart", "/dev/sda", "3"] and root["plan"][1]["cmd"] == ["pvresize", "/dev/sda3"]


def test_lvm_without_sudo_explains_why_it_cannot_tell():
    root = fs(report(lvm_text().split("===LVM")[0] + "===LVM\nNOSUDO\n===TOOLS\ngrowpart\n===END"), "/")
    assert root["kind"] == "lvm" and root["expandable"] is None
    assert "sudo" in root["blocked"].lower()


# ------------------------------------------------------------------ other layouts
def test_partition_that_is_not_last_cannot_grow():
    lsblk = [{"name": "vda", "path": "/dev/vda", "size": 100 * GiB, "type": "disk", "fstype": None, "mountpoints": [None], "pkname": None,
              "children": [{"name": "vda1", "path": "/dev/vda1", "size": 20 * GiB, "type": "part", "fstype": "ext4", "mountpoints": ["/"], "pkname": "vda"},
                           {"name": "vda2", "path": "/dev/vda2", "size": 10 * GiB, "type": "part", "fstype": "swap", "mountpoints": ["[SWAP]"], "pkname": "vda"}]}]
    t = build(lsblk, "/dev/vda1 ext4 21000000000 1000 20000000000 1% /", "vda1 vda 1 2048 41943040\nvda2 vda 2 41945088 20971520",
              f"vda {100 * GiB // 512} 0 0")
    rep = report(t)
    root = fs(rep, "/")
    assert root["expandable"] == 0 and root["plan"] == []
    assert "not the last partition" in root["note"]
    assert next(d for d in rep["disks"] if d["name"] == "vda")["unallocated"] > 69 * GiB


def test_nvme_xfs_partition_uses_xfs_growfs_on_the_mount():
    lsblk = [{"name": "nvme0n1", "path": "/dev/nvme0n1", "size": 200 * GiB, "type": "disk", "fstype": None, "mountpoints": [None], "pkname": None,
              "children": [{"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "size": 50 * GiB, "type": "part", "fstype": "xfs",
                            "mountpoints": ["/var/www/html"], "pkname": "nvme0n1"}]}]
    t = build(lsblk, "/dev/nvme0n1p1 xfs 53000000000 1000 52000000000 1% /var/www/html", "nvme0n1p1 nvme0n1 1 2048 104857600",
              f"nvme0n1 {200 * GiB // 512} 0 0")
    f = fs(report(t), "/var/www/html")
    assert [s["cmd"] for s in f["plan"]] == [["growpart", "/dev/nvme0n1", "1"], ["xfs_growfs", "/var/www/html"]]


def test_missing_growpart_blocks_with_a_hint():
    t = (FIX / "storage_vm_1tb_ext4.txt").read_text().replace("growpart\n", "")
    root = fs(report(t), "/")
    assert root["expandable"] > 0 and "cloud-guest-utils" in root["blocked"]


def test_unused_disk_is_reported():
    lsblk = [{"name": "sdb", "path": "/dev/sdb", "size": 2048 * GiB, "type": "disk", "fstype": None, "mountpoints": [None], "pkname": None}]
    rep = report(build(lsblk, "", "", f"sdb {2048 * GiB // 512} 0 0"))
    assert rep["unused_disks"][0]["name"] == "sdb" and rep["unused_disks"][0]["size"] == 2048 * GiB


def test_rescan_script_touches_only_sysfs_rescan_files():
    sh = storage.render_rescan_script()
    assert "/sys/class/block" in sh and "device/rescan" in sh
    subprocess.run(["bash", "-n"], input=sh.encode(), check=True)


def test_plan_rejects_weird_device_names():
    bad = {"mount": "/", "plan": [{"cmd": ["growpart", "/dev/sda;reboot", "2"], "why": "x"}], "blocked": None, "expandable": 5 * GiB}
    with pytest.raises(storage.StorageError):
        storage.render_expand_script(bad)


def test_paths_on_memory_filesystems_are_reported_as_such():
    t = (FIX / "storage_vm_1tb_ext4.txt").read_text().replace(
        "===END", "===PATHS\nPATH|/tmp/x|/tmp|tmpfs\nPATH|/var/www/html|/|ext4\n===END")
    rep = report(t)
    assert rep["paths"]["/tmp/x"] == "/tmp" and rep["path_types"]["/tmp/x"] == "tmpfs"
    assert rep["paths"]["/var/www/html"] == "/"


def test_gather_script_reports_mount_and_type_for_paths():
    sh = storage.gather_script(["/var/www/html"])
    out = subprocess.run(["bash", "-c", sh.replace("/var/www/html", "/tmp")], capture_output=True, text=True).stdout
    line = next(l for l in out.splitlines() if l.startswith("PATH|"))
    assert line.count("|") == 3
