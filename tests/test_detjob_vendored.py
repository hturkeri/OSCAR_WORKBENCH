"""detjob.py bileşen kopyaları kanonik kopyayla bayt bayt aynı olmalı (scripts/sync_detjob.py)."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CANON = ROOT / "workbench" / "core" / "detjob.py"
COPIES = [ROOT / "bilesenler" / "polymesher" / "pmgui" / "detjob.py",
          ROOT / "bilesenler" / "oscar" / "GUI" / "foamstudio" / "core" / "detjob.py"]


@pytest.mark.parametrize("copy", COPIES, ids=lambda p: p.parent.name)
def test_vendored_copy_identical(copy):
    if not copy.parent.is_dir():
        pytest.skip(f"bileşen kopyası yok: {copy.parent}")
    assert copy.is_file(), f"{copy} yok: python scripts/sync_detjob.py"
    assert copy.read_bytes() == CANON.read_bytes(), "kopya farklı: python scripts/sync_detjob.py çalıştırın"


def test_detjob_stdlib_only():
    import ast
    tree = ast.parse(CANON.read_text(encoding="utf-8"))
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods.update(a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.level == 0:
            mods.add(n.module.split(".")[0])
    assert not mods & {"workbench", "PySide6", "PyQt5", "qtpy", "pmgui", "foamstudio"}
