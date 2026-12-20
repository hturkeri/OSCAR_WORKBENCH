"""Application entry point."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if len(argv) > 1 and argv[1] == "--fluent-h5-worker":
        from .core.fluenth5_worker import main as convert_mesh
        return convert_mesh(argv[2:])
    if len(argv) > 2 and argv[1] == "--detjob-run":     # detached job runner (frozen exe)
        from .core.detjob import runner_main
        return runner_main(argv[2])
    from .ui.taskbar_identity import set_process_app_id
    from .ui.icons import APP_ID
    set_process_app_id(APP_ID)   # kendi görev çubuğu grubu / ikonu (python'unki değil)
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("FoamStudio")
    app.setOrganizationName("FoamStudio")
    app.setStyle("Fusion")
    from .ui.theme import QSS
    app.setStyleSheet(QSS)
    from .ui.icons import app_icon
    app.setWindowIcon(app_icon())
    # The main window pulls in VTK / PyVista / Matplotlib, which takes several seconds on a cold
    # Windows start. Show a splash at once so the user sees the program open immediately.
    splash = _show_splash(app, app_icon())

    from .config import Settings, autodetect
    from .ui.dialogs.misc_dialogs import LauncherDialog
    from .ui.mainwindow import MainWindow

    settings = Settings()
    inst = autodetect(settings)
    case_arg = None
    watch_job = os.environ.get("DETJOB_WATCH", "")     # set by MiHAD / MCP: watch this job
    skip_launcher = "--no-launcher" in argv or bool(watch_job)
    for a in argv[1:]:
        if not a.startswith("--"):
            case_arg = Path(a)
    session = ("empty", None)
    launcher_cores = None
    if not skip_launcher and case_arg is None:
        _close_splash(splash)
        splash = None
        dlg = LauncherDialog(settings, inst)
        if not dlg.exec():
            return 0
        inst = dlg.inst
        session = dlg.session()
        launcher_cores = settings.get("solver_processes", 1, int)
    if inst is None:
        _close_splash(splash)
        splash = None
        QMessageBox.warning(None, "MiHAD CFD", "No OpenFOAM installation was found. "
                                                "Set it in File > Preferences.")
    w = MainWindow(settings, inst)
    if launcher_cores is not None:
        w.model.run.cores = launcher_cores
        w.refresh_all()
    w.show()
    if splash is not None:
        splash.finish(w)
    if case_arg is not None:
        w.open_case(case_arg)
    elif session[0] == "open" and session[1]:
        p = Path(session[1])
        if p.is_dir() and ((p / "foamstudio.json").exists() or (p / "constant").is_dir()):
            w.open_case(p)
        else:
            w.console.warn(f"No case found in {p} - use File > New Case.")
    if watch_job:
        w.watch_job_dir(watch_job)
    return app.exec()


def _show_splash(app, icon):
    """Small splash window shown before the heavy UI modules are imported (None if it cannot be shown)."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
        from PySide6.QtWidgets import QSplashScreen
        from . import APP_TITLE
        w, h = 420, 150
        pix = QPixmap(w, h)
        pix.fill(QColor("#f4f6f8"))
        p = QPainter(pix)
        p.setPen(QColor("#c8ced6"))
        p.drawRect(0, 0, w - 1, h - 1)
        icon.paint(p, 24, (h - 64) // 2, 64, 64)
        p.setPen(QColor("#1f2933"))
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        p.setFont(f)
        p.drawText(108, 30, w - 120, 40, Qt.AlignLeft | Qt.AlignVCenter, APP_TITLE)
        f.setPointSize(9)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#52606d"))
        p.drawText(108, 72, w - 120, 40, Qt.AlignLeft | Qt.AlignVCenter, "Starting...")
        p.end()
        splash = QSplashScreen(pix, Qt.WindowStaysOnTopHint)
        splash.show()
        app.processEvents()
        return splash
    except Exception:  # noqa: BLE001 - a missing splash must never stop the program
        return None


def _close_splash(splash):
    if splash is not None:
        splash.close()


if __name__ == "__main__":
    sys.exit(main())
