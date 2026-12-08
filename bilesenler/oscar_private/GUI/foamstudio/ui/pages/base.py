"""Task page base class."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QScrollArea, QFrame, QHBoxLayout, \
    QToolButton

from ..icons import icon


class TaskPage(QWidget):
    title = "Task Page"
    help_text = ""

    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self._loading = False
        self.setObjectName("TaskPage")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        outer.setSpacing(2)
        hdr = QHBoxLayout()
        t = QLabel(self.title)
        t.setObjectName("TaskTitle")
        hdr.addWidget(t)
        hdr.addStretch(1)
        if self.help_text:
            hb = QToolButton()
            hb.setIcon(icon("help"))
            hb.setToolTip("Help")
            hb.setAutoRaise(True)
            hb.clicked.connect(self._help)
            hdr.addWidget(hb)
        outer.addLayout(hdr)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("TaskPage")
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(2, 2, 2, 2)
        self.lay.setSpacing(6)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        self.build()
        self.lay.addStretch(1)

    def _help(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, f"Help - {self.title}", self.help_text)

    @property
    def m(self):
        return self.mw.model

    def build(self):
        pass

    def load(self):
        pass

    def refresh(self):
        self._loading = True
        try:
            self.load()
        finally:
            self._loading = False

    def changed(self, *args):
        if not self._loading:
            self.apply()
            self.mw.set_dirty()

    def apply(self):
        pass
