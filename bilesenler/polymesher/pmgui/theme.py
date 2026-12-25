"""Central theme of the polyMesher GUI: every colour, spacing, control height, radius and font size of the
widgets is defined here (ThemeTokens) and turned into one Qt style sheet (build_qss).

The colours are the palette of the hex-dominant-mesher pre-processor (prepdemo/src/ToolStyle.cpp, light scheme;
the look hasret asked for on 2026-12-25): text #1C2430, window #F0F3F7, white surfaces, accent #2563EB, borders
#C3CDDB / #DDE2E9, hover #DFEAFD, viewer gradient #FAFAFF (top) -> #CCD9EB (bottom), ink #2B3A4A. Sizes are logical pixels derived from the font metrics of the system UI font, so
they follow the user's font and Qt's high-DPI scaling (QT_SCALE_FACTOR / Windows display scaling)."""
from dataclasses import dataclass, field, replace

from PyQt5 import QtGui, QtWidgets


@dataclass(frozen=True)
class Colors:
    # chrome
    menu_bg: str = "#F0F3F7"
    menu_fg: str = "#1C2430"
    menu_hover: str = "#DFEAFD"
    menu_popup_bg: str = "#FFFFFF"
    ribbon_bg: str = "#FFFFFF"
    ribbon_sep: str = "#DDE2E9"
    ribbon_title: str = "#8A97A6"  # group names under the groups
    ribbon_tabs_bg: str = "#F0F3F7"  # strip behind the tab names
    ribbon_accent: str = "#2563EB"  # selected tab line; accent colour of the line icons
    ribbon_tab_fg: str = "#1C2430"
    window_bg: str = "#F0F3F7"
    workflow_bg: str = "#FFFFFF"
    panel_bg: str = "#FFFFFF"
    header_bg: str = "#F0F3F7"  # console / viewer / panel title strips
    header_fg: str = "#1C2430"
    # text
    text: str = "#1C2430"
    text_muted: str = "#5B6678"
    text_disabled: str = "#9AA3B0"
    # controls
    border: str = "#C3CDDB"
    border_light: str = "#DDE2E9"
    control_bg: str = "#FFFFFF"
    hover_bg: str = "#DFEAFD"
    hover_border: str = "#8FB0EE"
    pressed_bg: str = "#C9DBFB"
    checked_bg: str = "#DFEAFD"
    focus: str = "#2563EB"
    disabled_bg: str = "#F3F4F6"
    primary_bg: str = "#2563EB"  # default / main action: dark grey-blue with light text
    primary_hover: str = "#3B76F0"
    primary_pressed: str = "#1E4FC2"
    primary_fg: str = "#FFFFFF"
    selection_bg: str = "#2563EB"  # blue-grey tree selection band
    selection_fg: str = "#FFFFFF"
    console_bg: str = "#FFFFFF"
    console_fg: str = "#1C2430"
    # semantic (always used together with an icon and/or text, never alone)
    ok: str = "#15803D"
    pending: str = "#E8892B"
    running: str = "#2563EB"
    stale: str = "#A05A00"
    failed: str = "#B42318"
    blocked: str = "#8A97A6"
    info: str = "#5B6678"
    warn_bg: str = "#FFF4C4"
    warn_fg: str = "#6E4500"
    warn_border: str = "#E2B54A"
    # 3D view defaults (the user's viewer preferences override them, see settings.ViewerPrefs)
    viewer_top: str = "#FAFAFF"
    viewer_bottom: str = "#CCD9EB"
    wall: str = "#C0C0C0"
    edge: str = "#000000"
    foreground: str = "#000000"
    cut_surface: str = "#E8ECF0"
    # model colours
    unassigned: str = "#C0C0C0"
    selected: str = "#FFD60A"
    boi: str = "#FF8C1A"
    per_a: str = "#2173E6"
    per_b: str = "#D6288C"
    per_overlay: str = "#8CE633"
    per_axis: str = "#D91A1A"
    bad_cells: str = "#E6007E"  # overlay of the diagnosis cell / face sets (pmgui.tani)


ZONE_PALETTE = ((86, 156, 214), (236, 151, 78), (120, 190, 110), (214, 110, 110), (160, 130, 210), (110, 200, 200),
                (220, 190, 90), (200, 120, 180), (140, 160, 90), (120, 140, 200))
TYPE_COLORS = {"wall": None, "inlet": (64, 120, 220), "outlet": (220, 70, 60), "symmetry": (150, 110, 200),
               "patch": (90, 170, 120), "periodic": (40, 160, 170)}  # None: the wall colour preference


@dataclass(frozen=True)
class Metrics:
    """Sizes in multiples of the font height (fh) or in logical pixels (px suffix)."""
    control_h: float = 1.6  # x font height, clamped to control_min_px .. control_max_px
    control_min_px: int = 24
    control_max_px: int = 30
    radius_px: int = 4
    pad_h_px: int = 8
    spacing_px: int = 6
    margin_px: int = 8
    ribbon_icon: float = 1.45  # large ribbon icon edge, x font height
    small_icon: float = 1.0
    title_pt_delta: float = 1.5  # task title font size = base + delta
    console_pt_delta: float = 0.0
    left_panel_frac: float = 495.0 / 1730.0  # reference proportion (1730 x 961 screen)
    left_panel_min_em: float = 22.0  # minimum width of the left area in font heights


@dataclass(frozen=True)
class ThemeTokens:
    colors: Colors = field(default_factory=Colors)
    metrics: Metrics = field(default_factory=Metrics)
    base_pt: float = 0.0  # 0 = system UI font size

    def with_colors(self, **kw):
        return replace(self, colors=replace(self.colors, **kw))


TOKENS = ThemeTokens()


def qcolor(hex_or_rgb):
    if isinstance(hex_or_rgb, str):
        return QtGui.QColor(hex_or_rgb)
    return QtGui.QColor(*hex_or_rgb)


def rgb255(hex_str):
    c = QtGui.QColor(hex_str)
    return c.red(), c.green(), c.blue()


def rgb01(hex_str):
    c = QtGui.QColor(hex_str)
    return c.redF(), c.greenF(), c.blueF()


class Sizes:
    """Logical pixel sizes for the current application font."""

    def __init__(self, tokens=TOKENS, font=None):
        m = tokens.metrics
        font = font or QtWidgets.QApplication.font()
        fm = QtGui.QFontMetrics(font)
        self.fh = fm.height()
        self.char_w = max(1, fm.averageCharWidth())
        self.control_h = int(min(max(round(self.fh * m.control_h), m.control_min_px), m.control_max_px))
        self.icon = int(round(self.fh * m.small_icon))
        self.ribbon_icon = int(round(self.fh * m.ribbon_icon))
        self.radius = m.radius_px
        self.pad_h = m.pad_h_px
        self.spacing = m.spacing_px
        self.margin = m.margin_px
        self.base_pt = font.pointSizeF() if font.pointSizeF() > 0 else 9.0
        self.left_min = int(m.left_panel_min_em * self.fh)

    def em(self, k):
        return int(round(k * self.fh))


def arrow_images(color="#4A5563"):
    """Small up / down arrow PNGs for the spin box and combo box sub-controls (a style sheet that styles these
    widgets must also draw their arrows). Written once per process into the temp folder."""
    import os
    import tempfile
    from PyQt5.QtCore import QPointF, Qt
    d = os.path.join(tempfile.gettempdir(), f"polymesher_theme_{os.getpid()}")
    os.makedirs(d, exist_ok=True)
    out = {}
    for name, pts in (("up", ((1, 5), (4.5, 1.5), (8, 5))), ("down", ((1, 1.5), (4.5, 5), (8, 1.5)))):
        for state, col in (("", color), ("_off", "#B4BAC2")):
            path = os.path.join(d, f"arrow_{name}{state}.png")
            if not os.path.exists(path):
                img = QtGui.QImage(18, 13, QtGui.QImage.Format_ARGB32)  # 2x for high-DPI
                img.fill(Qt.transparent)
                p = QtGui.QPainter(img)
                p.setRenderHint(QtGui.QPainter.Antialiasing)
                p.scale(2, 2)
                p.setPen(Qt.NoPen)
                p.setBrush(QtGui.QColor(col))
                p.drawPolygon(QtGui.QPolygonF([QPointF(x, y) for x, y in pts]))
                p.end()
                img.save(path)
            out[name + state] = path.replace("\\", "/")
    return out


def build_qss(tokens=TOKENS, sizes=None, arrows=None):
    """The application style sheet. Object names used: #menubar (QMenuBar), #ribbon* (see pmgui.ribbon),
    #workflowTree, #taskTitle, #hint, #actionRow, #primary (main action buttons), #console, #consoleHeader,
    #viewHeader, #staleChip, #quality, #statusOk/#statusWarn/#statusBad/#statusInfo/#statusRun (message labels),
    #sectionTitle, #noticeWarn/#noticeBad (inline notices)."""
    c = tokens.colors
    s = sizes or Sizes(tokens)
    h = s.control_h
    r = s.radius
    title_pt = s.base_pt + tokens.metrics.title_pt_delta
    ar = arrows or {}
    spin_arrows = ""
    if ar:
        bw = max(14, h // 2 + 2)
        spin_arrows = f"""
QAbstractSpinBox {{ padding-right: {bw}px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border; width: {bw}px; border-left: 1px solid {c.border_light}; background: {c.panel_bg}; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: {r}px; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: {r}px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {c.hover_bg}; }}
QAbstractSpinBox::up-arrow {{ image: url({ar['up']}); width: 9px; height: 6px; }}
QAbstractSpinBox::down-arrow {{ image: url({ar['down']}); width: 9px; height: 6px; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off {{ image: url({ar['up_off']}); }}
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{ image: url({ar['down_off']}); }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: {bw}px;
    border-left: 1px solid {c.border_light}; }}
QComboBox::down-arrow {{ image: url({ar['down']}); width: 9px; height: 6px; }}
QComboBox::down-arrow:disabled {{ image: url({ar['down_off']}); }}
"""
    return spin_arrows + f"""
QMainWindow, QDialog {{ background: {c.window_bg}; color: {c.text}; }}
QWidget {{ color: {c.text}; }}
QToolTip {{ background: #FFFFFF; color: {c.text}; border: 1px solid {c.border}; padding: 3px; }}

QMenuBar#menubar {{ background: {c.menu_bg}; color: {c.menu_fg}; border: none; padding: 1px 4px; }}
QMenuBar#menubar::item {{ background: transparent; color: {c.menu_fg}; padding: 4px 10px; border-radius: {r}px; }}
QMenuBar#menubar::item:selected, QMenuBar#menubar::item:pressed {{ background: {c.menu_hover}; }}
QMenuBar#menubar::item:disabled {{ color: {c.text_disabled}; }}
QMenu {{ background: {c.menu_popup_bg}; border: 1px solid {c.border}; padding: 3px 0px; }}
QMenu::item {{ padding: 4px 24px 4px 26px; color: {c.text}; }}
QMenu::item:selected {{ background: {c.selection_bg}; color: {c.selection_fg}; }}
QMenu::item:disabled {{ color: {c.text_disabled}; }}
QMenu::separator {{ height: 1px; background: {c.border_light}; margin: 3px 6px; }}

QWidget#ribbon {{ background: {c.ribbon_tabs_bg}; }}
QTabBar#ribbonTabs {{ background: transparent; }}
QTabBar#ribbonTabs::tab {{ padding: 4px 14px; margin: 0px; background: transparent; color: {c.text};
    border: 1px solid transparent; border-bottom: none; }}
QTabBar#ribbonTabs::tab:hover {{ background: {c.hover_bg}; }}
QTabBar#ribbonTabs::tab:selected {{ background: {c.ribbon_bg}; border-color: {c.border};
    color: {c.ribbon_tab_fg}; }}
QStackedWidget#ribbonPages {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F6F8FB, stop:0.7 {c.ribbon_bg}, stop:1 {c.ribbon_bg});
    border-top: 1px solid {c.border}; border-bottom: 1px solid {c.border}; }}
QScrollArea#ribbonScroll, QWidget#ribbonPage, QFrame#ribbonGroup {{ background: transparent; border: none; }}
QLabel#ribbonTitle {{ color: {c.ribbon_title}; font-size: {max(7.0, s.base_pt - 1.0):.1f}pt; padding: 0px 4px 1px 4px; }}
QFrame#ribbonSeparator {{ color: {c.ribbon_sep}; }}

QPushButton, QToolButton {{
    background: {c.control_bg}; color: {c.text}; border: 1px solid {c.border}; border-radius: {r}px;
    min-height: {h - 2}px; padding: 0px {s.pad_h}px; }}
QToolButton {{ padding: 0px 4px; }}
QPushButton:hover, QToolButton:hover {{ background: {c.hover_bg}; border-color: {c.hover_border}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c.pressed_bg}; }}
QPushButton:checked, QToolButton:checked {{ background: {c.checked_bg}; border-color: {c.hover_border}; }}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {c.focus}; }}
QPushButton:disabled, QToolButton:disabled {{ background: {c.disabled_bg}; color: {c.text_disabled}; border-color: {c.border_light}; }}
QPushButton#primary {{ background: {c.primary_bg}; color: {c.primary_fg}; border: 1px solid {c.primary_pressed}; font-weight: bold; }}
QPushButton#primary:hover {{ background: {c.primary_hover}; }}
QPushButton#primary:pressed {{ background: {c.primary_pressed}; }}
QPushButton#primary:focus {{ border: 2px solid {c.focus}; }}
QPushButton#primary:disabled {{ background: #B9CDF8; color: #FFFFFF; border-color: #B9CDF8; }}
QToolButton#ribbonButton, QToolButton#ribbonCollapseButton {{ background: transparent; border: 1px solid transparent; }}
QToolButton#ribbonButton[ribbonSize="large"] {{ padding: 2px 3px 1px 3px; }}
QToolButton#ribbonButton[ribbonSize="small"] {{ padding: 0px 5px 0px 3px; }}
QToolButton#ribbonCollapseButton {{ min-height: 0px; padding: 1px; }}
QToolButton#ribbonCollapseButton:hover {{ background: {c.hover_bg}; border-color: {c.hover_border}; }}
QToolButton#ribbonScrollButton {{ background: {c.ribbon_bg}; border: none; border-radius: 0px; padding: 0px;
    color: {c.text}; font-weight: bold; }}
QToolButton#ribbonScrollButton:hover {{ background: {c.hover_bg}; }}
QToolButton#ribbonButton:hover {{ background: {c.hover_bg}; border-color: {c.hover_border}; }}
QToolButton#ribbonButton:pressed {{ background: {c.pressed_bg}; }}
QToolButton#ribbonButton:checked {{ background: {c.checked_bg}; border-color: {c.hover_border}; }}
QToolButton#ribbonButton:disabled {{ background: transparent; border-color: transparent; color: {c.text_disabled}; }}

QLineEdit, QComboBox, QAbstractSpinBox {{
    background: {c.control_bg}; border: 1px solid {c.border}; border-radius: {r}px; min-height: {h - 4}px; padding: 0px 4px; }}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{ border: 1px solid {c.focus}; }}
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {{ background: {c.disabled_bg}; color: {c.text_disabled}; border-color: {c.border_light}; }}
QComboBox QAbstractItemView {{ background: #FFFFFF; selection-background-color: {c.selection_bg}; selection-color: {c.selection_fg}; }}
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled {{ color: {c.text_disabled}; }}
QGroupBox {{ border: 1px solid {c.border_light}; border-radius: {r}px; margin-top: {s.fh // 2 + 4}px; padding-top: 4px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0px 3px; color: {c.text}; font-weight: bold; }}

QTabWidget#leftTabs::pane {{ border: 1px solid {c.border}; background: {c.workflow_bg}; }}
QTabBar::tab {{ background: transparent; color: {c.text_muted}; border: none; border-bottom: 2px solid transparent; padding: 4px 16px; min-height: {h - 8}px; }}
QTabBar::tab:selected {{ color: {c.ribbon_accent}; border-bottom: 2px solid {c.ribbon_accent}; font-weight: bold; }}
QTabBar::tab:hover {{ background: {c.hover_bg}; }}

QTreeWidget#workflowTree, QTreeWidget#outline {{ background: {c.workflow_bg}; border: none; outline: 0; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: #EEF2F8; }}
QTreeWidget#workflowTree::item {{ min-height: {h}px; padding-right: 8px; }}
QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected {{
    background: {c.selection_bg}; color: {c.selection_fg}; }}
QTreeWidget#workflowTree::item:selected, QTreeWidget#outline::item:selected {{
    background: {c.checked_bg}; color: {c.text}; }}
QTreeWidget#workflowTree::branch:selected, QTreeWidget#outline::branch:selected {{ background: {c.checked_bg}; }}
QListWidget, QTableWidget {{ background: #FFFFFF; border: 1px solid {c.border_light}; }}
QHeaderView::section {{ background: #F6F8FB; border: none; border-right: 1px solid {c.border_light}; padding: 2px 4px; }}

QWidget#taskPanel, QScrollArea#taskScroll, QWidget#taskPage {{ background: {c.panel_bg}; }}
QWidget#taskPanel {{ border: 1px solid {c.border}; }}
QLabel#taskTitle {{ font-size: {title_pt:.1f}pt; font-weight: bold; color: {c.text}; padding: 8px 10px 2px 10px; }}
QLabel#hint {{ color: {c.text_muted}; }}
QLabel#stepNote {{ color: {c.text_muted}; background: #F6F8FB; border: 1px solid {c.border_light}; border-radius: {r}px; padding: 4px 6px; }}
QLabel#stepNote[used="true"] {{ color: {c.ok}; }}
QPushButton#nextStep {{ background: transparent; border: 1px solid transparent; color: {c.ribbon_accent}; font-weight: bold; padding: 2px 6px; }}
QPushButton#nextStep:hover {{ background: {c.hover_bg}; border-color: {c.hover_border}; }}
QFrame#actionRow {{ background: #F6F8FB; border-top: 1px solid {c.border_light}; }}
QLabel#quality {{ color: {c.text}; }}
QLabel#statusOk {{ color: {c.ok}; }}
QLabel#statusWarn {{ color: {c.stale}; }}
QLabel#statusBad {{ color: {c.failed}; }}
QLabel#statusInfo {{ color: {c.info}; }}
QLabel#statusRun {{ color: {c.running}; font-weight: bold; }}
QLabel#sectionTitle {{ color: {c.text}; font-weight: bold; padding-top: 4px; }}
QLabel#noticeWarn {{ background: {c.warn_bg}; color: {c.warn_fg}; border: 1px solid {c.warn_border}; border-radius: {r}px; padding: 3px 6px; }}
QLabel#noticeBad {{ background: {c.warn_bg}; color: {c.failed}; border: 1px solid {c.failed}; border-radius: {r}px; padding: 3px 6px; }}

QFrame#viewHeader, QFrame#consoleHeader {{ background: {c.header_bg}; border: none; }}
QLabel#viewTitle, QLabel#consoleTitle {{ color: {c.header_fg}; font-weight: bold; }}
QLabel#staleChip {{ background: {c.warn_bg}; color: {c.warn_fg}; border: 1px solid {c.warn_border}; border-radius: {r}px; padding: 1px 6px; font-weight: bold; }}
QFrame#toolStrip {{ background: {c.ribbon_bg}; border: 1px solid {c.border_light}; }}
QFrame#toolStripSep {{ background: {c.ribbon_sep}; border: none; margin: 2px; }}
QToolButton#toolStripButton, QToolButton#rowTool {{ background: transparent; border: 1px solid transparent; border-radius: {r}px; padding: 0px; }}
QToolButton#toolStripButton:hover, QToolButton#rowTool:hover {{ background: {c.hover_bg}; border-color: {c.hover_border}; }}
QToolButton#toolStripButton:pressed, QToolButton#rowTool:pressed {{ background: {c.pressed_bg}; }}
QToolButton#toolStripButton:checked {{ background: {c.checked_bg}; border-color: {c.hover_border}; }}
QToolButton#toolStripButton:disabled, QToolButton#rowTool:disabled {{ color: {c.text_disabled}; border-color: transparent; background: transparent; }}
QToolButton#rowTool::menu-indicator {{ image: none; }}
QLabel#selInfo {{ color: {c.text_muted}; padding: 0px 6px; }}
QTabBar#viewTabs::tab {{ background: transparent; color: {c.header_fg}; border: none; border-bottom: 2px solid transparent; padding: 2px 12px; min-height: {h - 8}px; }}
QTabBar#viewTabs::tab:selected {{ background: transparent; color: {c.ribbon_accent}; border-bottom: 2px solid {c.ribbon_accent}; font-weight: bold; }}
QTabBar#viewTabs::tab:hover {{ background: {c.hover_bg}; }}
QTabBar#viewTabs::tab:disabled {{ color: {c.text_disabled}; }}
QPlainTextEdit#console {{ background: {c.console_bg}; color: {c.console_fg}; border: 1px solid {c.border}; }}

QSplitter::handle {{ background: {c.border_light}; }}
QSplitter::handle:horizontal {{ width: 3px; }}
QSplitter::handle:vertical {{ height: 3px; }}
QSplitter::handle:hover {{ background: {c.hover_border}; }}
QStatusBar {{ background: {c.window_bg}; color: {c.text}; border-top: 1px solid {c.border_light}; }}
QStatusBar QLabel {{ color: {c.text}; }}
QProgressBar {{ border: 1px solid {c.border}; border-radius: {r}px; background: #FFFFFF; max-height: {h - 10}px; }}
QProgressBar::chunk {{ background: {c.running}; }}
"""


def apply_app_theme(app, tokens=TOKENS):
    """Fusion style + palette + style sheet; returns the Sizes used."""
    app.setStyle("Fusion")
    c = tokens.colors
    pal = app.palette()
    pal.setColor(QtGui.QPalette.Window, QtGui.QColor(c.window_bg))
    pal.setColor(QtGui.QPalette.WindowText, QtGui.QColor(c.text))
    pal.setColor(QtGui.QPalette.Base, QtGui.QColor("#FFFFFF"))
    pal.setColor(QtGui.QPalette.Text, QtGui.QColor(c.text))
    pal.setColor(QtGui.QPalette.Button, QtGui.QColor(c.control_bg))
    pal.setColor(QtGui.QPalette.ButtonText, QtGui.QColor(c.text))
    pal.setColor(QtGui.QPalette.Highlight, QtGui.QColor(c.selection_bg))
    pal.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor(c.selection_fg))
    pal.setColor(QtGui.QPalette.ToolTipBase, QtGui.QColor("#FFFFFF"))
    pal.setColor(QtGui.QPalette.ToolTipText, QtGui.QColor(c.text))
    for role in (QtGui.QPalette.WindowText, QtGui.QPalette.Text, QtGui.QPalette.ButtonText):
        pal.setColor(QtGui.QPalette.Disabled, role, QtGui.QColor(c.text_disabled))
    app.setPalette(pal)
    if tokens.base_pt > 0:
        f = app.font()
        f.setPointSizeF(tokens.base_pt)
        app.setFont(f)
    sizes = Sizes(tokens)
    app.setStyleSheet(build_qss(tokens, sizes, arrow_images()))
    return sizes


def ensure_theme(app=None, tokens=TOKENS):
    """Apply the theme once (also when MainWindow is created by a test without going through main())."""
    app = app or QtWidgets.QApplication.instance()
    if app is not None and not app.property("pmThemeApplied"):
        apply_app_theme(app, tokens)
        app.setProperty("pmThemeApplied", True)
