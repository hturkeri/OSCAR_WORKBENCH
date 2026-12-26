"""MiHAD ana penceresi: menü, şerit (ribbon), Araç Kutusu, Proje Şeması, Özellikler, Mesajlar/İlerleme."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QApplication, QDialog, QDockWidget, QFileDialog, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QTabWidget, QToolBar, QToolButton)

from workbench.core import yerel_guncelleme as yg
from . import model
from .controller import ProjectController
from .dx_views import DOEView, OptimizationView
from .icons import action_icon, app_icon, norm_state, norm_type, ribbon_template_icon
from .messages import MessagesPanel
from .options_dialog import OptionsDialog
from .parameters_view import ManageParametersDialog, ParametersView
from .progress import ProgressPanel
from .properties import PropertiesPanel
from .ribbon import RibbonBar
from .schematic import SchematicScene, SchematicView
from .toolbox import ToolboxWidget

APP_TITLE = "MiHAD Workbench"
APP_FULL_NAME = "Milli Hesaplamalı Akışkanlar Dinamiği Yazılımı"
UNIT_SYSTEMS = [("si", "SI (m, kg, s, K)"), ("si_mm", "SI-mm (mm, kg, s, K)"), ("metric", "Metrik (cm, g, s, °C)"),
                ("us", "ABD (in, lbm, s, °F)")]
EXT_FILTER = ("Desteklenen veriler (*.step *.stp *.pcad *.mitcad *.msh *.cas);;STEP (*.step *.stp);;persistCAD (*.pcad);;"
              "MitCad (*.mitcad);;"
              "Fluent ağı (*.msh);;Tüm dosyalar (*)")


class MainWindow(QMainWindow):
    def __init__(self, controller: ProjectController | None = None, engines=None, settings=None):
        super().__init__()
        self.controller = controller or ProjectController(engines=engines, settings=settings)
        self.confirm = True          # testlerde False: onay kutuları gösterilmez
        self.setWindowIcon(app_icon())
        from workbench.app import apply_taskbar_identity
        apply_taskbar_identity(self)  # görev çubuğunda MiHAD logosu (pythonw ikonu yerine); her başlatma yolunda
        self.resize(1440, 900)
        self.setObjectName("mainWindow")
        c = self.controller
        # ---- merkez: sekmeler
        self.tabs = QTabWidget()
        self.tabs.setObjectName("centralTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.scene = SchematicScene(c, self)
        self.view = SchematicView(self.scene)
        self.tabs.addTab(self.view, action_icon("layout"), "Proje Şeması")
        self.tabs.tabBar().setTabButton(0, self.tabs.tabBar().ButtonPosition.RightSide, None)
        self.setCentralWidget(self.tabs)
        self.params_view: ParametersView | None = None
        self.dx_tabs: dict[str, QDialog] = {}
        # ---- yuvalar
        self.toolbox = ToolboxWidget()
        self.dock_toolbox = self._dock("Araç Kutusu", self.toolbox, Qt.LeftDockWidgetArea, "dockToolbox")
        self.props = PropertiesPanel(c)
        self.dock_props = self._dock("Özellikler", self.props, Qt.RightDockWidgetArea, "dockProperties")
        self.messages = MessagesPanel()
        self.dock_messages = self._dock("Mesajlar", self.messages, Qt.BottomDockWidgetArea, "dockMessages")
        self.progress = ProgressPanel(c)
        self.dock_progress = self._dock("İlerleme", self.progress, Qt.BottomDockWidgetArea, "dockProgress")
        self.tabifyDockWidget(self.dock_messages, self.dock_progress)
        self.dock_messages.raise_()
        self.resizeDocks([self.dock_toolbox, self.dock_props], [230, 330], Qt.Horizontal)
        self.resizeDocks([self.dock_messages, self.dock_progress], [260, 260], Qt.Vertical)
        # ---- eylemler, menüler, şerit
        self._build_actions()
        self._build_menus()
        self._build_ribbon()
        self.dx_status = QPushButton("")
        self.dx_status.setObjectName("dxStatusButton")
        self.dx_status.setFlat(True)
        self.dx_status.setCursor(Qt.PointingHandCursor)
        self.dx_status.setToolTip("Optimizasyon izleme ekranını aç")
        self.dx_status.hide()
        self.dx_status.clicked.connect(self.open_dx_monitor)
        self._dx_status_uid = ""
        self.statusBar().addPermanentWidget(self.dx_status)
        self.run_status = QPushButton("")
        self.run_status.setObjectName("runStatusButton")
        self.run_status.setFlat(True)
        self.run_status.setCursor(Qt.PointingHandCursor)
        self.run_status.setToolTip("Koşan hücreyi şemada yakından göster (Ctrl+2)")
        self.run_status.setStyleSheet("QPushButton{color:#0b3d91; font-weight:bold; padding:0 8px; border:none;}"
                                      "QPushButton:hover{text-decoration:underline;}")
        self.run_status.hide()
        self.run_status.clicked.connect(self.show_running)
        self.statusBar().addPermanentWidget(self.run_status)
        self.zoom_label = QLabel("100%")
        self.statusBar().addPermanentWidget(self.zoom_label)
        hub = c.dx_hub
        hub.changed.connect(self._dx_status_update)
        hub.runStarted.connect(self._dx_status_update)
        hub.runFinished.connect(self._dx_status_update)
        self._dx_timer = QTimer(self)
        self._dx_timer.setInterval(1000)
        self._dx_timer.timeout.connect(lambda: self._dx_status_update(""))
        # ---- sinyaller
        self.toolbox.tree.templateActivated.connect(self.add_from_toolbox)
        self.scene.selectionInfo.connect(self.props.show_item)
        self.scene.openParameters.connect(self.open_parameters)
        self.scene.cellActivated.connect(self.activate_cell)
        self.controller.editError.connect(self._on_edit_error)
        self.scene.chooseExternal.connect(self.choose_external_data)
        self.scene.statusMessage.connect(self.show_status)
        self.scene.actionRequested.connect(self._scene_action)
        self.view.zoomChanged.connect(lambda z: self.zoom_label.setText(f"{z * 100:.0f}%"))
        c.statusMessage.connect(self.show_status)
        c.projectEvent.connect(self._running_update)
        c.projectReplaced.connect(self._running_update)
        c.busyChanged.connect(self._running_update)
        hub.runStarted.connect(self._running_update)
        hub.runFinished.connect(self._running_update)
        c.logMessage.connect(self.messages.add)
        c.updateFinished.connect(lambda *_: self.messages.flush())   # biriken günlük satırları güncelleme sonunda
        c.busyChanged.connect(self._busy)
        c.undoChanged.connect(self._update_title)
        c.undoChanged.connect(self._update_undo)
        c.projectReplaced.connect(self._project_replaced)
        c.projectEvent.connect(self._project_event)
        c.updateFinished.connect(lambda ok: self.dock_progress.raise_() if not ok else None)
        self._busy(False)
        self._update_title()
        self._update_undo()
        self._sync_local_update()
        self.show_status("Hazır")

    # ------------------------------------------------------------------ kurulum yardımcıları
    def _dock(self, title, widget, area, name):
        d = QDockWidget(title, self)
        d.setObjectName(name)
        d.setWidget(widget)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable |
                      QDockWidget.DockWidgetFloatable)
        self.addDockWidget(area, d)
        return d

    def _a(self, text, slot, name, shortcut=None, icon=None, tip=None):
        a = QAction(text, self)
        a.setObjectName(name)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if icon:
            a.setIcon(action_icon(icon))
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _build_actions(self):
        c = self.controller
        A = self._a
        self.act_new = A("Yeni", self.new_project, "actNew", QKeySequence.New, "new")
        self.act_open = A("Aç…", self.open_dialog, "actOpen", QKeySequence.Open, "open")
        self.act_save = A("Kaydet", self.save, "actSave", QKeySequence.Save, "save", "Projeyi kaydet")
        self.act_save_as = A("Farklı Kaydet…", self.save_as, "actSaveAs", QKeySequence.SaveAs, "save_as",
                              "Projeyi yeni bir adla kaydet")
        self.act_archive = A("Arşivle…", self.archive, "actArchive", None, "archive", "Projeyi .wbpz olarak arşivle")
        self.act_restore = A("Arşivden Aç…", self.restore_archive, "actRestore", None, "archive_open",
                              "Bir .wbpz arşivini seçilen dizine açar")
        self.act_quit = A("Çıkış", self.close, "actQuit", QKeySequence.Quit, "quit")
        self.act_undo = A("Geri Al", self.undo, "actUndo", QKeySequence.Undo, "undo")
        self.act_redo = A("İleri Al", self.redo, "actRedo", QKeySequence.Redo, "redo")
        self.act_delete = A("Sil", self.request_delete_selected, "actDelete", None, "delete",
                                 "Şemada seçili sistemi / bağlantıyı sil (Delete)")
        self.act_layout = A("Şemayı Düzenle", self.scene.auto_layout, "actLayout", "Ctrl+L", "layout",
                            "Sistemleri otomatik yerleştir")
        self.act_fit = A("Sığdır", self.view.zoom_fit, "actFit", "Ctrl+0", "zoom_fit")
        self.act_zoom_in = A("Yakınlaştır", lambda: self.view.zoom(1.15), "actZoomIn", QKeySequence.ZoomIn,
                              "zoom_in")
        self.act_zoom_out = A("Uzaklaştır", lambda: self.view.zoom(1 / 1.15), "actZoomOut", QKeySequence.ZoomOut,
                               "zoom_out")
        self.act_zoom_100 = A("%100", self.view.reset_zoom, "actZoom100", "Ctrl+1", "zoom_100")
        self.act_running = A("Koşan Hücre", self.show_running, "actZoomRunning", "Ctrl+2", "zoom_running",
                             "Koşan hücreyi şemada ortala ve yakınlaştır; birden çok koşan varsa hepsini sığdır")
        self.act_running.setEnabled(False)
        self.act_params = A("Parametre Kümesi", self.open_parameters, "actParams", None, "params",
                            "Parametreler ve Tasarım Noktaları")
        self.act_update = A("Proje Güncelle", c.update_project, "actUpdateProject", "F5", "update_project",
                            "Güncel olmayan tüm hücreleri güncelle")
        self.act_refresh = A("Projeyi Yenile", c.refresh_project, "actRefreshProject", "F6", "refresh_project",
                             "Üst verisi değişen hücrelere veriyi aktar")
        self.act_update_dps = A("Tüm Tasarım Noktalarını Güncelle", lambda: c.update_design_points(None),
                                "actUpdateAllDPs", None, "update_dps")
        self.act_stop = A("Durdur", c.stop, "actStop", None, "stop", "Çalışan güncellemeyi durdur")
        # Yerel Güncelleme kipi: Ağ yalnız değişen bölgeyi yeniden ağlar, Çözüm önceki sonuçtan başlar
        self.act_local_update = A(yg.LABEL, self.toggle_local_update, "actLocalUpdate", None, "local_update", yg.TIP)
        self.act_local_update.setCheckable(True)
        self.act_options = A("Seçenekler…", self.options, "actOptions", None, "options")
        self.act_script = A("Betik Çalıştır…", self.run_script, "actRunScript", None, "script")
        self.act_sync = A("Bileşenleri Derle ve Güncelle", lambda: c.sync_components(True, bundled_build=True),
                          "actSyncComponents", None,
                          "sync", "persistCAD'i gerekirse derle (dış eşitleme kapalıyken gömülü kaynak "
                          "bilesenler\\persistcad, MSYS2 CLANG64); persistCAD, MiHAD Mesher ve MiHAD CFD'nin yeni "
                          "dosyalarını bilesenler klasörüne al")
        self.act_journal = A("Günlüğü Kaydet…", self.save_journal, "actSaveJournal", None, "journal",
                              "Yapılan işlemleri Python betiği olarak kaydet")
        self.act_save_msgs = A("Mesajları Kaydet…", self.save_messages, "actSaveMessages", None, "save_msgs",
                                "Mesajlar panelinin içeriğini metin dosyasına yaz")
        self.act_about = A("Hakkında", self.about, "actAbout", None, "about")
        self.act_methods = A("Bağlantı Yöntemleri", self.connection_help, "actConnHelp", None, "conn_help",
                              "Sistemleri bağlama yollarının özeti")
        self.act_units = A("Birimler", self._popup_units, "actUnitsMenu", None, "units", "Proje birim sistemi")
        # Araç Kutusu şablonları: şeritteki "Sistemler" sayfasından tek tıkla şemaya eklenir
        self.act_add: dict[str, QAction] = {}
        for _group, items in model.toolbox_groups():
            for tmpl in items:
                tid = model._tmpl_id(tmpl)
                a = A(model.template_title(tid), lambda _=False, t=tid: self.add_from_toolbox(t), f"actAdd_{tid}",
                      None, None, f"Şemaya yeni “{model.template_title(tid)}” sistemi ekle")
                a.setIcon(ribbon_template_icon(tid))
                self.act_add[tid] = a
        for d, icon in ((self.dock_toolbox, "panel_toolbox"), (self.dock_props, "panel_props"),
                        (self.dock_messages, "panel_messages"), (self.dock_progress, "panel_progress")):
            d.toggleViewAction().setIcon(action_icon(icon))
            d.toggleViewAction().setToolTip(f"{d.windowTitle()} panelini göster / gizle")

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&Dosya")
        for a in (self.act_new, self.act_open, self.act_save, self.act_save_as):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.act_archive)
        m.addAction(self.act_restore)
        m.addSeparator()
        self.recent_menu = m.addMenu("Son Projeler")
        self.recent_menu.setObjectName("menuRecent")
        self.recent_menu.setIcon(action_icon("recent"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self._fill_recent()
        m.addSeparator()
        m.addAction(self.act_quit)
        m = mb.addMenu("D&üzen")
        m.addAction(self.act_undo)
        m.addAction(self.act_redo)
        m.addSeparator()
        m.addAction(self.act_delete)
        m = mb.addMenu("&Görünüm")
        for a in (self.act_layout, self.act_fit, self.act_zoom_in, self.act_zoom_out, self.act_zoom_100,
                  self.act_running):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.act_params)
        m.addSeparator()
        for d in (self.dock_toolbox, self.dock_props, self.dock_messages, self.dock_progress):
            m.addAction(d.toggleViewAction())
        m = mb.addMenu("&Araçlar")
        for a in (self.act_update, self.act_refresh, self.act_update_dps, self.act_stop):
            m.addAction(a)
        m.addAction(self.act_local_update)
        m.addSeparator()
        m.addAction(self.act_options)
        m.addAction(self.act_sync)
        m.addAction(self.act_script)
        m.addAction(self.act_journal)
        m.addAction(self.act_save_msgs)
        m = mb.addMenu("&Birimler")
        self.units_menu = m
        self.units_group = QActionGroup(self)
        cur = self._extra().get("units", "si_mm")
        for key, text in UNIT_SYSTEMS:
            a = QAction(text, self, checkable=True)
            a.setObjectName(f"actUnits_{key}")
            a.setChecked(key == cur)
            a.triggered.connect(lambda _=False, k=key: self._set_units(k))
            self.units_group.addAction(a)
            m.addAction(a)
        m.addSeparator()
        self.act_show_units = QAction("Değerleri Proje Birimlerinde Göster", self, checkable=True)
        self.act_show_units.setObjectName("actShowUnits")
        self.act_show_units.setIcon(action_icon("show_units"))
        self.act_show_units.setChecked(True)
        m.addAction(self.act_show_units)
        m = mb.addMenu("&Yardım")
        m.addAction(self.act_methods)
        m.addAction(self.act_about)

    def _build_ribbon(self):
        """Şerit: Proje / Sistemler / Görünüm / Araçlar / Yardım sekmeleri (menü çubuğu da durur)."""
        rb = RibbonBar(self)
        # ---- Proje
        pg = rb.add_page("Proje", "project")
        g = pg.add_group("Dosya")
        g.add_large(self.act_new)
        g.add_large(self.act_open, "Aç", menu=self.recent_menu)
        g.add_large(self.act_save)
        g.add_small(self.act_save_as, "Farklı Kaydet")
        g.add_small(self.act_archive, "Arşivle")
        g.add_small(self.act_restore, "Arşivden Aç")
        g = pg.add_group("Güncelleme")
        g.add_large(self.act_update, "Proje\nGüncelle")
        g.add_large(self.act_refresh, "Projeyi\nYenile")
        g.add_large(self.act_update_dps, "Tasarım\nNoktaları")
        g.add_large(self.act_stop)
        g.add_large(self.act_local_update, "Yerel\nGüncelleme")
        g = pg.add_group("Düzen")
        g.add_small(self.act_undo)
        g.add_small(self.act_redo)
        g.add_small(self.act_delete)
        g = pg.add_group("Şema")
        g.add_large(self.act_layout, "Şemayı\nDüzenle")
        g.add_large(self.act_fit)
        g.add_large(self.act_running, "Koşan\nHücre")
        g = pg.add_group("Parametreler")
        g.add_large(self.act_params, "Parametre\nKümesi")
        # ---- Sistemler (Araç Kutusu grupları)
        pg = rb.add_page("Sistemler", "systems")
        for group, items in model.toolbox_groups():
            g = pg.add_group(group)
            for tmpl in items:
                tid = model._tmpl_id(tmpl)
                g.add_large(self.act_add[tid], self._ribbon_label(model.template_title(tid)))
        # ---- Görünüm
        pg = rb.add_page("Görünüm", "view")
        g = pg.add_group("Yakınlaştırma")
        g.add_large(self.act_fit)
        g.add_large(self.act_running, "Koşan\nHücre")
        g.add_small(self.act_zoom_in)
        g.add_small(self.act_zoom_out)
        g.add_small(self.act_zoom_100)
        g = pg.add_group("Şema")
        g.add_large(self.act_layout, "Şemayı\nDüzenle")
        g.add_large(self.act_params, "Parametre\nKümesi")
        g = pg.add_group("Paneller")
        for d in (self.dock_toolbox, self.dock_props, self.dock_messages, self.dock_progress):
            g.add_large(d.toggleViewAction(), self._ribbon_label(d.windowTitle()))
        g = pg.add_group("Şerit")
        g.add_large(rb.act_collapse, "Şeridi\nDaralt")
        # ---- Araçlar
        pg = rb.add_page("Araçlar", "tools")
        g = pg.add_group("Ayarlar")
        g.add_large(self.act_options, "Seçenekler")
        g.add_large(self.act_units, menu=self.units_menu, popup=QToolButton.InstantPopup)
        g = pg.add_group("Bileşenler")
        g.add_large(self.act_sync, "Derle ve\nGüncelle")
        g = pg.add_group("Betik ve Günlük")
        g.add_large(self.act_script, "Betik\nÇalıştır")
        g.add_large(self.act_journal, "Günlüğü\nKaydet")
        g.add_large(self.act_save_msgs, "Mesajları\nKaydet")
        # ---- Yardım
        pg = rb.add_page("Yardım", "help")
        g = pg.add_group("Yardım")
        g.add_large(self.act_methods, "Bağlantı\nYöntemleri")
        g.add_large(self.act_about)
        self.addAction(rb.act_collapse)
        rb.set_collapsed(bool(self._extra().get("ribbon_collapsed", False)))
        rb.collapsedChanged.connect(self._ribbon_collapsed)
        tb = QToolBar("Şerit")
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setStyleSheet("QToolBar#mainToolbar { border: none; padding: 0; spacing: 0; }")
        tb.addWidget(rb)
        tb.toggleViewAction().setEnabled(False)      # şerit gizlenmez (daraltılır: Ctrl+F1)
        self.addToolBar(tb)
        self.ribbon_toolbar = tb
        self.ribbon = rb
        self.toolbar = rb                             # .actions(): şeritteki tüm eylemler (canlı MCP "toolbar")

    @staticmethod
    def _ribbon_label(text: str) -> str:
        """Büyük düğme yazısı: uzun adları ortaya en yakın boşluktan iki satıra böler."""
        text = text.replace("&", "").rstrip("…")
        if len(text) <= 10 or " " not in text:
            return text
        cuts = [i for i, ch in enumerate(text) if ch == " "]
        i = min(cuts, key=lambda k: abs(k - len(text) / 2))
        return text[:i] + "\n" + text[i + 1:]

    def _ribbon_collapsed(self, on):
        self._extra()["ribbon_collapsed"] = bool(on)
        self._save_settings()

    def _popup_units(self):
        self.units_menu.popup(self.cursor().pos())

    # ------------------------------------------------------------------ durum
    def show_status(self, text):
        self.statusBar().showMessage(text, 8000)

    def _busy(self, on):
        for a in (self.act_update, self.act_refresh, self.act_update_dps, self.act_new, self.act_open,
                  self.act_restore, self.act_layout, self.act_script, self.act_undo, self.act_redo,
                  *self.act_add.values()):
            a.setEnabled(not on)
        self.act_stop.setEnabled(on)
        self.act_local_update.setEnabled(not on)
        self.toolbox.setEnabled(not on)
        if on:
            self.dock_progress.raise_()
        else:
            self._update_undo()

    def _dx_status_update(self, uid=""):
        """Durum çubuğunda kalıcı optimizasyon özeti (tıklanınca izleme sekmesi)."""
        hub = self.controller.dx_hub
        act = hub.active()
        if uid and uid in hub.states:
            self._dx_status_uid = uid if (uid in act or not act) else (act[-1] if act else uid)
        if act and self._dx_status_uid not in act:
            self._dx_status_uid = act[-1]
        st = hub.states.get(self._dx_status_uid)
        if st is None or not st.started_at and not st.rows:
            self.dx_status.hide()
            self._dx_timer.stop()
            return
        running = st.running
        self.dx_status.setText(("⟳ " if running else "✓ " if st.status in ("done", "budget") else "■ ") + st.summary())
        col = "#0b3d91" if running else ("#1b6e26" if st.status in ("done", "budget") else "#8a5a00")
        self.dx_status.setStyleSheet(f"QPushButton{{color:{col}; font-weight:bold; padding:0 8px; border:none;}}"
                                     "QPushButton:hover{text-decoration:underline;}")
        self.dx_status.show()
        if running and not self._dx_timer.isActive():
            self._dx_timer.start()
        elif not running:
            self._dx_timer.stop()

    # ------------------------------------------------------------------ koşan hücre
    def _running_update(self, *_):
        """Durum çubuğundaki "⟳ BG2 Çözüm" düğmesi ve Koşan Hücre eylemi: yalnız koşan hücre varken."""
        uids = self.scene.running_cells()
        self.act_running.setEnabled(bool(uids))
        self.run_status.setVisible(bool(uids))
        if uids:
            cells = self.controller.project.cells
            more = f" +{len(uids) - 1}" if len(uids) > 1 else ""
            self.run_status.setText(f"⟳ {uids[0]} {model.cell_label(cells[uids[0]])}{more}")

    def show_running(self, *_) -> list[str]:
        self.tabs.setCurrentIndex(0)
        uids = self.view.zoom_running()
        self.show_status(f"Koşan: {', '.join(uids)}" if uids else "Koşan hücre yok")
        return uids

    def open_dx_monitor(self, uid=None):
        uid = uid or self._dx_status_uid
        if not uid or uid not in self.controller.project.cells:
            return None
        w = self.open_dx_view(uid)
        return w.show_monitor() if hasattr(w, "show_monitor") else w

    def _update_undo(self):
        c = self.controller
        self.act_undo.setEnabled(c.can_undo())
        self.act_redo.setEnabled(c.can_redo())

    def _update_title(self):
        p = self.controller.project
        name = p.path.name if getattr(p, "path", None) else "Adsız"
        self.setWindowTitle(f"{name}{' *' if self.controller.dirty else ''} — {APP_TITLE}")

    # ------------------------------------------------------------------ yerel güncelleme
    def toggle_local_update(self, _checked=False):
        """Yerel Güncelleme anahtarı: kapalı ya da kısmi ise tüm uygun hücrelerde açar, açıksa kapatır."""
        on = self.controller.project.local_update_state() != "on"
        if self.controller.set_local_update(on) is not None:
            self.show_status(f"{yg.LABEL} {'açık' if on else 'kapalı'}: " +
                             ("geometri değişince ağda yalnız değişen bölge yeniden ağlanır, çözüm önceki sonuçtan "
                              "başlar" if on else "tam ağ ve varsayılan başlangıç değerleri"))
        self._sync_local_update()

    def _sync_local_update(self):
        a = getattr(self, "act_local_update", None)
        if a is None:
            return
        st = self.controller.project.local_update_state()
        a.blockSignals(True)
        a.setChecked(st != "off")
        a.blockSignals(False)
        a.setText(yg.LABEL + (" (kısmi)" if st == "mixed" else ""))
        tip = yg.TIP + ("\nŞu an yalnız bazı hücrelerde açık; tıklayınca hepsinde açılır." if st == "mixed" else "")
        a.setToolTip(tip)
        a.setStatusTip(tip)

    def _project_replaced(self):
        for i in range(self.tabs.count() - 1, 0, -1):
            self.tabs.removeTab(i)
        self.params_view = None
        self.dx_tabs.clear()
        self._dx_status_uid = ""
        self._dx_status_update("")
        self._update_title()
        self._update_undo()
        self._sync_local_update()
        QTimer.singleShot(0, self.view.zoom_fit)

    def _project_event(self, ev, data):
        self._update_title()
        if ev in ("cell_changed", "local_update", "system_added", "system_removed", "project_loaded"):
            self._sync_local_update()
        if ev in ("system_removed", "renamed", "project_loaded"):
            QTimer.singleShot(0, self._prune_dx_tabs)

    def _prune_dx_tabs(self):
        p = self.controller.project
        cids = {getattr(c, "cid", None): c.uid for c in p.cells.values()}
        for key, w in list(self.dx_tabs.items()):
            cid = getattr(w, "_cid", None)
            if cid not in cids:
                i = self.tabs.indexOf(w)
                if i > 0:
                    self.tabs.removeTab(i)
                del self.dx_tabs[key]
            else:
                w.uid = cids[cid]
                i = self.tabs.indexOf(w)
                if i > 0:
                    self.tabs.setTabText(i, self._dx_title(p.cells[w.uid]))

    def _close_tab(self, i):
        if i == 0:
            return
        w = self.tabs.widget(i)
        self.tabs.removeTab(i)
        if w is self.params_view:
            self.params_view = None
        for k, v in list(self.dx_tabs.items()):
            if v is w:
                del self.dx_tabs[k]
        w.deleteLater()

    # ------------------------------------------------------------------ ayarlar / son projeler
    def _extra(self) -> dict:
        s = self.controller.settings
        if s is None:
            return {}
        if not isinstance(getattr(s, "extra", None), dict):
            s.extra = {}
        return s.extra

    def _save_settings(self):
        s = self.controller.settings
        if s is not None and hasattr(s, "save"):
            try:
                s.save()
            except OSError as exc:
                self.show_status(f"Ayarlar kaydedilemedi: {exc}")

    def _set_units(self, key):
        self._extra()["units"] = key
        self._save_settings()
        self.show_status(f"Birim sistemi: {dict(UNIT_SYSTEMS)[key]}")

    def _add_recent(self, path):
        rec = [str(Path(path))] + [r for r in self._extra().get("recent", []) if r != str(Path(path))]
        self._extra()["recent"] = rec[:10]
        self._save_settings()

    def _fill_recent(self):
        self.recent_menu.clear()
        rec = self._extra().get("recent", [])
        for r in rec:
            a = self.recent_menu.addAction(r)
            a.triggered.connect(lambda _=False, r=r: self.open_project(r))
        if not rec:
            a = self.recent_menu.addAction("(boş)")
            a.setEnabled(False)

    # ------------------------------------------------------------------ dosya işlemleri
    def _confirm_discard(self) -> bool:
        if not self.confirm or not self.controller.dirty or not self.controller.project.systems:
            return True
        r = QMessageBox.question(self, APP_TITLE, "Kaydedilmemiş değişiklikler var. Kaydedilsin mi?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_project(self):
        if self._confirm_discard():
            self.controller.new_project()

    def open_dialog(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Proje Aç", "", "MiHAD Workbench projesi (*.wbpj)")
        if path:
            self.open_project(path)

    def open_project(self, path) -> bool:
        try:
            self.controller.open_project(path)
        except Exception as exc:  # noqa: BLE001
            self._error(f"Proje açılamadı:\n{exc}")
            return False
        self._add_recent(path)
        QTimer.singleShot(50, self.view.zoom_fit)     # şema ertelenmiş kurulur; ardından tüm sistemleri göster
        return True

    def save(self) -> bool:
        if self.controller.project.path is None:
            return self.save_as()
        return self._do_save(None)

    def save_as(self, path=None) -> bool:
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Farklı Kaydet", "proje.wbpj",
                                                  "MiHAD Workbench projesi (*.wbpj)")
        if not path:
            return False
        return self._do_save(path)

    def _do_save(self, path) -> bool:
        try:
            self.controller.save(path)
        except Exception as exc:  # noqa: BLE001
            self._error(f"Kaydedilemedi:\n{exc}")
            return False
        self._add_recent(self.controller.project.path)
        self._update_title()
        return True

    def archive(self, path=None):
        if self.controller.project.path is None and not self.save_as():
            return
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Arşivle", f"{self.controller.project.name}.wbpz",
                                                  "Proje arşivi (*.wbpz)")
        if path:
            try:
                self.controller.archive(path)
            except Exception as exc:  # noqa: BLE001
                self._error(f"Arşivlenemedi:\n{exc}")

    def restore_archive(self, path=None, target=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Arşivden Aç", "", "Proje arşivi (*.wbpz)")
        if not path:
            return
        if not target:
            target = QFileDialog.getExistingDirectory(self, "Arşivin açılacağı dizin", str(Path(path).parent))
        if not target:
            return
        try:
            self.controller.restore_archive(path, target)
            self._add_recent(self.controller.project.path)
        except Exception as exc:  # noqa: BLE001
            self._error(f"Arşiv açılamadı:\n{exc}")

    def _error(self, text):
        self.messages.add("error", text)
        self.show_status(text.splitlines()[0])
        if self.confirm:
            QMessageBox.critical(self, APP_TITLE, text)

    # ------------------------------------------------------------------ düzenleme
    def undo(self):
        self.controller.undo()

    def redo(self):
        self.controller.redo()

    def request_delete_selected(self):
        sel = [it for it in self.scene.selectedItems()]
        from .schematic import SystemItem
        n_sys = sum(1 for it in sel if isinstance(it, SystemItem))
        if n_sys and self.confirm:
            r = QMessageBox.question(self, APP_TITLE, f"Seçili {n_sys} sistem silinsin mi?")
            if r != QMessageBox.Yes:
                return False
        return self.scene.delete_selected()

    def add_from_toolbox(self, tid):
        """Araç kutusunda çift tık: şemada boş yere bağımsız sistem."""
        items = list(self.scene.system_items.values())
        if items:
            x = max(it.pos().x() for it in items) + 300
            y = min(it.pos().y() for it in items)
        else:
            x, y = 40.0, 40.0
        if model.is_dx_template(tid) and self.scene.param_bar.isVisible():
            bar = self.scene.param_bar.sceneBoundingRect()
            dx_items = [it for it in items if model.is_dx_template(it.template_id)]
            x = (max(it.pos().x() for it in dx_items) + 300) if dx_items else bar.left() + 30
            y = bar.bottom() + 40
        return self.controller.add_system(tid, self.scene._free_pos((x, y)))

    # ------------------------------------------------------------------ hücre etkinleştirme (çift tık / Düzenle)
    def choose_file(self, title, filt, directory=False, start="") -> str:
        """Dosya/dizin seçimi (testlerde değiştirilebilir)."""
        if directory:
            return QFileDialog.getExistingDirectory(self, title, start)
        path, _ = QFileDialog.getOpenFileName(self, title, start, filt)
        return path

    def activate_cell(self, uid):
        """Çift tık: hücrenin yazılımını aç — Geometri: persistCAD (Dış Veri kaynağıysa SpaceClaim vb.),
        Ağ: polyMesher, Kurulum/Çözüm: FoamStudio, Sonuçlar: FoamStudio/ParaView, Dış Veri: ilgili uygulama."""
        c = self.controller
        p = c.project
        cell = p.cells.get(uid)
        if cell is None:
            return
        t = norm_type(cell.type)
        if t in ("doe", "optimization"):
            self.open_dx_view(uid)
            return
        if t == "requirements":
            self.open_requirements_view(uid)
            return
        st = cell.settings or {}
        if t == "external_data" and not st.get("path"):
            self.choose_external_data(uid)
            return
        if t == "geometry":
            # ANSYS gibi: geometri projeye aittir. Belge yoksa hücre dizininde boş geometri.pcad oluşturulur ve
            # persistCAD onunla açılır (var olan bir .pcad için sağ tık > Geometri İçe Aktar). Dış Veri'den
            # beslenen hücre: kaynak ilişkili uygulamada açılır (engine.edit).
            has_up = bool(p.inputs(uid))
            if not has_up and not st.get(c.geometry_doc_key(uid)):
                if not c.create_geometry_document(uid):
                    return
        if t == "results":
            if norm_state(cell.state) != "uptodate":
                c.edit_cell(uid)        # önce üst hücreleri günceller, sonra açar
            else:
                c.open_results(uid)
            return
        c.edit_cell(uid)

    def import_geometry(self, uid, path=None):
        """Sağ tık > Geometri İçe Aktar (.pcad): dosya hücre dizinine kopyalanır, hücrenin belgesi olur."""
        if path is None:
            cell = self.controller.project.cells.get(uid)
            key = self.controller.geometry_doc_key(uid)
            start = str(Path((cell.settings or {}).get(key, "")).parent) if cell and (cell.settings or {}).get(
                key) else ""
            if key == "mitcad":
                from workbench.engines.geometry_mitcad import IMPORT_FILTER
                path = self.choose_file(f"{uid}: Geometri İçe Aktar (MitCad)", IMPORT_FILTER, start=start)
            else:
                path = self.choose_file(f"{uid}: Geometri İçe Aktar (.pcad)", "persistCAD (*.pcad);;Tüm dosyalar (*)",
                                        start=start)
        if not path:
            return None
        return self.controller.import_geometry(uid, path)

    def import_step_geometry(self, uid, path=None):
        """Sağ tık > STEP İçe Aktar (persistCAD): STEP hücre dizinine kopyalanır, ImportStep'li yeni belge olur."""
        if not self.controller.can_import_step(uid):
            self.show_status(f"{uid}: Swirler Tasarımı bağlı; STEP içe aktarılamaz")
            return None
        tool = self.controller.geometry_tool_title(uid)
        if path is None:
            path = self.choose_file(f"{uid}: STEP İçe Aktar ({tool})", "STEP (*.step *.stp *.STEP *.STP);;Tüm dosyalar (*)")
        if not path:
            return None
        cell = self.controller.project.cells.get(uid)
        key = self.controller.geometry_doc_key(uid)
        cur = (cell.settings or {}).get(key) if cell is not None else ""
        if cur and os.path.isfile(cur) and self.confirm:
            from PySide6.QtWidgets import QMessageBox
            r = QMessageBox.question(self, "STEP İçe Aktar",
                                     f"{uid} hücresinin geometri belgesi STEP'i içe aktaran yeni bir belgeyle değiştirilecek.\n"
                                     f"Eski belge yedeklenir ({Path(cur).stem}_<zaman>{Path(cur).suffix}.bak). Devam edilsin mi?")
            if r != QMessageBox.StandardButton.Yes:
                return None
        return self.controller.import_step_geometry(uid, path)

    def _on_edit_error(self, uid, msg):
        self.show_status(f"{uid}: {msg}")
        if self.confirm:
            QMessageBox.warning(self, f"{uid} açılamadı", msg)

    def choose_external_data(self, uid):
        from PySide6.QtWidgets import QMenu
        cell = self.controller.project.cells[uid]
        start = str((cell.settings or {}).get("path", ""))
        m = QMenu(self)
        fa = m.addAction("Dosya seç (STEP / .pcad / .msh)…")
        da = m.addAction("polyMesh / OpenFOAM vaka dizini seç…")
        a = m.exec(self.cursor().pos()) if self.confirm else fa
        if a is None:
            return
        path = self.choose_file(f"{uid}: Dış veri", EXT_FILTER, directory=(a is da), start=start)
        if path:
            self.controller.set_cell_settings(uid, {"path": path})
            self.show_status(f"{uid}: dış veri = {path}")

    def _dx_title(self, cell):
        t = norm_type(cell.type)
        if t == "requirements":
            return f"İsterler ({cell.uid})"
        return f"{'DOE' if t == 'doe' else 'Optimizasyon'} ({cell.uid})"

    def open_requirements_view(self, uid):
        """Çift tık İsterler: merkez alanda 'İsterler (Cn)' düzenleyici sekmesi (docs/ISTERLER.md §5)."""
        from .requirements_view import RequirementsView
        cell = self.controller.project.cells[uid]
        key = getattr(cell, "cid", uid)
        w = self.dx_tabs.get(key)
        if w is None:
            w = RequirementsView(self.controller, uid)
            self.dx_tabs[key] = w
            from .icons import cell_type_icon
            self.tabs.addTab(w, cell_type_icon("requirements"), self._dx_title(cell))
        self.tabs.setCurrentWidget(w)
        return w

    def open_dx_view(self, uid):
        cell = self.controller.project.cells[uid]
        key = getattr(cell, "cid", uid)
        w = self.dx_tabs.get(key)
        if w is None:
            cls = DOEView if norm_type(cell.type) == "doe" else OptimizationView
            w = cls(self.controller, uid)
            w.monitor.dpRequested.connect(lambda _n: self.open_parameters())
            self.dx_tabs[key] = w
            from .icons import cell_type_icon
            self.tabs.addTab(w, cell_type_icon(norm_type(cell.type)), self._dx_title(cell))
        self.tabs.setCurrentWidget(w)
        return w

    def open_parameters(self):
        if self.params_view is None:
            self.params_view = ParametersView(self.controller)
            self.params_view.dp.statusMessage.connect(self.show_status)
            self.tabs.addTab(self.params_view, action_icon("params"), "Parametre Kümesi")
        self.tabs.setCurrentWidget(self.params_view)
        return self.params_view

    def manage_parameters(self, uid, exec_=True):
        dlg = ManageParametersDialog(self.controller, uid, self)
        if exec_:
            dlg.exec()
        return dlg

    def _scene_action(self, action, key):
        if action == "import_geometry":
            self.import_geometry(key)
        elif action == "import_step":
            self.import_step_geometry(key)
        elif action == "open_folder":
            self.controller.open_cell_folder(key)
        elif action == "manage_params":
            self.manage_parameters(key, exec_=self.confirm)
        elif action == "run_location":
            self.run_location(key, exec_=self.confirm)
        elif action == "properties":
            self.dock_props.show()
            self.dock_props.raise_()
            self.scene.select_cell(key)
        elif action == "system_properties":
            self.dock_props.show()
            self.scene.select_system(key)
        elif action == "delete_system":
            if self.confirm:
                r = QMessageBox.question(self, APP_TITLE, f"{key} sistemi silinsin mi?")
                if r != QMessageBox.Yes:
                    return
            self.controller.delete_system(key)

    def run_location(self, uid, exec_=True):
        """Hücreye sağ tık ▸ Çalıştırma Konumu…: seri / paralel / HPC (SSH)."""
        from workbench.ui.run_location_dialog import RunLocationDialog
        from .icons import norm_type
        c = self.controller
        cell = c.project.cells.get(uid)
        if cell is None or c.settings is None:
            return None
        kind = "mesh" if norm_type(cell.type) == "mesh" else "solution"
        dlg = RunLocationDialog(kind, cell.settings, c.settings, self, title=uid)
        if exec_ and dlg.exec() == QDialog.Accepted:
            self.apply_run_location(uid, dlg)
        return dlg

    def apply_run_location(self, uid, dlg):
        from workbench.core import hpc
        new = dlg.apply()
        self._save_settings()
        self.controller.updater.settings = self.controller.settings
        cur = self.controller.project.cells[uid].settings or {}
        if any(cur.get(k) != v for k, v in new.items()):
            self.controller.set_cell_settings(uid, new)
        self.show_status(f"{uid}: " + hpc.describe(new["run_mode"], new["nprocs"], hpc.load_profile(self.controller.settings)))

    # ------------------------------------------------------------------ araçlar
    def options(self):
        s = self.controller.settings
        if s is None:
            self._error("Ayarlar yüklenemedi (workbench.core.settings)")
            return
        dlg = OptionsDialog(s, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply()
            self._save_settings()
            self.controller.updater.settings = s
            self.show_status("Seçenekler kaydedildi")

    def run_script(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Betik Çalıştır", "", "Python betiği (*.py)")
        if not path:
            return False
        from workbench.core import journal
        c = self.controller
        c.checkpoint()
        return c.run_background(f"Betik {Path(path).name}",
                                lambda cancel: journal.run_script(path, c.project, c.updater) is not None)

    def save_journal(self, path=None):
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Günlüğü Kaydet", "journal.py", "Python betiği (*.py)")
        if path:
            self.controller.project.journal.save(path)
            self.show_status(f"Günlük kaydedildi: {path}")

    def save_messages(self):
        path, _ = QFileDialog.getSaveFileName(self, "Mesajları Kaydet", "mesajlar.txt", "Metin (*.txt)")
        if path:
            Path(path).write_text(self.messages.text(), encoding="utf-8")

    def about(self):
        QMessageBox.about(self, APP_TITLE, f"<b>MiHAD Workbench</b><br>{APP_FULL_NAME}<br><br>Proje şeması tabanlı mühendislik iş akışı.<br>"
                          "Geometri: MitCad · Ağ: MiHAD Mesher · Çözücü: MiHAD (OpenFOAM v2106)")

    def connection_help(self):
        QMessageBox.information(self, "Bağlantı Yöntemleri", (
            "1. Araç kutusundan boş alana sürükle-bırak / çift tık → bağımsız sistem\n"
            "2. Sistemi bir hücrenin üzerine bırak (Paylaş) → paylaşılan hücre\n"
            "3. Sistemi hücrenin sağındaki 'Veri aktar' kutusuna bırak → veri aktarımı\n"
            "4. Hücreden diğer sistemin hücresine sürükle → bağlantı (yeşil = geçerli)\n"
            "5. Hücre sağ tık → Yeni Sisteme Veri Aktar / Yeniden Veri Al / Değiştir\n"
            "6. Sistem başlığı sağ tık → Çoğalt / Yeniden Adlandır / Sil\n"
            "7. Hücre sağ tık → Parametreleri Yönet → Parametre Kümesi\n"
            "8. Parametre Kümesi çift tık → Tasarım Noktaları\n"
            "9. DOE / Doğrudan Optimizasyon → Parametre Kümesi'ne otomatik bağlanır\n"
            "Ctrl+Z / Ctrl+Y geri al / ileri al · Delete sil · tekerlek imleçte yakınlaştır · Shift+tekerlek yatay, orta tuş her yöne kaydır"))

    def _ask_close_busy(self, jobs: list[dict]) -> str:
        """Meşgulken ve ayrık hücre işi varken kapanış sorusu: 'detach' | 'stop' | 'cancel'.

        "Arka planda sürdür" yalnız KAYITLI projede sunulur: iş yeniden açılışta, diske yazılmış proje (PENDING
        hücre + güncel üst hücre çıktıları) üzerinden benimsenir; bu seçenekte proje kendiliğinden kaydedilir.
        Kaydedilmemiş (Adsız) projenin dosyaları geçici klasördedir ve "Farklı Kaydet" onları kopyalar; süren iş
        eski klasöre yazmayı sürdüreceği için benimsenemez — seçenek sunulmaz, nedeni açıklanır."""
        cells = ", ".join(sorted({str(j.get("cell")) for j in jobs}))
        saved = self.controller.project.path is not None
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question if saved else QMessageBox.Warning)
        box.setWindowTitle(APP_TITLE)
        box.setText(f"Güncelleme sürüyor ({cells} hücresinde ayrık iş çalışıyor).")
        b_detach = None
        if saved:
            box.setInformativeText("İş arka planda sürdürülebilir: proje şimdi kaydedilir; MiHAD yeniden açıldığında "
                                   "iş kendiliğinden izlenir ve bitince sonuç hücreye alınır.")
            b_detach = box.addButton("Arka planda sürdür ve çık", QMessageBox.AcceptRole)
        else:
            box.setInformativeText("Proje henüz kaydedilmedi (Adsız): iş arka planda sürdürülemez, çünkü yeniden "
                                   "açılacak bir proje dosyası yok. İşi korumak için Vazgeç'e basın ve iş bitene "
                                   "kadar MiHAD'ı açık tutun; sonraki koşulardan önce projeyi kaydedin.")
        b_stop = box.addButton("Durdur ve çık", QMessageBox.DestructiveRole)
        b_cancel = box.addButton("Vazgeç", QMessageBox.RejectRole)
        box.setDefaultButton(b_detach if b_detach is not None else b_cancel)
        box.setEscapeButton(b_cancel)
        box.exec()
        clicked = box.clickedButton()
        if b_detach is not None and clicked is b_detach:
            return "detach"
        if clicked is b_stop:
            return "stop"
        return "cancel"

    def closeEvent(self, e):
        if self.controller.busy:
            try:
                jobs = self.controller.cell_jobs()
            except Exception:  # noqa: BLE001
                jobs = []
            if jobs and self.confirm:
                choice = self._ask_close_busy(jobs)
                if choice == "detach" and self.controller.project.path is None:
                    choice = "cancel"          # Adsız proje: benimsenemez (bkz. _ask_close_busy)
                if choice == "cancel":
                    e.ignore()
                    return
                if choice == "detach":
                    self.controller.detach()
                    if not self.controller.wait(10000):
                        # süreç içi bir hücre hâlâ çalışıyor: pencere kapanırsa yarıda kalır; kullanıcı karar versin
                        self._error("Güncellemeden ayrılınamadı (süreç içi bir hücre hâlâ çalışıyor). "
                                    "Biraz sonra yeniden deneyin ya da 'Durdur ve çık' seçin.")
                        e.ignore()
                        return
                    # iş yeniden açılışta benimsenebilsin: PENDING hücre ve güncel üst hücre çıktıları diske yazılır
                    if not self._do_save(None):
                        e.ignore()
                        return
                else:
                    self.controller.stop()     # nazik: ayrık iş cancel.request'i kendi uygular (MiHAD kapansa da)
                    self.controller.wait(30000)
            else:
                if self.confirm and QMessageBox.question(self, APP_TITLE,
                                                         "Güncelleme sürüyor. Durdurup çıkılsın mı?") \
                        != QMessageBox.Yes:
                    e.ignore()
                    return
                # ayrık iş yoksa araç MiHAD'ın çocuğudur: çıkarken yetim kalmasın diye hemen (zorla) durdurulur
                self.controller.stop(force=not jobs)
                self.controller.wait(10000)
        if not self._confirm_discard():
            e.ignore()
            return
        e.accept()


def main(argv=None) -> int:
    """Giriş noktası: ``mtagwb [proje.wbpj] [-B -R betik.py] [--fake]``."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and (argv[0] == sys.argv[0] or
                 Path(argv[0]).name in ("run_workbench.py", "__main__.py", "mtagwb", "mtagwb.exe")):
        argv = argv[1:]          # main([program, *args]) biçiminde çağrıldıysa program adını at
    fake = "--fake" in argv
    if fake:
        argv.remove("--fake")
        os.environ["MTAGWB_FAKE_ENGINES"] = "1"
    if "-B" in argv:
        from workbench.core import journal
        script = argv[argv.index("-R") + 1] if "-R" in argv else None
        rest = [a for i, a in enumerate(argv) if a not in ("-B", "-R") and (i == 0 or argv[i - 1] != "-R")]
        prj = next((a for a in rest if a.lower().endswith(".wbpj")), None)
        if not script:
            print("Kullanım: -B -R betik.py [proje.wbpj]", file=sys.stderr)
            return 2
        return journal.run_batch(script, prj, fake=fake or None)
    from workbench import crashlog
    crashlog.install()
    from workbench.app import create_app
    app = create_app([sys.argv[0]] + argv)
    win = MainWindow()
    if os.environ.get("MTAGWB_MCP_BRIDGE", "1") != "0":
        try:
            from .mcp_bridge import install as _install_mcp_bridge
            _install_mcp_bridge(win)
        except Exception:  # noqa: BLE001 - köprü hatası uygulamayı durdurmasın
            pass
    # canlı yayın (MIHAD_GUI_CANLI=0 kapatır) + pencere içi canlı MCP dinleyicisi (--no-mcp / MIHAD_NO_MCP=1 kapatır)
    if "--no-mcp" in argv:
        argv.remove("--no-mcp")
        os.environ["MIHAD_NO_MCP"] = "1"
    try:
        from .mcp_live import install as _install_mcp_live
        _install_mcp_live(win)
    except Exception:  # noqa: BLE001 - canlı MCP hatası uygulamayı durdurmasın
        pass
    try:
        crashlog.set_notifier(lambda t: win.messages.add("error", "Beklenmeyen hata (ayrıntı günlükte: "
                                                         f"{crashlog.current_log()}): {t}"))
    except Exception:  # noqa: BLE001
        pass
    project_arg = next((a for a in argv if a.lower().endswith((".wbpj", ".wbpz"))), None)
    if project_arg and project_arg.lower().endswith(".wbpz"):
        arc = Path(project_arg).resolve()
        win.restore_archive(str(arc), str(arc.with_suffix("")))
    elif project_arg:
        win.open_project(project_arg)
    script = argv[argv.index("-R") + 1] if "-R" in argv and argv.index("-R") + 1 < len(argv) else None
    win.show()
    if script:
        QTimer.singleShot(200, lambda: win.run_script(script))
    elif (getattr(win.controller.settings, "extra", {}) or {}).get("auto_sync_components", True) \
            and os.environ.get("MTAGWB_NO_SYNC") != "1":
        # açılışta: persistCAD kaynağı değiştiyse derle, bileşenlerin yeni dosyalarını bilesenler/'e al
        QTimer.singleShot(800, lambda: win.controller.sync_components(True))
    return app.exec()
