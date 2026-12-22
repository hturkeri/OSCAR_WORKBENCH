"""Ana pencereyi, vaka okunup ilk görüntü çizilene kadar ekranda göstermeden açar.

Pencere WA_DontShowOnScreen ile "gösterilir": yerleşim ve grafik alanının boyutu gerçek pencereyle aynıdır, ama
ekranda beyaz / "(Not Responding)" bir pencere görünmez. Bu sırada kullanıcı LoadingWindow göstergesini görür.
"""
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QDialog

MAX_WAIT_S = 120.0      # grafik verisi arka planda bundan uzun okunursa pencere yine de açılır

FRAME_W, FRAME_H = 16, 40       # pencere çerçevesi + başlık çubuğu payı (gösterilmeden önce ölçülemez)


def fitted_geometry(size, available: QRect) -> QRect:
    """Pencerenin içeriği için ekrana sığan, ortalanmış dikdörtgen (çerçeve ve başlık çubuğu payıyla)."""
    w = min(size.width(), available.width() - FRAME_W)
    h = min(size.height(), available.height() - FRAME_H)
    x = available.x() + (available.width() - w) // 2
    y = available.y() + FRAME_H - FRAME_W // 2 + (available.height() - FRAME_H - h) // 2
    return QRect(x, y, w, h)


def bring_to_top(window) -> None:
    """Pencereyi öne getirir. Windows, kullanıcı başka programdayken activateWindow'u yok sayar ve pencere
    arkada kalır; kısa süre "en üstte" yapmak onu klavye odağını çalmadan öne taşır."""
    window.raise_()
    window.activateWindow()
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    fn = ctypes.windll.user32.SetWindowPos
    fn.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    for after in (-1, -2):                                  # HWND_TOPMOST, HWND_NOTOPMOST
        fn(int(window.winId()), after, 0, 0, 0, 0, 0x13)    # NOSIZE | NOMOVE | NOACTIVATE


class HiddenOpening(QObject):
    def __init__(self, app, window, loading, max_wait: float = MAX_WAIT_S):
        super().__init__(window)
        self.app, self.window, self.loading, self.max_wait = app, window, loading, max_wait
        self._hidden = False
        self._dialogs: set[int] = set()
        self._t0 = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._poll)

    def begin(self) -> None:
        self._hidden = True
        self._quit = self.app.quitOnLastWindowClosed()
        self.app.setQuitOnLastWindowClosed(False)      # gizli pencere kapanıp açılırken program çıkmasın
        self.app.installEventFilter(self)
        self.window.setAttribute(Qt.WA_DontShowOnScreen, True)
        self.window.show()
        self.app.processEvents()

    def eventFilter(self, obj, ev):
        # Açılış sırasında soru / uyarı penceresi çıkarsa gösterge onun önünü kapatmasın.
        if ev.type() in (QEvent.Show, QEvent.Hide) and isinstance(obj, QDialog) and obj.isWindow():
            before = bool(self._dialogs)
            (self._dialogs.add if ev.type() == QEvent.Show else self._dialogs.discard)(id(obj))
            if bool(self._dialogs) != before:
                self.loading.set_visible(before)
        return False

    def finish_when_drawn(self) -> None:
        if self._drawing():
            self.loading.step("Sonuçlar yükleniyor")
        self._t0 = time.monotonic()
        self._timer.start()

    def _drawing(self) -> bool:
        """Grafik verisi okunuyor mu? Okuma bitince çizim aynı olayda (arayüz iş parçacığında) yapılır."""
        return self.window.graphics.loading

    def _poll(self) -> None:
        if self._dialogs or (self._drawing() and time.monotonic() - self._t0 < self.max_wait):
            return
        self._timer.stop()
        self.reveal()

    def reveal(self) -> None:
        if not self._hidden:
            return
        self._hidden = False
        w = self.window
        self.app.removeEventFilter(self)
        w.hide()
        w.setAttribute(Qt.WA_DontShowOnScreen, False)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            w.setGeometry(fitted_geometry(w.size(), screen.availableGeometry()))
        w.show()
        bring_to_top(w)
        self.app.processEvents()        # ilk boyama bitmeden gösterge kapanmasın
        self.app.setQuitOnLastWindowClosed(self._quit)
        self.loading.close()
