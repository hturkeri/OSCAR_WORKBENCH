"""Motor testleri için ortak yardımcılar (testler `from test_engines_common import ...` ile alır).

* Çekirdek (`workbench.core`) yoksa yalnız `registry.CellType` ve `settings.WorkbenchSettings` için asgari taslak
  `sys.modules`'e eklenir (çekirdek geldiğinde gerçeği kullanılır).
* Başvuru bileşenleri /home/claude/ref altındadır; yoksa ilgili testler atlanır.
"""
from __future__ import annotations

import enum
import importlib.util
import os
import stat
import sys
import threading
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REF = Path(os.environ.get("MTAGWB_REF", "/home/claude/ref"))
MESHER = REF / "Claude_Mesher_BL"
PERSISTCAD = REF / "components" / "persistcad"
SOLVER = REF / "components" / "solver"


def _core_missing() -> bool:
    try:
        return importlib.util.find_spec("workbench.core.registry") is None
    except (ImportError, ValueError):
        return True


if _core_missing():
    class CellType(str, enum.Enum):
        GEOMETRY = "geometry"
        MESH = "mesh"
        SETUP = "setup"
        SOLUTION = "solution"
        RESULTS = "results"
        EXTERNAL_DATA = "external_data"
        PARAMETERS = "parameters"
        DOE = "doe"
        OPTIMIZATION = "optimization"

    class WorkbenchSettings(SimpleNamespace):
        pass

    pkg = sys.modules.get("workbench") or types.ModuleType("workbench")
    if not hasattr(pkg, "__path__"):
        pkg.__path__ = [str(ROOT / "workbench")]
    sys.modules["workbench"] = pkg
    core = types.ModuleType("workbench.core")
    core.__path__ = []
    reg = types.ModuleType("workbench.core.registry")
    reg.CellType = CellType
    st = types.ModuleType("workbench.core.settings")
    st.WorkbenchSettings = WorkbenchSettings
    core.registry, core.settings = reg, st
    sys.modules.update({"workbench.core": core, "workbench.core.registry": reg, "workbench.core.settings": st})

from workbench.core.registry import CellType  # noqa: E402,F811


def stub_fgmengine() -> None:
    """Başvuru kopyasında foamstudio/fgmengine yok (paketleme sırasında fgm/'den eşitlenir): yalnız içe aktarma için taslak."""
    if "foamstudio.fgmengine.liquid_names" in sys.modules:
        return
    p = types.ModuleType("foamstudio.fgmengine")
    p.__path__ = []
    m = types.ModuleType("foamstudio.fgmengine.liquid_names")
    m.clean_liquid_name = lambda n: n
    p.liquid_names = m
    sys.modules["foamstudio.fgmengine"] = p
    sys.modules["foamstudio.fgmengine.liquid_names"] = m


def settings(**kw) -> SimpleNamespace:
    return SimpleNamespace(**kw)


def make_cell(uid="A1", type=CellType.GEOMETRY, engine_id="x", settings=None, outputs=None, **kw):
    return SimpleNamespace(uid=uid, type=type, system="A", engine_id=engine_id, state="update",
                           settings=dict(settings or {}), outputs=dict(outputs or {}), shared_by=[], message="", **kw)


def make_ctx(cell, workdir, inputs=(), params=None, tool_settings=None, log=None, cancel=None):
    from workbench.engines.base import EngineContext
    lines = []
    ctx = EngineContext(project=SimpleNamespace(), cell=cell, workdir=Path(workdir), inputs=list(inputs),
                        params=dict(params or {}), log=log or lines.append, cancel=cancel or threading.Event(),
                        settings=tool_settings if tool_settings is not None else settings())
    ctx.lines = lines
    return ctx


def write_exe(path: Path, body: str) -> Path:
    """Python betiğini çalıştırılabilir 'exe' olarak yazar (Linux testleri için; Windows'ta .exe aranır)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_prelude_importable():
    from workbench.engines import default_registry
    assert default_registry(fake=True).get("persistcad")
