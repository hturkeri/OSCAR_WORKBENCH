"""İzleme sekmesi (Optimizasyon / DOE): problem kartı, durum şeridi, şu anki değerlendirme (zincir adımları + canlı
kalıntılar), canlı geçmiş tablosu, yakınsama ve tarama grafikleri, en iyi tasarım kartı ve erişim düğmeleri."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .dx_charts import ConvergenceChart, ExplorationChart, ResidualChart
from .dx_monitor import (METHOD_TEXT, STAGE_ORDER, STAGE_TITLE, STATUS_TEXT, LogTail, RunState, _ROW_META, _f,
                         fmt_duration, fmt_eta, fmt_num)
from .icons import action_icon, paint_cell_type, paint_state

STATUS_COLORS = {"running": ("#0b3d91", "#dbe7fb"), "done": ("#1b6e26", "#dcf2df"), "budget": ("#1b6e26", "#dcf2df"),
                 "stopped": ("#8a5a00", "#fff0cc"), "failed": ("#a1221a", "#fbdcd9"), "stale": ("#8a5a00", "#fff0cc"),
                 "idle": ("#555", "#eceff3")}
ROW_BEST = QColor("#d7f0da")
ROW_INFEASIBLE = QColor("#fff1d6")
ROW_FAILED = QColor("#fbdcd9")
ROW_CACHED = QColor("#f1f3f6")
_STAGE_ICON = {"running": "pending", "pending": "update", "uptodate": "uptodate", "failed": "failed",
               "interrupted": "interrupted", "skipped": "uptodate", "cached": "uptodate"}


def ask_yes_no(parent, title, text) -> bool:
    """Onay sorusu (testlerde monkeypatch)."""
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.Yes) == QMessageBox.Yes


def _card(title: str, name: str = "") -> QGroupBox:
    g = QGroupBox(title)
    if name:
        g.setObjectName(name)
    return g


# =========================================================================== zincir adımları şeridi
class StageStrip(QWidget):
    """Geometri → Ağ → Kurulum → Çözüm → Sonuçlar; her adım hücre tipi simgesi + durum simgesi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stageStrip")
        self.stages: dict = {}
        self.cached = False
        self.active = True
        self.setMinimumHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(520, 48)

    def set_stages(self, stages: dict, cached=False, active=True):
        self.stages = dict(stages or {})
        self.cached = bool(cached)
        self.active = active
        tips = []
        for k in STAGE_ORDER:
            s = self.stages.get(k) or {}
            if s:
                tips.append(f"{STAGE_TITLE[k]} ({s.get('cell', '')}): {s.get('state', '')}"
                            + (f" — {s['message']}" if s.get("message") else ""))
        self.setToolTip("\n".join(tips))
        self.update()

    def state_of(self, k) -> str:
        s = self.stages.get(k) or {}
        st = str(s.get("state", ""))
        if not st and self.cached:
            return "cached"
        return st

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        n = len(STAGE_ORDER)
        gap = 16.0
        w = (self.width() - 4 - gap * (n - 1)) / n
        h = 26.0
        y = 2.0
        f = QFont(self.font())
        small = QFont(f)
        small.setPixelSize(11)
        fm = QFontMetricsF(small)
        for i, k in enumerate(STAGE_ORDER):
            x = 2 + i * (w + gap)
            r = QRectF(x, y, w, h)
            st = self.state_of(k)
            fg, bg = {"running": ("#0b3d91", "#dbe7fb"), "uptodate": ("#1b6e26", "#e3f4e5"),
                      "failed": ("#a1221a", "#fbdcd9"), "pending": ("#555", "#f3f4f6"),
                      "cached": ("#55606e", "#eceff3")}.get(st, ("#8a9099", "#f7f8fa"))
            p.setPen(QPen(QColor(fg if st else "#c9ced6"), 1.8 if st == "running" else 1))
            p.setBrush(QColor(bg))
            p.drawRoundedRect(r, 5, 5)
            ic = _STAGE_ICON.get(st)
            if ic and w >= 46:
                paint_cell_type(p, QRectF(r.center().x() - 19, y + 5, 16, 16), k)
                paint_state(p, QRectF(r.center().x() + 3, y + 5, 16, 16), ic)
            else:
                paint_cell_type(p, QRectF(r.center().x() - 8, y + 5, 16, 16), k)
            sf = QFont(small)
            sf.setBold(st == "running")
            p.setFont(sf)
            p.setPen(QColor(fg if st else "#8a9099"))
            p.drawText(QRectF(x - gap / 2, y + h + 1, w + gap, 15), Qt.AlignCenter,
                       fm.elidedText(STAGE_TITLE[k], Qt.ElideRight, w + gap - 2))
            if i < n - 1:
                ax = x + w + 3
                ay = y + h / 2
                p.setPen(QPen(QColor("#9aa2ad"), 1.6))
                p.drawLine(QPointF(ax, ay), QPointF(ax + gap - 6, ay))
                p.drawLine(QPointF(ax + gap - 10, ay - 4), QPointF(ax + gap - 6, ay))
                p.drawLine(QPointF(ax + gap - 10, ay + 4), QPointF(ax + gap - 6, ay))


class _Item(QTableWidgetItem):
    """Sayısal sıralama (UserRole+1)."""

    def __lt__(self, other):
        a, b = self.data(Qt.UserRole + 1), other.data(Qt.UserRole + 1)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        if isinstance(a, (int, float)):
            return True
        if isinstance(b, (int, float)):
            return False
        return super().__lt__(other)


# =========================================================================== izleme sekmesi
class MonitorWidget(QWidget):
    dpRequested = Signal(str)

    LOG_POLL_MS = 400
    TICK_MS = 1000

    def __init__(self, controller, uid, compact=False, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.uid = uid
        self.compact = compact
        self.setObjectName("dxMonitor")
        self.hub = controller.dx_hub
        self._rows_key = None
        self._problem_key = None
        self._best_key = None
        self.paths: dict = {}
        self._build()
        self.hub.changed.connect(self._hub_changed)
        self.hub.runStarted.connect(self._hub_changed)
        self.hub.runFinished.connect(self._hub_changed)
        controller.busyChanged.connect(self._busy_changed)
        self._tick = QTimer(self)
        self._tick.setInterval(self.TICK_MS)
        self._tick.timeout.connect(self._update_status)
        self._tick.start()
        self._logt = QTimer(self)
        self._logt.setInterval(self.LOG_POLL_MS)
        self._logt.timeout.connect(self.poll_log)
        self._logt.start()
        self.refresh()

    # ------------------------------------------------------------------ kurulum
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        lay.addWidget(self._build_status())
        self.split = QSplitter(Qt.Vertical)
        self.split.setObjectName("monitorSplit")
        top = QSplitter(Qt.Horizontal)
        top.setChildrenCollapsible(False)
        # sol: problem + en iyi
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(4)
        self.problem = QLabel()
        self.problem.setObjectName("monitorProblem")
        self.problem.setWordWrap(True)
        self.problem.setTextFormat(Qt.RichText)
        self.problem.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        gp = _card("Ne en iyileniyor?", "problemCard")
        QVBoxLayout(gp).addWidget(self.problem)
        ll.addWidget(gp)
        if not self.compact:
            ll.addWidget(self._build_best(), 1)
        else:
            ll.addStretch(1)
        top.addWidget(left)
        # orta: şu anki değerlendirme
        top.addWidget(self._build_current())
        # sağ: grafikler
        if not self.compact:
            charts = QSplitter(Qt.Vertical)
            self.conv = ConvergenceChart()
            self.explore = ExplorationChart()
            charts.addWidget(self.conv)
            charts.addWidget(self.explore)
            top.addWidget(charts)
            top.setStretchFactor(0, 0)
            top.setStretchFactor(1, 4)
            top.setStretchFactor(2, 5)
            top.setSizes([330, 520, 620])
        else:
            self.conv = ConvergenceChart()
            self.explore = ExplorationChart()
            self.conv.hide()
            self.explore.hide()
            top.setSizes([330, 800])
        self.split.addWidget(top)
        # alt: geçmiş tablosu
        hw = QWidget()
        hl = QVBoxLayout(hw)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(2)
        hh = QHBoxLayout()
        t = QLabel("<b>Değerlendirme geçmişi</b>")
        self.hist_note = QLabel("")
        self.hist_note.setStyleSheet("color:#5b6470;")
        hh.addWidget(t)
        hh.addStretch(1)
        hh.addWidget(self.hist_note)
        hl.addLayout(hh)
        self.table = QTableWidget()
        self.table.setObjectName("monitorHistory")
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(21)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(False)
        self.table.setSortingEnabled(True)
        self.table.cellDoubleClicked.connect(self._row_activated)
        hl.addWidget(self.table)
        self.split.addWidget(hw)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.split.setSizes([470, 260])
        lay.addWidget(self.split, 1)
        self.setStyleSheet("QGroupBox{font-weight:bold; border:1px solid #c9ced6; border-radius:4px; margin-top:8px;"
                           " background:#fbfcfd;} QGroupBox::title{subcontrol-origin:margin; left:8px; padding:0 3px;}"
                           " QGroupBox QLabel{font-weight:normal;}")

    def _build_status(self):
        fr = QFrame()
        fr.setObjectName("statusStrip")
        fr.setStyleSheet("#statusStrip{background:#eef2f7; border:1px solid #c9ced6; border-radius:4px;}")
        h = QHBoxLayout(fr)
        h.setContentsMargins(8, 4, 8, 4)
        h.setSpacing(12)
        self.chip = QLabel("Başlatılmadı")
        self.chip.setObjectName("statusChip")
        self.chip.setAlignment(Qt.AlignCenter)
        self.chip.setMinimumWidth(104)
        self.count = QLabel("Değerlendirme 0 / 0")
        self.count.setObjectName("evalCount")
        f = QFont(self.count.font())
        f.setBold(True)
        self.count.setFont(f)
        self.bar = QProgressBar()
        self.bar.setObjectName("evalProgress")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(True)
        self.bar.setFormat("%p%")
        self.bar.setMinimumWidth(160)
        self.bar.setMaximumHeight(18)
        self.lbl_elapsed = QLabel()
        self.lbl_mean = QLabel()
        self.lbl_eta = QLabel()
        for lb, nm in ((self.lbl_elapsed, "lblElapsed"), (self.lbl_mean, "lblMean"), (self.lbl_eta, "lblEta")):
            lb.setObjectName(nm)
        self.btn_stop = QPushButton(action_icon("stop"), "Durdur")
        self.btn_stop.setObjectName("monitorStop")
        self.btn_stop.clicked.connect(self.controller.stop)
        h.addWidget(self.chip)
        h.addWidget(self.count)
        h.addWidget(self.bar, 1)
        h.addWidget(self.lbl_elapsed)
        h.addWidget(self.lbl_mean)
        h.addWidget(self.lbl_eta)
        h.addWidget(self.btn_stop)
        return fr

    def _build_current(self):
        g = _card("Şu anki değerlendirme", "currentCard")
        v = QVBoxLayout(g)
        v.setSpacing(4)
        top = QHBoxLayout()
        self.cur_title = QLabel("—")
        self.cur_title.setObjectName("currentTitle")
        f = QFont(self.cur_title.font())
        f.setBold(True)
        self.cur_title.setFont(f)
        self.cur_cached = QLabel("Önbellekten — çözülmüyor")
        self.cur_cached.setObjectName("cachedBadge")
        self.cur_cached.setStyleSheet("background:#eceff3; color:#55606e; border:1px solid #c9ced6;"
                                      " border-radius:3px; padding:1px 6px; font-weight:normal;")
        self.cur_cached.hide()
        top.addWidget(self.cur_title)
        top.addWidget(self.cur_cached)
        top.addStretch(1)
        v.addLayout(top)
        self.cur_inputs = QLabel("")
        self.cur_inputs.setObjectName("currentInputs")
        self.cur_inputs.setWordWrap(True)
        self.cur_inputs.setTextFormat(Qt.RichText)
        v.addWidget(self.cur_inputs)
        self.stages = StageStrip()
        v.addWidget(self.stages)
        self.cur_msg = QLabel("")
        self.cur_msg.setObjectName("currentMessage")
        self.cur_msg.setStyleSheet("color:#5b6470;")
        self.cur_msg.setWordWrap(True)
        v.addWidget(self.cur_msg)
        self.residuals = ResidualChart()
        v.addWidget(self.residuals, 1)
        return g

    def _build_best(self):
        g = _card("En iyi tasarım", "bestCard")
        v = QVBoxLayout(g)
        v.setSpacing(4)
        self.best_title = QLabel("Henüz uygun nokta yok")
        self.best_title.setObjectName("bestTitle")
        self.best_title.setWordWrap(True)
        self.best_title.setTextFormat(Qt.RichText)
        v.addWidget(self.best_title)
        self.best_table = QTableWidget(0, 2)
        self.best_table.setObjectName("bestValues")
        self.best_table.setHorizontalHeaderLabels(["Parametre", "Değer"])
        self.best_table.verticalHeader().setVisible(False)
        self.best_table.verticalHeader().setDefaultSectionSize(19)
        self.best_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.best_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.best_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.best_table.setMinimumHeight(90)
        v.addWidget(self.best_table, 1)
        grid = QGridLayout()
        grid.setSpacing(3)
        self.btn_apply = QPushButton(action_icon("update_project"), "Geçerli Tasarım Yap")
        self.btn_apply.setObjectName("bestApply")
        self.btn_apply.setToolTip("En iyi noktayı DP0 (geçerli tasarım) yap ve hücreleri güncelleme gerekli işaretle")
        self.btn_geom = QPushButton("Geometriyi Aç (persistCAD)")
        self.btn_mesh = QPushButton("Ağı Aç (MiHAD Mesher)")
        self.btn_case = QPushButton("Vakayı Aç (MiHAD CFD)")
        self.btn_dir = QPushButton(action_icon("open"), "Klasörü Aç")
        self.btn_report = QPushButton("Raporu Aç (HTML)")
        self.btn_csv = QPushButton("CSV'yi Aç")
        for b, nm in ((self.btn_geom, "bestGeometry"), (self.btn_mesh, "bestMesh"), (self.btn_case, "bestCase"),
                      (self.btn_dir, "bestFolder"), (self.btn_report, "bestReport"), (self.btn_csv, "bestCsv")):
            b.setObjectName(nm)
        f = QFont(self.btn_apply.font())
        f.setBold(True)
        self.btn_apply.setFont(f)
        grid.addWidget(self.btn_apply, 0, 0, 1, 2)
        grid.addWidget(self.btn_geom, 1, 0)
        grid.addWidget(self.btn_mesh, 1, 1)
        grid.addWidget(self.btn_case, 2, 0)
        grid.addWidget(self.btn_dir, 2, 1)
        grid.addWidget(self.btn_report, 3, 0)
        grid.addWidget(self.btn_csv, 3, 1)
        v.addLayout(grid)
        self.btn_apply.clicked.connect(self.apply_best)
        self.btn_geom.clicked.connect(self.open_geometry)
        self.btn_mesh.clicked.connect(self.open_mesh)
        self.btn_case.clicked.connect(self.open_case)
        self.btn_dir.clicked.connect(lambda: self._open_key("dir"))
        self.btn_report.clicked.connect(lambda: self._open_key("report"))
        self.btn_csv.clicked.connect(lambda: self._open_key("csv"))
        return g

    # ------------------------------------------------------------------ veri
    @property
    def state(self) -> RunState:
        return self.hub.state(self.uid)

    def _busy_changed(self, _on):
        self._best_key = None
        self.refresh()

    def _hub_changed(self, uid):
        if uid == self.uid:
            self.refresh()

    def _par(self, pid):
        return self.controller.project.parameters.get(pid)

    def _label(self, pid, st: RunState | None = None):
        st = st or self.state
        v = st.variables.get(pid) or {}
        par = self._par(pid)
        name = v.get("name") or (st.objective.get("name") if pid == st.obj_pid else "") or \
            (getattr(par, "name", "") if par else "")
        return f"{pid} {name}".strip()

    def _unit(self, pid, st: RunState | None = None):
        st = st or self.state
        v = st.variables.get(pid) or {}
        par = self._par(pid)
        return v.get("unit") or (st.objective.get("unit") if pid == st.obj_pid else "") or \
            (getattr(par, "unit", "") if par else "")

    def _fmt_with_unit(self, pid, val, st=None):
        u = self._unit(pid, st)
        return fmt_num(val) + (f" {u}" if u and _f(val) is not None else "")

    def tip_for(self, r: dict) -> str:
        st = self.state
        lines = [f"Değerlendirme #{r.get('eval')}" + (f" · {r['dp_name']}" if r.get("dp_name") else "")]
        for pid in st.variables:
            lines.append(f"{self._label(pid)} = {self._fmt_with_unit(pid, r.get(pid))}")
        if st.obj_pid:
            lines.append(f"Amaç {self._label(st.obj_pid)} = {self._fmt_with_unit(st.obj_pid, st.objective_of(r))}")
        lines.append("Durum: " + self.row_status(r))
        if r.get("duration_s") is not None:
            lines.append(f"Süre: {fmt_duration(r.get('duration_s'))}")
        return "\n".join(lines)

    @staticmethod
    def row_status(r) -> str:
        if not r.get("ok", True):
            return "Başarısız"
        if not r.get("feasible", True):
            return "Uygunsuz"
        return "Önbellek" if r.get("cached") else "Uygun"

    # ------------------------------------------------------------------ yenileme
    def refresh(self):
        st = self.state
        self._update_problem(st)
        self._update_status(st)
        self._update_current(st)
        self._update_table(st)
        self._update_charts(st)
        if not self.compact:
            self._update_best(st)

    def _update_problem(self, st: RunState):
        key = (st.run_id, st.source, st.version if st.source != "events" else 0, len(st.variables))
        if key == self._problem_key:
            return
        self._problem_key = key
        if not st.obj_pid and not st.variables:
            self.problem.setText("<i>Çalışma bilgisi yok. Ayarlar sekmesinden yapılandırıp <b>Çalıştır</b>.</i>")
            return
        e = html.escape
        parts = []
        if st.obj_pid:
            goal = "en büyük" if st.goal == "max" else "en küçük"
            arrow = "▲" if st.goal == "max" else "▼"
            unit = st.objective.get("unit") or self._unit(st.obj_pid)
            parts.append(f"<div style='font-size:13px'><b>{e(self._label(st.obj_pid))}</b>"
                         f"{' [' + e(unit) + ']' if unit else ''} → <b style='color:#0b3d91'>{arrow} {goal}</b></div>")
        rows = []
        for pid, v in st.variables.items():
            unit = v.get("unit") or self._unit(pid)
            rng = f"{fmt_num(v.get('lo'))} … {fmt_num(v.get('hi'))}"
            x0 = f" (başl. {fmt_num(v.get('x0'))})" if v.get("x0") is not None else ""
            rows.append(f"<tr><td>{e(self._label(pid))}</td><td align='right'>&nbsp;{e(rng)}"
                        f"{' ' + e(unit) if unit else ''}{e(x0)}</td></tr>")
        parts.append("<div style='margin-top:4px'><b>Değişkenler</b></div><table cellspacing='0' cellpadding='1'>"
                     + "".join(rows) + "</table>")
        req = getattr(st, "requirements", None) or {}
        if req.get("n"):
            ids = list(req.get("ids") or [])
            idt = (", ".join(ids[:3]) + ("…" if len(ids) > 3 else "")) if ids else ""
            parts.append(f"<div style='margin-top:4px;color:#7a3d0a'><b>İsterler</b>: {int(req['n'])} kısıt"
                         f"{' (' + e(idt) + ')' if idt else ''} — pay ≥ 0</div>")
        if st.constraints:
            cs = []
            for c in st.constraints:
                nm = c.get("name") or getattr(self._par(c.get("pid")), "name", "")
                rid = c.get("req_id")
                tag = f" <span style='color:#b34700'>[{e(str(rid))}]</span>" if rid else ""
                cs.append(f"{e(str(c.get('pid')))} {e(nm)} {e(str(c.get('op', '<=')))} {fmt_num(c.get('value'))}{tag}")
            parts.append("<div style='margin-top:4px'><b>Kısıtlar</b>: " + "; ".join(cs) + "</div>")
        else:
            parts.append("<div style='margin-top:4px'><b>Kısıtlar</b>: yok</div>")
        meth = METHOD_TEXT.get(st.method, st.method or "—")
        keep = {"best": "yalnız en iyi", "all": "hepsi", "none": "hiçbiri"}.get(st.keep, st.keep)
        parts.append(f"<div style='margin-top:4px'><b>Yöntem</b>: {e(meth)} · <b>Bütçe</b>: {st.max_evals or '—'}"
                     f" değerlendirme · <b>Dosyalar</b>: {e(keep)}</div>")
        self.problem.setText("".join(parts))

    def _update_status(self, st: RunState | None = None):
        st = st or self.state
        status = st.status
        if status == "running" and not self.controller.busy and st.source != "events":
            status = "stale"
        fg, bg = STATUS_COLORS.get(status, STATUS_COLORS["idle"])
        self.chip.setText(STATUS_TEXT.get(status, status))
        self.chip.setStyleSheet(f"background:{bg}; color:{fg}; border:1px solid {fg}; border-radius:9px;"
                                " padding:2px 10px; font-weight:bold;")
        n, m = st.n_done, st.max_evals
        self.count.setText(f"Değerlendirme {n} / {m or '?'}")
        self.bar.setValue(int(round(st.fraction() * 1000)))
        self.lbl_elapsed.setText(f"Geçen: <b>{fmt_duration(st.elapsed())}</b>")
        self.lbl_mean.setText(f"Ort. değerlendirme: <b>{fmt_duration(st.mean_eval())}</b>")
        eta = st.eta()
        self.lbl_eta.setText(f"Kalan: <b>{fmt_eta(eta) if st.running else '—'}</b>")
        self.btn_stop.setEnabled(st.running and self.controller.busy)
        if not self.compact:
            self.btn_apply.setEnabled(bool(st.best) and not st.running and not self.controller.busy)

    def _update_current(self, st: RunState):
        cur = st.current
        if not cur:
            self.cur_title.setText("Çalışan değerlendirme yok" if not st.running else "Başlıyor…")
            self.cur_inputs.setText("")
            self.stages.set_stages({}, active=False)
            self.cur_cached.hide()
            self.cur_msg.setText("")
            if not st.running:
                self.residuals.set_fields({}, 0, "Çözüm adımı başladığında canlı kalıntılar burada çizilir")
            return
        done = cur.get("done") or not st.running
        head = f"#{cur.get('eval')}" + (f" / {st.max_evals}" if st.max_evals else "")
        if cur.get("dp_name"):
            head += f" · {cur['dp_name']}"
        head += ("  (durduruldu)" if cur.get("cancelled") else "  (tamamlandı)") if done else ""
        self.cur_title.setText(("Son değerlendirme " if done else "Değerlendirme ") + head)
        ins = cur.get("inputs") or {}
        self.cur_inputs.setText(" &nbsp; ".join(
            f"{html.escape(self._label(k))} = <b>{html.escape(self._fmt_with_unit(k, v))}</b>" for k, v in ins.items()))
        self.cur_cached.setVisible(bool(cur.get("cached")))
        stages = cur.get("stages") or {}
        self.stages.set_stages(stages, cached=bool(cur.get("cached")), active=not done)
        running = [k for k in STAGE_ORDER if str((stages.get(k) or {}).get("state")) == "running"]
        k = running[-1] if running else next((k for k in reversed(STAGE_ORDER) if stages.get(k)), "")
        s = stages.get(k) or {}
        self.cur_msg.setText(f"{STAGE_TITLE.get(k, k)}: {s.get('message')}" if s.get("message") else "")
        if cur.get("cached"):
            self.residuals.set_fields({}, 0, "Önbellekten okundu — bu değerlendirme çözülmedi")
        self.poll_log()

    def current_log(self) -> str:
        cur = self.state.current or {}
        s = (cur.get("stages") or {}).get("solution") or {}
        return str(s.get("log") or "")

    def poll_log(self):
        """Çözüm adımının günlüğünü kuyruktan oku (yalnız yeni baytlar) ve kalıntı grafiğini güncelle."""
        st = self.state
        cur = st.current or {}
        path = self.current_log()
        if not path or cur.get("cached"):
            if cur and not cur.get("cached") and not path:
                self.residuals.set_fields({}, 0, "Çözüm adımı bekleniyor…")
            return False
        key = f"{cur.get('eval')}|{path}"
        tail = st.tails.get(key)
        if tail is None:
            for k in [k for k in st.tails if k != key]:
                del st.tails[k]
            tail = st.tails[key] = LogTail(path)
        if not self.isVisible() and tail.version > 0 and st.running:
            return False                     # görünmezken disk okuma yok (görününce yetişir)
        changed = tail.poll()
        if changed or tail.version == 0:
            lst = tail.last()
            sol = (cur.get("stages") or {}).get("solution") or {}
            finished = cur.get("done") or str(sol.get("state")) in ("uptodate", "failed")
            note = "" if lst else ("Bu değerlendirmenin çözücü günlüğünde kalıntı yok" if finished
                                   else "Çözücü günlüğü bekleniyor…")
            self.residuals.set_fields(tail.fields, tail.iteration, note)
            if lst:
                self.residuals.title = "Kalıntılar · " + Path(path).name
        return changed

    def _columns(self, st: RunState):
        cols = [("eval", "#"), ("_status", "Durum")]
        cols += [(pid, self._label(pid) + (f" [{self._unit(pid)}]" if self._unit(pid) else ""))
                 for pid in st.variables]
        if st.obj_pid:
            u = self._unit(st.obj_pid)
            cols.append(("_obj", f"Amaç {self._label(st.obj_pid)}" + (f" [{u}]" if u else "")))
        if st.constraints:
            cols.append(("_viol", "Kısıt ihlali"))
        cols += [("score", "Skor"), ("duration_s", "Süre"), ("dp_name", "DP")]
        return cols

    def _cell_value(self, st, r, key):
        if key == "_status":
            return self.row_status(r), None
        if key == "_obj":
            v = st.objective_of(r)
            return fmt_num(v, 6), v
        if key == "_viol":
            vio = r.get("violations") or {}
            tot = sum(abs(_f(x) or 0) for x in vio.values()) if isinstance(vio, dict) else 0
            if not vio:
                return ("—" if r.get("feasible", True) else "var"), 0.0 if r.get("feasible", True) else 1.0
            return ", ".join(f"{k}: {fmt_num(x, 3)}" for k, x in vio.items() if _f(x)) or "—", tot
        if key == "duration_s":
            v = _f(r.get(key))
            return ("önbellek" if r.get("cached") and v is None else fmt_duration(v)), v
        if key == "eval":
            return str(r.get("eval", "")), int(r.get("eval") or 0)
        v = r.get(key)
        x = _f(v)
        if key == "score" and x is not None and abs(x) >= 1e29:
            return "—", x
        return (fmt_num(v, 6) if x is not None else ("" if v is None else str(v))), x

    def _update_table(self, st: RunState):
        cols = self._columns(st)
        key = (tuple(c for c, _ in cols), st.run_id, st.source)
        tb = self.table
        sorting = tb.isSortingEnabled()
        tb.setSortingEnabled(False)
        if key != self._rows_key:
            self._rows_key = key
            tb.clear()
            tb.setRowCount(0)
            tb.setColumnCount(len(cols))
            tb.setHorizontalHeaderLabels([h for _, h in cols])
            self._shown: dict[int, int] = {}
        # satırları eval'e göre bul (sıralama sonrası da)
        idx = {}
        for r in range(tb.rowCount()):
            it = tb.item(r, 0)
            if it is not None:
                idx[int(it.data(Qt.UserRole + 1) or 0)] = r
        best = st.best_eval
        for row in st.rows:
            n = int(row.get("eval") or 0)
            r = idx.get(n)
            if r is None:
                r = tb.rowCount()
                tb.insertRow(r)
                idx[n] = r
            for ci, (k, _h) in enumerate(cols):
                text, sv = self._cell_value(st, row, k)
                it = tb.item(r, ci)
                if it is None:
                    it = _Item()
                    tb.setItem(r, ci, it)
                it.setText(text)
                it.setData(Qt.UserRole + 1, sv if sv is not None else text)
                it.setTextAlignment((Qt.AlignRight if k not in ("_status", "dp_name", "_viol") else Qt.AlignLeft)
                                    | Qt.AlignVCenter)
                if ci == 0:
                    it.setData(Qt.UserRole, row.get("eval_dir") or "")
                if row.get("message"):
                    it.setToolTip(str(row.get("message")))
            self._color_row(r, row, n == best)
        tb.setSortingEnabled(sorting)
        if len(st.rows) and tb.rowCount() and (len(st.rows) != getattr(self, "_n_sized", -1)):
            self._n_sized = len(st.rows)
            tb.resizeColumnsToContents()
            tb.horizontalHeader().setStretchLastSection(True)
        n_bad = sum(1 for r in st.rows if not r.get("ok", True))
        n_inf = sum(1 for r in st.rows if r.get("ok", True) and not r.get("feasible", True))
        n_c = sum(1 for r in st.rows if r.get("cached"))
        note = f"{len(st.rows)} değerlendirme"
        if n_inf:
            note += f" · {n_inf} uygunsuz"
        if n_bad:
            note += f" · {n_bad} başarısız"
        if n_c:
            note += f" · {n_c} önbellekten"
        note += " · çift tık: değerlendirmenin dosyaları"
        self.hist_note.setText(note)

    def _color_row(self, r, row, is_best):
        if is_best:
            bg = ROW_BEST
        elif not row.get("ok", True):
            bg = ROW_FAILED
        elif not row.get("feasible", True):
            bg = ROW_INFEASIBLE
        elif row.get("cached"):
            bg = ROW_CACHED
        else:
            bg = None
        for c in range(self.table.columnCount()):
            it = self.table.item(r, c)
            if it is None:
                continue
            it.setBackground(bg if bg is not None else QColor("white"))
            f = it.font()
            f.setBold(is_best)
            it.setFont(f)
            if c == 1:
                it.setForeground(QColor("#1b6e26") if is_best else QColor(
                    "#a1221a" if not row.get("ok", True) else ("#8a5a00" if not row.get("feasible", True)
                                                               else "#1a1a1a")))
                if is_best:
                    it.setText("★ En iyi")

    def _update_charts(self, st: RunState):
        if self.compact:
            return
        rows = st.rows
        obj = st.obj_pid
        u = self._unit(obj) if obj else ""
        self.conv.set_data([st.objective_of(r) for r in rows], [st.is_good(r) for r in rows], st.goal,
                           f"Yakınsama — {self._label(obj)}" if obj else "Yakınsama", [self.tip_for(r) for r in rows],
                           ylabel=(obj + (f" [{u}]" if u else "")) if obj else "", max_evals=st.max_evals)
        vars_ = [(pid, self._label(pid) + (f" [{self._unit(pid)}]" if self._unit(pid) else ""),
                  _f(v.get("lo")), _f(v.get("hi"))) for pid, v in st.variables.items()]
        self.explore.set_data(rows, vars_, (obj, (obj + (f" [{u}]" if u else "")) if obj else ""), st.goal,
                              st.best_eval, self.tip_for)

    def _update_best(self, st: RunState):
        b = st.best
        key = (st.best_eval, st.status, st.run_id, st.source, len(st.end))
        if key == self._best_key:
            return
        self._best_key = key
        self.paths = self.controller.dx_best_paths(self.uid, st) if b or st.end else {}
        if not b:
            self.best_title.setText("<i>Henüz uygun (kısıtları sağlayan) nokta yok</i>")
            self.best_table.setRowCount(0)
        else:
            obj = st.obj_pid
            dp = st.end.get("best_dp") or b.get("dp_name") or ""
            final = "" if st.running else " · <span style='color:#1b6e26'>kesin</span>"
            self.best_title.setText(
                f"<span style='font-size:13px'><b>#{b.get('eval')}</b>"
                + (f" · {html.escape(obj)} = <b style='color:#1b6e26'>"
                   f"{html.escape(self._fmt_with_unit(obj, st.objective_of(b)))}</b>" if obj else "")
                + "</span>" + (f"<br>DP: <b>{html.escape(str(dp))}</b>" if dp else "")
                + (" · <span style='color:#0b3d91'>çalışma sürüyor, değişebilir</span>" if st.running else final))
            items = []
            for pid in st.variables:
                items.append((pid, True))
            for k in b:
                if k in _ROW_META or k in st.variables or str(k).startswith("_") or isinstance(b[k], (dict, list)):
                    continue
                items.append((k, False))
            self.best_table.setRowCount(len(items))
            for i, (pid, is_in) in enumerate(items):
                a = QTableWidgetItem(("▸ " if is_in else "") + self._label(pid))
                v = QTableWidgetItem(self._fmt_with_unit(pid, b.get(pid)))
                v.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if is_in or pid == obj:
                    f = a.font()
                    f.setBold(True)
                    a.setFont(f)
                    v.setFont(f)
                if pid == obj:
                    a.setForeground(QColor("#1b6e26"))
                    v.setForeground(QColor("#1b6e26"))
                self.best_table.setItem(i, 0, a)
                self.best_table.setItem(i, 1, v)
        P = self.paths
        self.btn_geom.setEnabled(bool(P.get("geometry_pcad") or P.get("geometry_step")))
        self.btn_mesh.setEnabled(bool(P.get("mesh_cfg") or P.get("mesh_case")))
        self.btn_case.setEnabled(bool(P.get("solution_case") or P.get("setup_case")))
        self.btn_dir.setEnabled(bool(P.get("dir")))
        self.btn_report.setEnabled(bool(P.get("report")))
        self.btn_csv.setEnabled(bool(P.get("csv")))
        for b_, keys in ((self.btn_geom, ("geometry_pcad", "geometry_step")), (self.btn_mesh, ("mesh_cfg", "mesh_case")),
                         (self.btn_case, ("solution_case", "setup_case")), (self.btn_dir, ("dir",)),
                         (self.btn_report, ("report",)), (self.btn_csv, ("csv",))):
            pth = next((P[k] for k in keys if P.get(k)), "")
            b_.setToolTip(str(pth) if pth else "Bu dosya yok (değerlendirme dosyaları tutulmadı ya da çalışma bitmedi)")

    # ------------------------------------------------------------------ eylemler
    def _row_activated(self, r, _c):
        it = self.table.item(r, 0)
        if it is None:
            return
        n = int(it.data(Qt.UserRole + 1) or 0)
        row = next((x for x in self.state.rows if int(x.get("eval") or 0) == n), {})
        d = row.get("eval_dir") or ""
        best = self.state.best_eval == n
        if d and Path(d).exists():
            self.controller.open_path(d)
        elif best and self.paths.get("dir"):
            self.controller.open_path(self.paths["dir"])
        elif row.get("dp_name") and any(x.name == row["dp_name"] for x in self.controller.project.design_points):
            self.dpRequested.emit(row["dp_name"])
        else:
            self.controller.statusMessage.emit(
                f"#{n}: değerlendirme dosyaları tutulmadı (Dosyaları tut = '{self.state.keep}')")

    def _open_key(self, key):
        pth = self.paths.get(key)
        if pth:
            self.controller.open_path(pth)

    def open_geometry(self):
        P = self.paths
        if P.get("geometry_pcad"):
            return self.controller.open_in_persistcad(P["geometry_pcad"])
        if P.get("geometry_step"):
            return self.controller.open_path(P["geometry_step"])

    def open_mesh(self):
        P = self.paths
        return self.controller.open_in_polymesher(P.get("mesh_cfg") or "", P.get("mesh_case") or "",
                                                  P.get("geometry_step") or "")

    def open_case(self):
        P = self.paths
        case = P.get("solution_case") or P.get("setup_case")
        if case:
            return self.controller.open_in_foamstudio(case)

    def apply_best(self):
        name = self.controller.dx_apply_best(self.uid, self.state)
        if not name:
            return None
        if ask_yes_no(self, "Geçerli tasarım", f"En iyi nokta ({name}) geçerli tasarım (DP0) yapıldı.\n\n"
                                               "Şema şimdi güncellensin mi? (Geometri → Ağ → Kurulum → Çözüm → Sonuçlar)"):
            self.controller.update_project()
        return name
