"""Tool strips around the 3D view and the data tabs of its header.

ToolStrip: a narrow row / column of icon buttons next to the graphics area; the window uses one horizontal strip
above the 3D view (selection, camera, display and visibility tools). Every button is bound to an existing QAction of the main
window, so the enabled state, the reason tooltip (pmgui.rules) and the shortcut are the same as in the menus and
the ribbon. Styles live in pmgui/theme.py (#toolStrip, #toolStripButton, #toolStripSep, #viewTabs)."""
from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt


class ToolStrip(QtWidgets.QFrame):
    def __init__(self, sizes, orientation=Qt.Vertical, parent=None):
        super().__init__(parent)
        self.setObjectName("toolStrip")
        self.sizes = sizes
        self.orientation = orientation
        self.side = sizes.control_h
        vertical = orientation == Qt.Vertical
        self._lay = QtWidgets.QVBoxLayout(self) if vertical else QtWidgets.QHBoxLayout(self)
        self._lay.setContentsMargins(2, 2, 2, 2)
        self._lay.setSpacing(1)
        self._lay.addStretch(1)
        self.buttons = {}  # action -> button
        if vertical:
            self.setFixedWidth(self.side + 4)
        else:
            self.setFixedHeight(self.side + 4)

    def _insert(self, w):
        self._lay.insertWidget(self._lay.count() - 1, w)  # before the trailing stretch
        return w

    def add_action(self, action, text=None):
        """Icon button of an action; with text, a text-only button (axis views: +X, -Y, ...)."""
        b = QtWidgets.QToolButton()
        b.setObjectName("toolStripButton")
        b.setDefaultAction(action)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.TabFocus)
        b.setIconSize(QtCore.QSize(self.sizes.icon + 2, self.sizes.icon + 2))
        b.setFixedSize(self.side, self.side)
        if text is not None:
            b.setToolButtonStyle(Qt.ToolButtonTextOnly)
            b.setText(text)
            action.changed.connect(lambda b=b, t=text: b.text() == t or b.setText(t))
        else:
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        b.setAccessibleName(action.text().replace("&", ""))
        self.buttons[action] = b
        return self._insert(b)

    def add_separator(self):
        s = QtWidgets.QFrame()
        s.setObjectName("toolStripSep")
        if self.orientation == Qt.Vertical:
            s.setFixedHeight(1)
        else:
            s.setFixedWidth(1)
        return self._insert(s)

    def add_widget(self, w, stretch=0):
        self._lay.insertWidget(self._lay.count() - 1, w, stretch)
        return w

    def actions_on_strip(self):
        return list(self.buttons)


class ViewTabs(QtWidgets.QTabBar):
    """Data tabs in the header of the graphics window (Geometri / Yüzey ağı / Hacim ağı), kept in step with the
    'Veri' combo box of the ribbon: both show and change the same display mode."""

    def __init__(self, combo, parent=None):
        super().__init__(parent)
        self.setObjectName("viewTabs")
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Gösterilen veri sekmeleri")
        self.combo = combo
        for i in range(combo.count()):
            self.addTab(combo.itemText(i))
        self.setCurrentIndex(combo.currentIndex())
        self.currentChanged.connect(self._to_combo)
        combo.currentIndexChanged.connect(self._from_combo)

    def _to_combo(self, i):
        if i != self.combo.currentIndex():
            self.combo.setCurrentIndex(i)

    def _from_combo(self, i):
        if i != self.currentIndex():
            self.setCurrentIndex(i)
