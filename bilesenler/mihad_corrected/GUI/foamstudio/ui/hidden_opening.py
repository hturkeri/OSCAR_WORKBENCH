"""Ana pencereyi, vaka okunup ilk görüntü çizilene kadar ekranda göstermeden açar.

Pencere WA_DontShowOnScreen ile "gösterilir": yerleşim ve grafik alanının boyutu gerçek pencereyle aynıdır, ama
ekranda beyaz / "(Not Responding)" bir pencere görünmez. Bu sırada kullanıcı LoadingWindow göstergesini görür.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QDialog

MAX_WAIT_S = 120.0      # grafik verisi arka planda bundan uzun okunursa pencere yine de açılır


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
        w.show()
        w.raise_()
        w.activateWindow()
        self.app.processEvents()        # ilk boyama bitmeden gösterge kapanmasın
        self.app.setQuitOnLastWindowClosed(self._quit)
        self.loading.close()
