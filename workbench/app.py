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


def create_app(argv=None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv if argv is not None else sys.argv))
    app.setApplicationName("MTAG Workbench")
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
    return app


def run(argv=None) -> int:
    from workbench.ui.mainwindow import main
    return main(argv)
