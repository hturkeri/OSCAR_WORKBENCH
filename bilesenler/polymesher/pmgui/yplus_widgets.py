"""Window "y+ hesabı ve denetimi" of the layer panel (computation: pmgui.yplus)."""
import os

from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt

from . import yplus

_STYLE = {"resolved": "statusOk", "sublayer": "statusOk", "buffer": "statusWarn", "log": "statusWarn"}
_STATE = {"resolved": "✓ çözümlü", "sublayer": "✓ kabul edilebilir", "buffer": "⚠ ara bölge", "log": "⚠ duvar fonksiyonu"}


class _Worker(QtCore.QThread):
    finished_ok = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, case, target, parent=None):
        super().__init__(parent)
        self.args = (case, target)

    def run(self):
        try:
            self.finished_ok.emit(yplus.check_case(self.args[0], target=self.args[1]))
        except (ValueError, OSError, MemoryError) as e:
            self.failed.emit(str(e))


class YPlusDialog(QtWidgets.QDialog):
    apply = QtCore.pyqtSignal(float, int)  # h1 [m], layer count (0: leave)

    def __init__(self, case="", growth=1.2, parent=None):
        super().__init__(parent)
        self.setWindowTitle("y+ hesabı ve denetimi")
        self.result = self.report = self._worker = None
        v = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Hedef y+"))
        self.sp_target = self._num(1.0, 0.01, 300, 2, "Hedef y+", "EWT duvarı çözümlemek için y+ ≈ 1 ister; 5'e kadar ilk "
                                   "hücre viskoz alt tabakada kalır.")
        top.addWidget(self.sp_target)
        top.addStretch(1)
        v.addLayout(top)
        tabs = self.tabs = QtWidgets.QTabWidget()
        v.addWidget(tabs, 1)

        # --- before meshing
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)
        self.cb_kind = QtWidgets.QComboBox()
        self.cb_kind.addItem("kanal / boru (iç akış)", "duct")
        self.cb_kind.addItem("düz plaka / kanat (dış akış)", "plate")
        self.cb_kind.setAccessibleName("Akış türü")
        self.sp_u = self._num(50, 1e-3, 1e4, 3, "Hız", "Duvar yakınındaki serbest akış hızı; en hızlı duvarı esas alın.", " m/s")
        self.sp_l = self._num(20, 1e-3, 1e7, 3, "Boy", "Kanalda hidrolik çap, plakada hücum kenarından uzaklık.", " mm")
        self.sp_t = self._num(300, 50, 4000, 1, "Sıcaklık", "Duvar yakınındaki gaz sıcaklığı.", " K")
        self.sp_p = self._num(101325, 1, 1e9, 0, "Basınç", "Mutlak basınç.", " Pa")
        self.sp_g = self._num(growth, 1.0, 2.0, 3, "Büyüme oranı", "Katmanların büyüme oranı.")
        for t, x in (("Akış türü", self.cb_kind), ("Hız", self.sp_u), ("Hidrolik çap / uzaklık", self.sp_l),
                     ("Sıcaklık (hava)", self.sp_t), ("Basınç (mutlak)", self.sp_p), ("Büyüme oranı", self.sp_g)):
            f.addRow(t, x)
        self.lbl_est = QtWidgets.QLabel()
        self.lbl_est.setWordWrap(True)
        self.lbl_est.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f.addRow(self.lbl_est)
        self.bt_est = QtWidgets.QPushButton("Katman ayarlarına yaz")
        self.bt_est.setAccessibleName("Hesaplanan yüksekliği katman ayarlarına yaz")
        self.bt_est.clicked.connect(lambda: self.apply.emit(self.result["h1_m"], self.result["layers"]))
        f.addRow(self.bt_est)
        tabs.addTab(w, "Ağdan önce: h1 hesabı")

        # --- after meshing
        w = QtWidgets.QWidget()
        g = QtWidgets.QVBoxLayout(w)
        h = QtWidgets.QHBoxLayout()
        self.ed_case = QtWidgets.QLineEdit(case)
        self.ed_case.setAccessibleName("OpenFOAM vaka klasörü")
        self.ed_case.setPlaceholderText("OpenFOAM vaka klasörü (çözüm varsa y+ de okunur)")
        bt = QtWidgets.QPushButton("Seç…")
        bt.clicked.connect(self._pick)
        self.bt_check = QtWidgets.QPushButton("Denetle")
        self.bt_check.clicked.connect(self.check)
        h.addWidget(self.ed_case, 1)
        h.addWidget(bt)
        h.addWidget(self.bt_check)
        g.addLayout(h)
        self.table = QtWidgets.QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Duvar", "h1 medyan", "h1 %1-%99", "y+ medyan", "y+ %95", "Re_y<200 hücre",
                                              "Durum"])
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAccessibleName("Duvar duvar ilk katman yüksekliği ve y+")
        g.addWidget(self.table, 1)
        self.lbl_rep = QtWidgets.QLabel("Biten ağda ilk katman yüksekliği ölçülür; vakada çözüm varsa y+ çözücünün alanından okunur.")
        self.lbl_rep.setWordWrap(True)
        self.lbl_rep.setTextInteractionFlags(Qt.TextSelectableByMouse)
        g.addWidget(self.lbl_rep)
        self.bt_next = QtWidgets.QPushButton("Önerilen h1'i katman ayarlarına yaz")
        self.bt_next.setEnabled(False)
        self.bt_next.clicked.connect(self._apply_next)
        g.addWidget(self.bt_next)
        tabs.addTab(w, "Ağdan / çözümden sonra: denetim")

        bb = QtWidgets.QDialogButtonBox()
        bb.addButton("Kapat", QtWidgets.QDialogButtonBox.RejectRole)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for x in (self.sp_target, self.sp_u, self.sp_l, self.sp_t, self.sp_p, self.sp_g):
            x.valueChanged.connect(self._estimate)
        self.cb_kind.currentIndexChanged.connect(self._estimate)
        self.sp_target.valueChanged.connect(lambda *_: self.bt_next.setEnabled(False))  # the report is for the old target
        self._estimate()
        self.resize(self.fontMetrics().averageCharWidth() * 110, self.fontMetrics().height() * 30)

    @staticmethod
    def _num(val, lo, hi, dec, name, tip, suffix=""):
        s = QtWidgets.QDoubleSpinBox()
        s.setDecimals(dec)
        s.setRange(lo, hi)
        s.setValue(val)
        s.setSuffix(suffix)
        s.setAccessibleName(name)
        s.setToolTip(tip)
        return s

    def _estimate(self, *_):
        try:
            self.result = yplus.suggest(self.sp_u.value(), self.sp_l.value() * 1e-3, self.cb_kind.currentData(),
                                        self.sp_target.value(), self.sp_g.value(), self.sp_t.value(), self.sp_p.value())
            self.lbl_est.setText(yplus.suggest_text(self.result))
        except yplus.YPlusError as e:
            self.result = None
            self.lbl_est.setText(str(e))
        self.bt_est.setEnabled(self.result is not None)

    def _pick(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "OpenFOAM vaka klasörü", self.ed_case.text())
        if d:
            self.ed_case.setText(d)

    def check(self):
        case = self.ed_case.text().strip()
        if not os.path.isdir(case):
            self.lbl_rep.setText("Klasör bulunamadı.")
            return
        self.bt_check.setEnabled(False)
        self.bt_next.setEnabled(False)
        self.table.setRowCount(0)
        self.lbl_rep.setText("Ağ okunuyor…")
        self._worker = _Worker(case, self.sp_target.value(), self)
        self._worker.finished_ok.connect(self._show)
        self._worker.failed.connect(lambda t: self.lbl_rep.setText("Denetlenemedi: " + t))
        self._worker.finished.connect(lambda: self.bt_check.setEnabled(True))
        self._worker.start()

    def _show(self, r):
        self.report = r
        rows = [*r["patches"], r["all_walls"]]
        self.table.setRowCount(len(rows))
        for i, p in enumerate(rows):
            h, y, c = p["h1_um"], p.get("yplus"), p.get("cells_rey200")
            cells = [p["patch"], yplus.fmt_um(h["p50"]), f"{yplus.fmt_um(h['p1'])} - {yplus.fmt_um(h['p99'])}",
                     f"{y['p50']:.2g}" if y else "-", f"{y['p95']:.2g}" if y else "-", f"{c['p50']:.0f}" if c else "-",
                     _STATE.get(p.get("state"), "-")]
            for j, t in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(t)
                it.setToolTip(p.get("verdict_tr", ""))
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()
        txt = []
        if r["yplus_source"] is None:
            txt.append("Bu vakada çözüm yok: yalnız ilk katman yükseklikleri ölçüldü.")
        else:
            s = r["all_walls"]
            txt.append(f"Çözüm zamanı {r['time']}: {s['verdict_tr']}.")
            if "h1_next_um" in r:
                txt.append(f"y+ ≤ {r['target_yplus']:g} için h1 = {yplus.fmt_um(r['h1_next_um'])} (en sıkı duvarın alanının "
                           "%99'u). Yeni çözümden sonra yeniden denetleyin.")
            if r["ewt"] is False:
                txt.append("Bu vaka EWT kullanmıyor; eşikler EWT içindir.")
        self.lbl_rep.setObjectName(_STYLE.get(r["all_walls"].get("state"), "hint"))
        self.lbl_rep.style().unpolish(self.lbl_rep)
        self.lbl_rep.style().polish(self.lbl_rep)
        self.lbl_rep.setText("\n".join(txt))
        self.bt_next.setEnabled("h1_next_um" in r)

    def _apply_next(self):
        self.apply.emit(self.report["h1_next_um"] * 1e-6, yplus.layers_for(self.sp_target.value(), self.sp_g.value()))

    def done(self, code):
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait()  # reading a mesh cannot be interrupted; never destroy a running thread
        super().done(code)
