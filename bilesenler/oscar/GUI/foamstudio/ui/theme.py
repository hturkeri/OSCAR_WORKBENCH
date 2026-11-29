"""Light, OSCAR Qt style sheet."""

from pathlib import Path

_ASSETS = (Path(__file__).resolve().parents[1] / "assets").as_posix()

ACCENT = "#e8a33d"        # ribbon tab accent
SELECT = "#cfe5f7"
SELECT_BORDER = "#79b2e5"

QSS = f"""
QWidget {{
    font-family: "Segoe UI", "Noto Sans", "DejaVu Sans", Arial;
    font-size: 9pt;
    color: #1e1e1e;
}}
QMainWindow, QDialog {{ background: #f2f2f2; }}
QToolTip {{ background: #ffffe8; color: #000; border: 1px solid #999; padding: 3px; }}

/* ---------------- ribbon ---------------- */
#RibbonBar {{ background: #ffffff; border-bottom: 1px solid #c9c9c9; }}
#RibbonTabs {{ background: #ececec; }}
#RibbonTabs QTabBar::tab {{
    background: transparent; padding: 5px 14px 5px 14px; margin: 0px;
    border: none; color: #333; font-size: 9pt;
}}
#RibbonTabs QTabBar::tab:selected {{
    background: #ffffff; color: #000; border-top: 3px solid {ACCENT};
    font-weight: 600;
}}
#RibbonTabs QTabBar::tab:hover:!selected {{ background: #f7f7f7; }}
#RibbonPage {{ background: #ffffff; }}
#RibbonGroup {{ background: #ffffff; border-right: 1px solid #dddddd; }}
#RibbonGroupTitle {{ color: #444; font-weight: 600; font-size: 8.5pt; padding: 1px 2px; }}
#RibbonGroup QToolButton {{
    border: 1px solid transparent; border-radius: 2px; padding: 1px 4px;
    background: transparent; text-align: left;
}}
#RibbonGroup QToolButton:hover {{ background: #e5f1fb; border: 1px solid #a9d0f2; }}
#RibbonGroup QToolButton:pressed {{ background: #cce4f7; }}
#RibbonGroup QToolButton:disabled {{ color: #a0a0a0; }}
#FileButton {{
    background: {ACCENT}; color: #1b1b1b; font-weight: 600; border: none;
    padding: 4px 14px;
}}
#FileButton:hover {{ background: #f0b24f; }}
#FileButton::menu-indicator {{ image: none; }}

/* ---------------- docks / panels ---------------- */
#PanelHeader {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f6f6f6, stop:1 #e3e3e3);
    border-bottom: 1px solid #c4c4c4; padding: 3px 6px; font-weight: 600;
}}
QTreeWidget, QListWidget, QTableWidget, QPlainTextEdit, QTextEdit {{
    background: #ffffff; border: 1px solid #c8c8c8;
    selection-background-color: {SELECT}; selection-color: #000;
}}
QTreeWidget::item {{ padding: 1px 0px; }}
QTreeWidget::item:selected, QListWidget::item:selected {{
    background: {SELECT}; border: 1px solid {SELECT_BORDER}; color: #000;
}}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: #eef6fd; }}
QHeaderView::section {{
    background: #ececec; border: none; border-right: 1px solid #d0d0d0;
    border-bottom: 1px solid #c8c8c8; padding: 3px;
}}

/* ---------------- task page ---------------- */
#TaskPage {{ background: #f7f7f7; }}
#TaskTitle {{ font-size: 10.5pt; font-weight: 600; color: #222; padding: 4px 2px 2px 2px; }}
QGroupBox {{
    border: 1px solid #c9c9c9; border-radius: 2px; margin-top: 10px; padding: 8px 6px 6px 6px;
    background: #fbfbfb;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 7px; padding: 0 3px; color: #2a2a2a; font-weight: 600;
}}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fdfdfd, stop:1 #e6e6e6);
    border: 1px solid #adadad; border-radius: 2px; padding: 3px 12px; min-height: 17px;
}}
QPushButton:hover {{ background: #e5f1fb; border: 1px solid #0078d7; }}
QPushButton:pressed {{ background: #cce4f7; }}
QPushButton:disabled {{ color: #9a9a9a; border-color: #cfcfcf; }}
QPushButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffd27f, stop:1 {ACCENT});
    border: 1px solid #b97d1f; font-weight: 600; min-height: 22px;
}}
QPushButton#Primary:hover {{ background: #f6be5d; }}
QPushButton#InitializeAction {{
    color: white; background: #245677; border: 1px solid #1b4561;
    border-radius: 3px; font-weight: 600; padding: 5px 15px;
}}
QPushButton#InitializeAction:hover {{ background: #2d6a91; }}
QPushButton#InitializeAction:pressed {{ background: #1b4561; }}
QPushButton#InitializeAction:disabled {{ background: #657e90; border-color: #657e90; }}
QPushButton#Danger {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffb3a8, stop:1 #e86a5a);
    border: 1px solid #a8382b; font-weight: 600; min-height: 22px;
}}
QPushButton#CalculateAction, #RibbonGroup QToolButton#CalculateAction {{
    background: #245677; color: #ffffff; border: 1px solid #245677;
    border-radius: 6px; font-weight: 600;
}}
QPushButton#CalculateAction:hover, #RibbonGroup QToolButton#CalculateAction:hover {{ background: #2d6a91; }}
QPushButton#CalculateAction:pressed, #RibbonGroup QToolButton#CalculateAction:pressed {{ background: #1b4561; }}
QPushButton#CalculateAction:focus, #RibbonGroup QToolButton#CalculateAction:focus {{ border: 2px solid #6798bd; }}
QPushButton#CalculateAction:disabled, #RibbonGroup QToolButton#CalculateAction:disabled {{ background: #edf0f3; color: #8793a1; border: 1px solid #dbe1e7; }}
QPushButton#CalculateAction {{ padding: 6px 18px; min-height: 22px; }}
QPushButton#InterruptAction, #RibbonGroup QToolButton#InterruptAction {{
    background: #fff1f2; color: #9f3345; border: 1px solid #e5bac2;
    border-radius: 6px; font-weight: 600;
}}
QPushButton#InterruptAction:hover, #RibbonGroup QToolButton#InterruptAction:hover {{ background: #ffe4e8; }}
QPushButton#InterruptAction:pressed, #RibbonGroup QToolButton#InterruptAction:pressed {{ background: #f7cdd5; }}
QPushButton#InterruptAction:focus, #RibbonGroup QToolButton#InterruptAction:focus {{ border: 2px solid #6798bd; }}
QPushButton#InterruptAction:disabled, #RibbonGroup QToolButton#InterruptAction:disabled {{ background: #edf0f3; color: #8793a1; border: 1px solid #dbe1e7; }}
QPushButton#InterruptAction {{ padding: 6px 18px; min-height: 22px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: #ffffff; border: 1px solid #b9b9b9; border-radius: 1px; padding: 2px 4px;
    min-height: 17px;
}}
QComboBox {{ padding-right: 28px; border-radius: 3px; }}
QComboBox::drop-down {{
    subcontrol-origin: border; subcontrol-position: top right; width: 24px;
    border: none; border-left: 1px solid #d9e2e9;
    border-top-right-radius: 3px; border-bottom-right-radius: 3px; background: #f3f7fa;
}}
QComboBox::drop-down:hover {{ background: #e3eef5; }}
QComboBox::down-arrow {{
    image: url("{_ASSETS}/chevron-down.svg"); width: 14px; height: 12px;
}}
QComboBox::down-arrow:disabled {{ image: url("{_ASSETS}/chevron-down-disabled.svg"); }}
QSpinBox, QDoubleSpinBox {{ padding-right: 25px; border-radius: 3px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 23px;
    border: none; border-left: 1px solid #d9e2e9;
    border-top-right-radius: 3px; background: #f3f7fa;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 23px;
    border: none; border-left: 1px solid #d9e2e9;
    border-bottom-right-radius: 3px; background: #f3f7fa;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: #e3eef5; }}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {{ background: #cce1ee; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{_ASSETS}/chevron-up.svg"); width: 12px; height: 10px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{_ASSETS}/chevron-down.svg"); width: 12px; height: 10px;
}}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {{
    image: url("{_ASSETS}/chevron-up-disabled.svg");
}}
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {{
    image: url("{_ASSETS}/chevron-down-disabled.svg");
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid #0078d7;
}}
QLineEdit:disabled, QComboBox:disabled {{ background: #f0f0f0; color: #888; }}
QComboBox QAbstractItemView {{ background: #fff; selection-background-color: {SELECT}; }}
QTabWidget::pane {{ border: 1px solid #c4c4c4; background: #ffffff; top: -1px; }}
QTabBar::tab {{
    background: #e7e7e7; border: 1px solid #c4c4c4; padding: 3px 10px; margin-right: 1px;
}}
QTabBar::tab:selected {{ background: #ffffff; border-bottom-color: #ffffff; }}
#GraphicsTabs QTabBar::tab:selected {{ border-top: 2px solid {ACCENT}; }}
QStatusBar {{ background: #e9e9e9; border-top: 1px solid #c8c8c8; }}
QSplitter::handle {{ background: #d8d8d8; }}
QSplitter::handle:hover {{ background: #9cc3e8; }}
#Console {{
    font-family: "Consolas", "DejaVu Sans Mono", "Courier New", monospace; font-size: 9pt;
    background: #ffffff; color: #000000; border: none;
}}
#ConsoleInput {{
    font-family: "Consolas", "DejaVu Sans Mono", "Courier New", monospace; font-size: 9pt;
    border: none; border-top: 1px solid #d0d0d0;
}}
#GraphicsToolbar {{ background: #f4f4f4; border-right: 1px solid #cfcfcf; spacing: 1px; }}
#GraphicsToolbar QToolButton {{ border: 1px solid transparent; padding: 2px; }}
#GraphicsToolbar QToolButton:hover {{ background: #e5f1fb; border: 1px solid #a9d0f2; }}
#GraphicsToolbar QToolButton:checked {{ background: #cce4f7; border: 1px solid #79b2e5; }}
#LauncherHeader {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2f3640, stop:1 #4a5562);
    color: white;
}}
"""
