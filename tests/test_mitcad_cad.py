"""MitCad (.mitcad) Dış Veri: mitcad-cli ile adlı yüzlü STEP + yüz seçim kümeleri -> polyMesher yamaları."""
import json
import os
import stat
import sys
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from workbench.core.registry import CellType
from workbench.engines import mitcad_cad
from workbench.engines.external_data import ExternalDataEngine, classify
from workbench.engines.mesh_polymesher import PolyMesherEngine

ANSWER = [
    {"name": "inlet", "members": [{"kind": "face", "body": "F2.b0", "face": "F2:start", "occurrence": "",
                                   "exists": True, "active": True}]},
    {"name": "outlet", "members": [{"kind": "face", "body": "F2.b0", "face": "F2:end", "occurrence": "",
                                    "exists": True, "active": True},
                                   {"kind": "face", "body": "F2.b0", "face": "F4:side", "occurrence": "",
                                    "exists": True, "active": False}]},
    {"name": "Bodies only", "members": [{"kind": "body", "body": "F2.b0", "occurrence": "", "exists": True,
                                         "active": True}]},
]

STEP = """ISO-10303-21;
DATA;
#10=ADVANCED_FACE('inlet',(#11),#12,.T.);
#20=ADVANCED_FACE('outlet',(#21),#22,.T.);
#30=ADVANCED_FACE('',(#31),#32,.T.);
ENDSEC;
END-ISO-10303-21;
"""

FAKE = r'''
import json, sys
a = sys.argv[1:]
assert a[0] == "run" and "--open" in a and "--query" in a, a
script = json.load(open(a[1], encoding="utf-8"))
assert script[0]["cmd"] == "export"
open(script[0]["path"], "w").write(%r)
q = a[a.index("--query") + 1]
assert json.load(open(q, encoding="utf-8")) == {"query": "selection_sets"}
json.dump(json.loads(%r), open(a[a.index("--query") + 2], "w"))
print("Bodies: 1")
'''


def fake_cli(tmp_path: Path) -> str:
    py = tmp_path / "fake_mitcad_cli.py"
    py.write_text(FAKE % (STEP, json.dumps(ANSWER)), encoding="utf-8")
    if os.name == "nt":
        cli = tmp_path / "mitcad-cli.cmd"
        cli.write_text(f'@"{sys.executable}" "{py}" %*\r\n', encoding="utf-8")
    else:
        cli = tmp_path / "mitcad-cli"
        cli.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n', encoding="utf-8")
        cli.chmod(cli.stat().st_mode | stat.S_IEXEC)
    return str(cli)


def test_classify_mitcad(tmp_path):
    p = tmp_path / "kanal.mitcad"
    p.write_text("{}")
    assert classify(p)[0] == "mitcad"


def test_face_selections_only_face_sets_with_active_faces():
    sels = mitcad_cad.face_selections(ANSWER)
    assert sels == [{"name": "inlet", "kind": "face", "faces": 1}, {"name": "outlet", "kind": "face", "faces": 1}]
    assert mitcad_cad.face_selections({"selection_sets": ANSWER}) == sels
    assert mitcad_cad.face_selections([]) == []


def test_cli_from_settings_and_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("MTAGWB_MITCAD_CLI", raising=False)
    assert mitcad_cad.find_cli({"mitcad_cli": "C:/x/mitcad-cli.exe"}) == "C:/x/mitcad-cli.exe"
    monkeypatch.setenv("MTAGWB_MITCAD_CLI", "/opt/mitcad/mitcad-cli")
    assert mitcad_cad.find_cli({}) == "/opt/mitcad/mitcad-cli"
    with pytest.raises(Exception, match="mitcad-cli bulunamadı"):
        mitcad_cad.export_design("", tmp_path / "a.mitcad", tmp_path / "w")


@pytest.mark.skipif(os.name == "nt", reason="sahte mitcad-cli bir kabuk betiği")
def test_external_data_mitcad_exports_named_step(tmp_path, monkeypatch):
    design = tmp_path / "kanal.mitcad"
    design.write_text("{}")
    monkeypatch.setenv("MTAGWB_MITCAD_CLI", fake_cli(tmp_path))
    logs = []
    ctx = NS(cell=NS(settings={"path": str(design)}), workdir=tmp_path / "work", log=logs.append,
             cancel=threading.Event(), settings={})
    res = ExternalDataEngine().update(ctx)
    assert res.ok, (res.message, logs)
    out = res.outputs
    assert out["kind"] == "mitcad" and out["mitcad"] == str(design)
    assert Path(out["step"]).read_text().count("ADVANCED_FACE('inlet'") == 1
    assert [s["name"] for s in out["named_selections"]] == ["inlet", "outlet"]
    assert "inlet, outlet" in res.message


def test_mesh_takes_mitcad_face_sets_as_patch_names():
    """Dış Veri (MitCad) çıktısındaki küme adları, polyMesher'ın istenen yama adlarıdır."""
    up = NS(type=CellType.EXTERNAL_DATA, outputs={"named_selections": [{"name": "inlet", "kind": "face"},
                                                                        {"name": "outlet", "kind": "face"}]})
    ctx = NS(inputs=[up], cell=NS(settings={}), log=lambda s: None)
    names = PolyMesherEngine()._wanted_names(ctx, {1: {"label": "x"}})
    assert names == ["inlet", "outlet"]
