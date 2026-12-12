# KULLANIM DIŞI: OSCAR Private artık FoamStudio kopyasını (bilesenler/oscar_private/GUI) kullanır; bu modül yalnız geriye dönük uyumluluk/testler için durur.
"""OSCAR Private Kurulum düzenleyicisi — bağımsız PySide6 penceresi (İP-6).

    python -m workbench.ui.oscar_private_setup --patches <yamalar.json> [--case <case.json>] --save-to <kayit.json>
                                               [--foam-case <foamCase dizini>] [--title <başlık>]

* `--patches`: [{name, type(ipucu), foam_type, nFaces}] (ya da {"patches": [...]}); `--foam-case` verilirse yamalar
  `constant/polyMesh/boundary` dosyasından okunur.
* `--case`: başlangıç vaka sözlüğü (settings["case"]); yoksa varsayılanlar.
* Kaydedince `--save-to` dosyasına {"format":"oscar-private-setup/1","case":{...},"saved":...} atomik yazılır;
  Workbench'in `collect_edit` metodu bunu hücre ayarına (settings["case"]) alır.

Tüm kurallar `workbench.engines.oscar_private_setup_model` içindedir (Qt'siz test edilir); bu dosya yalnız görüntüler.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from workbench.engines import oscar_private_setup_model as M

TITLE = "OSCAR Private — Kurulum (sınır koşulları ve fizik)"
_LEVEL_TXT = {"error": "✗ ", "warning": "⚠ ", "info": "ℹ "}
_LEVEL_FG = {"error": "#b34700", "warning": "#8a6d00", "info": "#555555"}
_LEVEL_BG = {"error": "#fde0cc", "warning": "#fff4cc"}
_BAD = "background:#fde0cc;"
TAB_OF = {"physics": 1, "fluid": 1, "turbulence": 1, "initial": 2, "numerics": 2, "control": 3, "mesh": 3, "output": 3,
          "boundaries": 0}


class SetupWindow(QMainWindow):
    def __init__(self, model: M.SetupModel, save_to=None, title: str = TITLE):
        super().__init__()
        self.model = model
        self.save_to = Path(save_to) if save_to else None
        self._title = title
        self.saved_once = False
        self._gated: list = []           # (widget, Field): enerji/türbülans durumuna göre etkin/pasif
        self._building = False
        self.setWindowTitle(title)
        self.resize(1180, 760)
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self._build_boundaries_tab()
        self.tabs.addTab(self._global_page(("physics", "fluid", "turbulence")), "Fizik, akışkan, türbülans")
        self.tabs.addTab(self._global_page(("initial", "numerics")), "Başlangıç ve sayısal")
        self.tabs.addTab(self._global_page(("control",)), "Yakınsama ve çıktı")
        lay.addWidget(QLabel("Doğrulama (çift tık: ilgili alana git)"))
        self.issues = QListWidget()
        self.issues.setMaximumHeight(150)
        self.issues.itemActivated.connect(self._goto_issue)
        self.issues.itemDoubleClicked.connect(self._goto_issue)
        lay.addWidget(self.issues)
        bar = QHBoxLayout()
        self.status = QLabel("")
        bar.addWidget(self.status, 1)
        self.btn_save = QPushButton("Kaydet")
        self.btn_save_close = QPushButton("Kaydet ve kapat")
        self.btn_cancel = QPushButton("İptal")
        self.btn_save.clicked.connect(lambda: self.save())
        self.btn_save_close.clicked.connect(self._save_close)
        self.btn_cancel.clicked.connect(self.close)
        for b in (self.btn_save, self.btn_save_close, self.btn_cancel):
            bar.addWidget(b)
        lay.addLayout(bar)
        self._select_row(0)
        self._refresh()

    # ------------------------------------------------------------------ alan düzenleyicileri
    def _editor(self, f: M.Field, value, setter, rebuild_on_change: bool = False) -> QWidget:
        """Alan türüne göre düzenleyici + birim etiketi. `setter(değer_ya_da_metin)`."""
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        if f.kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(value))
            w.toggled.connect(lambda v: setter(bool(v)))
        elif f.kind == "choice":
            w = QComboBox()
            for val, lab in f.choices:
                w.addItem(lab, val)
            idx = w.findData(value)
            if idx < 0 and value is not None:
                w.addItem(str(value), value)
                idx = w.count() - 1
            w.setCurrentIndex(max(idx, 0))
            w.currentIndexChanged.connect(lambda _i, w=w: setter(w.currentData()))
        else:
            w = QLineEdit()
            w.setText(M.format_value(value) if not isinstance(value, bool) else "")
            ph = M.format_value(f.default)
            w.setPlaceholderText(f"{ph} (varsayılan)" if f.default is not None else ("zorunlu" if f.key in (
                "velocity_magnitude", "mass_flow", "velocity", "wall_temperature", "heat_flux") else "boş"))
            parse = {"int": M.parse_int, "vec3": M.parse_vec3}.get(f.kind, M.parse_number)

            def edited(text, w=w, parse=parse):
                _v, ok = parse(text)
                w.setStyleSheet("" if ok else _BAD)
                setter(text)
            w.setStyleSheet("" if parse(w.text())[1] else _BAD)
            w.textEdited.connect(edited)
        if f.tip:
            w.setToolTip(f.tip)
        h.addWidget(w, 1)
        if f.unit:
            u = QLabel(f.unit)
            u.setMinimumWidth(48)
            h.addWidget(u)
        box.main = w
        return box

    def _form_for(self, fields, getter, setter_for, gate=True) -> QFormLayout:
        form = QFormLayout()
        for f in fields:
            ed = self._editor(f, getter(f), setter_for(f))
            lab = QLabel(f.label)
            form.addRow(lab, ed)
            if gate and (f.needs_energy or f.key.startswith("turbulence.") or f.key in ("initial.k", "initial.omega",
                                                                                         "numerics.relax.turbulence",
                                                                                         "control.tolerance.turbulence")):
                self._gated.append((lab, ed, f))
        return form

    # ------------------------------------------------------------------ küresel sekmeler
    def _global_page(self, groups) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        for gid, gtitle, fields in M.GLOBAL_GROUPS:
            if gid not in groups:
                continue
            gb = QGroupBox(gtitle)
            gl = QVBoxLayout(gb)
            if gid == "fluid":
                row = QHBoxLayout()
                row.addWidget(QLabel("Hazır akışkan:"))
                self.preset = QComboBox()
                self.preset.addItem("Özel", None)
                for k, (t, _v) in M.FLUID_PRESETS.items():
                    self.preset.addItem(t, k)
                row.addWidget(self.preset, 1)
                gl.addLayout(row)
                self.preset.activated.connect(self._preset_chosen)
            fl = self._form_for(fields, lambda f: self.model.get(f.key) if f.kind != "bool" else self.model.get(f.key),
                                lambda f: (lambda val, f=f: self._set_global(f, val)))
            gl.addLayout(fl)
            v.addWidget(gb)
        v.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(page)
        return sc

    def _set_global(self, f: M.Field, val):
        if f.kind in ("bool", "choice"):
            self.model.set(f.key, val)
        else:
            self.model.set_text(f.key, val)
        if f.key.startswith("fluid."):
            self._sync_preset()
        self._refresh()

    def _preset_chosen(self, _i):
        k = self.preset.currentData()
        if k:
            self.model.apply_fluid_preset(k)
            self._rebuild_global_tabs()
            self._refresh()

    def _sync_preset(self):
        if not hasattr(self, "preset"):
            return
        k = self.model.fluid_preset()
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(max(self.preset.findData(k), 0))
        self.preset.blockSignals(False)

    def _rebuild_global_tabs(self):
        cur = self.tabs.currentIndex()
        for i in (3, 2, 1):
            self.tabs.removeTab(i)
        self._gated = [g for g in self._gated if g[2].key.startswith("boundaries")]
        self.tabs.addTab(self._global_page(("physics", "fluid", "turbulence")), "Fizik, akışkan, türbülans")
        self.tabs.addTab(self._global_page(("initial", "numerics")), "Başlangıç ve sayısal")
        self.tabs.addTab(self._global_page(("control",)), "Yakınsama ve çıktı")
        self.tabs.setCurrentIndex(cur)
        self._sync_preset()

    # ------------------------------------------------------------------ sınırlar sekmesi
    def _build_boundaries_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        n = len(self.model.patches)
        v.addWidget(QLabel(f"Ağdaki yamalar ({n}). Sınır tipi ağ yapısından/yama adından tahmin edilir; gerekirse değiştirin."))
        sp = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(n, 5)
        self.table.setHorizontalHeaderLabels(["Yama", "Yüz", "Ağ tipi", "Sınır tipi", "Özet"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        self.type_combos: list[QComboBox] = []
        for r, p in enumerate(self.model.patches):
            for c, txt in enumerate((p.name, str(p.n_faces or ""), p.foam_type)):
                it = QTableWidgetItem(txt)
                self.table.setItem(r, c, it)
            cb = QComboBox()
            cb.addItem("— seçiniz —", None)
            for t, lab in M.PATCH_TYPES:
                cb.addItem(lab, t)
            cur = self.model.bc_type(p.name)
            idx = cb.findData(cur)
            if idx < 0 and cur is not None:
                cb.addItem(str(cur), cur)
                idx = cb.count() - 1
            cb.setCurrentIndex(max(idx, 0))
            if p.foam_type == "empty":
                cb.setEnabled(False)
            cb.currentIndexChanged.connect(lambda _i, r=r, cb=cb: self._type_changed(r, cb.currentData()))
            self.table.setCellWidget(r, 3, cb)
            self.type_combos.append(cb)
            self.table.setItem(r, 4, QTableWidgetItem(""))
        self.table.itemSelectionChanged.connect(self._row_selected)
        sp.addWidget(self.table)
        self.detail_box = QGroupBox("Seçili yama")
        self.detail_lay = QVBoxLayout(self.detail_box)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.detail_box)
        sp.addWidget(sc)
        sc.setMinimumWidth(400)
        sp.setChildrenCollapsible(False)
        sp.setSizes([600, 520])
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 2)
        v.addWidget(sp, 1)
        self.tabs.addTab(page, "Sınır koşulları")

    def _select_row(self, r):
        if self.model.patches:
            self.table.blockSignals(True)
            self.table.selectRow(max(0, min(r, len(self.model.patches) - 1)))
            self.table.blockSignals(False)
        self._row_selected()

    def current_patch(self) -> str | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if rows and rows[0].row() < len(self.model.patches):
            return self.model.patches[rows[0].row()].name
        return None

    def _row_selected(self):
        self._build_detail(self.current_patch())

    def _type_changed(self, r, t):
        if self._building:
            return
        self.model.set_bc_type(self.model.patches[r].name, t)
        self._build_detail(self.current_patch())
        self._refresh()

    def _clear_detail(self):
        while self.detail_lay.count():
            it = self.detail_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif it.layout():
                self._drop_layout(it.layout())
        self._gated = [g for g in self._gated if not g[2].key.startswith("boundaries")]

    def _drop_layout(self, lay):
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif it.layout():
                self._drop_layout(it.layout())

    def _build_detail(self, name):
        self._clear_detail()
        if not name:
            self.detail_box.setTitle("Seçili yama")
            return
        m = self.model
        t = m.bc_type(name)
        self.detail_box.setTitle(f"{name} — {M.PATCH_TYPE_LABEL.get(t, 'tip seçilmedi')}")
        if t is None:
            self.detail_lay.addWidget(QLabel("Bu yama için sınır tipi seçin (tablodaki 'Sınır tipi' sütunu)."))
        if t == "velocity-inlet":
            cb = QComboBox()
            cb.addItem("Büyüklük (yüze dik, içeri)", "magnitude")
            cb.addItem("Vektör [x y z]", "vector")
            cb.setCurrentIndex(0 if m.vel_mode(name) == "magnitude" else 1)

            def mode_changed(_i, cb=cb, name=name):
                m.set_velocity_mode(name, cb.currentData())
                self._build_detail(name)
                self._refresh()
            cb.currentIndexChanged.connect(mode_changed)
            row = QFormLayout()
            row.addRow(QLabel("Hız tanımı"), cb)
            self.detail_lay.addLayout(row)
        fields = m.bc_fields(name)
        if fields:
            def getter(f, name=name):
                if f.kind in ("bool", "choice"):
                    return m.bc_value(name, f.key)
                return m.bc(name).get(f.key)

            def setter_for(f, name=name):
                def s(val, f=f):
                    if f.kind in ("bool", "choice"):
                        m.set_bc(name, f.key, val)
                    else:
                        m.set_bc_text(name, f.key, val)
                    if f.key == "thermal":
                        self._build_detail(name)
                    self._refresh()
                return s
            form = QFormLayout()
            for f in fields:
                ed = self._editor(f, getter(f), setter_for(f))
                lab = QLabel(f.label)
                form.addRow(lab, ed)
                if f.needs_energy:
                    self._gated.append((lab, ed, M.Field("boundaries." + f.key, f.label, needs_energy=True)))
            self.detail_lay.addLayout(form)
        elif t in ("symmetry", "empty"):
            self.detail_lay.addWidget(QLabel("Bu sınır tipinde değer girilmez."))
        self.detail_lay.addStretch(1)
        self._apply_gates()

    # ------------------------------------------------------------------ yenile / doğrula
    def _apply_gates(self):
        energy = bool(self.model.get("physics.energy"))
        model = str(self.model.get("physics.turbulence"))
        turb = model not in ("", "laminar", "None")
        for lab, ed, f in self._gated:
            on = True
            if f.needs_energy and not energy:
                on = False
            if f.key in ("turbulence.intensity", "turbulence.length_scale", "initial.k", "initial.omega",
                         "numerics.relax.turbulence", "control.tolerance.turbulence") and not turb:
                on = False
            if f.key == "turbulence.wall_treatment" and "k-epsilon" not in model:
                on = False
            lab.setEnabled(on)
            ed.setEnabled(on)

    def _refresh(self):
        m = self.model
        self._apply_gates()
        worst = m.issues_by_patch()
        for r, p in enumerate(m.patches):
            self.table.item(r, 4).setText(m.summary(p.name))
            bg = QBrush(QColor(_LEVEL_BG.get(worst.get(p.name, ""), "#ffffff")))
            for c in (0, 1, 2, 4):
                self.table.item(r, c).setBackground(bg)
        iss = m.validate()
        self.issues.clear()
        order = {"error": 0, "warning": 1, "info": 2}
        for i in sorted(iss, key=lambda i: order[i.level]):
            it = QListWidgetItem(_LEVEL_TXT[i.level] + i.text)
            it.setForeground(QBrush(QColor(_LEVEL_FG[i.level])))
            it.setData(Qt.UserRole, (i.scope, i.key))
            self.issues.addItem(it)
        ne = sum(1 for i in iss if i.level == "error")
        nw = sum(1 for i in iss if i.level == "warning")
        self.status.setText(("Hata yok" if not ne else f"{ne} hata") + (f", {nw} uyarı" if nw else "")
                            + ("  — kaydedilmemiş değişiklik var" if m.dirty else ""))
        self.setWindowTitle(self._title + (" *" if m.dirty else ""))

    def _goto_issue(self, item):
        scope, key = item.data(Qt.UserRole)
        if scope != "global":
            for r, p in enumerate(self.model.patches):
                if p.name == scope:
                    self.tabs.setCurrentIndex(0)
                    self.table.selectRow(r)
                    return
        self.tabs.setCurrentIndex(TAB_OF.get(str(key).split(".")[0], 0))

    # ------------------------------------------------------------------ kaydet / kapat
    def save(self, ask: bool = True) -> bool:
        if self.save_to is None:
            QMessageBox.warning(self, TITLE, "Kayıt dosyası (--save-to) verilmedi.")
            return False
        errs = self.model.errors()
        if errs and ask:
            r = QMessageBox.question(self, TITLE, f"{len(errs)} hata var (ör. {errs[0].text}).\nYine de kaydedilsin mi?\n"
                                     "(Güncelleme sırasında eksik koşullar yeniden denetlenir.)")
            if r != QMessageBox.Yes:
                return False
        M.write_save_file(self.save_to, self.model.to_case())
        self.model.mark_saved()
        self.saved_once = True
        self._refresh()
        return True

    def _save_close(self):
        if self.save():
            self._closing_ok = True
            self.close()

    def closeEvent(self, ev):
        if getattr(self, "_closing_ok", False) or not self.model.dirty:
            ev.accept()
            return
        r = QMessageBox.question(self, TITLE, "Kaydedilmemiş değişiklikler var. Kaydedilsin mi?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel or (r == QMessageBox.Save and not self.save()):
            ev.ignore()
        else:
            ev.accept()


# --------------------------------------------------------------------------------------------- giriş
def load_model(patches_file=None, case_file=None, foam_case=None) -> M.SetupModel:
    patches = []
    if foam_case:
        from workbench.engines.foamtools import read_boundary
        patches = [M.Patch(p["name"], "", p["foam_type"], p["nFaces"]) for p in read_boundary(foam_case)]
    elif patches_file:
        patches = M.load_patches(M.read_json_file(patches_file))
    return M.SetupModel(patches, M.case_from_file(case_file))


def build_window(patches_file=None, case_file=None, save_to=None, foam_case=None, title: str = TITLE) -> SetupWindow:
    return SetupWindow(load_model(patches_file, case_file, foam_case), save_to, title)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="oscar_private_setup", description="OSCAR Private Kurulum düzenleyicisi")
    ap.add_argument("--patches", help="yama listesi JSON")
    ap.add_argument("--foam-case", help="foamCase dizini (yamalar polyMesh/boundary'den)")
    ap.add_argument("--case", help="başlangıç vaka JSON (settings['case'])")
    ap.add_argument("--save-to", help="kaydedilecek JSON (collect_edit okur)")
    ap.add_argument("--title", default=TITLE)
    a = ap.parse_args(argv)
    if not (a.patches or a.foam_case):
        ap.error("--patches ya da --foam-case gerekli")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    w = build_window(a.patches, a.case, a.save_to, a.foam_case, a.title)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
