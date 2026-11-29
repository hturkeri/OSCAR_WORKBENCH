"""
GUI Workbench düzenleme kipi (app.py --wb-save / SWIRLER_WB_SAVE) — ekran dışı (QT_QPA_PLATFORM=offscreen).
Her senaryo ayrı süreçte çalışır (VTK/Qt durumu testler arasında taşınmaz); süreç son satırda JSON sonuç yazar.
Çalıştırma:  python -m pytest -q tests/test_wb_gui.py
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from swirler.params import load_json, save_json  # noqa: E402
from swirler.presets import get_preset, preset_names  # noqa: E402

PRELUDE = textwrap.dedent(f"""
    import json, os, sys
    sys.path.insert(0, {HERE!r})
    import app as swapp
    def done(**kw):
        print("@@RESULT@@" + json.dumps(kw, ensure_ascii=False))
""")


def run_gui(body: str, env_extra=None):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("SWIRLER_WB_SAVE", None)
    env.pop("DESIGNLOOP_SAVE_TO", None)
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, "-c", PRELUDE + textwrap.dedent(body)], capture_output=True, text=True,
                       env=env, timeout=300)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("@@RESULT@@")]
    assert r.returncode == 0 and lines, f"rc={r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}"
    return json.loads(lines[-1][len("@@RESULT@@"):])


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_wb_mode_save_stamp_and_close_prompt():
    d = tempfile.mkdtemp()
    target = os.path.join(d, "Swirler_1", "swirler.json")
    os.makedirs(os.path.dirname(target))
    save_json(target, get_preset(preset_names()[1]))  # Workbench'in init ile yazdığı dosya
    before = sha(target)
    res = run_gui(f"""
        app, w = swapp.build_window(["--params", {target!r}, "--wb-save", {target!r}, "--wb-cell", "Swirler Tasarımı"])
        w.show(); app.processEvents()
        r = dict(title=w.windowTitle(), dirty0=w.wb_dirty(), sec_type=w.params_panel.params().sec_type)
        from PyQt5.QtGui import QKeySequence
        r["wb_action"] = (w.act_workbench.text(), w.act_workbench.shortcut().toString())
        r["other_ctrl_s"] = [a.text() for a in w._file_menu.actions()
                             if a is not w.act_workbench and a.shortcut() == QKeySequence("Ctrl+S")]
        w.params_panel.set_value("sec_angle", 64.0)
        r["dirty1"] = w.wb_dirty(); r["modified1"] = w.isWindowModified()
        # kapatma: Vazgeç → pencere açık kalır, dosya değişmez
        w._ask_unsaved = lambda: "cancel"
        r["closed_cancel"] = w.close(); r["visible_after_cancel"] = w.isVisible()
        # Ctrl+S eylemi → atomik yazım + damga
        w.act_workbench.trigger()
        r["dirty2"] = w.wb_dirty(); r["modified2"] = w.isWindowModified()
        # yeni değişiklik + kapatırken "Kaydet"
        w.params_panel.set_value("req_max_od", 47.5)
        w._ask_unsaved = lambda: "save"
        r["closed_save"] = w.close()
        done(**r)
    """)
    assert res["title"].endswith("— Workbench: Swirler Tasarımı[*]")
    assert res["dirty0"] is False and res["sec_type"] == "slot"
    assert res["wb_action"] == ["Workbench'e Kaydet", "Ctrl+S"] and res["other_ctrl_s"] == []
    assert res["dirty1"] and res["modified1"]
    assert res["closed_cancel"] is False and res["visible_after_cancel"] is True
    assert res["dirty2"] is False and res["modified2"] is False
    assert res["closed_save"] is True
    p = load_json(target)
    assert p.sec_angle == 64.0 and p.req_max_od == 47.5 and p.sec_type == "slot"
    stamp_path = os.path.join(os.path.dirname(target), "swirler.wb_stamp.json")
    stamp = json.load(open(stamp_path, encoding="utf-8"))
    assert stamp["sha"] == sha(target) != before and stamp["saved_at"]
    assert not [f for f in os.listdir(os.path.dirname(target)) if f.endswith(".tmp")]
    data = json.load(open(target, encoding="utf-8"))
    assert data["meta"]["workbench"]["cell"] == "Swirler Tasarımı"


def test_wb_mode_env_var_discard_and_missing_file():
    d = tempfile.mkdtemp()
    target = os.path.join(d, "hucre", "swirler.json")  # henüz yok: varsayılanlarla açılır
    res = run_gui("""
        app, w = swapp.build_window([])
        w.show(); app.processEvents()
        r = dict(title=w.windowTitle(), wb=w.wb_mode, dirty0=w.wb_dirty())
        w.params_panel.set_value("prim_n", 9)
        w._ask_unsaved = lambda: "discard"
        r["closed"] = w.close()
        done(**r)
    """, {"SWIRLER_WB_SAVE": target})
    assert res["wb"] and res["title"].endswith("— Workbench: hucre[*]") and res["dirty0"] is False
    assert res["closed"] is True
    assert not os.path.exists(target)  # "Kaydetme": dosya yazılmaz


def test_normal_mode_unchanged():
    res = run_gui("""
        app, w = swapp.build_window([])
        from PyQt5.QtGui import QKeySequence
        r = dict(title=w.windowTitle(), wb=w.wb_mode, act=w.act_workbench is None,
                 ctrl_s=[a.text() for a in w._file_menu.actions() if a.shortcut() == QKeySequence("Ctrl+S")],
                 toolbars=[t.windowTitle() for t in w.findChildren(type(w._tb_view))])
        w.params_panel.set_value("prim_n", 9)
        r["dirty"] = w.wb_dirty()
        r["closed"] = w.close()
        # sonuçlar panelinde İsterler bölümü
        r["req_rows"] = w.results.req_tree.topLevelItemCount()
        r["req_hdr"] = w.results.req_header.text()
        done(**r)
    """)
    assert "Workbench" not in res["title"] and not res["wb"] and res["act"]
    assert res["ctrl_s"] == ["Parametre kaydet (.json)…"]
    assert "Workbench" not in res["toolbars"]
    assert res["dirty"] is False and res["closed"] is True
    assert res["req_rows"] == 9 and "9 / 9 sağlanıyor" in res["req_hdr"]


def test_results_panel_requirement_rows_and_param_enable():
    res = run_gui("""
        app, w = swapp.build_window([])
        w.params_panel.set_value("req_max_od", 30.0)
        w.params_panel.set_value("req_swirl_on", False)
        w.update_calcs()
        t = w.results.req_tree
        rows = [[t.topLevelItem(i).text(c) for c in range(5)] for i in range(t.topLevelItemCount())]
        col = t.topLevelItem(0).foreground(4).color().name()
        pp = w.params_panel
        r = dict(rows=rows, col=col, hdr=w.results.req_header.text(),
                 swirl_min_enabled=pp._widgets["req_swirl_min"].isEnabled(),
                 od_enabled=pp._widgets["req_max_od"].isEnabled(),
                 groups=[pp.toolbox.itemText(i) for i in range(pp.toolbox.count())],
                 tip=pp._widgets["req_dp_max"].toolTip(),
                 issues=[w.results.issues.item(i).text() for i in range(w.results.issues.count())])
        w.close()
        done(**r)
    """)
    od = res["rows"][0]
    assert od[0] == "En büyük dış çap" and od[2] == "≤ 30.00 mm" and od[3].startswith("-") and od[4] == "✗"
    assert res["col"] == "#b06000"  # ihlal: uyarı turuncusu
    sw = [r for r in res["rows"] if r[0].startswith("Geometrik swirl")][0]
    assert sw[4] == "–"
    assert "1 / 8 sağlanmıyor" in res["hdr"]
    assert res["swirl_min_enabled"] is False and res["od_enabled"] is True
    assert res["groups"][-1] == "İsterler" and len(res["groups"]) == 10
    assert "ṁ_tasarım" in res["tip"] and "Aralık" in res["tip"]
    assert any(i.startswith("▲  Uyarı: İster sağlanmıyor — En büyük dış çap") for i in res["issues"])
