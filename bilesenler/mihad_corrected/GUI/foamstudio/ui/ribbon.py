"""Ribbon toolbar (tabs with titled groups of small/large buttons)."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QGridLayout, QLabel,
                               QToolButton, QTabBar, QStackedWidget, QMenu, QFrame, QSizePolicy)

from .icons import icon


class RibbonGroup(QFrame):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonGroup")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 6, 2)
        lay.setSpacing(1)
        lbl = QLabel(title)
        lbl.setObjectName("RibbonGroupTitle")
        lay.addWidget(lbl)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(2)
        self.grid.setVerticalSpacing(0)
        lay.addLayout(self.grid)
        lay.addStretch(1)
        self._row = 0
        self._col = 0
        self.buttons: dict[str, QToolButton] = {}

    def add_button(self, text: str, icon_name: str | None = None,
                   callback: Callable | None = None, tooltip: str = "",
                   large: bool = False, menu: QMenu | None = None,
                   checkable: bool = False) -> QToolButton:
        b = QToolButton(self)
        b.setText(text)
        if icon_name:
            b.setIcon(icon(icon_name))
        if large:
            b.setIconSize(QSize(28, 28))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setMinimumWidth(56)
            if self._row != 0:
                self._col += 1
                self._row = 0
            self.grid.addWidget(b, 0, self._col, 3, 1)
            self._col += 1
        else:
            b.setIconSize(QSize(16, 16))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            self.grid.addWidget(b, self._row, self._col)
            self._row += 1
            if self._row >= 3:
                self._row = 0
                self._col += 1
        if tooltip:
            b.setToolTip(tooltip)
        if menu is not None:
            b.setMenu(menu)
            b.setPopupMode(QToolButton.InstantPopup)
        elif callback is not None:
            b.clicked.connect(lambda *_: callback())
        b.setCheckable(checkable)
        self.buttons[text] = b
        return b

    def add_widget(self, w: QWidget, span: int = 1):
        self.grid.addWidget(w, self._row, self._col, span, 1)
        self._row += span
        if self._row >= 3:
            self._row = 0
            self._col += 1


class RibbonPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonPage")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(2, 0, 2, 0)
        self.lay.setSpacing(0)
        self.lay.addStretch(1)
        self.groups: dict[str, RibbonGroup] = {}

    def add_group(self, title: str) -> RibbonGroup:
        g = RibbonGroup(title, self)
        self.lay.insertWidget(self.lay.count() - 1, g)
        self.groups[title] = g
        return g


class Ribbon(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonBar")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        top = QWidget(self)
        top.setObjectName("RibbonTabs")
        h = QHBoxLayout(top)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.file_button = QToolButton(top)
        self.file_button.setObjectName("FileButton")
        self.file_button.setText("File")
        self.file_button.setPopupMode(QToolButton.InstantPopup)
        h.addWidget(self.file_button)
        self.tabs = QTabBar(top)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        h.addWidget(self.tabs)
        h.addStretch(1)
        self.right = QHBoxLayout()
        self.right.setContentsMargins(0, 0, 6, 0)
        h.addLayout(self.right)
        v.addWidget(top)
        self.stack = QStackedWidget(self)
        self.stack.setFixedHeight(86)
        v.addWidget(self.stack)
        self.tabs.currentChanged.connect(self.stack.setCurrentIndex)
        self.pages: dict[str, RibbonPage] = {}

    def set_file_menu(self, menu: QMenu):
        self.file_button.setMenu(menu)

    def add_tab(self, title: str) -> RibbonPage:
        page = RibbonPage(self)
        self.stack.addWidget(page)
        self.tabs.addTab(title)
        self.pages[title] = page
        return page

    def add_right_widget(self, w: QWidget):
        self.right.addWidget(w)
