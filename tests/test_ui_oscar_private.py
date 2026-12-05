"""OSCAR Private arayüzleri (İP-6 Kurulum düzenleyicisi, İP-7 Sonuç penceresi) için BAĞIMSIZ Qt testleri (D-2).

PySide6 + QtWidgets yüklenemezse (ör. libEGL.so.1 olmayan Linux VM) modül ATLANIR; mevcut test_ui_* dosyaları aynı
durumda hata verirken bu dosya atlar. Başsız çalışır (QT_QPA_PLATFORM=offscreen). Matplotlib / pyvista yoksa ilgili
testler kendi içinde atlanır. Sonuç verisi gerçek OSCAR Private ikilisinden (g++ varsa) üretilir.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_API", "pyside6")

QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="PySide6 / libEGL yok: Qt testleri atlandı", exc_type=ImportError)
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QMessageBox  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from test_oscar_private_results_data import real_exe_d2, runs, raw  # noqa: E402,F401  (fixture'lar)
from test_oscar_private_setup_model import CATAL_BOUNDARY, full_model, std_patches  # noqa: E402

from workbench.engines import oscar_private_results_data as D  # noqa: E402
from workbench.engines import oscar_private_setup_model as M  # noqa: E402
from workbench.ui import oscar_private_results as UR  # noqa: E402
from workbench.ui import oscar_private_setup as US  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(sys.argv[:1])


def pump(app):
    for _ in range(3):
        app.processEvents()


def set_edit(w: QLineEdit, text: str):
    """Kullanıcı yazımı: setText + textEdited (kod ile setText sinyal göndermez)."""
    w.setText(text)
    w.textEdited.emit(text)


# =============================================================================================== Kurulum düzenleyicisi
@pytest.fixture
def setup_files(tmp_path):
    patches = [{"name": p.name, "type": p.hint, "foam_type": p.foam_type, "nFaces": p.n_faces} for p in std_patches()]
    pf = tmp_path / "patches.json"
    pf.write_text(json.dumps(patches), encoding="utf-8")
    cf = tmp_path / "case.json"
    cf.write_text(json.dumps({"fluid": {"rho": 2.0}, "boundaries": {"walls": {"type": "wall"}}}), encoding="utf-8")
    return pf, cf, tmp_path / "out" / "edit_save.json"


@pytest.fixture
def setup_win(app, setup_files):
    pf, cf, sv = setup_files
    w = US.build_window(str(pf), str(cf), str(sv))
    w.show()
    pump(app)
    yield w
    w._closing_ok = True
    w.close()
    w.deleteLater()
    pump(app)


def issue_texts(w) -> list[str]:
    return [w.issues.item(i).text() for i in range(w.issues.count())]


def detail_edits(w) -> list[QLineEdit]:
    return w.detail_box.findChildren(QLineEdit)


def test_setup_window_structure_and_initial_state(setup_win):
    w = setup_win
    assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == ["Sınır koşulları", "Fizik, akışkan, türbülans",
                                                                  "Başlangıç ve sayısal", "Yakınsama ve çıktı"]
    assert w.table.rowCount() == 4 and w.table.columnCount() == 5
    assert [w.table.item(r, 0).text() for r in range(4)] == ["inlet", "outlet", "walls", "frontBack"]
    assert [w.table.item(r, 1).text() for r in range(4)] == ["4", "4", "8", "8"]
    assert [w.table.item(r, 2).text() for r in range(4)] == ["patch", "patch", "wall", "empty"]
    assert [w.type_combos[r].currentData() for r in range(4)] == ["velocity-inlet", "pressure-outlet", "wall", "empty"]
    assert not w.type_combos[3].isEnabled() and all(w.type_combos[r].isEnabled() for r in range(3))        # empty kilitli
    assert w.current_patch() == "inlet" and "inlet" in w.detail_box.title() and "Hız girişi" in w.detail_box.title()
    assert w.table.item(0, 4).text() == "V = ? m/s" and w.table.item(1, 4).text() == "p = 0 Pa"
    assert w.status.text() == "1 hata"                                           # yalnız giriş hızı eksik
    assert any("hız tanımlı değil" in t for t in issue_texts(w)) and issue_texts(w)[0].startswith("✗ [inlet]")
    assert w.model.get("fluid.rho") == 2.0 and w.windowTitle() == US.TITLE       # kaydedilmemiş değişiklik yok


def test_setup_window_velocity_edit_clears_error_and_marks_dirty(setup_win):
    w = setup_win
    ed = detail_edits(w)[0]
    assert ed.placeholderText() == "zorunlu"
    set_edit(ed, "0")                                                            # sıfır hız geçerli
    assert w.model.bc("inlet")["velocity_magnitude"] == 0.0 and w.status.text().startswith("Hata yok")
    assert "kaydedilmemiş değişiklik var" in w.status.text() and w.windowTitle().endswith(" *")
    assert w.table.item(0, 4).text() == "V = 0 m/s"
    set_edit(ed, "1,5")                                                          # ondalık virgül
    assert w.model.bc("inlet")["velocity_magnitude"] == 1.5 and w.table.item(0, 4).text() == "V = 1.5 m/s"
    set_edit(ed, "abc")                                                          # sayı olmayan: kırmızı + hata
    assert "background" in ed.styleSheet() and any("sayı değil" in t for t in issue_texts(w))
    set_edit(ed, "-2")
    assert any("negatif olamaz" in t for t in issue_texts(w))
    set_edit(ed, "")
    assert any("tanımlı değil" in t for t in issue_texts(w))


def test_setup_window_type_change_updates_model_table_and_detail(setup_win):
    w = setup_win
    cb = w.type_combos[0]
    cb.setCurrentIndex(cb.findData("mass-flow-inlet"))
    assert w.model.bc_type("inlet") == "mass-flow-inlet" and w.table.item(0, 4).text() == "ṁ = ? kg/s"
    assert "Kütle debisi girişi" in w.detail_box.title()
    set_edit(detail_edits(w)[0], "0")
    assert w.model.bc("inlet")["mass_flow"] == 0.0 and w.status.text().startswith("Hata yok")
    cb.setCurrentIndex(cb.findData(None))                                        # tipi kaldır
    assert w.model.bc_type("inlet") is None and "tanımsız" in w.table.item(0, 4).text()
    assert any("belirlenemedi" in t for t in issue_texts(w))
    # tablo renklendirmesi: hatalı yama arka planı
    assert w.table.item(0, 0).background().color().name() == "#fde0cc"


def test_setup_window_energy_gate_enables_thermal_fields(setup_win):
    w = setup_win
    w.table.selectRow(2)                                                          # walls
    QApplication.processEvents()
    assert w.current_patch() == "walls"
    th = [c for c in w.detail_box.findChildren(QComboBox)][0]
    assert not th.isEnabled()                                                    # enerji kapalı
    energy_cb = w.tabs.widget(1).findChildren(QCheckBox)[1]
    energy_cb.setChecked(True)
    assert w.model.get("physics.energy") is True and th.isEnabled()
    th.setCurrentIndex(th.findData("temperature"))
    assert w.model.bc("walls")["thermal"] == "temperature"
    assert any("duvar sıcaklığı tanımlı değil" in t for t in issue_texts(w))
    set_edit(next(e for e in detail_edits(w) if e.placeholderText() == "zorunlu"), "350")
    assert w.model.bc("walls")["wall_temperature"] == 350.0
    assert not any("duvar sıcaklığı" in t for t in issue_texts(w))
    energy_cb.setChecked(False)
    assert any("enerji denklemi kapalı" in t for t in issue_texts(w))            # uyarı: ısıl koşul yok sayılır
    assert w.status.text().count("uyarı") == 1


def test_setup_window_global_fields_and_preset(setup_win):
    w = setup_win
    w.tabs.setCurrentIndex(1)
    rho = next(e for e in w.tabs.widget(1).findChildren(QLineEdit) if e.text() == "2")
    set_edit(rho, "0")
    assert any("Yoğunluk ρ: sıfırdan büyük" in t for t in issue_texts(w))
    w.preset.setCurrentIndex(w.preset.findData("air20"))
    w._preset_chosen(0)
    assert w.model.get("fluid.rho") == 1.204 and w.model.fluid_preset() == "air20"
    assert not any("Yoğunluk" in t for t in issue_texts(w))
    assert w.preset.currentData() == "air20"
    w.tabs.setCurrentIndex(3)
    it = next(e for e in w.tabs.widget(3).findChildren(QLineEdit) if e.text() == "500")
    set_edit(it, "0")
    assert any("Azami iterasyon" in t for t in issue_texts(w))


def test_setup_window_issue_double_click_navigates(setup_win):
    w = setup_win
    w.tabs.setCurrentIndex(2)
    w._goto_issue(w.issues.item(0))                                              # [inlet] hata -> sınır sekmesi + satır
    assert w.tabs.currentIndex() == 0 and w.current_patch() == "inlet"
    w.table.selectRow(1)
    w.model.set("fluid.rho", 0.0)
    w._refresh()
    gl = next(i for i in range(w.issues.count()) if "Yoğunluk" in w.issues.item(i).text())
    w._goto_issue(w.issues.item(gl))
    assert w.tabs.currentIndex() == US.TAB_OF["fluid"]


def test_setup_window_save_writes_collectable_file_and_clears_dirty(setup_win, setup_files, monkeypatch):
    w = setup_win
    _pf, _cf, sv = setup_files
    set_edit(detail_edits(w)[0], "0,5")
    assert w.model.dirty
    assert w.save(ask=False) is True and w.saved_once
    assert not w.model.dirty and not w.windowTitle().endswith(" *")
    d = json.loads(sv.read_text(encoding="utf-8"))
    assert d["format"] == M.SAVE_FORMAT and d["case"] == w.model.to_case() and d["case"]["boundaries"]["inlet"]["velocity_magnitude"] == 0.5
    assert [p.name for p in sv.parent.iterdir()] == ["edit_save.json"]
    # İP-F4: bu eski özel pencere artık Kurulum motoruna bağlı değil (Kurulum FoamStudio kopyasını açar); motor yalnız
    # FoamStudio kaydını ("oscar-case-model/1") alır, eski "oscar-private-setup/1" kaydını almaz
    from test_oscar_private_setup_model import mesh_cell_for, setup_ctx
    from workbench.engines.setup_oscar_private import OscarPrivateSetupEngine
    ctx = setup_ctx(sv.parent.parent, mesh_cell_for(sv.parent.parent))
    eng = OscarPrivateSetupEngine()
    monkeypatch.setattr(eng, "save_path", lambda c: sv)
    assert eng.collect_edit(ctx) is None


def test_setup_window_save_with_errors_asks_and_respects_no(setup_win, setup_files, monkeypatch):
    w = setup_win
    _pf, _cf, sv = setup_files
    asked = []

    class FakeMB:
        Yes, No, Save, Discard, Cancel = QMessageBox.Yes, QMessageBox.No, QMessageBox.Save, QMessageBox.Discard, QMessageBox.Cancel
        answer = QMessageBox.No

        @staticmethod
        def question(*a, **k):
            asked.append(a[2]); return FakeMB.answer

        @staticmethod
        def warning(*a, **k):
            asked.append(a[2])
    monkeypatch.setattr(US, "QMessageBox", FakeMB)
    assert w.model.errors() and w.save() is False and not sv.exists()            # hata var, kullanıcı Hayır dedi
    assert "1 hata var" in asked[-1] and "hız tanımlı değil" in asked[-1]
    FakeMB.answer = QMessageBox.Yes
    assert w.save() is True and sv.is_file()                                     # Evet: hatalı da kaydedilir
    w2 = US.SetupWindow(M.SetupModel(std_patches()), None)                        # kayıt dosyası yok
    assert w2.save() is False and "--save-to" in asked[-1]
    w2.close()


@pytest.mark.parametrize("answer,closes,saved", [("Discard", True, False), ("Cancel", False, False), ("Save", True, True)])
def test_setup_window_close_with_dirty_model(app, setup_files, monkeypatch, answer, closes, saved):
    pf, cf, sv = setup_files
    w = US.build_window(str(pf), str(cf), str(sv))
    w.show()
    set_edit(detail_edits(w)[0], "2")
    prompts = []

    class FakeMB:
        Yes, No, Save, Discard, Cancel = QMessageBox.Yes, QMessageBox.No, QMessageBox.Save, QMessageBox.Discard, QMessageBox.Cancel

        @staticmethod
        def question(*a, **k):
            prompts.append(a[2])
            return getattr(QMessageBox, answer) if "Kaydedilmemiş" in a[2] else QMessageBox.Yes

        @staticmethod
        def warning(*a, **k):
            pass
    monkeypatch.setattr(US, "QMessageBox", FakeMB)
    assert w.close() is closes
    assert any("Kaydedilmemiş değişiklikler var" in p for p in prompts)
    assert sv.is_file() is saved
    if not closes:
        w._closing_ok = True
        w.close()
    w.deleteLater()


def test_setup_window_clean_close_does_not_prompt(app, setup_files, monkeypatch):
    pf, cf, sv = setup_files
    w = US.build_window(str(pf), str(cf), str(sv))
    monkeypatch.setattr(US, "QMessageBox", type("X", (), {"question": staticmethod(lambda *a, **k: pytest.fail("sormamalı"))}))
    assert w.close() is True
    w.deleteLater()


def test_setup_window_save_and_close_button(app, setup_files, monkeypatch):
    pf, cf, sv = setup_files
    w = US.build_window(str(pf), str(cf), str(sv))
    w.show()
    set_edit(detail_edits(w)[0], "1")
    w.btn_save_close.click()                                                      # hata yok -> sormadan kaydeder ve kapanır
    assert sv.is_file() and not w.isVisible()
    w.deleteLater()


def test_setup_window_load_model_from_foam_case_and_roundtrip_through_case_file(app, tmp_path):
    if not CATAL_BOUNDARY.is_file():
        pytest.skip("çatal örneği yok")
    pm = tmp_path / "foam" / "constant" / "polyMesh"
    pm.mkdir(parents=True)
    (pm / "boundary").write_text(CATAL_BOUNDARY.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    cf = tmp_path / "case.json"
    cf.write_text(json.dumps({"format": M.SAVE_FORMAT, "case": {"boundaries": {"inlet": {"velocity_magnitude": 12.5}}}}),
                  encoding="utf-8")
    m = US.load_model(None, str(cf), str(tmp_path / "foam"))
    assert [p.name for p in m.patches] == ["inlet", "outlet_ana", "outlet_kat2", "duvar", "walls"]
    assert m.bc_type("outlet_kat2") == "pressure-outlet" and m.errors() == []
    w = US.SetupWindow(m, tmp_path / "s.json")
    assert w.table.rowCount() == 5 and w.status.text() == "Hata yok"
    assert [w.type_combos[r].currentData() for r in range(5)] == ["velocity-inlet", "pressure-outlet", "pressure-outlet", "wall", "wall"]
    w._closing_ok = True
    w.close()
    w.deleteLater()


def test_setup_main_requires_patches_argument(capsys):
    with pytest.raises(SystemExit) as e:
        US.main([])
    assert e.value.code == 2 and "--patches ya da --foam-case gerekli" in capsys.readouterr().err


def test_setup_window_screenshot_has_content(setup_win, tmp_path):
    img = setup_win.grab()
    assert img.width() > 800 and img.height() > 500 and img.save(str(tmp_path / "kurulum.png"), "PNG")
    assert (tmp_path / "kurulum.png").stat().st_size > 5000


# =============================================================================================== Sonuç penceresi
@pytest.fixture
def make_win(app):
    made = []

    def mk(path, **kw):
        w = UR.ResultsWindow(str(path), **kw)
        w.show()
        pump(app)
        made.append(w)
        return w
    yield mk
    for w in made:
        w.close()
        w.deleteLater()
    pump(app)


def find_row(tbl, label: str) -> int:
    """Etiketi `label` olan ve DEĞERİ dolu ilk satır (bölüm başlık satırlarının değeri boştur)."""
    return next(r for r in range(tbl.rowCount()) if tbl.item(r, 0) is not None and tbl.item(r, 0).text() == label
                and tbl.item(r, 1).text() != "")


def test_results_window_tabs_and_overview_values_match_summary(runs, make_win):
    w = make_win(runs["heat"])
    s = raw(runs["heat"])
    assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == ["Özet", "Kalıntılar", "3B Görünüm", "Günlük"]
    assert w.windowTitle() == "OSCAR Private Sonuçları — heat"
    r = find_row(w.tbl_over, "Hücre")
    assert w.tbl_over.item(r, 1).text() == str(s["mesh"]["cells"]) and w.tbl_over.item(r, 1).data(Qt.UserRole) == s["mesh"]["cells"]
    r = find_row(w.tbl_over, "Basınç düşüşü")
    it = w.tbl_over.item(r, 1)
    assert it.text() == f"{s['global']['pressure_drop']:.6g} Pa" and it.data(Qt.UserRole) == s["global"]["pressure_drop"]
    assert it.toolTip() == f"global.pressure_drop = {s['global']['pressure_drop']!r}"          # ipucu tam değer
    r = find_row(w.tbl_over, "Durum")
    assert w.tbl_over.item(r, 1).text() == "Yakınsadı"
    for key, val in s["residuals"].items():
        r = find_row(w.tbl_over, key)
        assert w.tbl_over.item(r, 1).data(Qt.UserRole) == val
    # bölüm başlık satırları kalın ve boş değerli
    sec = [w.tbl_over.item(r, 0).text() for r in range(w.tbl_over.rowCount()) if w.tbl_over.item(r, 1).text() == ""]
    assert sec == ["Durum", "Ağ", "Global büyüklükler", "Son kalıntılar"]
    assert w.lbl_notice.isHidden()                                                            # temiz koşu: uyarı yok


def test_results_window_patch_table_matches_summary_exactly(runs, make_win):
    w = make_win(runs["heat"])
    s = raw(runs["heat"])
    pt = D.patch_table(s)
    t = w.tbl_patch
    assert t.rowCount() == len(s["patches"]) == 4 and t.columnCount() == len(pt.columns)
    assert [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())] == [pt.header(c) for c in range(t.columnCount())]
    for r, p in enumerate(s["patches"]):
        for c, (key, _t, _u) in enumerate(pt.columns):
            it = t.item(r, c)
            assert it.data(Qt.UserRole) == p.get(key), (r, key)
            assert it.text() == pt.text(r, c)
            if key not in ("name", "type"):
                assert it.textAlignment() & Qt.AlignRight
    assert t.item(0, 0).text() == "inlet" and t.item(2, 1).text() == "wall/temperature"
    col = [c[0] for c in pt.columns].index("heat_rate")
    assert float(t.item(2, col).toolTip().split(" = ")[1]) == s["patches"][2]["heat_rate"]    # ipucu kayıpsız


@pytest.mark.parametrize("name,level_tag,frag", [("maxit", "Uyarı", "3 iterasyonda yakınsamadı"),
                                                 ("stopped", "Bilgi", "kullanıcı isteğiyle 1. iterasyonda durduruldu"),
                                                 ("error", "Hata", "Çözüm hata ile bitti")])
def test_results_window_notice_banner_per_status(runs, make_win, name, level_tag, frag):
    w = make_win(runs[name])
    assert not w.lbl_notice.isHidden()
    txt = w.lbl_notice.text()
    assert f"<b>{level_tag}:</b>" in txt and frag in txt


def test_results_window_error_run_shows_message_and_empty_patch_table(runs, make_win):
    w = make_win(runs["error"])
    s = raw(runs["error"])
    assert w.tbl_patch.rowCount() == 0
    r = find_row(w.tbl_over, "İleti")
    assert w.tbl_over.item(r, 1).text() == s["message"]
    assert w.tbl_over.item(find_row(w.tbl_over, "Durum"), 1).text() == "Hata"
    assert w.act_pv.isEnabled() is False                                                      # VTK yok: ParaView düğmesi pasif


def test_results_window_missing_dir_shows_error_notice(make_win, tmp_path):
    w = make_win(tmp_path / "yok")
    assert w.data is None and not w.lbl_notice.isHidden() and "Sonuç dosyası bulunamadı" in w.lbl_notice.text()
    assert w.tbl_over.rowCount() == 0 and w.tbl_patch.rowCount() == 0 and w.windowTitle() == "OSCAR Private Sonuçları"
    assert w.save_report(str(tmp_path / "x.png")) is None


def test_results_window_reload_picks_up_changed_summary(runs, make_win, tmp_path):
    import shutil
    dst = tmp_path / "kopya"
    shutil.copytree(runs["iso"], dst)
    w = make_win(dst)
    assert w.lbl_notice.isHidden()
    s = raw(dst)
    s["status"], s["converged"] = "max_iterations", False
    s["global"]["mass_imbalance_rel"] = 0.05
    (dst / "summary.json").write_text(json.dumps(s), encoding="utf-8")
    w.reload()
    assert not w.lbl_notice.isHidden() and "Kütle dengesi bozuk" in w.lbl_notice.text() and "yakınsamadı" in w.lbl_notice.text()
    assert w.tbl_over.item(find_row(w.tbl_over, "Yakınsadı mı"), 1).text() == "Hayır"
    assert w.tbl_over.item(find_row(w.tbl_over, "Kütle dengesizliği (bağıl)"), 1).data(Qt.UserRole) == 0.05
    (dst / "summary.json").write_text("{bozuk", encoding="utf-8")
    w.reload()
    assert "summary.json okunamadı" in w.lbl_notice.text() and w.tbl_over.rowCount() == 0


def test_results_window_banner_limits_to_four_lines(make_win, tmp_path):
    (tmp_path / "summary.json").write_text(json.dumps({"schema": "oscar-private-result/1", "status": "max_iterations", "iterations": 9,
                                                       "warnings": [f"w{i}" for i in range(6)]}), encoding="utf-8")
    w = make_win(tmp_path)
    assert w.lbl_notice.text().count("<div") == 5 and "... ve 3 ileti daha" in w.lbl_notice.text()


def test_results_window_log_tab(runs, make_win, tmp_path):
    log = runs["heat"].parent / "log.oscar_private"
    w = make_win(runs["heat"], log_path=str(log))
    assert "OSCAR Private" in w.txt_log.toPlainText() and "Iter" in w.txt_log.toPlainText()
    w2 = make_win(runs["heat"])                                                               # günlük verilmedi
    assert w2.txt_log.toPlainText() == "(günlük dosyası bulunamadı)"


def test_results_window_residual_widget_and_png_report(runs, make_win, tmp_path):
    pytest.importorskip("matplotlib")
    w = make_win(runs["heat"])
    assert w.residual_widget.objectName() == "residualPlot" and type(w.residual_widget).__name__ == "_MplResiduals"
    ax = w.residual_widget.ax
    assert ax.get_yscale() == "log" and {l.get_label() for l in ax.get_lines()} == {"Ux", "Uy", "p", "cont", "T"}
    ls = D.log_series(w.data.residuals)                                                        # log ölçek: ≤0 noktalar çizilmez
    assert all(list(l.get_xdata()) == ls[l.get_label()][0] and list(l.get_ydata()) == ls[l.get_label()][1] for l in ax.get_lines())
    out = w.save_report(str(tmp_path / "rapor.png"))
    data = Path(out).read_bytes()
    assert Path(out) == tmp_path / "rapor.png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 30_000
    assert "Rapor kaydedildi" in w.statusBar().currentMessage()
    # pencere görüntüsü de alınabilir
    assert w.grab().save(str(tmp_path / "pencere.png"), "PNG") and (tmp_path / "pencere.png").stat().st_size > 5000


def test_results_window_report_falls_back_to_window_grab_without_matplotlib(runs, make_win, tmp_path, monkeypatch):
    w = make_win(runs["iso"])

    def boom(*a, **k):
        raise D.ReportUnavailable("matplotlib yok")
    monkeypatch.setattr(D, "save_report_png", boom)
    out = w.save_report(str(tmp_path / "grab.png"))
    assert out == tmp_path / "grab.png" and out.read_bytes()[:4] == b"\x89PNG"


def test_results_window_tab_switch_and_3d_fallback_or_viewer(runs, make_win):
    w = make_win(runs["heat"])
    w.tabs.setCurrentIndex(UR.TAB_3D)
    QApplication.processEvents()
    assert w.viewer is not None and w.viewer._built
    # pyvista/GL yoksa yedek metin, varsa etkileşimci: ikisinde de çökmeden kurulur
    assert getattr(w.viewer, "fallback_text", None) or w.viewer.plotter is not None
    w.reload()                                                                                 # yenileme 3B'yi baştan kurar
    assert w.viewer is not None
    w.tabs.setCurrentIndex(UR.TAB_LOG)
    assert w.tabs.currentIndex() == UR.TAB_LOG


def test_results_window_error_run_3d_tab_has_no_vtk_message(runs, make_win):
    w = make_win(runs["error"])
    w.tabs.setCurrentIndex(UR.TAB_3D)
    assert "VTK çıktısı yok" in w.viewer.fallback_text


# --- CLI
def test_results_cli_report_png_without_qt_window(runs, tmp_path, capsys):
    pytest.importorskip("matplotlib")
    out = tmp_path / "cli.png"
    assert UR.main(["--results", str(runs["heat"]), "--report-png", str(out), "--title", "CLI Başlık"]) == 0
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and str(out) in capsys.readouterr().out
    assert UR.main(["--results", str(tmp_path / "yok"), "--report-png", str(tmp_path / "n.png")]) == 1
    assert "HATA:" in capsys.readouterr().err and not (tmp_path / "n.png").exists()


def test_results_cli_grab_and_tab_args(runs, tmp_path, app):
    ap = UR.build_parser()
    a = ap.parse_args(["--results", "x", "--tab", "1", "--grab", "g.png"])
    assert (a.tab, a.grab, a.results, a.report_png) == (1, "g.png", "x", "")
    out = tmp_path / "g.png"
    assert UR.main(["--results", str(runs["iso"]), "--tab", "1", "--grab", str(out)]) == 0
    assert out.read_bytes()[:4] == b"\x89PNG" and out.stat().st_size > 5000


def test_results_module_runs_as_subprocess_and_writes_report(runs, tmp_path):
    """`python -m workbench.ui.oscar_private_results --report-png` (Workbench'in başlattığı komut biçimi)."""
    pytest.importorskip("matplotlib")
    out = tmp_path / "sub.png"
    env = dict(os.environ, PYTHONPATH=str(REPO), QT_QPA_PLATFORM="offscreen", QT_API="pyside6", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "workbench.ui.oscar_private_results", "--results", str(runs["maxit"]),
                        "--report-png", str(out)], capture_output=True, text=True, timeout=120, env=env, cwd=str(tmp_path))
    assert r.returncode == 0, r.stderr[-500:]
    assert out.read_bytes()[:4] == b"\x89PNG"


def test_setup_module_runs_as_subprocess_with_bad_args(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(REPO), QT_QPA_PLATFORM="offscreen", QT_API="pyside6", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "workbench.ui.oscar_private_setup"], capture_output=True, text=True, timeout=120,
                       env=env, cwd=str(tmp_path))
    assert r.returncode == 2 and "--patches ya da --foam-case gerekli" in r.stderr
