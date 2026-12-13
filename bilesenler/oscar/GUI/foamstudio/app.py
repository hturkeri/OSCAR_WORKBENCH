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
        dlg = LauncherDialog(settings, inst)
        if not dlg.exec():
            return 0
        inst = dlg.inst
        session = dlg.session()
        launcher_cores = settings.get("solver_processes", 1, int)
    if inst is None:
        QMessageBox.warning(None, "MiHAD CFD", "No OpenFOAM installation was found. "
                                                "Set it in File > Preferences.")
    w = MainWindow(settings, inst)
    if launcher_cores is not None:
        w.model.run.cores = launcher_cores
        w.refresh_all()
    w.show()
    from .ui.mcp_live import install as install_live_mcp
    install_live_mcp(w)          # canlı MCP (mihad-cfd-canli); --no-mcp / MIHAD_CFD_NO_MCP=1 kapatır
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


if __name__ == "__main__":
    sys.exit(main())
