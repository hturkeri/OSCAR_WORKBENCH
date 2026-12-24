"""Live field display: contours fed from the running solver's memory (no result files).

`LiveFieldMonitor` polls the shared-memory channel written by the `oscarLiveFields` function object
(core/live_fields.py) and emits a frame whenever the solver has published new values.
`LiveFieldDialog` selects what the solver publishes (surface, fields, interval) and how it is drawn.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QStackedWidget, QWidget, QAbstractItemView)

from ..core import live_fields
from ..core.live_fields import LIVE_ALL
from .widgets import FluentDialog, NumEdit, VecEdit, combo, group, set_combo

POLL_MS = 200
VECTOR_FIELDS = ("U",)
CMAPS = ["jet", "turbo", "rainbow", "viridis", "coolwarm", "plasma", "gray", "bwr"]


class LiveFieldMonitor(QObject):
    """Polls the live channel of the current case. Never blocks and never touches case files."""
    frame = Signal(object)             # core.live_fields.LiveFrame
    status = Signal(object)            # core.live_fields.LiveStatus (on change)

    def __init__(self, token_fn, parent=None, poll_ms: int = POLL_MS):
        super().__init__(parent)
        self._token_fn = token_fn
        self._reader: live_fields.LiveReader | None = None
        self._last_status = None
        self._force = False
        self.timer = QTimer(self)
        self.timer.setInterval(poll_ms)
        self.timer.timeout.connect(self.tick)

    def start(self):
        self.timer.start()

    def stop(self):
        self.timer.stop()
        self._close()

    def _close(self):
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    @property
    def reader(self) -> live_fields.LiveReader | None:
        return self._reader

    def current_status(self) -> live_fields.LiveStatus:
        return self._last_status or live_fields.LiveStatus()

    def refresh(self):
        """Re-emit the latest frame on the next tick (display settings changed)."""
        self._force = True

    def request(self, **kwargs) -> bool:
        """Change what the running solver publishes. False when no solver is attached."""
        if self._reader is None or not self.current_status().running:
            return False
        try:
            self._reader.request(**kwargs)
        except (OSError, ValueError):
            return False
        return True

    def tick(self):
        token = self._token_fn() or ""
        if self._reader is not None and self._reader.token != token:
            self._close()
        if not token:
            return
        if self._reader is None:
            self._reader = live_fields.LiveReader(token)
        try:
            st = self._reader.status()
            if self._reader.remove_stale():
                # Solver died without closing the channel: it is dropped so a new run can be picked up.
                self._close()
                st = live_fields.LiveStatus()
            frame = self._reader.poll(force=self._force) if self._reader is not None else None
        except (OSError, ValueError):
            self._close()
            return
        key = (st.attached, st.state, st.run_id, st.gen, st.publish_count, st.message, st.interval, st.pending)
        if self._last_status is None or key != self._status_key:
            self._status_key = key
            self._last_status = st
            self.status.emit(st)
        if frame is not None:
            self._force = False
            self.frame.emit(frame)

    _status_key = None


def status_text(st: live_fields.LiveStatus) -> str:
    if not st.attached:
        return "No solver is publishing live fields."
    head = "Solver running" if st.running else "Solver finished"
    text = f"{head}: {st.ranks} process(es), every {st.interval} iteration(s)"
    if st.publish_count:
        text += f", last update at iteration {st.time_index}"
    if st.pending:
        text += " (request pending)"
    if st.message:
        text += f"\n{st.message}"
    return text


class LiveFieldDialog(FluentDialog):
    display = Signal(dict)
    redraw = Signal(dict)              # only the drawing changed (quantity, colormap ...): no solver request

    def __init__(self, live, field_names: list[str], zones: list[str], state: dict | None = None,
                 centre=None, parent=None):
        super().__init__("Live Field", parent, buttons=("Display", "Close"),
                         help_text="The solver copies the selected fields on the selected surface to shared "
                                   "memory every N iterations and the graphics window is refreshed from that "
                                   "memory. Nothing is written to or read from the case folder, and the solver "
                                   "never waits for the display. Surface, fields and interval can be changed "
                                   "while the solver is running.")
        st = state or {}
        self._centre = centre
        first = live.surfaces[0] if live.surfaces else {}

        g = group("Solver")
        f = g.layout()
        self.enabled = QCheckBox("Publish live fields from solver memory")
        self.enabled.setChecked(bool(live.enabled))
        self.enabled.setToolTip("Adds the oscarLiveFields function object at the next Calculate.")
        f.addRow(self.enabled)
        self.interval = NumEdit(int(live.interval), minimum=1, integer=True)
        f.addRow("Update every (iterations)", self.interval)
        self.auto_show = QCheckBox("Show live contours when the calculation starts")
        self.auto_show.setChecked(bool(live.show))
        f.addRow(self.auto_show)
        self.droplets = QCheckBox("Show spray droplets (parcel positions)")
        self.droplets.setChecked(bool(getattr(live, "droplets", True)))
        self.droplets.setToolTip("Spray cases: the parcels are drawn over the live contours, updated with them.")
        f.addRow(self.droplets)
        self.body.addWidget(g)

        g = group("Surface")
        f = g.layout()
        self.kind = combo([("plane", "Plane (point and normal)"), ("patch", "Boundary zones")],
                          first.get("type", "plane"))
        f.addRow("Type", self.kind)
        self.stack = QStackedWidget()
        plane = QWidget()
        pf = QFormLayout(plane)
        pf.setContentsMargins(0, 0, 0, 0)
        point = first.get("point") or (list(centre) if centre is not None else [0.0, 0.0, 0.0])
        self.point = VecEdit(point)
        row = QHBoxLayout()
        row.addWidget(self.point, 1)
        b = QPushButton("Domain centre")
        b.setEnabled(centre is not None)
        b.clicked.connect(lambda: self.point.setValue(list(self._centre)))
        row.addWidget(b)
        pf.addRow("Point [m]", row)
        self.normal = VecEdit(first.get("normal") or [0.0, 0.0, 1.0])
        row = QHBoxLayout()
        row.addWidget(self.normal, 1)
        for axis, vec in (("X", [1.0, 0.0, 0.0]), ("Y", [0.0, 1.0, 0.0]), ("Z", [0.0, 0.0, 1.0])):
            ab = QPushButton(axis)
            ab.setMaximumWidth(30)
            ab.clicked.connect(lambda _=False, v=vec: self.normal.setValue(v))
            row.addWidget(ab)
        pf.addRow("Normal", row)
        self.stack.addWidget(plane)
        self.zones = QListWidget()
        self.zones.setSelectionMode(QAbstractItemView.ExtendedSelection)
        chosen = set(first.get("patches") or [])
        for z in zones:
            it = QListWidgetItem(z)
            self.zones.addItem(it)
            it.setSelected(z in chosen)
        self.zones.setMaximumHeight(90)
        self.stack.addWidget(self.zones)
        self.stack.setFixedHeight(90)
        f.addRow(self.stack)
        self.kind.currentIndexChanged.connect(lambda *_: self.stack.setCurrentIndex(
            0 if self.kind.currentData() == "plane" else 1))
        self.stack.setCurrentIndex(0 if self.kind.currentData() == "plane" else 1)
        self.body.addWidget(g)

        g = group("Fields")
        f = g.layout()
        self.fields = QListWidget()
        self.fields.setFixedHeight(120)               # several fields stay visible
        names = list(dict.fromkeys([*live.fields, *live_fields.publishable_fields(field_names)]))
        for n in names:
            it = QListWidgetItem(live_fields.FIELD_LABELS.get(n, n))
            it.setData(Qt.UserRole, n)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n in live.fields else Qt.Unchecked)
            self.fields.addItem(it)
        self.fields.itemChanged.connect(self._fill_quantities)
        f.addRow(self.fields)
        self.quantity = combo([])
        self.quantity.setToolTip("Quantity drawn in the graphics window. Every checked field is published; "
                                 "switching here redraws at once from the last published values.")
        f.addRow("Display", self.quantity)
        # Default: every checked field side by side; a single quantity only when the user picked one.
        self._wanted = (st.get("key") or LIVE_ALL) if st.get("picked") else LIVE_ALL
        self._checked = set(self.selected_fields())
        self._fill_quantities()
        self.cmap = combo([(c, c) for c in CMAPS], st.get("cmap", "jet"))
        f.addRow("Colormap", self.cmap)
        self.levels = NumEdit(int(st.get("levels", 20)), minimum=2, integer=True)
        f.addRow("Levels", self.levels)
        self.banded = QCheckBox("Banded colours (off: smooth)")
        self.banded.setChecked(bool(st.get("banded", False)))
        f.addRow(self.banded)
        self.node = QCheckBox("Node values (smooth)")
        self.node.setChecked(st.get("node_values", True))
        f.addRow(self.node)
        self.auto = QCheckBox("Auto range")
        self.auto.setChecked(st.get("auto_range", True))
        f.addRow(self.auto)
        self.vmin = NumEdit(st.get("vmin", 0.0))
        self.vmax = NumEdit(st.get("vmax", 1.0))
        rng = QHBoxLayout()
        rng.addWidget(QLabel("Min"))
        rng.addWidget(self.vmin)
        rng.addWidget(QLabel("Max"))
        rng.addWidget(self.vmax)
        rng.addStretch(1)
        f.addRow(rng)
        self.auto.toggled.connect(self._range_enabled)
        self._range_enabled()
        self.body.addWidget(g)

        for w in (self.quantity, self.cmap):
            w.currentIndexChanged.connect(self._emit_redraw)
        for w in (self.node, self.auto, self.banded):
            w.toggled.connect(self._emit_redraw)

        self.status_label = QLabel(status_text(live_fields.LiveStatus()))
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color:#444;")
        self.body.addWidget(self.status_label)
        self.btns["Display"].setDefault(True)
        self.btns["Display"].clicked.connect(self._emit)
        # Qt opens a dialog at no more than 2/3 of the screen height, which would squeeze the field list.
        self.resize(self.sizeHint())

    def _range_enabled(self, *_):
        self.vmin.setEnabled(not self.auto.isChecked())
        self.vmax.setEnabled(not self.auto.isChecked())

    def selected_fields(self) -> list[str]:
        return [self.fields.item(i).data(Qt.UserRole) for i in range(self.fields.count())
                if self.fields.item(i).checkState() == Qt.Checked]

    def _fill_quantities(self, *_):
        current = self.quantity.currentData() or getattr(self, "_wanted", "")
        checked = set(self.selected_fields())
        added = [n for n in self.selected_fields() if n not in getattr(self, "_checked", checked)]
        self._checked = checked
        if added and current != LIVE_ALL:
            current = added[-1]          # a field just ticked is the one the user wants to see
        self.quantity.blockSignals(True)
        self.quantity.clear()
        if self.selected_fields():
            self.quantity.addItem("All checked fields (side by side)", LIVE_ALL)
        for name in self.selected_fields():
            if name in VECTOR_FIELDS or name.startswith("U"):
                self.quantity.addItem(f"{name} magnitude", name)
                for c in live_fields.COMPONENTS:
                    self.quantity.addItem(f"{name} {c}", f"{name}:{c}")
            else:
                self.quantity.addItem(live_fields.FIELD_LABELS.get(name, name), name)
        self.quantity.blockSignals(False)
        set_combo(self.quantity, current)
        self._emit_redraw()

    def set_status(self, st):
        self.status_label.setText(status_text(st))

    def surfaces(self) -> list[dict]:
        if self.kind.currentData() == "plane":
            normal = self.normal.value()
            if not any(abs(x) > 0 for x in normal):
                normal = [0.0, 0.0, 1.0]
            return [{"name": "live_plane", "type": "plane", "point": self.point.value(), "normal": normal}]
        patches = [it.text() for it in self.zones.selectedItems()]
        return [{"name": "live_zones", "type": "patch", "patches": patches}] if patches else []

    def params(self) -> dict:
        return {"enabled": self.enabled.isChecked(), "interval": int(self.interval.value()),
                "show": self.auto_show.isChecked(), "droplets": self.droplets.isChecked(), "fields": self.selected_fields(), "surfaces": self.surfaces(),
                "draw": {"key": self.quantity.currentData() or LIVE_ALL,
                         "picked": (self.quantity.currentData() or LIVE_ALL) != LIVE_ALL,
                         "cmap": self.cmap.currentData(),
                         "levels": int(self.levels.value()), "node_values": self.node.isChecked(),
                         "banded": self.banded.isChecked(),
                         "auto_range": self.auto.isChecked(), "vmin": self.vmin.value(),
                         "vmax": self.vmax.value()}}

    def _emit(self):
        self.display.emit(self.params())

    def _emit_redraw(self, *_):
        if hasattr(self, "status_label"):          # not while the dialog is being built
            self.redraw.emit(self.params()["draw"])
