"""Şerit (ribbon) menü: sekmeli araç çubuğu.

Yapı TabToolbar kütüphanesindeki (github.com/Qt-Widgets/Best-Ribbon-Tab-Toolbar) düzeni izler, PySide6 ile
yeniden yazılmıştır (o kütüphane C++/LGPL'dir; buraya kodu alınmamıştır):

    RibbonBar  ▸  RibbonPage (sekme)  ▸  RibbonGroup (altında adı yazan grup)  ▸  büyük / küçük düğmeler

- Büyük düğme: 32 px simge, altında (en çok iki satır) yazı. Küçük düğmeler üçerli sütunlar hâlinde dizilir.
- Düğmeler QAction'a bağlıdır: etkinlik, işaret durumu, simge ve ipucu eylemden gelir; şeritteki yazı
  (``label``) eylemin menüdeki yazısından ayrı ve kısa olabilir.
- Şerit daraltılabilir (yalnız sekme adları kalır): sağ üstteki ok, sekmeye çift tık ya da Ctrl+F1.
  Daraltılmışken bir sekmeye tıklamak sayfayı geçici açar; bir düğmeye basınca ya da şeridin dışına
  tıklayınca yeniden kapanır.
- ``RibbonBar.actions()`` şeritteki tüm eylemleri verir (testler ve canlı MCP "toolbar" kapsamı bunu kullanır).
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QScrollArea,
                               QSizePolicy, QStackedWidget, QTabBar, QToolButton, QVBoxLayout, QWidget)

from .icons import action_icon

LARGE_ICON = 32
SMALL_ICON = 16
ROWS = 3                     # küçük düğme sütununda satır sayısı
CONTENT_H = 70               # grup içeriğinin yüksekliği (büyük düğme = 3 küçük düğme)

STYLE = """
#ribbon { background: #f0f2f5; }
#ribbonTabs { background: transparent; }
#ribbonTabs::tab { padding: 4px 14px; margin: 0; background: transparent; border: 1px solid transparent;
                   border-bottom: none; color: #12283a; }
#ribbonTabs::tab:hover { background: #e3e9f2; }
#ribbonTabs::tab:selected { background: #fafbfd; border-color: #c9ced6; border-top: 2px solid #246bfd;
                            color: #1a56c4; }
#ribbonPages { background: #fafbfd; border-top: 1px solid #c9ced6; border-bottom: 1px solid #c9ced6; }
#ribbonPages QScrollArea, #ribbonPage { background: transparent; border: none; }
#ribbonGroupTitle { color: #5b6878; font-size: 8pt; padding: 0 4px 1px 4px; }
#ribbonSeparator { color: #d5dae2; }
#ribbon QToolButton { border: 1px solid transparent; border-radius: 3px; padding: 1px 3px; color: #12283a;
                      background: transparent; }
#ribbon QToolButton:hover { background: #dde8fb; border-color: #a9c3f5; }
#ribbon QToolButton:pressed { background: #c9dafa; border-color: #7da2ee; }
#ribbon QToolButton:checked { background: #e1eafb; border-color: #a9c3f5; }
#ribbon QToolButton:disabled { color: #9aa3af; }
#ribbon QToolButton::menu-indicator { subcontrol-origin: padding; subcontrol-position: bottom center; }
#ribbon QToolButton[ribbonSize="small"] { padding: 1px 5px 1px 3px; }
#ribbon QToolButton[ribbonSize="small"]::menu-indicator { subcontrol-position: center right; }
#ribbon QToolButton::menu-button { border: none; width: 14px; }
"""


class RibbonButton(QToolButton):
    """QAction'a bağlı şerit düğmesi; şeritteki yazı eylemin yazısından bağımsız tutulur."""

    def __init__(self, action: QAction, label: str | None = None, large: bool = True, parent=None):
        super().__init__(parent)
        self._label = label
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setProperty("ribbonSize", "large" if large else "small")
        if large:
            self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            self.setIconSize(QSize(LARGE_ICON, LARGE_ICON))
            self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Expanding)
            self.setMinimumWidth(52)
        else:
            self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            self.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
            self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
            self.setFixedHeight(CONTENT_H // ROWS - 1)
        self.setObjectName("rb_" + (action.objectName() or action.text()))
        self.setDefaultAction(action)
        self._sync()

    def _sync(self):
        a = self.defaultAction()
        if a is None:
            return
        if self._label is not None and self.text() != self._label:
            self.setText(self._label)
        full = a.text().replace("&", "").rstrip("…")
        tip = a.toolTip().rstrip("…") or full          # ipucu verilmemişse Qt eylemin yazısını döndürür
        if tip != full and not tip.startswith(full):
            tip = f"{full} — {tip}"
        sc = a.shortcut().toString()
        self.setToolTip(f"{tip} ({sc})" if sc else tip)

    def actionEvent(self, e):
        super().actionEvent(e)
        if e.type() == QEvent.ActionChanged and e.action() is self.defaultAction():
            self._sync()


class RibbonGroup(QWidget):
    """Altında adı yazan düğme grubu."""

    def __init__(self, title: str, bar: "RibbonBar", parent=None):
        super().__init__(parent)
        self.setObjectName("ribbonGroup")
        self.title = title
        self._bar = bar
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 0)
        lay.setSpacing(1)
        self._row = QHBoxLayout()
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(1)
        holder = QWidget()
        holder.setLayout(self._row)
        holder.setFixedHeight(CONTENT_H)
        lay.addWidget(holder)
        lab = QLabel(title)
        lab.setObjectName("ribbonGroupTitle")
        lab.setAlignment(Qt.AlignCenter)
        lay.addWidget(lab)
        self._grid: QGridLayout | None = None
        self._grid_count = 0

    # ---- düğme ekleme
    def add_large(self, action: QAction, label: str | None = None, menu: QMenu | None = None,
                  popup=QToolButton.MenuButtonPopup) -> RibbonButton:
        """Büyük düğme. ``menu`` verilirse düğme açılır menülüdür (``popup``: MenuButtonPopup = düğme + ok,
        InstantPopup = düğmenin tamamı menüyü açar)."""
        self._grid = None
        b = RibbonButton(action, label, large=True)
        if menu is not None:
            b.setMenu(menu)
            b.setPopupMode(popup)
        self._row.addWidget(b)
        self._bar._register(action, b)
        return b

    def add_small(self, action: QAction, label: str | None = None) -> RibbonButton:
        """Küçük düğme; art arda eklenenler üçerli sütunlara dizilir."""
        if self._grid is None:
            self._grid = QGridLayout()
            self._grid.setContentsMargins(0, 0, 0, 0)
            self._grid.setHorizontalSpacing(1)
            self._grid.setVerticalSpacing(0)
            self._grid_count = 0
            self._row.addLayout(self._grid)
        b = RibbonButton(action, label, large=False)
        self._grid.addWidget(b, self._grid_count % ROWS, self._grid_count // ROWS, Qt.AlignLeft | Qt.AlignVCenter)
        self._grid_count += 1
        self._bar._register(action, b)
        return b

    def add_widget(self, w: QWidget) -> QWidget:
        self._grid = None
        self._row.addWidget(w)
        return w


class _PageScroll(QScrollArea):
    """Sayfa pencereye sığmazsa kırpılır; fare tekerleği yatay kaydırır."""

    def __init__(self, page: QWidget):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(page)
        self.viewport().setAutoFillBackground(False)

    def wheelEvent(self, e):
        sb = self.horizontalScrollBar()
        if sb.maximum() > 0:
            d = e.angleDelta().y() or e.angleDelta().x()
            sb.setValue(sb.value() - d // 2)
            e.accept()
        else:
            e.ignore()

    def minimumSizeHint(self):
        return QSize(0, self.widget().minimumSizeHint().height())


class RibbonPage(QWidget):
    """Bir sekmenin içeriği: soldan sağa gruplar."""

    def __init__(self, title: str, name: str, bar: "RibbonBar"):
        super().__init__()
        self.setObjectName("ribbonPage")
        self.title = title
        self.name = name
        self._bar = bar
        self.groups: list[RibbonGroup] = []
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(2, 0, 2, 0)
        self._lay.setSpacing(0)
        self._lay.addStretch(1)

    def add_group(self, title: str) -> RibbonGroup:
        g = RibbonGroup(title, self._bar)
        n = self._lay.count() - 1                    # sondaki esnek boşluğun önüne
        if self.groups:
            sep = QFrame()
            sep.setObjectName("ribbonSeparator")
            sep.setFrameShape(QFrame.VLine)
            sep.setFrameShadow(QFrame.Plain)
            self._lay.insertWidget(n, sep)
            n += 1
        self._lay.insertWidget(n, g)
        self.groups.append(g)
        return g

    def group(self, title: str) -> RibbonGroup | None:
        return next((g for g in self.groups if g.title == title), None)


class RibbonBar(QWidget):
    """Sekmeli şerit. ``add_page`` ile sayfa, sayfada ``add_group`` ile grup, grupta ``add_large`` /
    ``add_small`` ile düğme eklenir."""

    collapsedChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbon")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(STYLE)
        self.pages: list[RibbonPage] = []
        self.buttons: dict[str, list[RibbonButton]] = {}      # eylem objectName -> düğmeler
        self._collapsed = False
        self._peek = False                                    # daraltılmışken sayfa geçici açık
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(4, 2, 4, 0)
        head.setSpacing(2)
        self.tabbar = QTabBar()
        self.tabbar.setObjectName("ribbonTabs")
        self.tabbar.setDrawBase(False)
        self.tabbar.setExpanding(False)
        self.tabbar.setUsesScrollButtons(False)
        self.tabbar.setFocusPolicy(Qt.NoFocus)
        self.tabbar.installEventFilter(self)
        head.addWidget(self.tabbar)
        head.addStretch(1)
        self.act_collapse = QAction("Şeridi Daralt", self, checkable=True)
        self.act_collapse.setObjectName("actRibbonCollapse")
        self.act_collapse.setShortcut("Ctrl+F1")
        self.act_collapse.setToolTip("Şeridi daralt / genişlet: yalnız sekme adları kalır")
        self.act_collapse.setIcon(action_icon("ribbon_collapse"))
        self.act_collapse.toggled.connect(self.set_collapsed)
        self.collapse_button = QToolButton()
        self.collapse_button.setObjectName("ribbonCollapseButton")
        self.collapse_button.setAutoRaise(True)
        self.collapse_button.setFocusPolicy(Qt.NoFocus)
        self.collapse_button.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        self.collapse_button.setDefaultAction(self.act_collapse)
        self.collapse_button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        head.addWidget(self.collapse_button)
        lay.addLayout(head)
        self.stack = QStackedWidget()
        self.stack.setObjectName("ribbonPages")
        self.stack.setAttribute(Qt.WA_StyledBackground, True)
        lay.addWidget(self.stack)
        self.tabbar.currentChanged.connect(self.stack.setCurrentIndex)
        self.tabbar.tabBarClicked.connect(self._tab_clicked)
        self.tabbar.tabBarDoubleClicked.connect(lambda _i: self.act_collapse.toggle())

    # ---- kurulum
    def add_page(self, title: str, name: str | None = None) -> RibbonPage:
        page = RibbonPage(title, name or title, self)
        self.pages.append(page)
        self.stack.addWidget(_PageScroll(page))
        self.tabbar.addTab(title)
        return page

    def page(self, name: str) -> RibbonPage | None:
        return next((p for p in self.pages if name in (p.name, p.title)), None)

    def set_current_page(self, name: str) -> bool:
        for i, p in enumerate(self.pages):
            if name in (p.name, p.title):
                self.tabbar.setCurrentIndex(i)
                return True
        return False

    def current_page(self) -> RibbonPage | None:
        i = self.tabbar.currentIndex()
        return self.pages[i] if 0 <= i < len(self.pages) else None

    def _register(self, action: QAction, button: RibbonButton):
        if action not in self.actions():
            self.addAction(action)                # düz QWidget: yalnız listeye girer, düğme üretmez
        self.buttons.setdefault(action.objectName() or action.text(), []).append(button)
        action.triggered.connect(self._after_trigger)

    def button(self, action_name: str) -> RibbonButton | None:
        b = self.buttons.get(action_name)
        return b[0] if b else None

    # ---- daraltma
    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, on: bool):
        on = bool(on)
        self._end_peek()
        if on == self._collapsed:
            return
        self._collapsed = on
        self.stack.setVisible(not on)
        if self.act_collapse.isChecked() != on:
            self.act_collapse.setChecked(on)
        self.act_collapse.setIcon(action_icon("ribbon_expand" if on else "ribbon_collapse"))
        self.act_collapse.setText("Şeridi Genişlet" if on else "Şeridi Daralt")
        self.collapsedChanged.emit(on)

    def _tab_clicked(self, i: int):
        if not self._collapsed or i < 0:
            return
        if self._peek and i == self.stack.currentIndex():
            self._end_peek()
            return
        self._peek = True
        self.stack.setCurrentIndex(i)
        self.stack.show()
        QApplication.instance().installEventFilter(self)

    def _end_peek(self):
        if not self._peek:
            return
        self._peek = False
        QApplication.instance().removeEventFilter(self)
        if self._collapsed:
            self.stack.hide()

    def _after_trigger(self, *_):
        if self._peek and self.sender() is not self.act_collapse:
            self._end_peek()

    def eventFilter(self, obj, e):
        if self._peek and e.type() == QEvent.MouseButtonPress:
            w = QApplication.widgetAt(QCursor.pos())
            inside = False
            while w is not None:
                if w is self or isinstance(w, QMenu):
                    inside = True
                    break
                w = w.parentWidget()
            if not inside:
                self._end_peek()
        return False
