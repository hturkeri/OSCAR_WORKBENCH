"""Çekirdek testleri ortak fixture'ları (test_core_* dosyaları `from core_support import *` ile alır)."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from fake_engines import FakeRegistry  # noqa: E402

from workbench.core.project import Project  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.core.update import Updater  # noqa: E402


@pytest.fixture
def prj(tmp_path):
    p = Project()
    p.save(tmp_path / "test.wbpj")
    return p


@pytest.fixture
def reg():
    return FakeRegistry()


@pytest.fixture
def upd(prj, reg):
    logs = []
    u = Updater(prj, reg, log=lambda lvl, t: logs.append((lvl, t)), settings=WorkbenchSettings())
    u.logs = logs
    prj.engines = reg
    return u


__all__ = ["prj", "reg", "upd", "Project", "Updater", "WorkbenchSettings", "FakeRegistry"]
