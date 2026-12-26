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
    from .ui.loading_window import FLAG as LOADING_FLAG, LoadingWindow
    if len(argv) > 1 and argv[1] == LOADING_FLAG:        # "Case hazırlanıyor" göstergesi (ayrı süreç)
        from .ui.loading_window import main as loading_main
        return loading_main()
    # Gösterge her şeyden önce başlatılır: Qt / VTK içe aktarımı da saniyeler sürer.
    loading = LoadingWindow("MiHAD CFD açılıyor" if _case_arg(argv) is None else "Case hazırlanıyor")
    try:
        return _run(argv, loading)
    finally:
        loading.close()


def _case_arg(argv) -> Path | None:
    case = None
    for a in argv[1:]:
        if not a.startswith("--"):
            case = Path(a)
    return case


def _run(argv, loading):
    from .ui.taskbar_identity import set_process_app_id
    from .ui.icons import APP_ID
    set_process_app_id(APP_ID)   # kendi görev çubuğu grubu / ikonu (python'unki değil)
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    case_arg = _case_arg(argv)
    app = QApplication(argv)
    app.setApplicationName("FoamStudio")
    app.setOrganizationName("FoamStudio")
    app.setStyle("Fusion")
    from .ui.theme import QSS
    app.setStyleSheet(QSS)
    from .ui.icons import app_icon
    app.setWindowIcon(app_icon())
    if case_arg is not None:
        loading.case(_case_label(case_arg))
    loading.step("Arayüz modülleri yükleniyor")
    from .config import Settings, autodetect
    from .ui.dialogs.misc_dialogs import LauncherDialog
    from .ui.mainwindow import MainWindow
    from .ui.hidden_opening import HiddenOpening

    settings = Settings()
    inst = autodetect(settings)
    watch_job = os.environ.get("DETJOB_WATCH", "")     # set by MiHAD / MCP: watch this job
    skip_launcher = "--no-launcher" in argv or bool(watch_job)
    session = ("empty", None)
    launcher_cores = None
    if not skip_launcher and case_arg is None:
        loading.close()
        dlg = LauncherDialog(settings, inst)
        if not dlg.exec():
            return 0
        inst = dlg.inst
        session = dlg.session()
        launcher_cores = settings.get("solver_processes", 1, int)
    if inst is None:
        loading.close()
        QMessageBox.warning(None, "MiHAD CFD", "No OpenFOAM installation was found. "
                                                "Set it in File > Preferences.")
    if session[0] == "open" and session[1]:
        p = Path(session[1])
        if p.is_dir() and ((p / "foamstudio.json").exists() or (p / "constant").is_dir()):
            case_arg = p
    if case_arg is not None and not loading.active:      # başlatma penceresinden vaka seçildi
        loading.reopen("Case hazırlanıyor")
        loading.case(_case_label(case_arg))
    loading.step("Pencere kuruluyor")
    w = MainWindow(settings, inst)
    if launcher_cores is not None:
        w.model.run.cores = launcher_cores
        w.refresh_all()
    opener = HiddenOpening(app, w, loading)
    opener.begin()
    try:
        if case_arg is not None:
            loading.step("Case ve ağ okunuyor")
            w.open_case(case_arg)
        elif session[0] == "open" and session[1]:
            w.console.warn(f"No case found in {session[1]} - use File > New Case.")
        if watch_job:
            w.watch_job_dir(watch_job)
    finally:
        opener.finish_when_drawn()
    return app.exec()


def _case_label(case: Path) -> str:
    """Workbench vakaları hep <sistem>/<hücre>/case altındadır; "case" yerine ör. "MCFD/setup" yazılır."""
    case = Path(case)
    parents = [p for p in case.parts[-3:-1] if p != case.anchor]
    return "/".join(parents) if case.name.lower() == "case" and parents else case.name


if __name__ == "__main__":
    sys.exit(main())
