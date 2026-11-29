"""Parametre tanımlarından (swirler.params.SPECS) otomatik üretilen giriş paneli."""
from __future__ import annotations

from typing import Dict

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QScrollArea,
                             QSpinBox, QToolBox, QVBoxLayout, QWidget)

from swirler.params import G_REQ, GROUPS, REQ_FLAGS, REQ_KEYS, SPEC_BY_KEY, SPECS, Params, default_params


class ParamPanel(QWidget):
    paramsChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._widgets: Dict[str, QWidget] = {}
        self._labels: Dict[str, QLabel] = {}
        self._block = False
        self._lock = None  # Workbench İsterler kilidi: {"source", "values", "ids"} (salt okunur İsterler grubu)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.toolbox = QToolBox(self)
        lay.addWidget(self.toolbox)
        for grp in GROUPS:
            page = QWidget()
            form = QFormLayout(page)
            form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            form.setContentsMargins(6, 6, 6, 6)
            form.setVerticalSpacing(5)
            for spec in [s for s in SPECS if s.group == grp]:
                w = self._make_widget(spec)
                lbl = QLabel(spec.label)
                lbl.setWordWrap(True)
                tip = spec.tip
                if spec.minimum is not None and spec.kind in ("int", "float"):
                    tip = (tip + "\n" if tip else "") + f"Aralık: {spec.minimum} – {spec.maximum} {spec.unit}"
                if tip:
                    w.setToolTip(tip)
                    lbl.setToolTip(tip)
                form.addRow(lbl, w)
                self._widgets[spec.key] = w
                self._labels[spec.key] = lbl
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            self.toolbox.addItem(scroll, grp)
        self.set_params(default_params())

    # ------------------------------------------------------------------------------
    def _make_widget(self, spec):
        if spec.kind == "bool":
            w = QCheckBox()
            w.toggled.connect(self._changed)
        elif spec.kind == "choice":
            w = QComboBox()
            for val, txt in spec.choices:
                w.addItem(txt, val)
            w.currentIndexChanged.connect(self._changed)
        elif spec.kind == "int":
            w = QSpinBox()
            w.setRange(int(spec.minimum), int(spec.maximum))
            w.setSingleStep(int(spec.step or 1))
            if spec.unit:
                w.setSuffix(f" {spec.unit}")
            w.setKeyboardTracking(False)
            w.valueChanged.connect(self._changed)
        else:
            w = QDoubleSpinBox()
            w.setDecimals(spec.decimals)
            w.setRange(spec.minimum if spec.minimum is not None else -1e9,
                       spec.maximum if spec.maximum is not None else 1e9)
            w.setSingleStep(spec.step or 0.1)
            if spec.unit:
                w.setSuffix(f" {spec.unit}")
            w.setKeyboardTracking(False)
            w.valueChanged.connect(self._changed)
        return w

    def _changed(self, *_):
        if self._block:
            return
        self._update_enabled()
        self.paramsChanged.emit()

    def _update_enabled(self):
        p = self.params()
        for pre in ("prim", "sec"):
            t = p[f"{pre}_type"]
            self._enable(f"{pre}_t", t in ("flat", "curved"))
            self._enable(f"{pre}_inlet_angle", t == "curved")
            self._enable(f"{pre}_w", t == "slot")
            self._enable(f"{pre}_d", t == "hole")
        mode = p.get("inj_mode", "open")
        self._enable("noz_include", mode != "closed")
        self._enable("ferrule_r", mode == "open")
        self._enable("inlet_equal_mode", bool(p.get("inlet_equal", False)))
        for k in ("noz_r", "noz_l_tip"):
            self._enable(k, mode != "closed" and p.noz_include)
        for k in ("cfd_plenum_r", "cfd_plenum_l"):
            self._enable(k, p.cfd_plenum)
        for k in ("cfd_chamber_shape", "cfd_chamber_size", "cfd_chamber_l"):
            self._enable(k, p.cfd_chamber)
        self._enable("ven_lip_t", p.ven_lip_taper > 0)
        jet = bool(p.jet_enable)
        for k in ("jet_feed", "liner_t", "jet_cd", "jet_tg", "jet1_on", "jet2_on"):
            self._enable(k, jet)
        self._enable("jet_stub_l", jet and p.jet_feed == "stub")
        for r in (1, 2):
            on = jet and bool(p[f"jet{r}_on"])
            for k in ("n", "d", "x", "angle"):
                self._enable(f"jet{r}_{k}", on)
            self._enable(f"jet{r}_phase", on and p.cfd_chamber_shape == "round")
        for flag, keys in REQ_FLAGS.items():  # isterler: sınır alanları yalnız ister etkinken düzenlenir
            for k in keys:
                self._enable(k, bool(p[flag]))
        if self._lock is not None:  # Workbench'ten gelen isterler salt okunur
            for k in REQ_KEYS:
                self._enable(k, False)

    def _enable(self, key, on):
        self._widgets[key].setEnabled(on)
        self._labels[key].setEnabled(on)

    # ------------------------------------------------------------------------------
    def params(self) -> Params:
        p = default_params()
        for spec in SPECS:
            w = self._widgets[spec.key]
            if spec.kind == "bool":
                p[spec.key] = w.isChecked()
            elif spec.kind == "choice":
                p[spec.key] = w.currentData()
            elif spec.kind == "int":
                p[spec.key] = int(w.value())
            else:
                p[spec.key] = float(w.value())
        return p

    def set_value(self, key: str, value) -> None:
        """Tek bir parametreyi değiştirir (paramsChanged yayılır)."""
        w = self._widgets[key]
        spec = next(sp for sp in SPECS if sp.key == key)
        if spec.kind == "bool":
            w.setChecked(bool(value))
        elif spec.kind == "choice":
            w.setCurrentIndex(max(w.findData(value), 0))
        else:
            w.setValue(value)

    def set_params(self, p: Params) -> None:
        """Tüm parametreleri uygular. Workbench İsterler kilidi varsa req_* değerleri (ön ayar / JSON ne
        getirirse getirsin) kilit değerleriyle ezilir."""
        self._block = True
        try:
            for spec in SPECS:
                v = p.get(spec.key, spec.default)
                if self._lock is not None and spec.key in REQ_KEYS:
                    v = self._lock["values"].get(spec.key, v)
                self._write_widget(spec, v)
        finally:
            self._block = False
        self._update_enabled()
        self.paramsChanged.emit()

    def _write_widget(self, spec, v) -> None:
        w = self._widgets[spec.key]
        if spec.kind == "bool":
            w.setChecked(bool(v))
        elif spec.kind == "choice":
            w.setCurrentIndex(max(w.findData(v), 0))
        elif spec.kind == "int":
            w.setValue(int(v))
        else:
            w.setValue(float(v))

    # ------------------------------------------------------------------------------
    # Workbench İsterler kilidi (app.py --wb-requirements)
    @property
    def requirements_locked(self) -> bool:
        return self._lock is not None

    @property
    def requirements_source(self) -> str:
        return self._lock["source"] if self._lock else ""

    def requirement_ids(self) -> Dict[str, str]:
        """İster anahtarı ('req_max_od' …) → Workbench ister kimliği (kilitliyken)."""
        return dict(self._lock["ids"]) if self._lock else {}

    def lock_requirements(self, values: dict, source: str = "", ids: dict = None) -> None:
        """İsterler grubunu Workbench değerleriyle kilitler: değerler uygulanır, alanlar devre dışı kalır, grup
        başlığı 'Workbench'ten — <kaynak>' olur, ipuçlarına ister kimliği eklenir. values'ta olmayan etkinlik
        anahtarı: sınır anahtarlarının hepsi verilmişse etkin, aksi halde devre dışı; olmayan sınırlar varsayılan
        kalır. ids anahtarları sınır, etkinlik ('…_on') ya da ister ('req_dp') anahtarı olabilir."""
        vals = {}
        for k, v in (values or {}).items():
            spec = SPEC_BY_KEY.get(k)
            if spec is None or k not in REQ_KEYS:
                continue
            vals[k] = bool(v) if spec.kind == "bool" else (int(round(float(v))) if spec.kind == "int" else float(v))
        for flag, keys in REQ_FLAGS.items():
            if flag not in vals:
                vals[flag] = all(k in vals for k in keys)
        source = str(source or "").strip()
        ids = {str(k): str(v) for k, v in (ids or {}).items() if v}
        # ister kimliğini ister anahtarına (req_xxx) ve her ilgili alana yay
        by_req = {}
        for flag, keys in REQ_FLAGS.items():
            rk = flag[:-3]
            cand = [rk, flag] + list(keys)
            ident = next((ids[c] for c in cand if c in ids), "")
            if ident:
                by_req[rk] = ident
                for c in cand:
                    ids.setdefault(c, ident)
        self._lock = {"source": source, "values": vals, "ids": ids, "by_req": by_req}
        title = "Workbench'ten" + (f" — {source}" if source else "")
        idx = list(GROUPS).index(G_REQ)
        self.toolbox.setItemText(idx, f"{G_REQ}  ·  {title}")
        self.toolbox.setItemToolTip(idx, "Bu isterler Workbench İsterler hücresinden gelir ve burada salt okunurdur; "
                                          "değiştirmek için Workbench'te İsterler hücresini düzenleyin.")
        for k in REQ_KEYS:
            ident = ids.get(k)
            extra = (f"İster kimliği: {ident}\n" if ident else "") + f"Workbench'ten ({source or 'İsterler'}): salt okunur"
            base = SPEC_BY_KEY[k].tip
            if SPEC_BY_KEY[k].minimum is not None and SPEC_BY_KEY[k].kind in ("int", "float"):
                base = (base + "\n" if base else "") + f"Aralık: {SPEC_BY_KEY[k].minimum} – {SPEC_BY_KEY[k].maximum} {SPEC_BY_KEY[k].unit}"
            tip = (extra + ("\n" + base if base else ""))
            self._widgets[k].setToolTip(tip)
            self._labels[k].setToolTip(tip)
        self.set_params(self.params())
