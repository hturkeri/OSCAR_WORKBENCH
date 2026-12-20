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


def _solved(case: Path) -> None:
    (case / "constant" / "polyMesh" / "points").write_text("p1")
    (case / "constant" / "polyMesh" / "owner").write_text("o1")
    (case / "0.002").mkdir()
    (case / "0.002" / "U").write_text("u")
    (case / "processor0" / "0.002").mkdir(parents=True)
    (case / "postProcessing" / "p_inlet").mkdir(parents=True)
    (case / "log.simpleSprayFGMFOAM").write_text("End")
    (case / "foamstudio_residuals.json").write_text("{}")
    (case / "0").mkdir()


def _rebuild(eng, case: Path, tmp_path: Path, points: str):
    kept = eng._stash_results(case, tmp_path, lambda *_: None)
    shutil.rmtree(case)
    (case / "constant" / "polyMesh").mkdir(parents=True)
    (case / "constant" / "polyMesh" / "points").write_text(points)
    (case / "constant" / "polyMesh" / "owner").write_text("o1")
    eng._restore_results(case, kept, lambda *_: None)
    return kept


def test_solver_results_survive_rebuild_with_same_mesh(tmp_path):
    eng, case = OscarSetupEngine(), _case(tmp_path)
    _solved(case)
    kept = _rebuild(eng, case, tmp_path, "p1")
    assert kept is not None
    assert (case / "0.002" / "U").read_text() == "u"
    assert (case / "processor0" / "0.002").is_dir() and (case / "postProcessing" / "p_inlet").is_dir()
    assert (case / "log.simpleSprayFGMFOAM").is_file() and (case / "foamstudio_residuals.json").is_file()
    assert not (case / "0").exists()            # 0/ Workbench'in yazdığı başlangıç alanıdır, korunmaz
    assert not (tmp_path / "_result_keep").exists()


def test_solver_results_dropped_when_mesh_changes(tmp_path):
    eng, case = OscarSetupEngine(), _case(tmp_path)
    _solved(case)
    _rebuild(eng, case, tmp_path, "p2")
    assert not (case / "0.002").exists() and not (case / "processor0").exists()
    assert not (tmp_path / "_result_keep").exists()


def test_unsolved_case_has_nothing_to_keep(tmp_path):
    case = _case(tmp_path)
    (case / "0").mkdir()
    assert OscarSetupEngine()._stash_results(case, tmp_path, lambda *_: None) is None


def test_session_file_kept_without_results(tmp_path):
    """Çözülmemiş vakada da MiHAD CFD oturum dosyası (konsol, grafik durumu) korunur."""
    eng, case = OscarSetupEngine(), _case(tmp_path)
    (case / "constant" / "polyMesh" / "points").write_text("p1")
    (case / "constant" / "polyMesh" / "owner").write_text("o1")
    (case / "foamstudio_session.json").write_text('{"console": [["x", null]]}')
    kept = _rebuild(eng, case, tmp_path, "p1")
    assert kept is not None
    assert (case / "foamstudio_session.json").read_text() == '{"console": [["x", null]]}'
