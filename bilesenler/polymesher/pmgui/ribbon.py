"""Light, dense ribbon below the menu bar: titled groups of tool buttons and small controls.
The ribbon scrolls horizontally when the window is narrower than its content."""
from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt

from . import icons


class RibbonGroup(QtWidgets.QFrame):
    """A titled group (title on top, as in the reference). Content is placed on a grid."""

    def __init__(self, title, sizes, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbonGroup")
        self.sizes = sizes
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(sizes.margin, 2, sizes.margin, 3)
        v.setSpacing(2)
        self.title = QtWidgets.QLabel(title)
        self.title.setObjectName("ribbonTitle")
        self.title.setAlignment(Qt.AlignHCenter)
        v.addWidget(self.title)
        self.grid = QtWidgets.QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(sizes.spacing)
        self.grid.setVerticalSpacing(2)
        v.addLayout(self.grid)
        v.addStretch(1)

    def add(self, w, row, col, rowspan=1, colspan=1, align=None):
        if align is None:
            self.grid.addWidget(w, row, col, rowspan, colspan)
        else:
            self.grid.addWidget(w, row, col, rowspan, colspan, align)
        return w


def ribbon_button(action, sizes, large=False, text=None):
    """Tool button bound to an action (enabled state, tooltip and check state follow the action)."""
    b = QtWidgets.QToolButton()
    b.setObjectName("ribbonButton")
    b.setDefaultAction(action)
    b.setAutoRaise(True)
    if large:
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setIconSize(QtCore.QSize(sizes.ribbon_icon, sizes.ribbon_icon))
    else:
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if (text or action.text()) and not action.icon().isNull()
                             else Qt.ToolButtonTextOnly if action.icon().isNull() else Qt.ToolButtonIconOnly)
        b.setIconSize(QtCore.QSize(sizes.icon, sizes.icon))
        b.setFixedHeight(sizes.control_h)
    if text is not None:
        # the action keeps its long menu text; tool buttons show the short icon text
        action.setIconText(text)
    # an explicit minimum width would replace the minimum size hint (text elided): never below the hint
    if large:
        b.setMinimumWidth(max(sizes.em(3.0), b.sizeHint().width()))
    b.setAccessibleName(action.text().replace("&", ""))
    return b


class Ribbon(QtWidgets.QScrollArea):
    def __init__(self, sizes, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbon")
        self.sizes = sizes
        self.inner = QtWidgets.QWidget()
        self.inner.setObjectName("ribbonInner")
        self.row = QtWidgets.QHBoxLayout(self.inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(0)
        self.row.addStretch(1)
        self.setWidget(self.inner)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.groups = []
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def add_group(self, title):
        g = RibbonGroup(title, self.sizes)
        self.row.insertWidget(self.row.count() - 1, g)
        self.groups.append(g)
        return g

    def content_height(self):
        return self.inner.minimumSizeHint().height()

    def _fit_height(self):
        h = self.content_height()
        if self.inner.minimumSizeHint().width() > self.viewport().width() + 1 or \
                self.inner.minimumSizeHint().width() > self.width():
            h += self.horizontalScrollBar().sizeHint().height()
        h += 1  # bottom border
        if self.height() != h:
            self.setFixedHeight(h)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        QtCore.QTimer.singleShot(0, self._fit_height)

    def showEvent(self, ev):
        super().showEvent(ev)
        self._fit_height()


def axis_icon_text(name):
    return {"+X": "+X", "-X": "−X", "+Y": "+Y", "-Y": "−Y", "+Z": "+Z", "-Z": "−Z"}.get(name, name)


__all__ = ["Ribbon", "RibbonGroup", "ribbon_button", "icons"]
