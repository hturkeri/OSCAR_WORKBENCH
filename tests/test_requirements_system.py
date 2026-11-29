"""İsterler sistemi (docs/ISTERLER.md §1–§5, §7, §8): şablon/kurallar, katalog ve ilk doldurma, parametre rolleri,
Swirler'a --set akışı, bağlantı silme geri dönüşü, durum toplama, DP'ye özgü ister, uygunluk raporu, düzenleyici,
DX otomatik kısıtlar (sahte motorlarla İsterler → Swirler → Akış zinciri), kaydet/aç/arşiv, journal, Swirler GUI
kilit dosyası (--wb-requirements); gerçek wb_bridge ile işaretli bir test."""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from workbench.core import requirements as rq  # noqa: E402
from workbench.core.journal import run_script  # noqa: E402
from workbench.core.project import Project  # noqa: E402
from workbench.core.registry import CONNECTION_RULES, TEMPLATES, TOOLBOX, CellType, GROUP_TOOLS  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.core.states import CellState as S  # noqa: E402
from workbench.core.update import Updater  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.engines import fake as F  # noqa: E402
from workbench.engines import swirler_design as sd  # noqa: E402

REAL_BRIDGE = ROOT / "bilesenler" / "swirler" / "tools" / "wb_bridge.py"


def _has_ocp() -> bool:
    try:
        import OCP  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    sd._SPEC_CACHE.clear()


def make(tmp_path, reg=None, settings=None):
    reg = reg or default_registry(fake=True)
    p = Project()
    p.engines = reg
    p.settings = settings or WorkbenchSettings()
    p.save(tmp_path / "proje" / "ist.wbpj")
    logs = []
    u = Updater(p, reg, log=lambda lv, t: logs.append((lv, t)), settings=p.settings)
    u.logs = logs
    return p, u


def setup_req(p):
    """A1 Swirler + (bırakma = transfer_from_new) B1 İsterler."""
    sw = p.add_system("swirler_designer", (400, 40))
    s1 = sw.cells[0]
    r = p.transfer_from_new(s1, "requirements")
    return s1, r.cells[0]


def pid(p, owner, key):
    return next(x.id for x in p.parameters.values() if x.owner == owner and x.key == key)


def rec(p, r1, rid):
    return next(x for x in p.requirements(r1) if x["id"] == rid)


# --------------------------------------------------------------------------------------------- §1 şablon / kurallar
def test_template_rules_and_drop(tmp_path):
    t = TEMPLATES["requirements"]
    assert t.title == "İsterler" and t.group == GROUP_TOOLS and t.cells == [CellType.REQUIREMENTS]
    assert t.feeds_on_drop and not t.is_dx
    tools = dict(TOOLBOX)[GROUP_TOOLS]
    assert tools.index("requirements") < tools.index("swirler_designer")      # Swirler Designer'ın üstünde
    assert CONNECTION_RULES[CellType.REQUIREMENTS] == {CellType.SWIRLER_DESIGN}
    p, _u = make(tmp_path)
    ff = p.add_system("fluid_flow", (700, 40))
    sw = p.add_system("swirler_designer", (400, 40))
    sw2 = p.add_system("swirler_designer", (400, 300))
    d = p.valid_drop_targets("requirements")
    assert d["share"] == [] and d["transfer"] == [] and set(d["feed"]) == {sw.cells[0], sw2.cells[0]}
    assert "requirements" in p.transfer_from_new_templates(sw.cells[0])
    rs = p.add_system("requirements", (40, 40))
    r1 = rs.cells[0]
    assert p.cells[r1].state == S.UPDATE_REQUIRED                    # kendi kendine karşılanmış
    assert p.can_connect(r1, sw.cells[0])[0] and p.can_connect(r1, sw2.cells[0])[0]
    assert not p.can_connect(r1, ff.cells[0])[0] and not p.can_connect(sw.cells[0], r1)[0]
    p.connect(r1, sw.cells[0])
    p.connect(r1, sw2.cells[0])                                       # bir İsterler birden çok aracı besler
    r2 = p.add_system("requirements", (40, 400)).cells[0]
    ok, why = p.can_connect(r2, sw.cells[0])
    assert not ok and "tek kaynaklı" in why                             # araç en çok bir İsterler'den beslenir
    assert sw.cells[0] not in p.valid_drop_targets("requirements")["feed"]
    assert p.transfer_from_new_templates(sw.cells[0]) == []              # dolu
    assert [c.uid for c in rq.consumers(p, p.cells[r1])] == [sw.cells[0], sw2.cells[0]]


# --------------------------------------------------------------------------------------------- §2 katalog / doldurma
def test_catalog_and_initial_fill(tmp_path):
    p, _u = make(tmp_path)
    s1, r1 = setup_req(p)
    c = p.cells[r1]
    cat = rq.catalog(c)
    assert set(cat) == {"od_actual", "len_actual", "wall_actual", "mdot_actual", "swirl_number"}
    e = cat["mdot_actual"]
    assert e["kind"] == "aralik" and e["format"] == "tolerance" and e["limit_keys"] == ["req_mdot", "req_mdot_tol"]
    assert e["enable_key"] == "req_mdot_on" and e["margin_key"] == "req_mdot_margin" and e["consumers"] == [p.cells[s1].cid]
    recs = p.requirements(r1)
    assert [r["id"] for r in recs] == ["IST-001", "IST-002", "IST-003", "IST-004", "IST-005"]
    od = rec(p, r1, "IST-001")
    assert (od["nicelik"], od["tur"], od["sinir"], od["birim"], od["etkin"]) == ("od_actual", "max", 70.0, "mm", True)
    md = rec(p, r1, "IST-004")
    assert md["tur"] == "aralik" and md["alt"] == pytest.approx(0.045) and md["ust"] == pytest.approx(0.055)
    sw = rec(p, r1, "IST-005")
    assert (sw["alt"], sw["ust"]) == (0.6, 1.6)
    # araca geri çevirme: aralık [alt, üst] → nominal + yüzde tolerans
    tv = rq.tool_values(p, c, p.cells[s1])
    assert tv["values"]["req_mdot"] == pytest.approx(0.05) and tv["values"]["req_mdot_tol"] == pytest.approx(10.0)
    assert tv["values"]["req_max_od"] == 70.0 and tv["values"]["req_max_od_on"] is True
    assert tv["ids"]["req_mdot_tol"] == "IST-004" and tv["source"] == f"İsterler ({r1})"
    # katalogda olmayan nicelik: kayıt tutulur, araca verilmez, durum "—"
    p.set_requirement(r1, "IST-006", tanim="Kütle", nicelik="m_hw", tur="max", sinir=120.0, birim="g")
    assert "IST-006" in rq.tool_values(p, c, p.cells[s1])["unsupported"]
    # describe'da 'requirements' listesi yoksa katalog ister parametrelerinden türetilir
    spec = F.fake_swirler_spec()
    spec.pop("requirements")
    der = {e["rkey"]: e for e in sd.derive_catalog(spec)}
    assert der["req_mdot"]["format"] == "tolerance" and der["req_swirl"]["limit_keys"] == ["req_swirl_min",
                                                                                         "req_swirl_max"]
    assert der["req_min_wall"]["kind"] == "min" and der["req_max_od"]["nicelik"] == "req_max_od_value"


# --------------------------------------------------------------------------------------------- §3 parametreler
def test_parameter_roles_and_swirler_inputs(tmp_path):
    p, _u = make(tmp_path)
    sw = p.add_system("swirler_designer", (400, 40))
    s1 = sw.cells[0]
    own_req = {x.key for x in p.parameters.values() if x.owner == s1 and x.direction == "input"
               and x.key.startswith("req_")}
    assert own_req >= {"req_max_od", "req_mdot", "req_swirl_min"}       # bağlı değilken bugünkü gibi
    r1 = p.transfer_from_new(s1, "requirements").cells[0]
    ins = [x for x in p.parameters.values() if x.owner == s1 and x.direction == "input"]
    assert not any(x.key.startswith("req_") for x in ins)                # İsterler bağlıyken yayınlanmaz
    outs = {x.key for x in p.parameters.values() if x.owner == s1 and x.direction == "output"}
    assert {"od_actual", "req_max_od_margin"} <= outs                    # ölçüm/pay çıktıları aynen
    rp = {x.key: x for x in p.parameters.values() if x.owner == r1}
    assert rp["IST-001:sinir"].name == "IST-001 En büyük dış çap ≤" and rp["IST-001:sinir"].role == "requirement"
    assert rp["IST-003:sinir"].name.endswith("≥") and rp["IST-004:alt"].name.endswith(" alt")
    assert rp["IST-004:ust"].name.endswith(" üst") and rp["IST-004:ust"].unit == "kg/s"
    assert rp["n_ok"].direction == rp["n_viol"].direction == "output" and rp["n_ok"].name == "İsterler sağlanan"
    # devre dışı ister: parametresi kalkar; yeniden etkin: geri gelir
    p.set_requirement(r1, "IST-002", etkin=False)
    assert "IST-002:sinir" not in {x.key for x in p.parameters.values() if x.owner == r1}
    p.set_requirement(r1, "IST-002", etkin=True)
    assert "IST-002:sinir" in {x.key for x in p.parameters.values() if x.owner == r1}
    # Parametre Kümesi'nden değişen sınır kayda yansır ve araç "güncelleme gerekiyor"
    p.cells[s1].state = S.UP_TO_DATE
    p.set_parameter(pid(p, r1, "IST-001:sinir"), 64.0)
    assert rec(p, r1, "IST-001")["sinir"] == 64.0 and p.cells[s1].settings and p.cells[s1].state == S.UPDATE_REQUIRED
    # Swirler'ın Parametreleri Yönet listesinde isterler yok
    ctx = Updater(p, p.engines, settings=p.settings).make_context(p.cells[s1])
    assert not any(r.get("requirement") for r in p.engines.get("swirler_design").available_parameters(ctx))


def test_dx_views_hide_requirement_params(tmp_path, app):
    from workbench.ui.controller import ProjectController
    from workbench.ui.dx_views import DOEView, OptimizationView
    c = ProjectController(engines=default_registry(fake=True), settings=WorkbenchSettings())
    p = c.project
    s1, r1 = setup_req(p)
    o = c.add_system("direct_opt", (900, 40)).cells[0]
    d = c.add_system("doe", (900, 300)).cells[0]
    ov, dv = OptimizationView(c, o), DOEView(c, d)

    def names(tbl):
        return [tbl.item(i, 1).text() for i in range(tbl.rowCount())]
    assert not any("IST-" in n for n in names(ov.vars)) and not any("IST-" in n for n in names(dv.ranges))
    assert any("Sekonder" in n for n in names(ov.vars))
    assert ov.show_req.isVisibleTo(ov) and ov.req_cons.isChecked() and "5 etkin ister" in ov.req_cons_info.text()
    ov.show_req.setChecked(True)
    dv.show_req.setChecked(True)
    rows = {ov.vars.item(i, 1).text(): ov.vars.item(i, 0).checkState() for i in range(ov.vars.rowCount())}
    from PySide6.QtCore import Qt
    assert any("IST-001" in n for n in rows) and all(v == Qt.Unchecked for n, v in rows.items() if "IST-" in n)
    assert any("IST-001" in n for n in names(dv.ranges))
    assert "IST-001" not in json.dumps(ov.settings()["variables"])          # gösterilse de seçili değil
    ov.req_cons.setChecked(False)
    assert ov.settings()["requirements_as_constraints"] is False


# --------------------------------------------------------------------------------------------- §3 --set akışı
def test_build_receives_requirement_limits(tmp_path, monkeypatch):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    calls = []
    orig = F.FakeSwirlerDesign.backend_build

    def spy(self, ctx, params_file, sets, out_dir, no_cad=False):
        calls.append(dict(sets))
        return orig(self, ctx, params_file, sets, out_dir, no_cad)
    monkeypatch.setattr(F.FakeSwirlerDesign, "backend_build", spy)
    assert u.update_cell(s1), u.logs
    assert calls[-1]["req_max_od"] == 70.0 and calls[-1]["req_max_od_on"] is True
    assert calls[-1]["req_mdot"] == pytest.approx(0.05) and calls[-1]["req_mdot_tol"] == pytest.approx(10.0)
    assert p.cells[s1].state == S.UP_TO_DATE and p.cells[r1].state == S.UP_TO_DATE
    p.set_requirement(r1, "IST-001", sinir=60.0)
    p.set_requirement(r1, "IST-002", etkin=False)
    assert p.cells[s1].state == S.UPDATE_REQUIRED                        # İsterler değişti → araç güncellenmeli
    assert u.update_cell(s1)
    assert calls[-1]["req_max_od"] == 60.0 and calls[-1]["req_max_len_on"] is False
    res = json.loads((p.cell_dir(s1) / "build" / "params.json").read_text())["params"]
    assert res["req_max_od"] == 60.0 and res["req_max_len_on"] is False


# --------------------------------------------------------------------------------------------- bağlantı silme
def test_link_delete_restores_tool_requirements(tmp_path):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    lid = next(l.id for l in p.links.values() if l.kind == "transfer" and l.src == r1)
    p.delete_link(lid)
    keys = {x.key for x in p.parameters.values() if x.owner == s1 and x.direction == "input"}
    assert {"req_max_od", "req_mdot", "req_mdot_tol", "req_swirl_min"} <= keys     # geri yayınlandı
    assert rq.MARK not in p.cells[s1].settings and rq.catalog(p.cells[r1]) == {}
    assert len(p.requirements(r1)) == 5                                  # İsterler kayıtlarını korur
    assert u.update_cell(s1)                                             # bugünkü davranış: kendi girdileriyle
    # yeniden bağlama: kayıtlar dolu → yeniden doldurulmaz, aracın req_* girdileri yine kalkar
    p.set_requirement(r1, "IST-001", sinir=55.0)
    p.connect(r1, s1)
    assert rec(p, r1, "IST-001")["sinir"] == 55.0
    assert not any(x.key.startswith("req_") for x in p.parameters.values() if x.owner == s1 and x.direction == "input")
    # İsterler sistemi silinince de geri döner
    p.delete_system(p.cells[r1].system)
    assert "req_max_od" in {x.key for x in p.parameters.values() if x.owner == p.cells[next(iter(p.cells))].uid}


# --------------------------------------------------------------------------------------------- §4 durum
def test_status_aggregation_and_violation(tmp_path):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    assert u.update_project(), u.logs
    c = p.cells[r1]
    st = c.outputs["status"]
    assert st["n_total"] == 5 and st["n_ok"] == 5 and st["n_viol"] == 0
    assert c.state == S.UP_TO_DATE and "5/5" in c.message
    assert p.parameters[pid(p, r1, "n_ok")].value == 5.0 and p.parameters[pid(p, r1, "n_viol")].value == 0.0
    row = next(r for r in st["rows"] if r["id"] == "IST-001")
    assert row["value"] == pytest.approx(63.0) and row["margin"] == pytest.approx(7.0) and row["cell"] == s1
    p.set_requirement(r1, "IST-001", sinir=60.0)
    p.set_requirement(r1, "IST-006", tanim="Kütle", nicelik="m_hw", tur="max", sinir=1.0)
    assert u.update_project()
    c = p.cells[r1]
    assert c.state == S.UP_TO_DATE                                       # ihlal hücreyi FAILED yapmaz
    assert c.message.startswith("UYARI: 1/6 ister sağlanmadı") and "IST-001" in c.message and "1 ölçülmedi" in c.message
    rows = {r["id"]: r for r in c.outputs["status"]["rows"]}
    assert rows["IST-001"]["durum"] == "✗" and rows["IST-001"]["margin"] == pytest.approx(-3.0)
    assert rows["IST-006"]["durum"] == "—" and rows["IST-002"]["durum"] == "✓"
    assert p.parameters[pid(p, r1, "n_viol")].value == 1.0
    assert (p.cell_dir(r1) / "durum.json").is_file()
    # yalnız tüketiciyi güncellemek de durumu yeniden toplar
    p.set_requirement(r1, "IST-001", sinir=80.0)
    assert u.update_cell(s1)
    assert p.cells[r1].outputs["status"]["n_viol"] == 0


def test_design_point_specific_requirement(tmp_path):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    k = pid(p, r1, "IST-001:sinir")
    p.add_design_point({k: 60.0}, name="DP1")
    res = u.update_design_points()
    assert res == {"DP0": True, "DP1": True}, u.logs
    nv = pid(p, r1, "n_viol")
    assert p.get_design_point("DP0").values[nv] == 0.0 and p.get_design_point("DP1").values[nv] == 1.0
    c = p.cells[r1]
    assert c.outputs["status"]["n_viol"] == 0 and c.outputs["by_dp"]["DP1"]["n_viol"] == 1   # DP0 geri yüklendi
    assert rec(p, r1, "IST-001")["sinir"] == 70.0                        # kayıt = DP0
    html_p, csv_p = p.requirements_report(r1)
    rows = list(csv.reader(csv_p.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
    dps = {(r[0], r[9]): r[7] for r in rows[1:]}
    assert dps[("IST-001", "DP0")] == "✓" and dps[("IST-001", "DP1")] == "✗"


def test_conformity_report_files(tmp_path):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    p.set_requirement(r1, "IST-001", kaynak="Yanma odası tasarım raporu rev B §3.2", gerekce="Liner kubbe açıklığı",
                      sinir=60.0)
    assert u.update_project()
    html_p, csv_p = p.requirements_report(r1, tmp_path / "rapor")
    assert html_p.name == "uygunluk.html" and csv_p.name == "uygunluk.csv" and html_p.parent == tmp_path / "rapor"
    rows = list(csv.reader(csv_p.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
    assert rows[0][:11] == ["Kimlik", "Tanım", "Kaynak", "Gerekçe", "Sınır", "Değer", "Pay", "Durum", "Araç / hücre",
                            "DP", "Tarih"]
    r = next(x for x in rows[1:] if x[0] == "IST-001")
    assert r[2].startswith("Yanma odası") and r[3] == "Liner kubbe açıklığı" and r[4] == "≤ 60 mm"
    assert float(r[5]) == pytest.approx(63.0) and float(r[6]) == pytest.approx(-3.0) and r[7] == "✗" and r[8] == s1
    h = html_p.read_text(encoding="utf-8")
    assert "uygunluk raporu" in h and "IST-001" in h and "class='bad'" in h and "Liner kubbe" in h


# --------------------------------------------------------------------------------------------- §5 düzenleyici
@pytest.fixture(scope="module")
def app():
    from workbench.app import create_app
    return create_app([])


def test_editor_basic_operations_and_csv(tmp_path, app):
    from workbench.ui.controller import ProjectController
    from workbench.ui.requirements_view import COL, RequirementsView
    c = ProjectController(engines=default_registry(fake=True), settings=WorkbenchSettings())
    p = c.project
    s1, r1 = setup_req(p)
    v = RequirementsView(c, r1)
    t = v.table
    assert t.rowCount() == 5 and t.item(0, COL["id"]).text() == "IST-001"
    cb = t.cellWidget(0, COL["nicelik"])
    assert cb.count() == 5 and cb.currentData() == "od_actual"            # katalogdan açılır liste
    assert t.item(0, COL["durum"]).text() == "—"
    assert v.add_row()
    assert t.rowCount() == 5 + 1 and t.item(5, COL["id"]).text() == "IST-006"
    assert v.set_field(5, "tanim", "Yeni ister") and rec(p, r1, "IST-006")["tanim"] == "Yeni ister"
    t.item(0, COL["sinir"]).setText("65")                                # hücre düzenleme → kayıt + DP0 parametresi
    assert rec(p, r1, "IST-001")["sinir"] == 65.0 and p.parameters[pid(p, r1, "IST-001:sinir")].value == 65.0
    assert v.duplicate_rows([0]) and t.rowCount() == 7 and t.item(6, COL["tanim"]).text() == "En büyük dış çap"
    assert v.delete_rows([6]) and t.rowCount() == 6
    assert c.undo() and t.rowCount() == 7                                # projenin geri al yığını
    assert c.redo() and t.rowCount() == 6
    assert c.undo() and c.undo() and t.rowCount() == 6 and rec(p, r1, "IST-001")["sinir"] == 65.0
    assert c.undo() and rec(p, r1, "IST-001")["sinir"] == 70.0
    # tür değişimi ve ölçülmeyen nicelik işareti
    assert v.set_field(5, "nicelik", "m_hw")
    assert "ölçülmüyor" in t.cellWidget(5, COL["nicelik"]).toolTip()
    # güncelleme sonrası renkli durum sütunu
    assert c.updater.update_project()
    v.reload()
    assert t.item(0, COL["durum"]).text() == "✓" and t.item(0, COL["durum"]).background().color().name() == "#d7f0dc"
    # CSV gidiş-dönüş
    out = v.export_file(str(tmp_path / "ist.csv"))
    before = v.records()
    assert out.is_file() and out.read_text(encoding="utf-8-sig").startswith("Kimlik;Tanım;Nicelik;Tür;Sınır")
    assert v.delete_rows(list(range(t.rowCount()))) and t.rowCount() == 0
    assert v.import_file(str(out))
    after = v.records()
    keys = ("id", "tanim", "nicelik", "tur", "sinir", "alt", "ust", "birim", "etkin")
    assert [{k: r[k] for k in keys} for r in after] == [{k: r[k] for k in keys} for r in before]
    if rq.has_openpyxl():
        x = v.export_file(str(tmp_path / "ist.xlsx"))
        assert rq.import_xlsx(x)[3]["alt"] == pytest.approx(before[3]["alt"])


def test_mainwindow_double_click_opens_editor_and_menus(tmp_path, app, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from workbench.ui.mainwindow import MainWindow
    w = MainWindow(engines=default_registry(fake=True), settings=WorkbenchSettings())
    w.confirm = False
    try:
        c = w.controller
        c.open_reports = False
        sw = c.add_system("swirler_designer", (400, 40))
        s1 = sw.cells[0]
        m = w.scene.cell_menu(s1)
        acts = {a.objectName(): a for a in m.findChildren(type(m.actions()[0]))}
        assert "act_req_new" in acts and acts["act_req_new"].isEnabled()
        acts["act_req_new"].trigger()
        QApplication.processEvents()
        r1 = c.requirements_source(s1)
        assert r1 and c.project.cells[r1].type == CellType.REQUIREMENTS
        w.scene.rebuild()
        QApplication.processEvents()
        li = [x for x in w.scene.link_items if x.req]
        assert len(li) == 1 and "İster akışı" in li[0].label                # kesik turuncu çizgi
        m2 = w.scene.cell_menu(s1)
        names2 = {a.objectName(): a for a in m2.findChildren(type(m2.actions()[0]))}
        assert not names2["act_req_new"].isEnabled() and "act_req_open_source" in names2
        w.activate_cell(r1)
        QApplication.processEvents()
        assert w.tabs.tabText(w.tabs.currentIndex()) == f"İsterler ({r1})"
        mr = w.scene.cell_menu(r1)
        rep = next(a for a in mr.actions() if a.objectName() == "act_req_report")
        rep.trigger()
        assert (c.project.cell_dir(r1) / "uygunluk.html").is_file()
    finally:
        w.controller.stop()
        w.close()
        w.deleteLater()
        QApplication.processEvents()


def test_drop_requirements_on_swirler(tmp_path, app):
    from PySide6.QtWidgets import QApplication
    from workbench.ui.mainwindow import MainWindow
    w = MainWindow(engines=default_registry(fake=True), settings=WorkbenchSettings())
    w.confirm = False
    try:
        c = w.controller
        sw = c.add_system("swirler_designer", (500, 60))
        w.scene.rebuild()
        QApplication.processEvents()
        w.scene.show_drop_targets("requirements")
        z = [d for d in w.scene.drop_items if d.uid == sw.cells[0]]
        assert z and z[0].kind == "feed"
        assert "isterler" in w.scene.drop_tip_text("requirements", z[0])
        w.scene.drop_template("requirements", z[0].rect().center())
        QApplication.processEvents()
        assert c.requirements_source(sw.cells[0]) is not None
    finally:
        w.close()
        w.deleteLater()
        QApplication.processEvents()


# --------------------------------------------------------------------------------------------- §7 optimizasyon
def test_optimization_auto_constraints_full_chain(tmp_path):
    """İsterler → Swirler → Akış Analizi (sahte): ister sınırını ihlal eden noktalar uygunsuz."""
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    ff = p.transfer_to_new(s1, "fluid_flow")
    p.set_requirement(r1, "IST-004", etkin=False)                       # debi açıyla değişir; bu testte kapalı
    p.set_requirement(r1, "IST-005", alt=1.0, ust=3.0)                  # swirl ≥ 1 → sekonder açı ≳ 54°
    o = p.add_system("direct_opt", (900, 600)).cells[0]
    var, obj = pid(p, s1, "sec_angle"), pid(p, s1, "swirl_number")
    user = [{"pid": pid(p, s1, "req_swirl_margin") if any(x.key == "req_swirl_margin" and x.owner == s1
                                                          for x in p.parameters.values()) else obj,
             "op": ">=", "value": 0.0}]
    p.set_cell_settings(o, {"objective": obj, "goal": "min", "variables": {var: [30, 75]}, "method": "scan",
                            "scan_levels": 5, "max_evals": 5, "constraints": user})
    events = []
    p.listeners.append(lambda ev, d: events.append(d) if ev == "dx_progress" else None)
    assert u.update_cell(o), u.logs
    start = next(e for e in events if e.get("phase") == "start")
    cons = start["constraints"]
    ids = [c.get("req_id") for c in cons if c.get("req_id")]
    assert start["requirements"]["n"] == 4 and start["requirements"]["ids"] == ["IST-001", "IST-002", "IST-003",
                                                                                "IST-005"]
    margin_pids = {c["pid"] for c in cons if c.get("req_id")}
    keys = {p.parameters[x].key for x in margin_pids}
    assert keys == {"req_max_od_margin", "req_max_len_margin", "req_min_wall_margin", "req_swirl_margin"}
    assert len(cons) == len({(c["pid"], c["op"]) for c in cons})        # yinelenen birleşti
    assert "IST-005" in ids
    hist = p.cells[o].outputs["history"]
    assert len(hist) == 5 and all(r["ok"] for r in hist), [r["message"] for r in hist]
    for r in hist:
        a = r[var]
        assert r["feasible"] == (a > 54.2), (a, r["violations"])         # ihlal eden noktalar uygunsuz
    best = p.cells[o].outputs["best"]
    assert best[var] == pytest.approx(63.75)
    st = json.loads((p.cell_dir(o) / "run" / "status.json").read_text())
    assert st["requirements"]["n"] == 4
    rep = (p.cell_dir(o) / "run" / "rapor.html").read_text(encoding="utf-8")
    assert "ister IST-005" in rep
    # kapatılınca kısıt eklenmez
    p.set_cell_settings(o, {"requirements_as_constraints": False, "constraints": [], "restart": True})
    events.clear()
    assert u.update_cell(o)
    start = next(e for e in events if e.get("phase") == "start")
    assert start["constraints"] == [] and not start.get("requirements")
    assert all(r["feasible"] for r in p.cells[o].outputs["history"])
    assert ff.cells                                                        # zincir duruyor


def test_monitor_card_shows_requirement_ids(tmp_path, app):
    from workbench.ui.controller import ProjectController
    from workbench.ui.dx_monitor_view import MonitorWidget
    c = ProjectController(engines=default_registry(fake=True), settings=WorkbenchSettings())
    p = c.project
    s1, r1 = setup_req(p)
    o = c.add_system("direct_opt", (900, 40)).cells[0]
    var, obj = pid(p, s1, "sec_angle"), pid(p, s1, "swirl_number")
    p.set_cell_settings(o, {"objective": obj, "variables": {var: [50, 70]}, "method": "scan", "scan_levels": 2,
                            "max_evals": 2})
    mw = MonitorWidget(c, o)
    c.dx_hub.post({"phase": "start", "cell": o, "dx_cell": o, "run_id": "r1", "method": "scan",
                   "objective": {"pid": obj, "name": "S", "goal": "min"},
                   "variables": {var: {"name": "a", "lo": 50, "hi": 70}},
                   "constraints": [{"pid": "P15", "name": "Pay", "op": ">=", "value": 0.0, "req_id": "IST-001"}],
                   "requirements": {"n": 9, "ids": [f"IST-{i:03d}" for i in range(1, 10)]}, "max_evals": 2})
    c.dx_hub.flush_now()
    from PySide6.QtWidgets import QApplication
    for _ in range(5):
        QApplication.processEvents()
    mw.refresh()
    txt = mw.problem.text()
    assert "İsterler" in txt and "9 kısıt" in txt and "IST-001, IST-002, IST-003…" in txt and "[IST-001]" in txt


# --------------------------------------------------------------------------------------------- §8 kaydet / aç / journal
def test_save_open_archive_and_journal(tmp_path):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    p.set_requirement(r1, "IST-001", sinir=61.0, kaynak="rev B")
    assert u.update_project()
    p.save()
    q = Project.load(p.path)
    q.engines = p.engines
    assert rec(q, r1, "IST-001")["sinir"] == 61.0 and rec(q, r1, "IST-001")["kaynak"] == "rev B"
    assert q.parameters[pid(q, r1, "IST-001:sinir")].role == "requirement"
    assert rq.catalog(q.cells[r1]) and q.cells[r1].outputs["status"]["n_total"] == 5
    assert q.cells[s1].settings[rq.MARK] == q.cells[r1].cid
    zp = p.archive(tmp_path / "ist.wbpz")
    z = Project.restore(zp, tmp_path / "acildi")
    assert len(z.requirements(r1)) == 5 and z.parameters[pid(z, r1, "IST-002:sinir")].role == "requirement"
    lines = p.journal.lines
    assert any(l.startswith(f"wb.set_requirement('{r1}', 'IST-001', sinir=61.0") for l in lines), lines
    # betikten yeniden oynatma
    script = tmp_path / "j.py"
    script.write_text("\n".join([
        "sysA = wb.add_system('swirler_designer', pos=(400, 40))",
        "sysB = wb.transfer_from_new('A1', 'requirements')",
        "wb.set_requirement('B1', 'IST-001', sinir=60.0)",
        "update_cell('A1')"]), encoding="utf-8")
    np_ = Project()
    np_.save(tmp_path / "b" / "b.wbpj")
    run_script(script, np_, Updater(np_, default_registry(fake=True), log=lambda *a: None,
                                    settings=WorkbenchSettings()))
    assert np_.cells["B1"].outputs["status"]["n_viol"] == 1


def test_old_projects_without_requirements_unchanged(tmp_path):
    p, u = make(tmp_path)
    sw = p.add_system("swirler_designer", (40, 40))
    data = p.to_dict()
    assert not any("role" in x for x in data["parameters"])             # eski biçim aynen
    assert u.update_cell(sw.cells[0])
    assert rq.requirement_cells(p) == [] and rq.auto_constraints(p) == []


# --------------------------------------------------------------------------------------------- §6 GUI kilit dosyası
def test_swirler_gui_gets_requirements_lock(tmp_path, monkeypatch):
    p, u = make(tmp_path)
    s1, r1 = setup_req(p)
    p.set_requirement(r1, "IST-001", sinir=58.0)
    launched = []

    class Proc:
        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("x", timeout)

        def poll(self):
            return None

    monkeypatch.setattr(sd, "launch_gui", lambda cmd, env=None, cwd=None, **kw: launched.append(
        NS(cmd=[str(x) for x in cmd], env=env)) or Proc())
    monkeypatch.setattr(sd, "has_ocp", lambda: True)
    eng = p.engines.get("swirler_design")
    ctx = u.make_context(p.cells[s1])
    eng.edit(ctx)
    cmd = launched[-1].cmd
    i = cmd.index("--wb-requirements")
    lock = Path(cmd[i + 1])
    assert lock.name == "wb_requirements.json" and lock.parent == p.cell_dir(s1)
    assert launched[-1].env["SWIRLER_WB_REQUIREMENTS"] == str(lock)
    data = json.loads(lock.read_text(encoding="utf-8"))
    assert data["source"] == f"İsterler ({r1})" and data["values"]["req_max_od"] == 58.0
    assert data["values"]["req_max_od_on"] is True and data["ids"]["req_max_od"] == "IST-001"
    # araçta kaydedilen JSON'daki req_* değerleri yok sayılır
    pf = p.cell_dir(s1) / "swirler.json"
    d = json.loads(pf.read_text(encoding="utf-8"))
    d["params"]["req_max_od"] = 999.0
    d["params"]["sec_angle"] = 58.0
    d["meta"] = {"requirements_locked": True, "workbench": {"requirements_locked": True}}
    pf.write_text(json.dumps(d), encoding="utf-8")
    new = eng.collect_edit(ctx)
    assert new["design"]["sec_angle"] == 58.0 and new["design"]["req_max_od"] == 70.0
    eng.end_edit(ctx)
    # bağ yokken kilit dosyası verilmez (bugünkü davranış)
    lid = next(l.id for l in p.links.values() if l.kind == "transfer" and l.src == r1)
    p.delete_link(lid)
    eng.edit(u.make_context(p.cells[s1]))
    assert "--wb-requirements" not in launched[-1].cmd and not lock.exists()


# --------------------------------------------------------------------------------------------- gerçek köprü
@pytest.mark.real_swirler
@pytest.mark.skipif(not (REAL_BRIDGE.is_file() and _has_ocp()), reason="gerçek swirler köprüsü / OCP yok")
def test_real_bridge_requirements(tmp_path):
    st = WorkbenchSettings(swirler_dir=str(REAL_BRIDGE.parents[1]), swirler_python=sys.executable)
    reg = default_registry(fake=True)
    reg.register(sd.SwirlerDesignEngine(st), "swirler", "swirler_designer")
    p, u = make(tmp_path, reg, st)
    p.set_cell_settings  # noqa: B018
    s1, r1 = setup_req(p)
    p.set_cell_settings(s1, {"no_cad": True})
    cat = rq.catalog(p.cells[r1])
    assert {"D_max", "L_tot", "D_t", "wall_min", "gap_min", "m_t", "dp_req", "S_mw", "split_p"} == set(cat)
    assert cat["m_t"]["format"] == "tolerance" and cat["dp_req"]["limit_keys"] == ["req_dp_max"]
    recs = {r["nicelik"]: r for r in p.requirements(r1)}
    assert len(recs) == 9 and recs["D_max"]["sinir"] == 50.0
    assert recs["m_t"]["alt"] == pytest.approx(18.9) and recs["m_t"]["ust"] == pytest.approx(23.1)
    assert not any(x.key.startswith("req_") for x in p.parameters.values() if x.owner == s1 and x.direction == "input")
    rid = recs["D_max"]["id"]
    p.set_requirement(r1, rid, sinir=35.0)
    assert u.update_cell(s1), u.logs
    prm = json.loads((p.cell_dir(s1) / "build" / "params.json").read_text(encoding="utf-8"))["params"]
    assert prm["req_max_od"] == 35.0 and prm["req_mdot"] == pytest.approx(21.0)
    assert prm["req_mdot_tol"] == pytest.approx(10.0)
    c = p.cells[r1]
    rows = {r["nicelik"]: r for r in c.outputs["status"]["rows"]}
    assert rows["D_max"]["ok"] is False and rows["D_max"]["value"] == pytest.approx(39.2426, rel=1e-3)
    assert c.outputs["status"]["n_viol"] == 1 and c.state == S.UP_TO_DATE
    cons = rq.auto_constraints(p)
    assert {p.parameters[x["pid"]].key for x in cons} >= {"req_max_od_margin", "req_mdot_margin"}
