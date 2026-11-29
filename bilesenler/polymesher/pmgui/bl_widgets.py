"""Volume-job widgets driven by pmgui.bl_log: the pipeline stage list (StageList) and the boundary-layer / quality
result summary (BLSummary). Colours come from the theme style sheet (object names #statusOk, #statusWarn,
#statusBad, #statusInfo, #statusRun, #warnCell) and the state is always shown by icon + text, never by colour alone."""
import os

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from . import bl_log, icons
from .theme import TOKENS

_ICON = {bl_log.WAITING: "waiting", bl_log.RUNNING: "running", bl_log.DONE: "done", bl_log.SKIPPED: "skipped",
         bl_log.FAILED: "failed", bl_log.CANCELLED: "stale"}
_STYLE = {bl_log.WAITING: "statusInfo", bl_log.RUNNING: "statusRun", bl_log.DONE: "statusOk",
          bl_log.SKIPPED: "statusInfo", bl_log.FAILED: "statusBad", bl_log.CANCELLED: "statusWarn"}


def _restyle(w, name):
    if w.objectName() != name:
        w.setObjectName(name)
        w.style().unpolish(w)
        w.style().polish(w)


class StageList(QtWidgets.QFrame):
    """Compact list of the backend pipeline stages: icon, Turkish stage name, state (+ duration / reason)."""

    def __init__(self, sizes, parent=None):
        super().__init__(parent)
        self.setObjectName("stageList")
        self.sz = sizes
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.lbl_head = QtWidgets.QLabel("Aşamalar")
        self.lbl_head.setObjectName("sectionTitle")
        v.addWidget(self.lbl_head)
        self.grid_w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(self.grid_w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(1)
        g.setColumnStretch(1, 1)
        self.rows = {}
        for r, (name, title) in enumerate(bl_log.STAGES):
            self._add_row(g, r, name, title)
        v.addWidget(self.grid_w)
        self.lbl_note = QtWidgets.QLabel("")
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setObjectName("statusInfo")
        self.lbl_note.setVisible(False)
        v.addWidget(self.lbl_note)
        self.reset()

    def _add_row(self, g, r, name, title):
        ic = QtWidgets.QLabel()
        ic.setFixedSize(self.sz.icon, self.sz.icon)
        nm = QtWidgets.QLabel(title)
        st = QtWidgets.QLabel("")
        st.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        tip = f"{name}: {bl_log.STAGE_HELP.get(name, '')}"
        for w in (ic, nm, st):
            w.setToolTip(tip)
        g.addWidget(ic, r, 0)
        g.addWidget(nm, r, 1)
        g.addWidget(st, r, 2)
        self.rows[name] = (ic, nm, st, tip)

    def reset(self, active=False):
        """All stages 'bekliyor'. active: a job is starting (the list is shown)."""
        for name in list(self.rows):
            self._set(name, bl_log.Stage(name))
        self.lbl_note.setVisible(False)
        self.grid_w.setVisible(True)
        self.lbl_head.setText("Aşamalar" + (" (çalışıyor)" if active else ""))

    def _set(self, name, st):
        if name not in self.rows:  # stage unknown to this GUI: appended row
            g = self.grid_w.layout()
            self._add_row(g, g.rowCount(), name, st.title)
        ic, nm, lab, tip = self.rows[name]
        ic.setPixmap(icons.pixmap(_ICON[st.state], self.sz.icon))
        lab.setText(st.state_text())
        _restyle(lab, _STYLE[st.state])
        f = nm.font()
        f.setBold(st.state == bl_log.RUNNING)
        nm.setFont(f)
        info = " ".join(f"{k}={v}" for k, v in st.info.items())
        t = tip + (f"\n{info}" if info else "") + (f"\n{st.reason}" if st.reason else "")
        for w in (ic, nm, lab):
            w.setToolTip(t)
        nm.setAccessibleName(f"{st.title}: {st.state_text()}")

    def update_from(self, log, finished=False):
        """Show the stage states of a BLLog. finished: the job ended (a log without stage lines gets a note)."""
        for st in log.ordered_stages():
            self._set(st.name, st)
        notes = []
        if finished and not log.has_stages:
            notes.append("Arka uç aşama bilgisi vermedi (eski sürüm): ilerleme yalnız ilerleme çubuğunda görünür.")
        if getattr(log, "surface_reuse", None):
            notes.append(bl_log.surface_reuse_text(log.surface_reuse))
        if log.legacy_order():
            notes.append("Eski yöntem: sınır tabakası poly ağından SONRA eklendi (BL-önce sırası sağlanmaz).")
        fail = log.failed_stage() if finished else None
        if fail is not None and fail.reason:
            notes.append(f"Hata ({fail.title}): {fail.reason}")
        self.grid_w.setVisible(log.has_stages or not finished)
        self.lbl_note.setText("\n".join(notes))
        _restyle(self.lbl_note, "statusBad" if fail is not None else "statusInfo")
        self.lbl_note.setVisible(bool(notes))
        run = log.running_stage()
        if finished:
            fail = log.failed_stage()
            self.lbl_head.setText("Aşamalar" + (f" (hata: {fail.title})" if fail else ""))
        else:
            self.lbl_head.setText("Aşamalar" + (f" (çalışıyor: {run.title})" if run else " (çalışıyor)"))

    def states(self):
        """{stage name: shown state text} (tests / accessibility)."""
        return {n: r[2].text() for n, r in self.rows.items()}


class BLSummary(QtWidgets.QFrame):
    """Result of the last volume job: per-patch boundary-layer table from the [BL] final lines, tet and poly quality
    kept apart, warnings, and the record files."""

    def __init__(self, sizes, parent=None):
        super().__init__(parent)
        self.setObjectName("blSummary")
        self.sz = sizes
        self.open_path = lambda p: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(p))
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        self.lbl_head = QtWidgets.QLabel("Sınır tabakası sonucu")
        self.lbl_head.setObjectName("sectionTitle")
        v.addWidget(self.lbl_head)
        self.lbl_info = QtWidgets.QLabel("")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setObjectName("statusInfo")
        v.addWidget(self.lbl_info)
        # one column per patch, one row per quantity: fits the narrow task panel for the usual few wall patches
        self._metrics = bl_log.BL_COLUMNS[1:]
        self.tbl = QtWidgets.QTableWidget(len(self._metrics), 0)
        self.tbl.setObjectName("blTable")
        self.tbl.setAccessibleName("Sınır tabakası sonuç tablosu (sütun başına bir yama)")
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectColumns)
        self.tbl.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tbl.setWordWrap(False)
        for r, (_k, head, tip) in enumerate(self._metrics):
            it = QtWidgets.QTableWidgetItem(head)
            it.setToolTip(tip)
            self.tbl.setVerticalHeaderItem(r, it)
        v.addWidget(self.tbl)
        self.lbl_tetq = QtWidgets.QLabel("")
        self.lbl_polyq = QtWidgets.QLabel("")
        self.lbl_planar = QtWidgets.QLabel("")
        self.lbl_warn = QtWidgets.QLabel("")
        for w in (self.lbl_tetq, self.lbl_polyq, self.lbl_planar, self.lbl_warn):
            w.setWordWrap(True)
            w.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.addWidget(w)
        self.lbl_tetq.setToolTip("Çekirdek tet ağının kalitesi (tet → poly dönüşümünden önce). Poly kalitesiyle aynı "
                                 "ölçü değildir.")
        self.lbl_polyq.setToolTip("Nihai çokyüzlü (poly) ağın orthogonal quality değeri (BL hücreleri dahil).")
        self.lbl_planar.setToolTip("Yüz düzleştirme aşamasının sonucu: yüz eğriliği W = d / D_h (d: köşelerin ortalama düzleme "
                                   "uzaklıklarının yarı aralığı, D_h = 4A/P). Kalite ölçülerinden ayrı bir ölçüdür.")
        self.rec_box = QtWidgets.QWidget()
        self.rec_lay = QtWidgets.QGridLayout(self.rec_box)
        self.rec_lay.setContentsMargins(0, 0, 0, 0)
        self.rec_lay.setColumnStretch(0, 1)
        v.addWidget(self.rec_box)
        self.records = []
        self.clear()

    def clear(self):
        self.tbl.setColumnCount(0)
        self.tbl.setVisible(False)
        for w in (self.lbl_tetq, self.lbl_polyq, self.lbl_planar, self.lbl_warn):
            w.setText("")
            w.setVisible(False)
        self.lbl_info.setText("")
        self.lbl_info.setVisible(False)
        self._set_records([])
        self.setVisible(False)

    def _set_records(self, recs):
        while self.rec_lay.count():
            it = self.rec_lay.takeAt(0)
            wdg = it.widget()
            if wdg is not None:  # hide at once: deleteLater runs only after the next event-loop turn
                wdg.hide()
                wdg.deleteLater()
        self.records = list(recs)
        for r, (label, path) in enumerate(recs):
            lab = QtWidgets.QLabel(f"{label}: {os.path.basename(path)}")
            lab.setToolTip(path)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            exists = os.path.isfile(path)
            b_open = QtWidgets.QPushButton("Aç")
            b_open.setToolTip(f"Kayıt dosyasını varsayılan programla aç:\n{path}")
            b_open.setAccessibleName(f"{label} aç")
            b_dir = QtWidgets.QPushButton("Klasörü göster")
            b_dir.setToolTip(f"Kayıt dosyasının bulunduğu klasörü aç:\n{os.path.dirname(path)}")
            b_dir.setAccessibleName(f"{label} klasörünü göster")
            for b in (b_open, b_dir):
                b.setEnabled(exists)
                if not exists:
                    b.setToolTip(b.toolTip() + "\n\nKullanılamıyor: dosya bulunamadı.")
            b_open.clicked.connect(lambda _=False, p=path: self.open_path(p))
            b_dir.clicked.connect(lambda _=False, p=path: self.open_path(os.path.dirname(p)))
            self.rec_lay.addWidget(lab, r, 0)
            self.rec_lay.addWidget(b_open, r, 1)
            self.rec_lay.addWidget(b_dir, r, 2)
        self.rec_box.setVisible(bool(recs))

    def show_log(self, log, records=(), layers_requested=True, unit=""):
        """Fill from a finished BLLog. records: [(Turkish label, absolute path)] of the record files; unit: length
        unit of the geometry (d1 and T are in geometry units)."""
        for r, (key, head, _tip) in enumerate(self._metrics):
            self.tbl.verticalHeaderItem(r).setText(f"{head} ({unit})" if unit and key in ("d1", "T") else head)
        rows = bl_log.bl_rows(log)
        info = []
        if not rows:
            if log.stages["BL"].state == bl_log.SKIPPED or not layers_requested:
                info.append("Sınır tabakası yok (katman istenmedi veya duvar seçilmedi).")
            elif log.legacy_order():
                info.append("Eski yöntem: nihai katman ölçümü ([BL] final) üretilmez; tablo yok.")
            elif log.failed_stage() is not None:
                info.append("İş başarısız oldu; katman sonucu yok.")
            else:
                info.append("Günlükte katman sonucu bulunamadı.")
        self.lbl_info.setText(" ".join(info))
        self.lbl_info.setVisible(bool(info))
        self.tbl.setColumnCount(len(rows))
        c = TOKENS.colors
        for col, (cells, warn) in enumerate(rows):
            head = QtWidgets.QTableWidgetItem(cells[0])
            head.setToolTip(f"Yama: {cells[0]}")
            self.tbl.setHorizontalHeaderItem(col, head)
            for r, (key, _h, tip) in enumerate(self._metrics):
                txt = cells[r + 1]
                it = QtWidgets.QTableWidgetItem(("⚠ " + txt) if warn.get(key) else txt)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if warn.get(key):
                    it.setBackground(QtGui.QColor(c.warn_bg))
                    it.setForeground(QtGui.QColor(c.warn_fg))
                    it.setToolTip(f"{cells[0]}: {tip}\n\nUyarı: sıfır değil.")
                else:
                    it.setToolTip(f"{cells[0]}: {tip}")
                self.tbl.setItem(r, col, it)
        self.tbl.setVisible(bool(rows))
        if rows:
            self.tbl.resizeColumnsToContents()
            self.tbl.resizeRowsToContents()
            h = self.tbl.horizontalHeader().sizeHint().height() + 2 * self.tbl.frameWidth()
            h += sum(self.tbl.rowHeight(r) for r in range(self.tbl.rowCount()))
            h += self.tbl.horizontalScrollBar().sizeHint().height()
            self.tbl.setFixedHeight(h)
        for lab, qs, kind in ((self.lbl_tetq, log.tetq, "tet"), (self.lbl_polyq, log.polyq, "poly")):
            if qs:
                txt, warn = bl_log.quality_text(qs[-1], kind)
                lab.setText(("⚠ " if warn else "") + txt)
                _restyle(lab, "statusWarn" if warn else "")
            lab.setVisible(bool(qs))
        pl = getattr(log, "planar", [])
        if pl:
            txt, warn = bl_log.planar_text(pl[-1])
            self.lbl_planar.setText(("⚠ " if warn else "") + txt)
            _restyle(self.lbl_planar, "statusWarn" if warn else "")
        self.lbl_planar.setVisible(False)  # the compact PlanarSummary (pmgui.ayar_widgets) shows the planarity result
        warns = bl_log.summary_warnings(log)
        self.lbl_warn.setText("⚠ Uyarılar: " + "; ".join(warns) if warns else "")
        _restyle(self.lbl_warn, "statusWarn")
        self.lbl_warn.setVisible(bool(warns))
        self._set_records(records)
        self.setVisible(True)

    def rows_text(self):
        """Per patch [patch, value, ...] in bl_log.BL_COLUMNS order, as shown (tests)."""
        return [[self.tbl.horizontalHeaderItem(c).text()] + [self.tbl.item(r, c).text() for r in range(self.tbl.rowCount())]
                for c in range(self.tbl.columnCount())]
