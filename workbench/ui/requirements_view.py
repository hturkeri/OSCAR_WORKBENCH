"""İsterler düzenleyici sekmesi (çift tık İsterler hücresi) — docs/ISTERLER.md §5.

Tablo: Kimlik, Tanım, Nicelik (bağlı araçların ister kataloğundan açılır liste; serbest giriş de olur), Tür, Sınır,
Alt, Üst, Birim, Etkin, Kaynak, Gerekçe, Not | Durum, Değer, Pay (son güncellemeden, salt okunur, renkli).
Her düzenleme ``ProjectController.set_requirements`` ile tek geri al adımıdır (projenin undo yığını).
"""
from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from workbench.core import requirements as rq

from . import model
from .icons import action_icon, cell_type_icon

COLS = [("id", "Kimlik"), ("tanim", "Tanım"), ("nicelik", "Nicelik"), ("tur", "Tür"), ("sinir", "Sınır"),
        ("alt", "Alt"), ("ust", "Üst"), ("birim", "Birim"), ("etkin", "Etkin"), ("kaynak", "Kaynak"),
        ("gerekce", "Gerekçe"), ("not", "Not"), ("durum", "Durum"), ("value", "Değer"), ("margin", "Pay")]
COL = {k: i for i, (k, _t) in enumerate(COLS)}
READONLY = ("durum", "value", "margin")
STATUS_BG = {"✓": "#d7f0dc", "✗": "#fde0cc", "—": "#ececec", "devre dışı": "#f5f5f5"}
STATUS_FG = {"✓": "#1e7b34", "✗": "#b34700", "—": "#777777", "devre dışı": "#999999"}
NOT_MEASURED_BG = QColor("#eeeeee")


def _fmt(v) -> str:
    return "" if v is None else model.fmt_value(v)


class RequirementsView(QWidget):
    def __init__(self, controller, uid, parent=None):
        super().__init__(parent)
        self.setObjectName("requirementsView")
        self.controller = controller
        self.uid = uid
        cell = controller.project.cells[uid]
        self._cid = cell.cid
        self._loading = False
        self._recs: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.header = QLabel()
        f = QFont(self.header.font())
        f.setBold(True)
        self.header.setFont(f)
        self.header.setStyleSheet("padding:3px; background:#fbe9d6; border:1px solid #e0b98f; color:#5a2e08;")
        lay.addWidget(self.header)
        self.info = QLabel()
        self.info.setObjectName("reqInfo")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("padding:2px 4px; color:#333;")
        lay.addWidget(self.info)
        bar = QHBoxLayout()

        def btn(text, slot, name, icon=None, tip=""):
            b = QPushButton(text)
            b.setObjectName(name)
            if icon is not None:
                b.setIcon(icon)
            if tip:
                b.setToolTip(tip)
            b.clicked.connect(lambda _=False: slot())
            bar.addWidget(b)
            return b
        self.btn_add = btn("Satır Ekle", self.add_row, "reqAdd", tip="Yeni ister (sıradaki IST-nnn)")
        self.btn_del = btn("Sil", self.delete_rows, "reqDelete")
        self.btn_dup = btn("Çoğalt", self.duplicate_rows, "reqDuplicate")
        bar.addSpacing(10)
        self.btn_undo = btn("Geri Al", lambda: self.controller.undo(), "reqUndo", action_icon("undo"))
        self.btn_redo = btn("İleri Al", lambda: self.controller.redo(), "reqRedo", action_icon("redo"))
        bar.addSpacing(10)
        self.btn_import = btn("İçe Aktar…", lambda: self.import_file(), "reqImport",
                              tip="CSV" + (" ya da Excel (.xlsx)" if rq.has_openpyxl() else " (openpyxl yok: yalnız CSV)"))
        self.btn_export = btn("Dışa Aktar…", lambda: self.export_file(), "reqExport")
        bar.addSpacing(10)
        self.btn_report = btn("Uygunluk Raporu…", lambda: self.controller.requirements_report(self.uid), "reqReport")
        self.btn_update = btn("Güncelle", lambda: self.controller.update_cell(self.uid), "reqUpdate",
                              action_icon("update_project"), "İsterler hücresini ve bağlı araçları güncelle (durum)")
        bar.addStretch(1)
        lay.addLayout(bar)
        self.table = QTableWidget(0, len(COLS))
        self.table.setObjectName("reqTable")
        self.table.setHorizontalHeaderLabels([t for _k, t in COLS])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(False)
        hh = self.table.horizontalHeader()
        for i in range(len(COLS)):
            hh.setSectionResizeMode(i, QHeaderView.Interactive)
        for k, w in (("id", 64), ("tanim", 165), ("nicelik", 105), ("tur", 84), ("sinir", 54), ("alt", 54),
                     ("ust", 54), ("birim", 44), ("etkin", 40), ("kaynak", 150), ("gerekce", 120), ("not", 60),
                     ("durum", 52), ("value", 70), ("margin", 62)):
            self.table.setColumnWidth(COL[k], w)
        self.table.itemChanged.connect(self._item_changed)
        lay.addWidget(self.table, 1)
        controller.projectEvent.connect(self._event)
        controller.undoChanged.connect(self._update_buttons)
        self.reload()

    # ------------------------------------------------------------------ veri
    @property
    def cell(self):
        p = self.controller.project
        c = p.cells.get(self.uid)
        if c is None or c.cid != self._cid:
            for x in p.cells.values():
                if x.cid == self._cid:
                    self.uid = x.uid
                    return x
            return None
        return c

    def catalog(self) -> dict:
        c = self.cell
        return rq.catalog(c) if c is not None else {}

    def records(self) -> list[dict]:
        return copy.deepcopy(self._recs)

    def _event(self, ev, data):
        if ev in ("cell_changed", "parameters", "project_loaded", "renamed", "link_added", "link_removed",
                  "design_points") or (ev == "cell_state" and isinstance(data, dict) and data.get("cid") == self._cid):
            if ev == "cell_changed" and isinstance(data, dict) and data.get("cid") not in (None, self._cid):
                return
            self.reload()

    def _update_buttons(self):
        self.btn_undo.setEnabled(self.controller.can_undo())
        self.btn_redo.setEnabled(self.controller.can_redo())

    def reload(self):
        c = self.cell
        if c is None:
            return
        p = self.controller.project
        self._loading = True
        try:
            self.header.setText(f"İsterler ({c.uid}) — {p.owner_system(c).title}")
            self._recs = rq.effective_records(p, c)
            st = {r["id"]: r for r in ((c.outputs or {}).get("status") or {}).get("rows", [])}
            cat = rq.catalog(c)
            cons = rq.consumers(p, c)
            tools = ", ".join(f"{x.uid} {model.cell_label(x)}" for x in cons) or "yok (bir Swirler Tasarımı hücresine bağlayın)"
            msg = c.message or ""
            self.info.setText(f"Bağlı araçlar: <b>{tools}</b> · Katalog: {len(cat)} nicelik · "
                              f"Durum: {msg or 'güncellenmedi'}")
            self.table.setRowCount(0)
            for r in self._recs:
                self._add_table_row(r, st.get(r["id"]), cat)
        finally:
            self._loading = False
        self._update_buttons()

    def _add_table_row(self, r: dict, s: dict | None, cat: dict):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for k, _t in COLS:
            if k in ("nicelik", "tur"):
                continue
            if k == "etkin":
                it = QTableWidgetItem("")
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                it.setCheckState(Qt.Checked if r["etkin"] else Qt.Unchecked)
            elif k in READONLY:
                v = (s or {}).get(k)
                txt = (v or "") if k == "durum" else _fmt(v)
                if k == "durum" and not txt:
                    txt = "devre dışı" if not r["etkin"] else "—"
                it = QTableWidgetItem(txt)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if k == "durum":
                    it.setBackground(QColor(STATUS_BG.get(txt, "#ffffff")))
                    it.setForeground(QColor(STATUS_FG.get(txt, "#000000")))
                    it.setTextAlignment(Qt.AlignCenter)
                    bf = QFont(it.font())
                    bf.setBold(True)
                    bf.setPointSizeF(bf.pointSizeF() * 1.25 if bf.pointSizeF() > 0 else 11)
                    it.setFont(bf)
                    if s and s.get("cell"):
                        it.setToolTip(f"{s.get('cell')} · {s.get('dp')} · {s.get('tarih')}")
                else:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            else:
                v = r.get(k)
                it = QTableWidgetItem(_fmt(v) if k in ("sinir", "alt", "ust") else ("" if v is None else str(v)))
                if k in ("sinir", "alt", "ust"):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    active = (k == "sinir") == (r["tur"] != "aralik")
                    if not active:
                        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        it.setBackground(QColor("#f4f4f4"))
            self.table.setItem(row, COL[k], it)
        # nicelik: katalog açılır listesi (serbest giriş)
        cb = QComboBox()
        cb.setEditable(True)
        cb.setObjectName(f"reqNicelik_{row}")
        for q, e in cat.items():
            cb.addItem(q, q)
            cb.setItemData(cb.count() - 1, f"{q} — {e.get('label', '')}" + (f" [{e['unit']}]" if e.get("unit") else "")
                           + f" · araç: {rq.KIND_TEXT.get(e.get('kind'), '')}", Qt.ToolTipRole)
        i = cb.findData(r["nicelik"])
        if i >= 0:
            cb.setCurrentIndex(i)
            e = cat[r["nicelik"]]
            cb.setToolTip(f"{e.get('label', '')}" + (f" [{e['unit']}]" if e.get("unit") else ""))
        else:
            cb.setEditText(r["nicelik"])
        cb.lineEdit().setCursorPosition(0)
        if r["nicelik"] and r["nicelik"] not in cat:
            cb.setToolTip("Bu nicelik bağlı araçlarda ölçülmüyor (kayıt tutulur; gelecekteki araçlar için)")
            cb.setStyleSheet("QComboBox{background:#eeeeee; color:#666; font-style:italic}")
        else:
            e = cat.get(r["nicelik"]) or {}
            if e and not rq.supports(e, r["tur"]):
                cb.setToolTip(f"Araç bu niceliği '{rq.KIND_TEXT.get(e.get('kind'))}' olarak destekliyor; bu tür "
                              "Workbench'te denetlenir, araca verilmez")
                cb.setStyleSheet("QComboBox{background:#fff4e0}")
        cb.activated.connect(lambda _i, rr=row: self._nicelik_changed(rr))
        cb.lineEdit().editingFinished.connect(lambda rr=row: self._nicelik_changed(rr))
        self.table.setCellWidget(row, COL["nicelik"], cb)
        tb = QComboBox()
        tb.setObjectName(f"reqTur_{row}")
        for k in rq.KINDS:
            tb.addItem(rq.KIND_TEXT[k], k)
        tb.setCurrentIndex(rq.KINDS.index(r["tur"]))
        tb.activated.connect(lambda _i, rr=row: self._kind_changed(rr))
        self.table.setCellWidget(row, COL["tur"], tb)

    # ------------------------------------------------------------------ düzenleme
    def _commit(self, recs: list[dict]) -> bool:
        ok = bool(self.controller.set_requirements(self.uid, recs))
        if not ok:
            self.reload()
        return ok

    def set_field(self, row: int, field: str, value) -> bool:
        recs = self.records()
        if not (0 <= row < len(recs)):
            return False
        recs[row][field] = value
        return self._commit(recs)

    def _item_changed(self, it: QTableWidgetItem):
        if self._loading:
            return
        k = COLS[it.column()][0]
        if k in READONLY or k in ("nicelik", "tur"):
            return
        if k == "etkin":
            v = it.checkState() == Qt.Checked
        elif k in ("sinir", "alt", "ust"):
            v = rq._num(it.text())
            if v is None and it.text().strip():
                self.controller.statusMessage.emit(f"Sayı bekleniyor: {it.text()!r}")
                self.reload()
                return
        else:
            v = it.text().strip()
        self.set_field(it.row(), k, v)

    def _nicelik_changed(self, row: int):
        if self._loading:
            return
        cb = self.table.cellWidget(row, COL["nicelik"])
        if cb is None:
            return
        q = cb.currentText().split(" — ")[0].strip()
        recs = self.records()
        if not (0 <= row < len(recs)) or recs[row]["nicelik"] == q:
            return
        r = recs[row]
        r["nicelik"] = q
        e = self.catalog().get(q)
        if e is not None:                # katalogdan: tanım/birim/tür önerisi
            if not r.get("tanim"):
                r["tanim"] = e.get("label") or q
            r["birim"] = e.get("unit") or r.get("birim") or ""
            if r["tur"] != e.get("kind"):
                r["tur"] = e.get("kind")
        self._commit(recs)

    def _kind_changed(self, row: int):
        if self._loading:
            return
        tb = self.table.cellWidget(row, COL["tur"])
        recs = self.records()
        if tb is None or not (0 <= row < len(recs)):
            return
        k = tb.currentData()
        r = recs[row]
        if r["tur"] == k:
            return
        v = r.get("sinir")
        if k == "aralik":
            if r["tur"] == "min":
                r["alt"], r["ust"] = v, (abs(v) * 2 if v else 1.0)
            else:
                r["alt"], r["ust"] = 0.0, v
        elif r["tur"] == "aralik":
            r["sinir"] = r.get("ust") if k == "max" else r.get("alt")
        r["tur"] = k
        self._commit(recs)

    def selected_rows(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows and self.table.currentRow() >= 0:
            rows = [self.table.currentRow()]
        return rows

    def add_row(self, **fields) -> bool:
        recs = self.records()
        cat = self.catalog()
        used = {r["nicelik"] for r in recs}
        q = fields.pop("nicelik", None) or next((x for x in cat if x not in used), "")
        e = cat.get(q) or {}
        rec = {"id": rq.next_id(recs), "tanim": e.get("label") or "", "nicelik": q,
               "tur": e.get("kind") or "max", "birim": e.get("unit") or "", "etkin": True,
               "sinir": 0.0 if (e.get("kind") or "max") != "aralik" else None,
               "alt": 0.0 if e.get("kind") == "aralik" else None, "ust": 1.0 if e.get("kind") == "aralik" else None}
        rec.update(fields)
        recs.append(rq.normalize(rec))
        ok = self._commit(recs)
        if ok:
            self.table.selectRow(self.table.rowCount() - 1)
        return ok

    def delete_rows(self, rows: list[int] | None = None) -> bool:
        rows = self.selected_rows() if rows is None else rows
        if not rows:
            return False
        recs = [r for i, r in enumerate(self.records()) if i not in set(rows)]
        return self._commit(recs)

    def duplicate_rows(self, rows: list[int] | None = None) -> bool:
        rows = self.selected_rows() if rows is None else rows
        if not rows:
            return False
        recs = self.records()
        for i in rows:
            r = copy.deepcopy(recs[i])
            r["id"] = rq.next_id(recs)
            r["not"] = (r.get("not") or "") + (f" (kopya: {recs[i]['id']})")
            recs.append(r)
        return self._commit(recs)

    # ------------------------------------------------------------------ içe / dışa aktarım
    def _filters(self) -> str:
        return ("Excel (*.xlsx);;CSV (*.csv)" if rq.has_openpyxl() else "CSV (*.csv)")

    def export_file(self, path: str | None = None) -> Path | None:
        if path is None:
            start = str(self.controller.project.cell_dir(self._cid, "dp0") / f"isterler_{self.uid}.csv")
            path, _f = QFileDialog.getSaveFileName(self, "İsterleri dışa aktar", start, self._filters())
            if not path:
                return None
        p = Path(path)
        try:
            if p.suffix.lower() == ".xlsx":
                if not rq.has_openpyxl():
                    raise RuntimeError("openpyxl kurulu değil: yalnız CSV")
                out = rq.export_xlsx(self.records(), p)
            else:
                out = rq.export_csv(self.records(), p if p.suffix else p.with_suffix(".csv"))
        except Exception as exc:  # noqa: BLE001
            self.controller.statusMessage.emit(f"Dışa aktarılamadı: {exc}")
            return None
        self.controller.statusMessage.emit(f"İsterler dışa aktarıldı: {out}")
        return out

    def import_file(self, path: str | None = None, replace: bool = True) -> bool:
        if path is None:
            path, _f = QFileDialog.getOpenFileName(self, "İsterleri içe aktar", "", self._filters() +
                                                   ";;Tüm dosyalar (*)")
            if not path:
                return False
            if self.records() and QMessageBox.question(
                    self, "İsterler", "Mevcut isterler içe aktarılanlarla değiştirilsin mi?\n"
                                      "(Hayır: içe aktarılanlar sona eklenir)") != QMessageBox.Yes:
                replace = False
        p = Path(path)
        try:
            new = rq.import_xlsx(p) if p.suffix.lower() == ".xlsx" else rq.import_csv(p)
        except Exception as exc:  # noqa: BLE001
            self.controller.statusMessage.emit(f"İçe aktarılamadı: {exc}")
            return False
        recs = [] if replace else self.records()
        for r in new:
            if any(x["id"] == r["id"] for x in recs):
                r["id"] = rq.next_id(recs + new)
            recs.append(r)
        ok = self._commit(recs)
        if ok:
            self.controller.statusMessage.emit(f"{len(new)} ister içe aktarıldı: {p.name}")
        return ok


def tab_icon():
    return cell_type_icon("requirements")
