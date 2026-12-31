import shutil
from pathlib import Path

import pytest

SRC_FAKE_ROOT = Path(__file__).parent / "fake_vcfdt" / "vcf-download-tool-9.1.1.0200.25801073"


@pytest.fixture(autouse=True)
def fake_root(tmp_path, request, monkeypatch):
    """Fresh copy of the fake tool per test (tests write conf/telemetry.flag like the real tool does)."""
    dst = tmp_path / "tool" / SRC_FAKE_ROOT.name
    shutil.copytree(SRC_FAKE_ROOT, dst)
    if hasattr(request.module, "FAKE_ROOT"):
        monkeypatch.setattr(request.module, "FAKE_ROOT", dst)
    return dst
