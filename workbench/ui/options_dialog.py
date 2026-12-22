"""Araçlar ▸ Seçenekler: bileşen araç yolları (WorkbenchSettings)."""
from __future__ import annotations

import dataclasses
import json

from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

LABELS = {
    "persistcad_dir": "persistCAD dizini",
    "mesher_dir": "MiHAD Mesher dizini",
    "solver_dir": "MiHAD CFD dizini (emekli; eski projeler)",
    "mesher_python": "MiHAD Mesher arayüzü Python",
    "solver_python": "MiHAD CFD Python",
    "swirler_dir": "Swirler Designer dizini",
    "swirler_python": "Swirler Designer Python",
    "mitcad_dir": "MitCad dizini",
    "nprocs": "İşlemci sayısı",
    "keep_dp_files": "Tasarım noktası dosyalarını sakla",
    "extra": "Ek seçenekler (JSON)",
}


PLACEHOLDERS = {
    "mesher_python": "(otomatik: Workbench ortamı (PyQt5+vtk) > <MiHAD Mesher dizini>\\.venv > Downloads\\Claude_Mesher_BL\\.venv)",
    "solver_python": "(otomatik: MiHAD CFD ortamı > Workbench ortamı)",
    "swirler_python": "(otomatik: Workbench ortamı (cadquery-ocp) > <Swirler dizini>\\.venv > python)",
}


class OptionsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Seçenekler")
        self.setObjectName("optionsDialog")
        self.resize(640, 420)
        self.settings = settings
        self.editors: dict[str, QWidget] = {}
        lay = QVBoxLayout(self)
        box = QGroupBox("Araç yolları ve çalışma seçenekleri")
        form = QFormLayout(box)
        try:
            from workbench.core.settings import bundled_dir
            root = bundled_dir("persistcad").parent
            info = QLabel(f"Gömülü bileşenler: {root}" + ("" if root.is_dir() else "  (klasör yok)") +
                          "\n\"Varsayılana dön\" bu klasörleri (persistcad, polymesher, oscar, swirler, mitcad) seçer; Python alanları "
                          "boşsa otomatik bulunur.")
            info.setObjectName("optBundledInfo")
            info.setWordWrap(True)
            form.addRow(info)
        except Exception:  # noqa: BLE001
            pass
        flds = dataclasses.fields(settings) if dataclasses.is_dataclass(settings) else []
        for f in flds:
            v = getattr(settings, f.name)
            label = LABELS.get(f.name, f.name)
            if isinstance(v, bool):
                w = QCheckBox()
                w.setChecked(v)
                form.addRow(label, w)
            elif isinstance(v, int):
                w = QSpinBox()
                w.setRange(1, 1024)
                w.setValue(v)
                form.addRow(label, w)
            elif isinstance(v, dict):
                w = QPlainTextEdit(json.dumps(v, indent=1, ensure_ascii=False))
                w.setMaximumHeight(80)
                form.addRow(label, w)
            else:
                w = QLineEdit(str(v))
                if f.name in PLACEHOLDERS:
                    w.setPlaceholderText(PLACEHOLDERS[f.name])
                row = QWidget()
                h = QHBoxLayout(row)
                h.setContentsMargins(0, 0, 0, 0)
                h.addWidget(w, 1)
                b = QPushButton("…")
                b.setFixedWidth(28)
                is_dir = f.name.endswith("_dir")
                b.clicked.connect(lambda _=False, w=w, d=is_dir: self._browse(w, d))
                h.addWidget(b)
                form.addRow(label, row)
            w.setObjectName(f"opt_{f.name}")
            self.editors[f.name] = w
        lay.addWidget(box)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).setText("Varsayılana dön")
        bb.button(QDialogButtonBox.RestoreDefaults).setToolTip("Gömülü bileşen klasörlerini ve varsayılan seçenekleri "
                                                               "geri yükler (Tamam ile kaydedilir)")
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._defaults)
        bb.button(QDialogButtonBox.Cancel).setText("İptal")
        bb.button(QDialogButtonBox.Ok).setText("Tamam")
        lay.addWidget(bb)

    def _browse(self, w: QLineEdit, is_dir: bool):
        if is_dir:
            p = QFileDialog.getExistingDirectory(self, "Dizin seç", w.text())
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Dosya seç", w.text())
        if p:
            w.setText(p)

    def _defaults(self):
        d = type(self.settings)()
        self._load(d)

    def _load(self, s):
        for name, w in self.editors.items():
            v = getattr(s, name)
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QSpinBox):
                w.setValue(int(v))
            elif isinstance(w, QPlainTextEdit):
                w.setPlainText(json.dumps(v, indent=1, ensure_ascii=False))
            else:
                w.setText(str(v))

    def apply(self):
        """Düzenleyici değerlerini ayarlar nesnesine yaz (kaydetmeden)."""
        for name, w in self.editors.items():
            if isinstance(w, QCheckBox):
                setattr(self.settings, name, w.isChecked())
            elif isinstance(w, QSpinBox):
                setattr(self.settings, name, w.value())
            elif isinstance(w, QPlainTextEdit):
                try:
                    setattr(self.settings, name, json.loads(w.toPlainText() or "{}"))
                except ValueError:
                    pass
            else:
                setattr(self.settings, name, w.text())
        return self.settings
