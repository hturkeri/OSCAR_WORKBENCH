"""QApplication kurulumu (stil, yazı tipi, palet)."""
from __future__ import annotations

import sys

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

STYLE = """
QMainWindow::separator { background: #c9ced6; width: 3px; height: 3px; }
QDockWidget { font-weight: bold; }
QDockWidget::title { background: #dfe5ee; padding: 4px; border-bottom: 1px solid #b9c0ca; }
QToolBar { background: #f0f2f5; border-bottom: 1px solid #c9ced6; spacing: 2px; }
QTabWidget::pane { border: 1px solid #c9ced6; }
QTabBar::tab { padding: 4px 12px; background: #e3e7ed; border: 1px solid #c9ced6; border-bottom: none; }
QTabBar::tab:selected { background: #ffffff; }
QTreeWidget, QTableWidget { background: #ffffff; alternate-background-color: #f6f8fb; }
QHeaderView::section { background: #e9edf3; border: 1px solid #c9ced6; padding: 2px 4px; }
QStatusBar { background: #f0f2f5; border-top: 1px solid #c9ced6; }
"""


APP_USER_MODEL_ID = "MiHAD.Workbench"


def _set_windows_app_id() -> None:
    """Windows görev çubuğu pencereyi pythonw.exe yerine MiHAD olarak
    gruplasın ve Workbench logosunu göstersin. QApplication'dan önce çağrılmalı."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception as exc:  # noqa: BLE001 - ikon kozmetik; başlatmayı engellemesin
        print(f"[ikon] AppUserModelID atanamadı: {exc}")


def _relaunch_command() -> str:
    """Görev çubuğuna sabitlenince çalıştırılacak komut."""
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exe = os.path.join(root, "MTAG_Workbench.exe")
    if os.environ.get("MTAGWB_INSTALLED") == "1" and os.path.isfile(exe):
        return f'"{exe}"'
    pyw = sys.executable
    if pyw.lower().endswith("python.exe"):
        cand = pyw[:-len("python.exe")] + "pythonw.exe"
        if os.path.isfile(cand):
            pyw = cand
    return f'"{pyw}" "{os.path.join(root, "run_workbench.py")}"'


def apply_taskbar_identity(widget) -> None:
    """Görev çubuğunda MiHAD logosu: Windows 11, açık AppUserModelID'li pencerelerde ikonu pencereden değil
    pencerenin özellik deposundan alır. Özellikler pencere her gösterildiğinde / yerel tutamacı değiştiğinde
    yeniden yazılır (ayrıntı: workbench/ui/taskbar_identity.py)."""
    import os
    from workbench.ui.icons import _RES_DIR
    from workbench.ui.taskbar_identity import apply_to_window
    ico = os.path.join(_RES_DIR, "mihad.ico")  # yeni ad: Windows simge önbelleği eski logoyu göstermesin
    apply_to_window(widget, APP_USER_MODEL_ID, ico, "MiHAD Workbench", _relaunch_command())


def create_app(argv=None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        _set_windows_app_id()
        app = QApplication(list(argv if argv is not None else sys.argv))
    app.setApplicationName("MiHAD")
    app.setOrganizationName("MTAG")
    app.setStyle("Fusion")
    f = QFont("Segoe UI" if sys.platform.startswith("win") else app.font().family())
    f.setPointSize(9)
    app.setFont(f)
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#f0f2f5"))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.AlternateBase, QColor("#f6f8fb"))
    pal.setColor(QPalette.Highlight, QColor("#2b6cb0"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    app.setStyleSheet(STYLE)
    from workbench.ui.icons import app_icon
    app.setWindowIcon(app_icon())  # tüm pencereler (başlık çubuğu, Alt+Tab)
    return app


def run(argv=None) -> int:
    from workbench.ui.mainwindow import main
    return main(argv)
