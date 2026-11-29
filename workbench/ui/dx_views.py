"""Tasarım Keşfi görünümleri: DOE (aralıklar, yöntem, Noktaları Üret) ve Doğrudan Optimizasyon
(hedef, kısıtlar, yöntem, Çalıştır). Her ikisi sekmeli: "Ayarlar" + "İzleme" (canlı izleme; dx_monitor_view)."""
from __future__ import annotations


from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QPushButton, QSpinBox, QSplitter, QTabWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import model
from .dx_charts import ConvergenceChart  # noqa: F401  (geriye uyumluluk: dx_views.ConvergenceChart)
from .dx_monitor_view import MonitorWidget
from .icons import action_icon

DOE_METHODS = [("full_factorial", "Tam faktöriyel"), ("lhs", "Latin hiperküp (LHS)"),
               ("ccd", "Merkez-kompozit (CCD)")]
OPT_METHODS = [("nelder-mead", "Nelder–Mead"), ("nelder-mead-py", "Nelder–Mead (yerleşik)"),
               ("scan", "Tarama (ızgara)")]
CONS_OPS = ["<=", ">=", "=="]
KEEP_OPTS = [("best", "Yalnız en iyiyi tut"), ("all", "Hepsini tut"), ("none", "Hiçbirini tutma")]


def _header(text):
    h = QLabel(text)
    f = QFont(h.font())
    f.setBold(True)
    h.setFont(f)
    h.setStyleSheet("padding:3px; background:#e9edf3; border:1px solid #c9ced6;")
    return h


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _default_range(v):
    x = _num(v, 1.0)
    d = abs(x) * 0.1 or 1.0
    return x - d, x + d


class _DxBase(QWidget):
    def __init__(self, controller, uid, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.uid = uid
        self._loading = False
        controller.projectEvent.connect(self._event)
        controller.busyChanged.connect(lambda on: self.setEnabled(True))

    @property
    def cell(self):
        p = self.controller.project
        c = p.cells.get(self.uid)
        if c is None:  # yeniden harfleme: cid ile bul
            cid = getattr(self, "_cid", None)
            for x in p.cells.values():
                if getattr(x, "cid", None) == cid:
                    self.uid = x.uid
                    return x
        return c

    def _event(self, ev, data):
        if ev in ("parameters", "design_points", "cell_state", "project_loaded", "cell_changed", "renamed"):
            if ev == "cell_state" and isinstance(data, dict) and data.get("cell") != self.uid:
                return
            self.reload_results()
            if ev in ("parameters", "project_loaded", "renamed"):
                self.reload()

    def inputs(self):
        """Girdi parametreleri; İsterler hücresinin ister sınırları (role=requirement) tasarım değişkeni değildir:
        varsayılan gizli, "İster sınırlarını da göster" ile görünür (docs/ISTERLER.md §3)."""
        show = getattr(self, "show_req", None) is not None and self.show_req.isChecked()
        return [p for p in self.controller.project.parameters.values() if p.direction == "input"
                and (show or getattr(p, "role", "") != "requirement")]

    def has_requirement_params(self) -> bool:
        return any(getattr(p, "role", "") == "requirement" for p in self.controller.project.parameters.values())

    def _make_show_req(self, name):
        cb = QCheckBox("İster sınırlarını da göster")
        cb.setObjectName(name)
        cb.setToolTip("İsterler hücresinin ister sınırı parametreleri (ör. 'IST-001 En büyük dış çap ≤') tasarım "
                      "değişkeni değildir ve listede varsayılan olarak gizlidir.")
        cb.toggled.connect(lambda _on: self._toggle_show_req())
        return cb

    def _toggle_show_req(self):
        if self._loading:
            return
        self.reload(override=self.settings())

    def _make_tabs(self, settings_widget, compact):
        self.tabs = QTabWidget()
        self.tabs.setObjectName("dxTabs")
        self.tabs.setDocumentMode(True)
        self.monitor = MonitorWidget(self.controller, self.uid, compact=compact)
        self.tabs.addTab(settings_widget, action_icon("options"), "Ayarlar")
        self.tabs.addTab(self.monitor, action_icon("update_project"), "İzleme")
        hub = self.controller.dx_hub
        hub.runStarted.connect(self._run_started)
        st = hub.state(self.uid)
        if st.rows or st.running:
            self.tabs.setCurrentWidget(self.monitor)
        return self.tabs

    def _run_started(self, uid):
        if uid == self.uid:
            self.show_monitor()

    def show_monitor(self):
        self.tabs.setCurrentWidget(self.monitor)
        return self.monitor

    def show_settings(self):
        self.tabs.setCurrentIndex(0)

    def reload(self):  # pragma: no cover - alt sınıflar
        pass

    def reload_results(self):  # pragma: no cover
        pass


# =========================================================================== DOE
class DOEView(_DxBase):
    def __init__(self, controller, uid, parent=None):
        super().__init__(controller, uid, parent)
        self.setObjectName("doeView")
        self._cid = getattr(self.cell, "cid", None)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(_header(f"Deney Tasarımı (DOE) — {uid}"))
        split = QSplitter(Qt.Vertical)
        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        g1 = QGroupBox("Girdi parametresi aralıkları")
        g1l = QVBoxLayout(g1)
        self.ranges = QTableWidget(0, 5)
        self.ranges.setObjectName("doeRanges")
        self.ranges.setHorizontalHeaderLabels(["Dahil", "Parametre", "Alt sınır", "Üst sınır", "Seviye"])
        self.ranges.verticalHeader().setVisible(False)
        hh = self.ranges.horizontalHeader()
        for i in range(5):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        g1l.addWidget(self.ranges)
        self.show_req = self._make_show_req("doeShowRequirements")
        g1l.addWidget(self.show_req)
        g2 = QGroupBox("Yöntem")
        f = QFormLayout(g2)
        self.method = QComboBox()
        self.method.setObjectName("doeMethod")
        for k, t in DOE_METHODS:
            self.method.addItem(t, k)
        self.samples = QSpinBox()
        self.samples.setObjectName("doeSamples")
        self.samples.setRange(2, 10000)
        self.samples.setValue(10)
        self.levels = QSpinBox()
        self.levels.setObjectName("doeLevels")
        self.levels.setRange(2, 20)
        self.levels.setValue(3)
        self.seed = QSpinBox()
        self.seed.setRange(0, 10 ** 6)
        self.replace = QCheckBox("Önceki DOE noktalarını değiştir")
        self.replace.setChecked(True)
        self.run_after = QCheckBox("Güncellemede noktaları çalıştır")
        self.run_after.setChecked(True)
        f.addRow("Yöntem:", self.method)
        f.addRow("Örnek sayısı (LHS):", self.samples)
        f.addRow("Seviye (tam faktöriyel):", self.levels)
        f.addRow("Tohum:", self.seed)
        f.addRow(self.replace)
        f.addRow(self.run_after)
        btns = QHBoxLayout()
        self.btn_apply = QPushButton("Ayarları Uygula")
        self.btn_gen = QPushButton("Noktaları Üret")
        self.btn_gen.setObjectName("doeGenerate")
        self.btn_run = QPushButton(action_icon("update_project"), "DOE'yi Güncelle")
        self.btn_run.setObjectName("doeRun")
        for b in (self.btn_apply, self.btn_gen, self.btn_run):
            btns.addWidget(b)
        f.addRow(btns)
        self.count = QLabel("")
        f.addRow(self.count)
        tl.addWidget(g1, 3)
        tl.addWidget(g2, 2)
        split.addWidget(top)
        bot = QWidget()
        bl = QVBoxLayout(bot)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(_header("Üretilen tasarım noktaları"))
        self.results = QTableWidget()
        self.results.setObjectName("doeResults")
        self.results.verticalHeader().setVisible(False)
        self.results.setEditTriggers(QAbstractItemView.NoEditTriggers)
        bl.addWidget(self.results)
        split.addWidget(bot)
        lay.addWidget(self._make_tabs(split, compact=True))
        self.btn_apply.clicked.connect(self.apply)
        self.btn_gen.clicked.connect(self.generate)
        self.btn_run.clicked.connect(self.run)
        self.method.currentIndexChanged.connect(self._update_count)
        self.samples.valueChanged.connect(self._update_count)
        self.levels.valueChanged.connect(self._update_count)
        self.ranges.itemChanged.connect(lambda *_: self._update_count())
        self.reload()
        self.reload_results()

    def reload(self, override=None):
        c = self.cell
        if c is None:
            return
        self._loading = True
        st = override if override is not None else (c.settings or {})
        self.show_req.setVisible(self.has_requirement_params())
        rng = st.get("ranges", {})
        lv = st.get("levels", 3)
        self.ranges.setRowCount(0)
        for par in self.inputs():
            r = self.ranges.rowCount()
            self.ranges.insertRow(r)
            chk = QTableWidgetItem("")
            chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            chk.setCheckState(Qt.Checked if (par.id in rng or (not rng and par.role != "requirement"))
                              else Qt.Unchecked)
            chk.setData(Qt.UserRole, par.id)
            self.ranges.setItem(r, 0, chk)
            nm = QTableWidgetItem(f"{par.id} - {par.name}" + (f" [{par.unit}]" if par.unit else ""))
            nm.setFlags(Qt.ItemIsEnabled)
            self.ranges.setItem(r, 1, nm)
            lo, hi = rng.get(par.id, _default_range(par.value))
            self.ranges.setItem(r, 2, QTableWidgetItem(model.fmt_value(float(lo))))
            self.ranges.setItem(r, 3, QTableWidgetItem(model.fmt_value(float(hi))))
            lvl = lv.get(par.id, 3) if isinstance(lv, dict) else lv
            self.ranges.setItem(r, 4, QTableWidgetItem(str(lvl)))
        keys = [k for k, _ in DOE_METHODS]
        m = st.get("method", "full_factorial")
        self.method.setCurrentIndex(keys.index(m) if m in keys else 0)
        self.samples.setValue(int(st.get("samples", 10)))
        self.levels.setValue(int(lv if not isinstance(lv, dict) else 3))
        self.seed.setValue(int(st.get("seed", 0) or 0))
        self.replace.setChecked(bool(st.get("replace", True)))
        self.run_after.setChecked(bool(st.get("run", True)))
        self._loading = False
        self._update_count()

    def settings(self) -> dict:
        rng, levels = {}, {}
        for r in range(self.ranges.rowCount()):
            pid = self.ranges.item(r, 0).data(Qt.UserRole)
            if self.ranges.item(r, 0).checkState() != Qt.Checked:
                continue
            lo, hi = _num(self.ranges.item(r, 2).text()), _num(self.ranges.item(r, 3).text())
            rng[pid] = [min(lo, hi), max(lo, hi)]
            levels[pid] = max(2, int(_num(self.ranges.item(r, 4).text(), self.levels.value())))
        uniform = len(set(levels.values())) <= 1
        return {"method": self.method.currentData(), "ranges": rng,
                "levels": (next(iter(levels.values())) if levels else self.levels.value()) if uniform else levels,
                "samples": self.samples.value(), "seed": self.seed.value(), "replace": self.replace.isChecked(),
                "run": self.run_after.isChecked()}

    def _update_count(self):
        if self._loading:
            return
        st = self.settings()
        n = len(st["ranges"])
        m = st["method"]
        if m == "full_factorial":
            lv = st["levels"]
            cnt = 1
            for pid in st["ranges"]:
                cnt *= lv.get(pid, 3) if isinstance(lv, dict) else lv
            cnt = cnt if n else 0
        elif m == "lhs":
            cnt = st["samples"] if n else 0
        else:
            cnt = (2 ** n + 2 * n + 1) if n else 0
        self.count.setText(f"Üretilecek nokta sayısı: {cnt}")

    def apply(self):
        return self.controller.set_cell_settings(self.uid, self.settings())

    def generate(self):
        if not self.apply():
            return None
        from workbench.core import dx
        res = self.controller._op("DOE noktaları üretilemedi", dx.generate_doe, self.controller.project, self.uid)
        if res:
            self.controller.statusMessage.emit(f"{len(res)} tasarım noktası üretildi")
        self.reload_results()
        return res

    def run(self):
        if self.apply():
            self.controller.update_cell(self.uid)

    def reload_results(self):
        c = self.cell
        p = self.controller.project
        if c is None:
            return
        names = (c.outputs or {}).get("design_points")
        src = getattr(c, "cid", None)
        dps = [d for d in p.design_points if (names and d.name in names) or (src and d.source == src)]
        pars = list(p.parameters.values())
        self.results.clear()
        self.results.setColumnCount(2 + len(pars))
        self.results.setHorizontalHeaderLabels(["DP", "Durum"] + [f"{x.id} - {x.name}" for x in pars])
        self.results.setRowCount(len(dps))
        for r, d in enumerate(dps):
            self.results.setItem(r, 0, QTableWidgetItem(d.name))
            from .design_points import DP_STATE_ICON, DP_STATE_TEXT
            from .icons import state_icon
            st = str(d.state)
            si = QTableWidgetItem(DP_STATE_TEXT.get(st, st))
            si.setIcon(state_icon(DP_STATE_ICON.get(st, "update")))
            self.results.setItem(r, 1, si)
            for i, x in enumerate(pars):
                it = QTableWidgetItem(model.fmt_value(d.values.get(x.id)))
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.results.setItem(r, 2 + i, it)
        self.results.resizeColumnsToContents()


# =========================================================================== Doğrudan Optimizasyon
class OptimizationView(_DxBase):
    def __init__(self, controller, uid, parent=None):
        super().__init__(controller, uid, parent)
        self.setObjectName("optimizationView")
        self._cid = getattr(self.cell, "cid", None)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(_header(f"Doğrudan Optimizasyon — {uid}"))
        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        # hedef ve yöntem
        g0 = QGroupBox("Hedef ve yöntem")
        f = QFormLayout(g0)
        self.objective = QComboBox()
        self.objective.setObjectName("optObjective")
        self.goal = QComboBox()
        self.goal.setObjectName("optGoal")
        self.goal.addItem("En küçükle", "min")
        self.goal.addItem("En büyükle", "max")
        self.method = QComboBox()
        self.method.setObjectName("optMethod")
        for k, t in OPT_METHODS:
            self.method.addItem(t, k)
        self.max_evals = QSpinBox()
        self.max_evals.setObjectName("optMaxEvals")
        self.max_evals.setRange(1, 100000)
        self.max_evals.setValue(60)
        self.tol = QDoubleSpinBox()
        self.tol.setDecimals(8)
        self.tol.setRange(1e-10, 1.0)
        self.tol.setValue(1e-4)
        self.scan_levels = QSpinBox()
        self.scan_levels.setRange(2, 50)
        self.scan_levels.setValue(5)
        self.insert_best = QCheckBox("En iyi noktayı DP tablosuna ekle")
        self.insert_best.setChecked(True)
        f.addRow("Amaç:", self.objective)
        f.addRow("Hedef:", self.goal)
        f.addRow("Yöntem:", self.method)
        f.addRow("En çok değerlendirme:", self.max_evals)
        f.addRow("Tolerans:", self.tol)
        f.addRow("Tarama seviyesi:", self.scan_levels)
        self.keep = QComboBox()
        self.keep.setObjectName("optKeep")
        for k, t in KEEP_OPTS:
            self.keep.addItem(t, k)
        f.addRow(self.insert_best)
        f.addRow("Değerlendirme dosyaları:", self.keep)
        btns = QHBoxLayout()
        self.btn_apply = QPushButton("Ayarları Uygula")
        self.btn_run = QPushButton(action_icon("update_project"), "Çalıştır")
        self.btn_run.setObjectName("optRun")
        self.btn_restart = QPushButton("Sıfırdan Başlat")
        self.btn_restart.setObjectName("optRestart")
        self.btn_restart.setToolTip("Önceki değerlendirmeleri önbellekten okumadan baştan çalıştır "
                                    "(eski run/ kayıtları run_<zaman>/ olarak arşivlenir)")
        self.btn_restart.clicked.connect(self.restart)
        self.btn_stop = QPushButton(action_icon("stop"), "Durdur")
        self.btn_stop.clicked.connect(controller.stop)
        for b in (self.btn_apply, self.btn_run, self.btn_restart, self.btn_stop):
            btns.addWidget(b)
        f.addRow(btns)
        self.best = QLabel("")
        self.best.setWordWrap(True)
        f.addRow(self.best)
        # değişkenler + kısıtlar
        g1 = QGroupBox("Tasarım değişkenleri")
        g1l = QVBoxLayout(g1)
        self.vars = QTableWidget(0, 5)
        self.vars.setObjectName("optVariables")
        self.vars.setHorizontalHeaderLabels(["Dahil", "Parametre", "Alt sınır", "Üst sınır", "Başlangıç"])
        self.vars.verticalHeader().setVisible(False)
        for i in range(5):
            self.vars.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.vars.horizontalHeader().setStretchLastSection(True)
        g1l.addWidget(self.vars)
        self.show_req = self._make_show_req("optShowRequirements")
        g1l.addWidget(self.show_req)
        g2 = QGroupBox("Kısıtlar")
        g2l = QVBoxLayout(g2)
        self.req_cons = QCheckBox("İsterleri kısıt olarak ekle")
        self.req_cons.setObjectName("optRequirementConstraints")
        self.req_cons.setChecked(True)
        self.req_cons.setToolTip("Çalışma başında her etkin ve ölçülen ister için 'pay ≥ 0' kısıtı (aracın "
                                 "<ister>_margin çıktısı) kurulur; elle eklenen kısıtlar korunur, yinelenenler birleşir.")
        self.req_cons_info = QLabel("")
        self.req_cons_info.setObjectName("optRequirementInfo")
        self.req_cons_info.setStyleSheet("color:#7a3d0a")
        g2l.addWidget(self.req_cons)
        g2l.addWidget(self.req_cons_info)
        self.cons = QTableWidget(0, 3)
        self.cons.setObjectName("optConstraints")
        self.cons.setHorizontalHeaderLabels(["Parametre", "İşleç", "Sınır"])
        self.cons.verticalHeader().setVisible(False)
        self.cons.horizontalHeader().setStretchLastSection(True)
        cb = QHBoxLayout()
        add = QPushButton("Kısıt Ekle")
        add.setObjectName("optAddConstraint")
        rem = QPushButton("Kısıt Sil")
        add.clicked.connect(lambda: self.add_constraint())
        rem.clicked.connect(lambda: self.cons.removeRow(self.cons.currentRow()) if self.cons.currentRow() >= 0
                            else None)
        cb.addWidget(add)
        cb.addWidget(rem)
        cb.addStretch(1)
        g2l.addWidget(self.cons)
        g2l.addLayout(cb)
        mid = QVBoxLayout()
        mid.addWidget(g1, 3)
        mid.addWidget(g2, 2)
        tl.addWidget(g0, 2)
        tl.addLayout(mid, 3)
        lay.addWidget(self._make_tabs(top, compact=False))
        # geriye uyumluluk: geçmiş tablosu ve yakınsama grafiği artık İzleme sekmesinde
        self.history = self.monitor.table
        self.chart = self.monitor.conv
        self.btn_apply.clicked.connect(self.apply)
        self.btn_run.clicked.connect(self.run)
        self.reload()
        self.reload_results()

    def _param_combo(self, current=None):
        cb = QComboBox()
        for par in self.controller.project.parameters.values():
            cb.addItem(f"{par.id} - {par.name}", par.id)
        if current is not None:
            i = cb.findData(current)
            if i >= 0:
                cb.setCurrentIndex(i)
        return cb

    def add_constraint(self, pid=None, op="<=", value=0.0):
        r = self.cons.rowCount()
        self.cons.insertRow(r)
        self.cons.setCellWidget(r, 0, self._param_combo(pid))
        ocb = QComboBox()
        ocb.addItems(CONS_OPS)
        ocb.setCurrentText(op)
        self.cons.setCellWidget(r, 1, ocb)
        self.cons.setItem(r, 2, QTableWidgetItem(model.fmt_value(float(value))))

    def reload(self, override=None):
        c = self.cell
        if c is None:
            return
        p = self.controller.project
        st = override if override is not None else (c.settings or {})
        self._loading = True
        self.show_req.setVisible(self.has_requirement_params())
        from workbench.core import requirements as _rq
        reqs = _rq.requirement_cells(p)
        self.req_cons.setVisible(bool(reqs))
        self.req_cons_info.setVisible(bool(reqs))
        self.req_cons.setChecked(bool(st.get("requirements_as_constraints", True)))
        if reqs:
            n = sum(1 for r in reqs for x in _rq.records(r) if x["etkin"])
            self.req_cons_info.setText(f"İsterler: {', '.join(r.uid for r in reqs)} — {n} etkin ister "
                                       "(çalışma başında kısıt olarak eklenir)")
        self.objective.clear()
        pars = sorted(p.parameters.values(), key=lambda x: (x.direction == "input", x.id))
        for par in pars:
            kind = {"input": "girdi", "output": "çıktı", "derived": "türetilmiş"}.get(par.direction, "")
            self.objective.addItem(f"{par.id} - {par.name} ({kind})", par.id)
        if st.get("objective"):
            i = self.objective.findData(st["objective"])
            if i >= 0:
                self.objective.setCurrentIndex(i)
        self.goal.setCurrentIndex(1 if st.get("goal") == "max" else 0)
        keys = [k for k, _ in OPT_METHODS]
        m = st.get("method", "nelder-mead")
        self.method.setCurrentIndex(keys.index(m) if m in keys else 0)
        self.max_evals.setValue(int(st.get("max_evals", 60)))
        self.tol.setValue(float(st.get("tol", 1e-4)))
        self.scan_levels.setValue(int(st.get("scan_levels", 5)))
        self.insert_best.setChecked(bool(st.get("insert_best", True)))
        i = self.keep.findData(st.get("keep", "best"))
        self.keep.setCurrentIndex(i if i >= 0 else 0)
        var = st.get("variables", {})
        x0 = st.get("x0", {})
        self.vars.setRowCount(0)
        for par in self.inputs():
            r = self.vars.rowCount()
            self.vars.insertRow(r)
            chk = QTableWidgetItem("")
            chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            chk.setCheckState(Qt.Checked if (par.id in var or (not var and par.role != "requirement"))
                              else Qt.Unchecked)
            chk.setData(Qt.UserRole, par.id)
            self.vars.setItem(r, 0, chk)
            nm = QTableWidgetItem(f"{par.id} - {par.name}")
            nm.setFlags(Qt.ItemIsEnabled)
            self.vars.setItem(r, 1, nm)
            lo, hi = var.get(par.id, _default_range(par.value))
            self.vars.setItem(r, 2, QTableWidgetItem(model.fmt_value(float(lo))))
            self.vars.setItem(r, 3, QTableWidgetItem(model.fmt_value(float(hi))))
            self.vars.setItem(r, 4, QTableWidgetItem(model.fmt_value(_num(x0.get(par.id, par.value)))))
        self.cons.setRowCount(0)
        for k in st.get("constraints", []):
            self.add_constraint(k.get("pid"), k.get("op", "<="), _num(k.get("value")))
        self._loading = False

    def settings(self) -> dict:
        var, x0 = {}, {}
        for r in range(self.vars.rowCount()):
            if self.vars.item(r, 0).checkState() != Qt.Checked:
                continue
            pid = self.vars.item(r, 0).data(Qt.UserRole)
            lo, hi = _num(self.vars.item(r, 2).text()), _num(self.vars.item(r, 3).text())
            var[pid] = [min(lo, hi), max(lo, hi)]
            x0[pid] = _num(self.vars.item(r, 4).text(), (lo + hi) / 2)
        cons = []
        for r in range(self.cons.rowCount()):
            pid = self.cons.cellWidget(r, 0).currentData()
            op = self.cons.cellWidget(r, 1).currentText()
            it = self.cons.item(r, 2)
            if pid:
                cons.append({"pid": pid, "op": op, "value": _num(it.text() if it else 0)})
        return {"objective": self.objective.currentData(), "goal": self.goal.currentData(),
                "variables": var, "x0": x0, "constraints": cons, "method": self.method.currentData(),
                "max_evals": self.max_evals.value(), "tol": self.tol.value(),
                "scan_levels": self.scan_levels.value(), "insert_best": self.insert_best.isChecked(),
                "keep": self.keep.currentData(), "requirements_as_constraints": self.req_cons.isChecked()}

    def apply(self):
        return self.controller.set_cell_settings(self.uid, self.settings())

    def restart(self):
        """Sıfırdan başlat: tek seferlik ``restart: true`` (çekirdek tüketir)."""
        if self.controller.set_cell_settings(self.uid, {**self.settings(), "restart": True}):
            self.controller.update_cell(self.uid)

    def run(self):
        if self.apply():
            self.controller.update_cell(self.uid)

    def reload_results(self):
        c = self.cell
        if c is None:
            return
        self.monitor.uid = self.uid
        self.monitor.refresh()
        st = self.monitor.state
        obj = st.obj_pid
        best = st.best
        if best and obj:
            dp = st.end.get("best_dp") or (c.outputs or {}).get("best_design_point")
            self.best.setText(f"En iyi: {obj} = {model.fmt_value(st.objective_of(best))}  "
                              f"(#{best.get('eval')}, {st.n_done} değerlendirme" + (f", {dp}" if dp else "") + ")"
                              + "  — ayrıntılar İzleme sekmesinde")
        else:
            self.best.setText(f"{st.n_done} değerlendirme" if st.rows else "")
