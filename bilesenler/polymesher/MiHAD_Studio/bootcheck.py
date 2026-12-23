"""Test both interactive launchers in a new empty offscreen process."""
import os
import sys
from pathlib import Path
from PySide6.QtCore import QTimer

def event_loop(app, win):
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and "--boot-check" in sys.argv:
        def observe():
            if hasattr(win,"studio_button"):
                ok = win.studio_button.isVisible() and win.toolbox.isVisible()
                group = "workbench"
            else:
                ok = win.dock.isVisible() and win.tabs.count()==4
                group = "studio"
            if ok:
                f = Path(__file__).parent/"evidence"/(group+"-startup.txt")
                f.write_text(type(win).__name__+" / "+sys.version.split()[0]+" / OK", encoding="utf8")
            app.exit(0 if ok else 3)
        QTimer.singleShot(550,observe)
    return app.exec()
