"""New, independent Studio window built on the installed MiHAD CFD component."""
from __future__ import annotations
import os
from pathlib import Path
import sys
from types import MethodType
from PySide6.QtCore import Qt, QSettings, QTimer, QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QShortcut, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QVBoxLayout, QPushButton, QWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QListWidget,
    QListWidgetItem, QComboBox, QFileDialog, QPlainTextEdit, QMessageBox, QAbstractItemView,
    QDialog, QHeaderView)
from start import VAR
from foamstudio.config import Settings, autodetect
from foamstudio.ui.mainwindow import MainWindow
import domain as d
from instruments import probe, Telemetry

STYLE = """
QWidget#inspector {background:#f4f7fa;color:#193247;}
#inspector QLabel {color:#334f62;font-size:12px;}
#inspector QLabel#metric {background:#e4f1f2;color:#07535b;font-size:13px;padding:10px;font-weight:600;border-radius:4px;}
#inspector QLabel#caption {color:#436075;font-size:12px;font-weight:600;}
#inspector QTabBar::tab {padding:8px 7px;background:#e7edf2;color:#40586b;border:0;}
#inspector QTabBar::tab:selected {background:white;color:#005d66;border-bottom:2px solid #00858c;}
#inspector QTabWidget::pane {background:white;border:1px solid #d3dde5;}
#inspector QPushButton {background:#fff;color:#1c465e;font-weight:600;border:1px solid #c6d5df;border-radius:4px;padding:6px;}
#inspector QPushButton:hover {background:#e8f4f7;border-color:#67afb3;}
#inspector QPushButton#main {background:#096469;color:white;border-color:#096469;}
#inspector QPushButton#main:hover {background:#0e787c;}
#inspector QPushButton:disabled {color:#76838d;background:#e0e6ed;border-color:#cdd7df;}
#inspector QLineEdit,#inspector QComboBox,#inspector QListWidget,#inspector QTreeWidget,#inspector QPlainTextEdit {
    border:1px solid #cbd6df;border-radius:3px;padding:4px;background:white;color:#143145;selection-background-color:#d3eeef;selection-color:#143145;}
#inspector QListWidget::item {padding:7px 3px;border-bottom:1px solid #edf1f5;}
#inspector QTreeWidget::item {padding:3px;}
QFrame#strip {background:#122f43;}
#strip QLabel {color:#e5f2f6;padding:2px 8px;font-weight:600;}
#strip QPushButton {color:#e7f4f9;background:#25485e;border:0;border-radius:4px;padding:5px 10px;font-weight:500;}
#strip QPushButton:hover {background:#35617c;}
#strip QPushButton#main {background:#087479;color:white;font-weight:600;}
"""
PAGES = {"general":"Genel • Çözücü ve ağ", "models":"Fizik modelleri", "boundaries":"Sınır koşulları",
    "cellzones":"Hücre bölgeleri", "materials":"Malzemeler", "reference":"Referans değerleri",
    "methods":"Sayısal yöntemler", "controls":"Gevşetme katsayıları", "initialization":"Başlatma",
    "monitors":"Monitörler", "activities":"Hesaplama etkinlikleri", "run-calculation":"Çalıştırma ve işlemci",
    "report-defs":"Rapor tanımları", "reports":"Yüzey ve hacim raporları", "graphics":"Alan görselleştirme",
    "surfaces":"Kesit ve yüzeyler", "plots":"Grafikler ve kalıntılar"}


def label(text="", kind="caption"):
    obj = QLabel(text)
    obj.setTextFormat(Qt.PlainText)
    obj.setObjectName(kind)
    obj.setWordWrap(True)
    return obj


def button(text, fn, primary=False):
    obj = QPushButton(text)
    obj.setObjectName("main" if primary else "secondary")
    obj.clicked.connect(lambda _=False: fn())
    return obj


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(5)
    for widget in items:
        layout.addWidget(widget)
    return layout


class Result(QObject):
    done = Signal(object,object)


class AuditJob(QRunnable):
    def __init__(self, args, key):
        super().__init__()
        self.args, self.key, self.result = args, key, Result()

    def run(self):
        try:
            report = d.audit_table(*self.args)
        except Exception as e:
            report = str(e)
        self.result.done.emit(self.key,report)


class StudioSettings(Settings):
    def __init__(self):
        self.q = QSettings(str(VAR / "studio.ini"), QSettings.IniFormat)


class StudioWindow(MainWindow):
    def __init__(self, settings, inst):
        self.telemetry = Telemetry()
        self.audit = None
        self.audit_key = None
        self.job = None
        super().__init__(settings, inst)
        self.graphics.probe = MethodType(probe,self.graphics)
        self.changes = d.Changes(self.model)
        self.last_case = self.case_dir
        self.signature = None
        self.setStyleSheet(self.styleSheet() + STYLE)
        self.dock = QDockWidget("Studio   /   Vaka merkezi",self)
        self.dock.setObjectName("StudioInspector")
        self.dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        panel = QWidget()
        panel.setObjectName("inspector")
        self.dock.setWidget(panel)
        self.addDockWidget(Qt.RightDockWidgetArea,self.dock)
        panel.setMinimumWidth(298)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8,8,8,8)
        self.summary = label("","metric")
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.checks_page()
        self.bc_page()
        self.physics_page()
        self.run_page()
        layout.addWidget(button("Vaka ve denetim raporu   •   JSON",self.export))
        self.resizeDocks([self.dock],[342],Qt.Horizontal)
        strip = QFrame()
        strip.setObjectName("strip")
        h = QHBoxLayout(strip)
        h.setContentsMargins(5,5,8,5)
        h.addWidget(QLabel("MiHAD   /   STUDIO"))
        h.addWidget(button("Komut ara     Ctrl+K",self.palette))
        h.addWidget(button("Sınırlar",lambda:self.reveal(1)))
        h.addWidget(button("FGM ve sprey",lambda:self.reveal(2)))
        h.addWidget(button("Çözüm",lambda:self.reveal(3)))
        h.addStretch()
        self.state = QLabel()
        h.addWidget(self.state)
        h.addWidget(button("Ön kontrol",self.check_case,True))
        h.addWidget(button("Panel",lambda:self.dock.setVisible(not self.dock.isVisible())))
        self.centralWidget().layout().insertWidget(0,strip)
        self.shortcut = QShortcut(QKeySequence("Ctrl+K"),self)
        self.shortcut.activated.connect(self.palette)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(850)
        self.tick()
        self.check_case()
        self._update_title()
        self.welcome()

    def welcome(self):
        if hasattr(self,"home_page") and self.gtabs.indexOf(self.home_page)>=0:
            self.gtabs.setCurrentWidget(self.home_page)
            return
        page = self.home_page = QFrame()
        page.setObjectName("welcome")
        page.setStyleSheet("""
        QFrame#welcome {background:#f2f6fa;}
        #welcome QLabel {color:#315168;font-size:13px;}
        #welcome QLabel#brand {color:#007472; font-size:12px;font-weight:700;}
        #welcome QLabel#heading {color:#102f46; font-size:25px;font-weight:600;}
        #welcome QPushButton {background:white;text-align:left;border:1px solid #cbdbe6;
           color:#183d54;border-radius:6px;font-size:14px;font-weight:600;padding:12px 15px;}
        #welcome QPushButton:hover {border:1px solid #007573;background:#ecf8fa;}
        #welcome QPushButton#main {background:#096469;color:white;border-color:#096469;}
        #welcome QPushButton#main:hover {background:#08767c;}
        """)
        v = QVBoxLayout(page)
        v.setContentsMargins(28,18,28,18)
        v.setSpacing(10)
        v.addStretch()
        v.addWidget(label("MiHAD     /     CFD STUDIO                                      0.1","brand"))
        v.addWidget(label("Analize başla","heading"))
        v.addWidget(label("Yeni bir ağ oluşturun veya mevcut vaka klasörünü açın."))
        v.addSpacing(6)
        v.addWidget(button("Vaka klasörü aç",self.open_case_dialog,True))
        v.addLayout(row(button("Ağ içe aktar",self.choose_mesh),button("Kutu ağı oluştur",self.generate_box_mesh)))
        v.addWidget(button("FGM tablosunu incele",lambda:self.reveal(2)))
        v.addSpacing(10)
        v.addWidget(label("Ctrl+K ile tüm ayar sayfalarında arama yapabilirsiniz."))
        v.addStretch()
        self.gtabs.addTab(page,"Studio")
        self.gtabs.setCurrentWidget(page)

    def _update_title(self):
        super()._update_title()
        self.setWindowTitle("MiHAD Studio   |   " + self.windowTitle())

    def reveal(self,i):
        self.dock.show()
        self.dock.raise_()
        self.tabs.setCurrentIndex(i)
        self.tick()

    def tab(self,text):
        pane = QWidget()
        self.tabs.addTab(pane,text)
        v = QVBoxLayout(pane)
        v.setContentsMargins(10,12,10,12)
        v.setSpacing(8)
        return v

    def checks_page(self):
        v = self.tab("Kontrol")
        self.status = label()
        v.addWidget(self.status)
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        self.issues.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.issues.itemActivated.connect(lambda item:self.show_page(item.data(Qt.UserRole)))
        v.addWidget(self.issues)
        v.addWidget(label("İlgili ayara gitmek için satıra çift tıklayın.","note"))
        v.addLayout(row(button("Ağı içe aktar",self.choose_mesh),button("Yeniden denetle",self.check_case,True)))

    def choose_mesh(self):
        from foamstudio.ui.mainwindow import MESH_FORMATS
        from PySide6.QtWidgets import QInputDialog
        choices = [item[1] for item in MESH_FORMATS]
        item,ok = QInputDialog.getItem(self,"Ağ biçimi","Kaynak biçimi",choices,0,False)
        if ok:
            self.import_mesh(MESH_FORMATS[choices.index(item)][0])

    def check_case(self):
        if not hasattr(self,"issues"):
            return super().check_case()
        self.reveal(0)
        self.issues.clear()
        findings = d.diagnose(self)
        self.status.setText(f"{sum(i.level=='error' for i in findings)} engel   /   {sum(i.level=='warning' for i in findings)} uyarı")
        for issue in sorted(findings,key=lambda f:{"error":0,"warning":1}.get(f.level,2)):
            prefix,color = {"error":("ENGEL","#a52c35"),"warning":("UYARI","#965910")}.get(issue.level,("BİLGİ","#245773"))
            item = QListWidgetItem(f"{prefix}   /   {PAGES.get(issue.page,issue.page)}\n{issue.message}")
            item.setToolTip(issue.message)
            item.setForeground(QColor(color))
            item.setData(Qt.UserRole,issue.page)
            self.issues.addItem(item)
        if not findings:
            self.issues.addItem("Etkin denetimlerde sorun bulunmadı.")
        self.checked = self.model.to_json()  # the check belongs to this snapshot
        return findings

    def allowed(self):
        if any(i.level=="error" for i in d.extra_checks(self.model,self.writer().solver)):
            self.check_case()
            self.console.error("Studio ön kontrolündeki engelleri giderin.")
            return False
        return True

    def calculate(self):
        if getattr(self,"_pause_state",None)=="paused" or self.allowed():
            return super().calculate()

    def initialize(self):
        if self.allowed():
            return super().initialize()

    def write_case(self,quiet=False):
        return super().write_case(quiet) if self.allowed() else False

    def bc_page(self):
        v = self.tab("Sınırlar")
        self.name_filter = QLineEdit()
        self.name_filter.setPlaceholderText("Sınır adı veya türü ara")
        self.name_filter.setClearButtonEnabled(True)
        self.name_filter.textChanged.connect(self.filter_bc)
        v.addWidget(self.name_filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Sınır","Tür","SI"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.header().setSectionResizeMode(QHeaderView.Interactive)
        self.tree.setColumnWidth(0,100)
        self.tree.setColumnWidth(1,102)
        self.tree.itemSelectionChanged.connect(self.selection)
        v.addWidget(self.tree)
        v.addLayout(row(button("Görünürleri seç",self.tree.selectAll), button("3B vurgula",self.mark)))
        self.field = QComboBox()
        self.field.currentIndexChanged.connect(self.describe)
        self.value = QLineEdit()
        self.value.textChanged.connect(self.describe)
        v.addWidget(self.field)
        v.addWidget(self.value)
        self.preview = label("Aynı tipte bir veya daha çok sınır seçin.","note")
        v.addWidget(self.preview)
        self.commit = button("Seçime uygula",lambda:self.change("apply"),True)
        self.undo_btn = button("Geri al",lambda:self.change("undo"))
        self.redo_btn = button("Yinele",lambda:self.change("redo"))
        v.addWidget(self.commit)
        v.addLayout(row(self.undo_btn,self.redo_btn))
        v.addWidget(label("Geçmiş yalnızca bu paneldeki işlemleri kapsar.","note"))

    def filter_bc(self):
        text = self.name_filter.text().casefold()
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            hide = text not in (item.text(0)+" "+item.text(1)).casefold()
            if hide:
                item.setSelected(False)
            item.setHidden(hide)

    def chosen(self):
        return [i.text(0) for i in self.tree.selectedItems() if not i.isHidden()]

    def selection(self):
        selected = set(self.chosen())
        values = [b for b in self.model.boundaries if b.name in selected]
        key = self.field.currentData()
        self.field.blockSignals(True)
        self.field.clear()
        if values and len(set(b.zone_type for b in values)) == 1:
            for k in d.fields_for(values[0]):
                if all(k in d.fields_for(b) for b in values):
                    title,unit = d.FIELDS[k]
                    self.field.addItem(f"{title}   [{unit}]",k)
        self.field.setCurrentIndex(max(0,self.field.findData(key)))
        self.field.blockSignals(False)
        self.describe()

    def describe(self):
        key = self.field.currentData()
        count = len(self.chosen())
        self.commit.setEnabled(False)
        fields = {b.name:b for b in self.model.boundaries}
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            b = fields.get(item.text(0))
            item.setText(2, f"{getattr(b,key):.6g}" if b and key in d.fields_for(b) else "")
        if not key:
            self.preview.setText("Aynı tipte, düzenlenebilir sınırlar seçin.")
            return
        unit = d.FIELDS[key][1]
        self.value.setPlaceholderText({"Pa":"1,2 bar","K":"25 °C","kg/s":"2 * 15 g/s","m/s":"50 m/s"}[unit])
        try:
            val = d.quantity(self.value.text(),unit)
            self.preview.setText(f"{count} sınır   →   {val:.8g} {unit}")
            self.commit.setEnabled(not self.locked())
        except ValueError as e:
            self.preview.setText(str(e) if self.value.text() else f"{count} sınır seçildi.")

    def mark(self):
        if self.graphics.data and self.chosen():
            self.graphics.show_mesh()
        self.graphics.highlight(set(self.chosen()))
        self.gtabs.setCurrentWidget(self.graphics)

    def locked(self):
        return self.solver_running or self.runner.busy or self._watch_external

    def change(self,action):
        if self.locked() or self.model is not self.changes.model:
            return
        try:
            n = (self.changes.apply(self.chosen(),self.field.currentData(),self.value.text())
                 if action=="apply" else self.changes.step(action=="redo"))
        except ValueError as exc:
            self.preview.setText(str(exc))
            return
        if n:
            self.set_dirty()
            self.refresh_all(keep_page=True)
            self.console.write(f"Studio • {n} sınır güncellendi.")
        self.describe()
        self.tick()
    def physics_page(self):
        v = self.tab("Fizik")
        self.physics = label("","note")
        v.addWidget(self.physics)
        v.addLayout(row(button("FGM ayarları",lambda:self.edit_model("species")),button("Sprey",lambda:self.edit_model("dpm"))))
        v.addWidget(label("FGM   /   PDF tablosu"))
        self.audit_btn = button("Tablo seç ve denetle",self.pick_table,True)
        v.addWidget(self.audit_btn)
        self.audit_text = QPlainTextEdit()
        self.audit_text.setReadOnly(True)
        self.audit_text.setPlaceholderText("table.npz eksenleri, sonlu değerler, sıcaklık aralığı, basınç ve mekanizma adı denetlenir. Bu karşılaştırma tabloyu vakaya bağlamaz.")
        v.addWidget(self.audit_text)
        v.addWidget(label("CHT   /   Bölge envanteri"))
        self.region_text = label("","note")
        v.addWidget(self.region_text)
        v.addWidget(button("Bölgeleri tara",self.scan_regions))

    def scan_regions(self):
        names = d.regions(self.case_dir)
        self.region_text.setText((", ".join(names) if names else "Bölgesel ağ bulunamadı.") +
            "\nÇok bölgeli CHT vaka yazımı bu sürümde kapalı.")

    def pick_table(self):
        initial = self.case_dir/"constant" if self.case_dir else VAR
        path,_ = QFileDialog.getOpenFileName(self,"Tablo seç",str(initial),"FGM (*.npz)")
        if path:
            self.start_audit(path)

    def current_key(self):
        return (id(self.model),str(self.case_dir),self.model.general.operating_pressure,self.model.models.fgm.mechanism)

    def start_audit(self,path):
        if self.job:
            return
        self.audit = None
        self.audit_key = self.current_key()
        self.audit_btn.setEnabled(False)
        self.audit_text.setPlainText("Tablo okunuyor…")
        self.job = AuditJob((path,*self.audit_key[2:]), self.audit_key)
        self.job.result.done.connect(self.audit_done,Qt.QueuedConnection)
        QThreadPool.globalInstance().start(self.job)

    def audit_done(self,key,result):
        self.job = None
        self.audit_btn.setEnabled(True)
        if key != self.current_key():
            self.audit_text.setPlainText("Vaka değişti. Denetimi tekrarlayın.")
            return
        if isinstance(result,str):
            self.audit_text.setPlainText("Denetim başarısız\n" + result)
            return
        self.audit = result
        lo,hi = result["temperature_K"]
        lines = [Path(result["path"]).name, "  ·  ".join(f"{k} {n}" for k,n in result["shape"].items()),
                 f"{result['columns']} sütun   /   {lo:.5g} – {hi:.5g} K", f"Basınç   {result['pressure_Pa']:g} Pa",
                 "Mekanizma   " + result["mechanism"], f"Yakıt   {result['fuel']}", f"PV   {result['progress']}",""]
        lines.extend(result["warnings"] or ["Seçili kontroller geçti."])
        self.audit_text.setPlainText("\n".join(lines))

    def run_page(self):
        v = self.tab("Çözüm")
        self.process = label("","note")
        v.addWidget(self.process)
        v.addLayout(row(button("İşlemci ayarı",lambda:self.show_page("run-calculation")),
                        button("Monitörler",lambda:self.show_page("monitors"))))
        v.addWidget(label("Son başlangıç kalıntıları"))
        self.residual = QPlainTextEdit()
        self.residual.setReadOnly(True)
        v.addWidget(self.residual)
        v.addWidget(label("Son 12 olay   /   sıcaklık, sınırlama, NaN, FPE"))
        self.alerts = QPlainTextEdit()
        self.alerts.setReadOnly(True)
        v.addWidget(self.alerts)
        v.addLayout(row(button("Başlat / sürdür",self.calculate,True),button("Durdur",self.stop_calculation)))

    def _on_runner_line(self,line):
        self.telemetry.feed(line)
        super()._on_runner_line(line)

    def _start_solver(self,w):
        self.telemetry = Telemetry()
        return super()._start_solver(w)

    def tick(self):
        if self.changes.model is not self.model or self.last_case != self.case_dir:
            if self.case_dir and self.gtabs.currentWidget() is getattr(self,"home_page",None):
                self.gtabs.setCurrentWidget(self.graphics)
            self.changes = d.Changes(self.model)
            self.last_case = self.case_dir
            self.signature = None
            self.telemetry = Telemetry()
            self.issues.clear()
            self.status.setText("Vaka değişti. Ön kontrolü yenileyin.")
            self.checked = None
            self.value.clear()
        if self.audit_key and self.current_key() != self.audit_key:
            self.audit = self.audit_key = None
            self.audit_text.setPlainText("Vaka değişti. Tabloyu yeniden seçin.")
        m = self.model
        sig = [(b.name,b.zone_type,b.thermal_condition,b.vel_spec) for b in m.boundaries]
        if self.signature != sig:
            self.signature = sig
            self.tree.blockSignals(True)
            self.tree.clear()
            for b in m.boundaries:
                self.tree.addTopLevelItem(QTreeWidgetItem([b.name,b.zone_type,""]))
            self.tree.blockSignals(False)
            self.filter_bc()
            self.selection()
            self.scan_regions()
        if getattr(self,"checked",None) and self.checked != m.to_json():
            self.status.setText("Ayarlar değişti. Ön kontrolü yenileyin.")
            self.issues.clear()
            self.checked = None
        self.undo_btn.setEnabled(bool(self.changes.undo) and not self.locked())
        self.redo_btn.setEnabled(bool(self.changes.redo) and not self.locked())
        if self.tabs.currentIndex()==1:
            self.describe()
        cpu = os.cpu_count() or 1
        status = "İzleme" if self._watch_external else "Çözülüyor" if self.solver_running else "İşlem sürüyor" if self.runner.busy else "Beklemede"
        self.state.setText(f"{status}   /   {m.run.cores} CPU")
        try:
            solver = self.writer().solver
        except (KeyError,ValueError):
            solver = "Çözücü seçin"
        self.summary.setText(f"{solver}   /   {m.general.time}\n{len(sig)} sınır   ·   {m.run.cores} süreç   ·   {cpu} yerel CPU")
        f = m.models.fgm
        j = m.models.dpm
        self.physics.setText(f"FGM   {'Açık' if m.models.fgm_on else 'Kapalı'}   /   {f.max_cpu} flamelet CPU\n"
            f"{Path(f.mechanism).name}   ·   {m.general.operating_pressure:g} Pa\n"
            f"DPM   {'Açık' if j.enabled else 'Kapalı'}   /   {len(j.injections)} enjeksiyon\n"
            f"Tanımlı toplam debi   {sum(x.mass_flow for x in j.injections):.6g} kg/s")
        t = self.telemetry
        self.process.setText(f"{status}   /   Time = {t.time}\n{m.run.cores} süreç   ·   {cpu} mantıksal işlemci")
        if self.tabs.currentIndex()==3:
            for box,text in [(self.residual,"\n".join(f"{k}     {v:.5e}" for k,v in t.last.items()) or "Kalıntı bekleniyor."),
                             (self.alerts,"\n".join(reversed(t.alerts)) or "Kayıtlı olay yok.")]:
                if box.toPlainText()!=text:
                    box.setPlainText(text)

    def export(self):
        path,_ = QFileDialog.getSaveFileName(self,"Denetim raporu",str(VAR/"studio-report.json"),"JSON (*.json)")
        if not path:
            return
        try:
            data = d.report(self)
            data["telemetry"] = self.telemetry.snapshot()
            data["table_review"] = self.audit if self.current_key()==self.audit_key else None
            d.atomic_json(path,data)
            self.console.write("Studio • Rapor yazıldı   " + path)
        except Exception as e:
            QMessageBox.warning(self,"Rapor yazılamadı",str(e))

    def palette(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("MiHAD Studio   /   Komut ara")
        dialog.resize(490,430)
        v = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setPlaceholderText("Sayfa, komut veya İngilizce anahtar sözcük…")
        v.addWidget(search)
        items = QListWidget()
        v.addWidget(items)
        actions = {f"{name}   /   {key}":lambda k=key:self.show_page(k) for key,name in PAGES.items()}
        actions.update({"Studio   /   Başlangıç":self.welcome,"Vaka aç   /   open case":self.open_case_dialog,
            "Ağ içe aktar   /   import mesh":self.choose_mesh,"Ön kontrol   /   check":self.check_case,
            "Toplu sınırlar   /   batch":lambda:self.reveal(1),"FGM PDF   /   spray":lambda:self.reveal(2),
            "Çözüm durumu   /   residuals":lambda:self.reveal(3),"JSON raporu":self.export,
            "Ağ kalitesi   /   quality":self.mesh_quality,"Görüntü kaydet   /   picture":self.save_picture})
        def populate(text):
            items.clear()
            items.addItems([k for k in actions if all(t in k.casefold() for t in text.casefold().split())])
            items.setCurrentRow(0)
        populate("")
        search.textChanged.connect(populate)
        search.returnPressed.connect(dialog.accept)
        items.itemActivated.connect(dialog.accept)
        if dialog.exec() and items.currentItem():
            actions[items.currentItem().text()]()


def launch(argv):
    from foamstudio.ui.theme import QSS
    from foamstudio.ui.icons import app_icon
    app = QApplication(argv)
    app.setApplicationName("MiHAD Studio")
    app.setOrganizationName("MiHAD Studio")
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setWindowIcon(app_icon())
    settings = StudioSettings()
    win = StudioWindow(settings,autodetect(settings))
    win.showMaximized()
    case = next((arg for arg in argv[1:] if not arg.startswith("--")),None)
    if case:
        win.open_case(Path(case))
        win.tick()
        win.check_case()
    if os.getenv("DETJOB_WATCH"):
        win.watch_job_dir(os.environ["DETJOB_WATCH"])
    from bootcheck import event_loop
    return event_loop(app,win)

