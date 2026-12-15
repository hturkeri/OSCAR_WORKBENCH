"""MitCad geometri hücresinin kapılı yolu (gate): parametreler dış kapıdan (ör. AeroJET) geçer."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_engines_common import make_cell, make_ctx, settings  # noqa: E402

from workbench.engines.base import EngineError  # noqa: E402
from workbench.engines.geometry_mitcad import MitCadEngine  # noqa: E402

# Sahte kapı: "python kapi.py apply --name dp --out DIR --step --json-last ... --set K=V ..."
# OL4_d > 8 -> imal edilemez (LN-03); yoksa adlı yüzlü küçük bir STEP yazar.
GATE = r'''
import json, sys, pathlib
a = sys.argv[1:]
assert a[0] == "apply" and "--step" in a and "--json-last" in a
out = pathlib.Path(a[a.index("--out") + 1]); out.mkdir(parents=True, exist_ok=True)
vals = {k: float(v) for k, v in (a[i + 1].split("=") for i, x in enumerate(a) if x == "--set")}
(out / "args.json").write_text(json.dumps({"vals": vals, "design": a[a.index("--design") + 1] if "--design" in a else None}))
if vals.get("OL4_d", 0) > 8:
    print("DFM/aero gate FAILED - no geometry written:\n  LN-03 liner/OL4-OL5: 1.2 (limit >= 2.0)")
    print(json.dumps({"ok": False, "error": "DFM/aero gate FAILED: LN-03 liner/OL4-OL5"}))
    sys.exit(3)
step = out / "dp.step"
step.write_text("ISO-10303-21;\nDATA;\n#1 = ADVANCED_FACE('inlet',(#2),#3,.T.);\n#4 = ADVANCED_FACE('outlet',(#2),#3,.T.);\n"
                "#5 = ADVANCED_FACE('',(#2),#3,.T.);\nENDSEC;\nEND-ISO-10303-21;\n")
(out / "dp.mitcad").write_text("{}")
print("...rapor...")
print(json.dumps({"ok": True, "mitcad": str(out / "dp.mitcad"), "step": str(step),
                  "faces": {"inlet": 1, "outlet": 1}, "report": str(out / "report" / "report.md")}))
'''


@pytest.fixture
def gate(tmp_path):
    g = tmp_path / "kapi.py"
    g.write_text(GATE, encoding="utf-8")
    doc = tmp_path / "R02.mitcad"
    doc.write_text("{}", encoding="utf-8")
    return {"kind": "aerojet", "cmd": [sys.executable, str(g)], "cwd": str(tmp_path)}, doc


def test_gate_passes_and_publishes_named_step(tmp_path, gate):
    g, doc = gate
    cell = make_cell(settings={"mitcad": str(doc), "gate": g})
    eng = MitCadEngine()
    ctx = make_ctx(cell, tmp_path / "dp1", params={"OL4_d": 6.6, "OL4_x": 54.1}, tool_settings=settings())
    assert eng.validate(ctx) == []                        # mitcad-cli Workbench'te kurulu olmasa da geçerli
    r = eng.update(ctx)
    assert r.ok, r.message
    assert Path(r.outputs["step"]).name == "geometry.step" and Path(r.outputs["step"]).is_file()
    assert {n["name"] for n in r.outputs["named_selections"]} == {"inlet", "outlet"}
    assert r.out_params["n_named_selections"] == 2.0
    sent = json.loads((tmp_path / "dp1" / "aerojet" / "args.json").read_text())
    assert sent["vals"] == {"OL4_d": 6.6, "OL4_x": 54.1} and sent["design"] == str(doc)


def test_gate_rejection_fails_cell_with_rule_id(tmp_path, gate):
    g, doc = gate
    cell = make_cell(settings={"mitcad": str(doc), "gate": g})
    ctx = make_ctx(cell, tmp_path / "dp2", params={"OL4_d": 8.7}, tool_settings=settings())
    r = MitCadEngine().update(ctx)                        # @guarded: EngineError -> başarısız sonuç
    assert not r.ok and "LN-03" in r.message
    assert not (tmp_path / "dp2" / "geometry.step").exists()
