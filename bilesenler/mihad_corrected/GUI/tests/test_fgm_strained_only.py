"""MiHAD Corrected generates FGM tables only with MiChem: premixed (default) or diffusion flamelets."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core import fgmlink  # noqa: E402
from foamstudio.core.model import CaseModel, FGMModel  # noqa: E402


def test_default_and_old_projects_use_the_own_solver():
    assert FGMModel().flame_type == "strained-premixed"
    for old in ("counterflow-premixed", "free"):
        data = json.loads(CaseModel().to_json())
        data["models"]["fgm"].update(flame_type=old, width=0.01, counterflow_k=750.0)
        fgm = CaseModel.from_dict(data).models.fgm
        assert fgm.flame_type == "strained-premixed"
        assert fgm.counterflow_k == 750.0


def test_diffusion_flamelets_are_kept_and_passed_to_the_generator():
    data = json.loads(CaseModel().to_json())
    assert data["models"]["fgm"]["diffusion_chi_min"] == 0.01
    data["models"]["fgm"].update(flame_type="diffusion", diffusion_chi_min=2.0)
    fgm = CaseModel.from_dict(json.loads(CaseModel.from_dict(data).to_json())).models.fgm
    assert (fgm.flame_type, fgm.diffusion_chi_min) == ("diffusion", 2.0)
    cfg = fgmlink.config_dict(fgm, 101325.0)
    assert (cfg["flame_type"], cfg["diffusion_chi_min"]) == ("diffusion", 2.0)
    assert fgmlink.validate(fgm, 101325.0) == []
    fgm.counterflow_k = 0.0                      # premixed-only setting: not checked for diffusion
    assert fgmlink.validate(fgm, 101325.0) == []
    fgm.diffusion_chi_min = 0.0
    assert any("scalar dissipation" in e for e in fgmlink.validate(fgm, 101325.0))


def test_heat_loss_source_is_off_by_default_and_premixed_only():
    fgm = FGMModel()
    assert fgmlink.config_dict(fgm, 101325.0)["heat_loss_source"] is False
    fgm.heat_loss_source, fgm.defect_number = True, 16
    assert fgmlink.validate(fgm, 101325.0) == []
    assert fgmlink.config_dict(fgm, 101325.0)["heat_loss_source"] is True
    fgm.defect_number = 7
    assert any("heat loss" in e for e in fgmlink.validate(fgm, 101325.0))
    fgm.flame_type = "diffusion"
    assert fgmlink.config_dict(fgm, 101325.0)["heat_loss_source"] is False


def test_project_saved_before_the_diffusion_option_opens_unchanged():
    data = json.loads(CaseModel().to_json())
    del data["models"]["fgm"]["diffusion_chi_min"]
    fgm = CaseModel.from_dict(data).models.fgm
    assert (fgm.flame_type, fgm.diffusion_chi_min) == ("strained-premixed", 0.01)
    assert fgmlink.config_dict(fgm, 101325.0)["flame_type"] == "strained-premixed"


def test_generator_config_never_uses_a_cantera_flame_type():
    fgm = FGMModel()
    fgm.flame_type = "free"                      # e.g. set through a script
    cfg = fgmlink.config_dict(fgm, 101325.0)
    assert cfg["flame_type"] == "strained-premixed"
    assert "width" not in cfg                    # the solver sizes its own domain
    assert fgmlink.validate(fgm, 101325.0) == []
    fgm.counterflow_k = 0.0
    assert any("Strain rate" in e for e in fgmlink.validate(fgm, 101325.0))


def test_engine_without_the_flame_solver_is_not_used(tmp_path):
    assert fgmlink.valid_engine(fgmlink.BUNDLED_ENGINE)
    (tmp_path / "openfoam/tools").mkdir(parents=True)
    for name in ("fgm.py", "pdf_table.py", "openfoam/tools/prepare_table.py"):
        (tmp_path / name).write_text("", encoding="utf-8")
    assert not fgmlink.valid_engine(tmp_path)
    (tmp_path / "laminar_flame.py").write_text("", encoding="utf-8")
    assert not fgmlink.valid_engine(tmp_path)    # diffusion flamelets missing
    (tmp_path / "diffusion_flamelet.py").write_text("", encoding="utf-8")
    assert fgmlink.valid_engine(tmp_path)


def test_existing_table_note(tmp_path):
    assert "No table" in fgmlink.existing_table_note(tmp_path / "m", tmp_path / "p")
    m = tmp_path / "m"
    m.mkdir()
    (m / "metadata.json").write_text(json.dumps({"config": {"flame_type": "counterflow-premixed"}}))
    note = fgmlink.existing_table_note(m, tmp_path / "p")
    assert "Cantera" in note and "Calculate FGM" in note
    p = tmp_path / "p"
    p.mkdir()
    (p / "metadata.json").write_text(json.dumps(
        {"source_metadata": {"config": {"flame_type": "strained-premixed"}}}))
    assert "with MiChem (premixed flamelets)." in fgmlink.existing_table_note(m, p)
    (p / "metadata.json").write_text(json.dumps(
        {"source_metadata": {"config": {"flame_type": "diffusion"}}}))
    assert "with MiChem (diffusion flamelets)." in fgmlink.existing_table_note(m, p)
