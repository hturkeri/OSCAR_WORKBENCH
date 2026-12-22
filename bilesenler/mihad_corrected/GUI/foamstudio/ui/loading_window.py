"""Açılış göstergesi: "Case hazırlanıyor" penceresi ve dönen halka.

Ana pencere açılırken arayüz iş parçacığı uzun süre meşguldür (VTK içe aktarımı, ağ okuma, sonuç çizimi). Aynı
süreçteki bir gösterge bu sürede dönmez ve Windows başlığa "(Not Responding)" yazar. Bu yüzden gösterge AYRI bir
süreçte çalışır (`run_foamstudio.py --loading-window`); ana süreç ona standart girdiden satır satır JSON yollar.
Ana süreç kapanır ya da çökerse boru kapanır ve gösterge de kendiliğinden kapanır.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

FLAG = "--loading-window"
TITLE = "Case hazırlanıyor"


def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG]
    return [sys.executable, str(Path(__file__).resolve().parents[2] / "run_foamstudio.py"), FLAG]


class LoadingWindow:
    """Ana süreçteki uç. Hiçbir çağrı hata fırlatmaz: gösterge açılamasa da program açılmalıdır."""

    def __init__(self, title: str = TITLE):
        self._proc = None
        self.reopen(title)

    def reopen(self, title: str) -> None:
        self.close()
        try:
            self._proc = subprocess.Popen(_command(), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL,
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            return
        self._send(title=title)

    @property
    def active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _send(self, **msg) -> None:
        if self._proc is None:
            return
        try:
            self._proc.stdin.write((json.dumps(msg) + "\n").encode("ascii"))
            self._proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def step(self, text: str) -> None:
        self._send(step=text)

    def case(self, name: str) -> None:
        self._send(case=name)

    def set_visible(self, on: bool) -> None:
        self._send(visible=bool(on))

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()              # boru kapanınca gösterge çıkar
        except OSError:
            pass
        # Süreç beklenmez (açılışı geciktirmesin); arka planda toplanır.
        threading.Thread(target=proc.wait, daemon=True).start()


# ---------------------------------------------------------------------- #
# Gösterge süreci
# ---------------------------------------------------------------------- #
def make_panel():
    from PySide6.QtCore import QRectF, Qt, QTimer
    from PySide6.QtGui import QColor, QFont, QPainter, QPen
    from PySide6.QtWidgets import QWidget
    from .. import APP_TITLE
    from .icons import app_icon

    class Panel(QWidget):
        def __init__(self):
            super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setAttribute(Qt.WA_ShowWithoutActivating)
            self.setFixedSize(440, 150)
            self.setWindowIcon(app_icon())
            self.title, self.case_name, self.step = TITLE, "", "Program başlatılıyor"
            self.t0 = time.monotonic()
            self._drag = None
            self._update_title()
            self._timer = QTimer(self)
            self._timer.setInterval(30)
            self._timer.timeout.connect(self.update)
            self._timer.start()

        def _update_title(self):
            self.setWindowTitle(f"{self.title} - {APP_TITLE}")

        def message(self, msg: dict):
            self.title = str(msg.get("title", self.title))
            self.case_name = str(msg.get("case", self.case_name))
            self.step = str(msg.get("step", self.step))
            self._update_title()
            if "visible" in msg:
                self.setVisible(bool(msg["visible"]))
            self.update()

        def mousePressEvent(self, ev):
            self._drag = ev.globalPosition().toPoint() - self.pos()

        def mouseMoveEvent(self, ev):
            if self._drag is not None:
                self.move(ev.globalPosition().toPoint() - self._drag)

        def mouseReleaseEvent(self, _ev):
            self._drag = None

        def paintEvent(self, _ev):
            sec = time.monotonic() - self.t0
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(self.rect(), QColor("#f4f6f8"))
            p.setPen(QColor("#c8ced6"))
            p.drawRect(0, 0, self.width() - 1, self.height() - 1)
            ring = QRectF(28, 45, 60, 60)
            p.setPen(QPen(QColor("#d9e0e8"), 5))
            p.drawEllipse(ring)
            pen = QPen(QColor("#2f7de1"), 5)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(ring, int(-sec * 300 % 360 * 16), 100 * 16)
            self.windowIcon().paint(p, 43, 60, 30, 30)
            f = QFont(self.font())
            x, w = 112, self.width() - 128

            def line(y, h, size, bold, color, text):
                f.setPointSize(size)
                f.setBold(bold)
                p.setFont(f)
                p.setPen(QColor(color))
                p.drawText(x, y, w, h, Qt.AlignLeft | Qt.AlignVCenter,
                           p.fontMetrics().elidedText(text, Qt.ElideMiddle, w))
            line(24, 32, 15, True, "#1f2933", self.title)
            line(58, 22, 9, False, "#1f2933", " · ".join(s for s in (APP_TITLE, self.case_name) if s))
            line(82, 22, 9, False, "#52606d", f"{self.step}…")
            line(106, 20, 8, False, "#7b8794", f"Geçen süre: {int(sec)} s")
            p.end()

    return Panel()


def main() -> int:
    from .taskbar_identity import set_process_app_id
    from .icons import APP_ID
    set_process_app_id(APP_ID)
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtGui import QCursor, QGuiApplication
    from PySide6.QtWidgets import QApplication

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)

    class Bridge(QObject):
        message = Signal(dict)
        ended = Signal()

    bridge = Bridge()
    panel = make_panel()
    bridge.message.connect(panel.message, Qt.QueuedConnection)
    bridge.ended.connect(app.quit, Qt.QueuedConnection)

    def read():
        try:
            # pythonw'de sys.stdin None olabilir: doğrudan 0 numaralı tanıtıcı okunur
            with os.fdopen(0, "rb", closefd=False) as fh:
                for raw in fh:
                    try:
                        msg = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(msg, dict):
                        bridge.message.emit(msg)
        except OSError:
            pass
        bridge.ended.emit()

    threading.Thread(target=read, daemon=True).start()
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    if screen is not None:
        panel.move(screen.availableGeometry().center() - panel.rect().center())
    panel.show()
    app.exec()
    # Okuyucu iş parçacığı readline'da bekliyor olabilir; yorumlayıcı kapanışını bekletmesin.
    os._exit(0)
