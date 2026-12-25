"""Şerit (ribbon) menü: menü çubuğunun altındaki sekmeli araç çubuğu.

Düzen TabToolbar kütüphanesindeki (github.com/Qt-Widgets/Best-Ribbon-Tab-Toolbar) yapıyı ve MiHAD Workbench
şeridini (workbench/ui/ribbon.py) izler; PyQt5 ile yeniden yazılmıştır (o kütüphane C++/LGPL'dir, kodu alınmamıştır):

    RibbonBar  >  RibbonPage (sekme)  >  RibbonGroup (altında adı yazan grup)  >  büyük / küçük düğmeler, denetimler

- Büyük düğme: 32 px simge, altında (en çok iki satır) yazı. Küçük düğmeler üçerli sütunlar hâlinde dizilir.
- Düğmeler QAction'a bağlıdır: etkinlik, işaret durumu, simge ve ipucu eylemden gelir (pmgui.rules ipucuna
  "neden kapalı" açıklamasını yazar); şeritteki yazı (``label``) eylemin menüdeki yazısından ayrı ve kısadır.
- Onay kutusu, kaydırıcı gibi denetimler ``RibbonGroup.add`` ile grubun ızgarasına (3 satır) yerleştirilir.
- Şerit daraltılabilir (yalnız sekme adları kalır): sağ üstteki ok, sekmeye çift tık ya da Ctrl+F1.
  Daraltılmışken bir sekmeye tıklamak sayfayı geçici açar; bir düğmeye basınca ya da şeridin dışına
  tıklayınca yeniden kapanır.
- Sayfa pencereye sığmazsa kenarlarda kaydırma okları çıkar; fare tekerleği de yatay kaydırır.
- ``RibbonBar.actions()`` şeritteki tüm eylemleri, ``RibbonBar.buttons`` eylem başına düğmeleri verir.

Renkler ve ölçüler pmgui.theme'den gelir (nesne adları: #ribbon, #ribbonTabs, #ribbonPages, #ribbonPage,
#ribbonGroup, #ribbonTitle, #ribbonSeparator, #ribbonButton, #ribbonCollapseButton, #ribbonScrollButton)."""
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from . import icons

ROWS = 3  # küçük düğme sütununda / denetim ızgarasında satır sayısı


def large_icon_px(sizes):
    """Büyük düğme simgesinin kenarı (mantıksal piksel): renkli simgelerin çizim boyu olan 32, büyük yazıda 44'e dek."""
    return int(min(max(round(sizes.fh * 2.2), 32), 44))


def content_height(sizes):
    """Grup içeriğinin yüksekliği: üç küçük düğme satırı (büyük düğme hepsini kaplar)."""
    return ROWS * sizes.control_h + (ROWS - 1) * 2


class RibbonButton(QtWidgets.QToolButton):
    """QAction'a bağlı şerit düğmesi; şeritteki yazı eylemin yazısından bağımsız tutulur."""

    def __init__(self, action, sizes, label=None, large=True, parent=None):
        super().__init__(parent)
        self._label = label
        self.large = large
        self.setObjectName("ribbonButton")
        self.setAutoRaise(True)
        self.setProperty("ribbonSize", "large" if large else "small")
        if large:
            self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            n = large_icon_px(sizes)
            self.setIconSize(QtCore.QSize(n, n))
            self.setSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Expanding)
        else:
            self.setToolButtonStyle(Qt.ToolButtonTextOnly if action.icon().isNull() else Qt.ToolButtonTextBesideIcon)
            self.setIconSize(QtCore.QSize(sizes.icon, sizes.icon))
            self.setSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Fixed)
            self.setFixedHeight(sizes.control_h)
        self.setDefaultAction(action)
        self.setAccessibleName(action.text().replace("&", "").replace("...", ""))
        self._sync()
        if large:
            # açık bir alt sınır en küçük boyut ipucunun yerine geçer: ipucundan küçük olmasın (yazı kırpılmasın)
            self.setMinimumWidth(max(sizes.em(3.2), self.sizeHint().width()))

    def _sync(self):
        if self._label is not None and self.text() != self._label:
            self.setText(self._label)

    def actionEvent(self, e):
        super().actionEvent(e)  # eylem değişince Qt düğmenin yazısını eylemin yazısına döndürür
        if e.type() == QtCore.QEvent.ActionChanged and e.action() is self.defaultAction():
            self._sync()


class RibbonGroup(QtWidgets.QFrame):
    """Altında adı yazan grup. Düğmeler ``add_large`` / ``add_small`` ile, diğer denetimler ``add`` ile eklenir."""

    def __init__(self, title, bar, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbonGroup")
        self.title_text = title
        self._bar = bar
        self.sizes = sz = bar.sizes
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(sz.margin, 3, sz.margin, 1)
        lay.setSpacing(1)
        self._row = QtWidgets.QHBoxLayout()
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(2)
        holder = QtWidgets.QWidget()
        holder.setLayout(self._row)
        holder.setFixedHeight(content_height(sz))
        lay.addWidget(holder)
        self.title = QtWidgets.QLabel(title)
        self.title.setObjectName("ribbonTitle")
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        self._small = None  # küçük düğmelerin açık sütun ızgarası
        self._small_count = 0
        self.grid = None  # ``add`` ile doldurulan denetim ızgarası

    def _new_grid(self, hspacing):
        g = QtWidgets.QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(hspacing)
        g.setVerticalSpacing(2)
        g.setRowStretch(ROWS, 1)  # eksik satırlar alta boşluk bırakır, düğmeler üstten dizilir
        self._row.addLayout(g)
        return g

    def add_large(self, action, label=None, menu=None, popup=QtWidgets.QToolButton.MenuButtonPopup):
        """Büyük düğme. ``menu`` verilirse düğme açılır menülüdür."""
        self._small = None
        b = RibbonButton(action, self.sizes, label, large=True)
        if menu is not None:
            b.setMenu(menu)
            b.setPopupMode(popup)
        self._row.addWidget(b)
        self._bar._register(action, b)
        return b

    def add_small(self, action, label=None):
        """Küçük düğme; art arda eklenenler üçerli sütunlara dizilir."""
        if self._small is None:
            self._small = self._new_grid(2)
            self._small_count = 0
        b = RibbonButton(action, self.sizes, label, large=False)
        self._small.addWidget(b, self._small_count % ROWS, self._small_count // ROWS, Qt.AlignLeft | Qt.AlignVCenter)
        self._small_count += 1
        self._bar._register(action, b)
        return b

    def break_column(self):
        """Sonraki küçük düğme yeni bir sütun bloğundan başlar."""
        self._small = None

    def add(self, w, row, col, rowspan=1, colspan=1, align=None):
        """Herhangi bir denetimi grubun ızgarasına koy (satır 0-2)."""
        self._small = None
        if self.grid is None:
            self.grid = self._new_grid(self.sizes.spacing)
        if align is None:
            self.grid.addWidget(w, row, col, rowspan, colspan)
        else:
            self.grid.addWidget(w, row, col, rowspan, colspan, align)
        return w

    def add_action_cell(self, action, row, col, label=None):
        """Izgaraya küçük bir eylem düğmesi koy (ör. +X / −X bakış yönleri)."""
        b = RibbonButton(action, self.sizes, label, large=False)
        self.add(b, row, col)
        self._bar._register(action, b)
        return b


class _PageScroll(QtWidgets.QScrollArea):
    """Sayfa pencereye sığmazsa kırpılır: kenarlarda kaydırma okları çıkar, fare tekerleği yatay kaydırır."""

    def __init__(self, page):
        super().__init__()
        self.setObjectName("ribbonScroll")
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(page)
        self.viewport().setAutoFillBackground(False)
        self._arrows = []
        for text, d, name in (("‹", -1, "Şeridi sola kaydır"), ("›", 1, "Şeridi sağa kaydır")):
            b = QtWidgets.QToolButton(self)
            b.setObjectName("ribbonScrollButton")
            b.setText(text)
            b.setAutoRepeat(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _=False, d=d: self._step(d))
            b.hide()
            self._arrows.append(b)
        sb = self.horizontalScrollBar()
        sb.rangeChanged.connect(self._place_arrows)
        sb.valueChanged.connect(self._place_arrows)

    def _step(self, d):
        sb = self.horizontalScrollBar()
        sb.setValue(sb.value() + d * max(60, self.viewport().width() // 3))

    def _place_arrows(self, *_):
        sb = self.horizontalScrollBar()
        left, right = self._arrows
        w = 16
        left.setGeometry(0, 0, w, self.height())
        right.setGeometry(self.width() - w, 0, w, self.height())
        left.setVisible(sb.value() > sb.minimum())
        right.setVisible(sb.value() < sb.maximum())
        left.raise_()
        right.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_arrows()

    def wheelEvent(self, e):
        sb = self.horizontalScrollBar()
        if sb.maximum() > 0:
            d = e.angleDelta().y() or e.angleDelta().x()
            sb.setValue(sb.value() - d // 2)
            e.accept()
        else:
            e.ignore()

    def minimumSizeHint(self):
        return QtCore.QSize(0, self.widget().minimumSizeHint().height())

    def sizeHint(self):
        return QtCore.QSize(self.widget().sizeHint().width(), self.widget().minimumSizeHint().height())


class RibbonPage(QtWidgets.QWidget):
    """Bir sekmenin içeriği: soldan sağa gruplar."""

    def __init__(self, title, name, bar):
        super().__init__()
        self.setObjectName("ribbonPage")
        self.title = title
        self.name = name
        self._bar = bar
        self.groups = []
        self._lay = QtWidgets.QHBoxLayout(self)
        self._lay.setContentsMargins(2, 0, 2, 0)
        self._lay.setSpacing(0)
        self._lay.addStretch(1)

    def add_group(self, title):
        g = RibbonGroup(title, self._bar)
        n = self._lay.count() - 1  # sondaki esnek boşluğun önüne
        if self.groups:
            sep = QtWidgets.QFrame()
            sep.setObjectName("ribbonSeparator")
            sep.setFrameShape(QtWidgets.QFrame.VLine)
            sep.setFrameShadow(QtWidgets.QFrame.Plain)
            self._lay.insertWidget(n, sep)
            n += 1
        self._lay.insertWidget(n, g)
        self.groups.append(g)
        return g

    def group(self, title):
        return next((g for g in self.groups if g.title_text == title), None)


class RibbonBar(QtWidgets.QWidget):
    """Sekmeli şerit. ``add_page`` ile sayfa, sayfada ``add_group`` ile grup, grupta ``add_large`` / ``add_small`` /
    ``add`` ile düğme ve denetim eklenir."""

    collapsedChanged = QtCore.pyqtSignal(bool)

    def __init__(self, sizes, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbon")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.sizes = sizes
        self.pages = []
        self.buttons = {}  # eylem -> düğmeler
        self._collapsed = False
        self._peek = False  # daraltılmışken sayfa geçici açık
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(4, 2, 4, 0)
        head.setSpacing(2)
        self.tabbar = QtWidgets.QTabBar()
        self.tabbar.setObjectName("ribbonTabs")
        self.tabbar.setDrawBase(False)
        self.tabbar.setExpanding(False)
        self.tabbar.setUsesScrollButtons(False)
        self.tabbar.setFocusPolicy(Qt.NoFocus)
        self.tabbar.setAccessibleName("Şerit sekmeleri")
        head.addWidget(self.tabbar)
        head.addStretch(1)
        self.act_collapse = QtWidgets.QAction("Şeridi daralt", self)
        self.act_collapse.setCheckable(True)
        self.act_collapse.setShortcut(QtGui.QKeySequence("Ctrl+F1"))
        self.act_collapse.setShortcutContext(Qt.WindowShortcut)
        self.act_collapse.setToolTip("Şeridi daralt / genişlet: yalnız sekme adları kalır  (Ctrl+F1)")
        self.act_collapse.setIcon(icons.icon("ribbon_collapse"))
        self.act_collapse.toggled.connect(self.set_collapsed)
        self.collapse_button = QtWidgets.QToolButton()
        self.collapse_button.setObjectName("ribbonCollapseButton")
        self.collapse_button.setAutoRaise(True)
        self.collapse_button.setFocusPolicy(Qt.NoFocus)
        self.collapse_button.setIconSize(QtCore.QSize(sizes.icon, sizes.icon))
        self.collapse_button.setDefaultAction(self.act_collapse)
        self.collapse_button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.collapse_button.setAccessibleName("Şeridi daralt / genişlet")
        head.addWidget(self.collapse_button)
        lay.addLayout(head)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.setObjectName("ribbonPages")
        self.stack.setAttribute(Qt.WA_StyledBackground, True)
        lay.addWidget(self.stack)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.tabbar.currentChanged.connect(self.stack.setCurrentIndex)
        self.tabbar.tabBarClicked.connect(self._tab_clicked)
        self.tabbar.tabBarDoubleClicked.connect(lambda _i: self.act_collapse.toggle())

    # ---- kurulum
    def add_page(self, title, name=None):
        page = RibbonPage(title, name or title, self)
        self.pages.append(page)
        self.stack.addWidget(_PageScroll(page))
        self.tabbar.addTab(title)
        return page

    def page(self, name):
        return next((p for p in self.pages if name in (p.name, p.title)), None)

    def set_current_page(self, name):
        for i, p in enumerate(self.pages):
            if name in (p.name, p.title):
                self.tabbar.setCurrentIndex(i)
                return True
        return False

    def current_page(self):
        i = self.tabbar.currentIndex()
        return self.pages[i] if 0 <= i < len(self.pages) else None

    def _register(self, action, button):
        if action not in self.actions():
            self.addAction(action)  # düz QWidget: yalnız listeye girer, düğme üretmez
            action.triggered.connect(self._after_trigger)
        self.buttons.setdefault(action, []).append(button)

    def button(self, action):
        b = self.buttons.get(action)
        return b[0] if b else None

    # ---- daraltma
    def is_collapsed(self):
        return self._collapsed

    def set_collapsed(self, on):
        on = bool(on)
        self._end_peek()
        if on == self._collapsed:
            return
        self._collapsed = on
        self.stack.setVisible(not on)
        if self.act_collapse.isChecked() != on:
            self.act_collapse.setChecked(on)
        self.act_collapse.setIcon(icons.icon("ribbon_expand" if on else "ribbon_collapse"))
        self.collapsedChanged.emit(on)

    def _tab_clicked(self, i):
        if not self._collapsed or i < 0:
            return
        if self._peek and i == self.stack.currentIndex():
            self._end_peek()
            return
        self._peek = True
        self.stack.setCurrentIndex(i)
        self.stack.show()
        QtWidgets.QApplication.instance().installEventFilter(self)

    def _end_peek(self):
        if not self._peek:
            return
        self._peek = False
        QtWidgets.QApplication.instance().removeEventFilter(self)
        if self._collapsed:
            self.stack.hide()

    def _after_trigger(self, *_):
        if self._peek:
            self._end_peek()

    def eventFilter(self, obj, e):
        if self._peek and e.type() == QtCore.QEvent.MouseButtonPress:
            w = QtWidgets.QApplication.widgetAt(QtGui.QCursor.pos())
            inside = False
            while w is not None:
                if w is self or isinstance(w, QtWidgets.QMenu):
                    inside = True
                    break
                w = w.parentWidget()
            if not inside:
                self._end_peek()
        return False


__all__ = ["RibbonBar", "RibbonPage", "RibbonGroup", "RibbonButton", "content_height", "large_icon_px"]
