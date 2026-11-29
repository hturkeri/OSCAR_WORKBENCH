"""
Workbench İsterler kilidi (app.py --wb-requirements / SWIRLER_WB_REQUIREMENTS; sözleşme docs/ISTERLER.md §6) ve
wb_bridge describe 'requirements' alanı. GUI senaryoları ayrı süreçte, QT_QPA_PLATFORM=offscreen.
Çalıştırma:  python -m pytest -q tests/test_wb_requirements.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

from test_wb_gui import run_gui  # noqa: E402

from swirler.design import REQUIREMENT_OUTPUTS  # noqa: E402
from swirler.params import REQ_FLAGS, REQ_KEYS, SPEC_BY_KEY  # noqa: E402
from tools.wb_bridge import describe  # noqa: E402

LOCK = {"source": "İsterler (C1)",
        "values": {"req_max_od": 33.0, "req_max_od_on": True, "req_max_len": 45.5, "req_max_len_on": True,
                   "req_mdot": 18.0, "req_mdot_tol": 5.0, "req_mdot_on": True, "req_swirl_on": False,
                   "req_dp_max": 7.0, "req_dp_on": True},
        "ids": {"req_max_od": "IST-001", "req_max_len": "IST-002", "req_mdot": "IST-003", "req_dp_max": "IST-004"}}


def _write(d, name, data):
    path = os.path.join(d, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return path


def test_describe_requirements_field():
    spec = describe()
    reqs = spec["requirements"]
    assert [r["key"] for r in reqs] == list(REQUIREMENT_OUTPUTS)
    outs = {o["key"] for o in spec["outputs"]}
    for r in reqs:
        assert set(r) >= {"value_key", "label", "unit", "kind", "limit_keys", "enable_key", "margin_key", "ok_key",
                          "format"}
        assert r["kind"] in ("max", "min", "range") and r["format"] in ("single", "bounds", "tolerance")
        assert r["enable_key"] in REQ_FLAGS and r["limit_keys"] == REQ_FLAGS[r["enable_key"]]
        assert all(k in SPEC_BY_KEY for k in r["limit_keys"])
        assert r["value_key"] == REQUIREMENT_OUTPUTS[r["key"]][0]
        assert {r["value_key"], r["margin_key"], r["ok_key"]} <= outs
        assert len(r["limit_keys"]) == (1 if r["format"] == "single" else 2)
    by = {r["key"]: r for r in reqs}
    assert by["req_mdot"]["format"] == "tolerance" and by["req_mdot"]["limit_keys"] == ["req_mdot", "req_mdot_tol"]
    assert by["req_mdot"]["limit_units"] == ["g/s", "%"]
    assert by["req_swirl"]["format"] == "bounds" and by["req_dp"]["limit_keys"] == ["req_dp_max"]
    assert by["req_max_od"]["kind"] == "max" and by["req_min_wall"]["kind"] == "min"
    assert [p["key"] for p in spec["params"]]  # eski alanlar duruyor
    assert "requirement_flags" in spec


def test_gui_requirements_lock():
    d = tempfile.mkdtemp()
    req = _write(d, "req.json", LOCK)
    target = os.path.join(d, "hucre", "swirler.json")
    res = run_gui(f"""
        app, w = swapp.build_window(["--preset", "1", "--wb-requirements", {req!r}, "--wb-save", {target!r}])
        w.show(); app.processEvents()
        pp = w.params_panel
        from swirler.params import REQ_KEYS
        r = dict(locked=pp.requirements_locked, od=pp.params().req_max_od, len=pp.params().req_max_len,
                 mdot=pp.params().req_mdot, tol=pp.params().req_mdot_tol, swirl_on=pp.params().req_swirl_on,
                 split_on=pp.params().req_split_on,
                 enabled=[k for k in REQ_KEYS if pp._widgets[k].isEnabled()],
                 title=pp.toolbox.itemText(pp.toolbox.count() - 1), tip=pp._widgets["req_max_od"].toolTip(),
                 tip_dp=pp._widgets["req_dp_max"].toolTip(), tip_flag=pp._widgets["req_dp_on"].toolTip())
        # ön ayar uygulama ve JSON açma isterleri ezmez
        for i in range(w.preset_box.count()):
            w.preset_box.setCurrentIndex(i); w.apply_preset()
        r["od_after_presets"] = pp.params().req_max_od
        r["mdot_after_presets"] = pp.params().req_mdot
        from swirler.params import save_json, default_params
        other = default_params(); other["req_max_od"] = 99.0; other["req_max_od_on"] = False; other["sec_angle"] = 63.0
        path = os.path.join({d!r}, "other.json"); save_json(path, other)
        from swirler.params import load_json
        pp.set_params(load_json(path))
        r["od_after_open"] = pp.params().req_max_od; r["od_on_after_open"] = pp.params().req_max_od_on
        r["sec_after_open"] = pp.params().sec_angle
        w.update_calcs()
        t = w.results.req_tree
        r["heads"] = [t.headerItem().text(c) for c in range(t.columnCount())]
        r["rows"] = [[t.topLevelItem(i).text(c) for c in range(t.columnCount())] for i in range(t.topLevelItemCount())]
        # kaydet
        w.act_workbench.trigger()
        r["edit_flag_enabled"] = pp._widgets["req_max_od_on"].isEnabled()
        w.close()
        done(**r)
    """)
    assert res["locked"] and res["od"] == 33.0 and res["len"] == 45.5
    assert res["mdot"] == 18.0 and res["tol"] == 5.0 and res["swirl_on"] is False
    assert res["split_on"] is False  # dosyada yok → devre dışı
    assert res["enabled"] == [] and res["edit_flag_enabled"] is False
    assert res["title"].startswith("İsterler") and "Workbench'ten — İsterler (C1)" in res["title"]
    assert "IST-001" in res["tip"] and "IST-004" in res["tip_dp"] and "IST-004" in res["tip_flag"]
    assert res["od_after_presets"] == 33.0 and res["mdot_after_presets"] == 18.0
    assert res["od_after_open"] == 33.0 and res["od_on_after_open"] is True and res["sec_after_open"] == 63.0
    assert res["heads"][0] == "Kimlik" and res["heads"][1] == "İster"
    rows = {r[1]: r for r in res["rows"]}
    assert rows["En büyük dış çap"][0] == "IST-001"
    assert rows["Tasarım hava debisi"][0] == "IST-003"
    assert rows["En büyük basınç düşümü ΔP/P3"][0] == "IST-004"
    assert rows["En küçük venturi boğaz çapı"][0] == ""
    assert rows["Geometrik swirl sayısı S_top"][5] == "–"  # devre dışı
    # kayıt meta'sı
    data = json.load(open(target, encoding="utf-8"))
    assert data["meta"]["requirements_locked"] is True
    assert data["meta"]["workbench"]["requirements_locked"] is True
    assert data["meta"]["requirements_source"] == "İsterler (C1)"
    assert data["params"]["req_max_od"] == 33.0  # kilit değerleri kalır


def test_gui_requirements_env_var_and_no_file_unchanged():
    d = tempfile.mkdtemp()
    req = _write(d, "req.json", LOCK)
    res = run_gui("""
        app, w = swapp.build_window([])
        pp = w.params_panel
        r = dict(locked=pp.requirements_locked, od=pp.params().req_max_od, title=pp.toolbox.itemText(9),
                 heads=[w.results.req_tree.headerItem().text(c) for c in range(w.results.req_tree.columnCount())],
                 od_enabled=pp._widgets["req_max_od"].isEnabled())
        w.close()
        done(**r)
    """, {"SWIRLER_WB_REQUIREMENTS": req})
    assert res["locked"] and res["od"] == 33.0 and res["od_enabled"] is False
    assert res["heads"][0] == "Kimlik"
    res = run_gui("""
        app, w = swapp.build_window(["--wb-requirements", "yok.json"])  # okunamayan dosya: araç yine açılır
        pp = w.params_panel
        r = dict(locked=pp.requirements_locked, od_enabled=pp._widgets["req_max_od"].isEnabled(),
                 title=pp.toolbox.itemText(9), msg=w.statusBar().currentMessage())
        w.close()
        done(**r)
    """)
    assert res["locked"] is False and res["od_enabled"] is True and res["title"] == "İsterler"
    assert "okunamadı" in res["msg"]


def test_save_without_lock_has_no_lock_meta():
    d = tempfile.mkdtemp()
    target = os.path.join(d, "swirler.json")
    run_gui(f"""
        app, w = swapp.build_window(["--wb-save", {target!r}])
        w.act_workbench.trigger(); w.close(); done()
    """)
    data = json.load(open(target, encoding="utf-8"))
    assert "requirements_locked" not in data["meta"] and "requirements_locked" not in data["meta"]["workbench"]
