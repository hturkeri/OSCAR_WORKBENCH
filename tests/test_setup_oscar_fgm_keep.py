"""Kurulum hücresi vakayı yeniden kurarken FGM varlıklarını (fgm/, tablo dosyaları, kökteki mekanizma) korur."""
import shutil
from pathlib import Path

from workbench.engines.setup_oscar import OscarSetupEngine


def _case(tmp_path: Path) -> Path:
    case = tmp_path / "case"
    (case / "fgm" / "manifold").mkdir(parents=True)
    (case / "fgm" / "manifold" / "manifold.npz").write_bytes(b"m")
    (case / "constant" / "polyMesh").mkdir(parents=True)
    (case / "constant" / "fgmTable").write_text("t")
    (case / "constant" / "tableMetadata.json").write_text("{}")
    (case / "constant" / "g").write_text("g")
    (case / "system").mkdir()
    (case / "mechanism.yaml").write_text("species: []")   # Import CHEMKIN varsayılan çıktısı
    (case / "case.foam").write_text("")
    return case


def test_keep_items_include_root_mechanism(tmp_path):
    items = OscarSetupEngine()._fgm_keep_items(_case(tmp_path))
    assert "mechanism.yaml" in items
    assert "fgm" in items and "constant/fgmTable" in items and "constant/tableMetadata.json" in items
    assert "case.foam" not in items and "constant/g" not in items


def test_stash_restore_survives_case_rebuild(tmp_path):
    eng, case = OscarSetupEngine(), _case(tmp_path)
    kept = eng._stash_fgm_assets(case, tmp_path, lambda *_: None)
    shutil.rmtree(case)
    case.mkdir()
    eng._restore_fgm_assets(case, kept, lambda *_: None)
    assert (case / "mechanism.yaml").read_text() == "species: []"
    assert (case / "fgm" / "manifold" / "manifold.npz").is_file()
    assert (case / "constant" / "fgmTable").is_file()
    assert not (tmp_path / "_fgm_keep").exists()
