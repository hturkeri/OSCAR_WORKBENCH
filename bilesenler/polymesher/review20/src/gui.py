"""Non-destructive Review20 panel shared by the two PolyMesher GUIs."""
from pathlib import Path
import json
import shutil

from PyQt5 import QtCore as C, QtGui as G, QtWidgets as W
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtk.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor

from . import preview, replay20

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "review19" / "19"
DATA = ROOT / "20"


def polydata(buffers):
    xyz, offsets, indices = buffers
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(xyz, deep=True))
    faces = vtk.vtkCellArray()
    faces.SetData(numpy_to_vtkIdTypeArray(offsets, deep=True),
                  numpy_to_vtkIdTypeArray(indices, deep=True))
    data = vtk.vtkPolyData()
    data.SetPoints(pts)
    data.SetPolys(faces)
    return data


def output_path(folder):
    dest = Path(folder) / "sonuc20"
    if dest.exists():
        raise ValueError("sonuc20 zaten var. Başka bir üst klasör seçin.")
    free = shutil.disk_usage(folder).free
    if free < 2_000_000_000:
        raise ValueError(f"Bu sürücüde {free/1e9:.2f} GB boş alan var. En az 2 GB boş alanı olan bir konum seçin.")
    return dest


class Worker(C.QThread):
    notice = C.pyqtSignal(str)

    def __init__(self, source, rows, result=None, dest=None):
        super().__init__()
        self.source, self.rows, self.result, self.dest = source, rows, result, dest
        self.error = None
        self.display = None

    def run(self):
        try:
            if self.dest is not None:
                self.notice.emit("OpenFOAM dosyaları yazılıyor ve doğrulanıyor…")
                replay20.write_verified(self.source, self.dest, self.result)
            else:
                self.notice.emit("Review19 okunuyor ve Review20 bellekte oluşturuluyor…")
                self.result = replay20.verified(self.source)
                self.notice.emit("Ağ doğrulandı. Sınır yüzleri ve hedef hücreler hazırlanıyor…")
                self.display = preview.layers(self.result[0], self.rows)
        except Exception as exc:
            self.error = {
                "Stage 19 input SHA-256 mismatch": "Özgün Review19 ağı bulunamadı veya değişmiş. 19 klasörünü seçin.",
                "Destination must be new": "Çıktı klasörü zaten var. Yeni bir konum seçin.",
                "Result digest mismatch": "Üretilen ağın SHA-256 değeri kayıtla uyuşmuyor.",
                "Wrong layer data": "Girdi katman dosyası özgün Review19 verisiyle uyuşmuyor.",
            }.get(str(exc), str(exc) or type(exc).__name__)


class ReviewDialog(W.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review20  ·  Referans ağ")
        self.resize(1030, 690)
        self.setWindowFlags(self.windowFlags() | C.Qt.WindowMaximizeButtonHint)
        self.job = self.result = self.dest = self.canvas = self.selected = None
        self.actors = []
        self.rows = preview.read_targets(DATA / "targets.csv")
        counts = json.loads((DATA / "change.json").read_text())
        checks = json.loads((DATA / "openfoam.json").read_text())
        meta = json.loads((DATA / "after.json").read_text())
        self.digest = meta["sha256"]
        self.ncells = meta["cells"]
        layout = W.QVBoxLayout(self)
        header = W.QLabel("Review20    /    Sınır tabakası geçişleri")
        font = header.font()
        font.setBold(True)
        font.setPointSize(15)
        header.setFont(font)
        layout.addWidget(header)
        note = W.QLabel("Yalnızca özgün Review19 ağına uygulanır. Açık proje, STEP geometrisi ve üretim motoru değişmez.")
        note.setWordWrap(True)
        layout.addWidget(note)
        line = W.QHBoxLayout()
        line.addWidget(W.QLabel("Review19"))
        self.source = W.QLineEdit(str(SOURCE))
        self.source.setReadOnly(True)
        self.browse = W.QPushButton("Klasör seç…")
        self.browse.clicked.connect(self.choose_source)
        self.build = W.QPushButton("Bellekte oluştur")
        self.build.clicked.connect(self.start)
        self.build.setDefault(True)
        for w in (self.source, self.browse, self.build):
            line.addWidget(w)
        layout.addLayout(line)
        split = W.QSplitter(C.Qt.Horizontal)
        self.stage = W.QStackedWidget()
        self.stage.setMinimumSize(380, 290)
        splash = W.QLabel("3B önizleme\n\nBaşlamak için “Bellekte oluştur” düğmesine basın.\nYeni bir ağ dosyası yazılmaz.")
        splash.setAlignment(C.Qt.AlignCenter)
        splash.setStyleSheet("background:#14263a;color:#e6efff;padding:16px;border-radius:6px")
        splash.setWordWrap(True)
        self.stage.addWidget(splash)
        split.addWidget(self.stage)
        side = W.QWidget()
        col = W.QVBoxLayout(side)
        col.setContentsMargins(12, 0, 0, 0)
        label = W.QLabel(f"<b>Kayıtlı sonuçlar</b><br>{self.ncells:,} hücre · {meta['faces']:,} yüz".replace(",", "."))
        col.addWidget(label)
        warning = W.QLabel(f"OpenFOAM · {checks['failed']} kalite kontrolü başarısız")
        warning.setStyleSheet("color:#9c3514;background:#fff0df;padding:7px;border-radius:4px")
        warning.setWordWrap(True)
        col.addWidget(warning)
        self.filters = []
        texts = ["Sınır yüzleri", "Turkuaz · En az bir sorun giderildi", "Kırmızı · Dört sorun sürüyor"]
        for i, text in enumerate(texts):
            if i == 1:
                text += f" ({counts['reviewed']-counts['remaining']})"
            if i == 2:
                text += f" ({counts['remaining']})"
            check = W.QCheckBox(text)
            check.setChecked(True)
            check.toggled.connect(self.update_visibility)
            self.filters.append(check)
            col.addWidget(check)
        self.reset = W.QPushButton("Tüm ağı göster")
        self.reset.clicked.connect(self.overview)
        col.addWidget(self.reset)
        self.table = W.QTableWidget(len(self.rows), 3)
        self.table.setHorizontalHeaderLabels(["Hücre", "Katman", "Sorun"])
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.setMinimumWidth(264)
        self.order = sorted(self.rows, key=lambda k: (-int(self.rows[k]["mask20"]), k))
        for i, c in enumerate(self.order):
            r = self.rows[c]
            for j, val in enumerate((c, r["level"], int(r["mask20"]).bit_count())):
                self.table.setItem(i, j, W.QTableWidgetItem(str(val)))
        self.table.currentCellChanged.connect(self.focus_cell)
        col.addWidget(self.table, 1)
        self.detail = W.QLabel("Bir hücre seçerek yakından inceleyin. Sarı renk seçili hücreyi gösterir.")
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(60)
        col.addWidget(self.detail)
        split.addWidget(side)
        split.setSizes([690, 310])
        layout.addWidget(split, 1)
        self.bar = W.QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()
        layout.addWidget(self.bar)
        self.status = W.QLabel("Giriş ve sonuç SHA-256 ile kontrol edilecek.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(C.Qt.PlainText)
        self.status.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
        layout.addWidget(self.status)
        actions = W.QHBoxLayout()
        report = W.QPushButton("Teknik rapor")
        report.clicked.connect(self.report)
        self.save = W.QPushButton("OpenFOAM ağı kaydet…")
        self.save.clicked.connect(self.choose_output)
        self.open_folder = W.QPushButton("Çıktıyı aç")
        self.open_folder.clicked.connect(lambda: G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(self.dest / "diagnostic"))))
        self.close_btn = W.QPushButton("Kapat")
        self.close_btn.clicked.connect(self.reject)
        actions.addWidget(report)
        actions.addStretch()
        for w in (self.save, self.open_folder, self.close_btn):
            actions.addWidget(w)
        layout.addLayout(actions)
        self.controls()

    def controls(self):
        busy = self.job is not None
        self.bar.setVisible(busy)
        self.close_btn.setEnabled(not busy)
        ready = self.result is not None
        for w in (self.save, self.table, self.reset):
            w.setEnabled(ready and not busy)
        for check in self.filters:
            check.setEnabled(ready and not busy and self.selected is None)
        self.open_folder.setEnabled(self.dest is not None and not busy)
        self.build.setEnabled(not ready and not busy)
        self.browse.setEnabled(not ready and not busy)

    def report(self):
        dlg = W.QDialog(self)
        dlg.setWindowTitle("Review20 · Teknik rapor")
        dlg.resize(780, 600)
        text = W.QTextBrowser()
        text.setMarkdown((ROOT / "src/PolyMesher_20_Raporu.md").read_text(encoding="utf-8-sig"))
        W.QVBoxLayout(dlg).addWidget(text)
        dlg.exec_()

    def choose_source(self):
        path = W.QFileDialog.getExistingDirectory(self, "Review19 · 19 klasörünü seçin", self.source.text())
        if path:
            self.source.setText(path)

    def choose_output(self):
        path = W.QFileDialog.getExistingDirectory(self, "Yeni sonuc20 klasörünün oluşturulacağı konum", str(ROOT))
        if path:
            self.start_save(Path(path))

    def start_save(self, folder):
        if self.job or self.result is None:
            return
        try:
            dest = output_path(folder)
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        self.launch(Worker(Path(self.source.text()), self.rows, self.result, dest))

    def start(self):
        if self.job or self.result is not None:
            return
        self.launch(Worker(Path(self.source.text()), self.rows))

    def launch(self, worker):
        self.job = worker
        self.controls()
        worker.notice.connect(self.status.setText)
        worker.finished.connect(self.finished_job)
        worker.start()

    def finished_job(self):
        task, self.job = self.job, None
        try:
            if task.error:
                self.status.setText("İşlem tamamlanamadı. " + task.error)
            elif task.dest is not None:
                self.dest = task.dest
                self.status.setText(f"Doğrulandı ve kaydedildi. {self.dest}")
            else:
                self.result = task.result
                self.incident, buffers = task.display
                self.status.setText("Review20 bellekte doğrulandı. Klasöre yazmak için en az 2 GB boş alan gerekir.")
                self.show_mesh(buffers)
        except Exception as exc:
            self.status.setText(f"Önizleme açılamadı. {exc}")
        finally:
            self.controls()
            task.deleteLater()

    def actor(self, buffers, color, opacity=1.):
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(polydata(buffers))
        obj = vtk.vtkActor()
        obj.SetMapper(mapper)
        props = obj.GetProperty()
        props.SetColor(*color)
        props.SetOpacity(opacity)
        props.SetAmbient(.48)
        props.SetDiffuse(.52)
        self.renderer.AddActor(obj)
        return obj

    def show_mesh(self, buffers):
        self.canvas = QVTKRenderWindowInteractor(self.stage)
        self.stage.addWidget(self.canvas)
        self.stage.setCurrentWidget(self.canvas)
        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(.055, .095, .155)
        win = self.canvas.GetRenderWindow()
        win.SetMultiSamples(0)
        win.AddRenderer(self.renderer)
        self.canvas.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
        self.actors = [self.actor(buffers[0], (.65, .78, .94), .20),
                       self.actor(buffers[1], (.12, .9, .79)),
                       self.actor(buffers[2], (1., .26, .20))]
        self.selected = None
        self.canvas.Initialize()
        self.overview()

    def update_visibility(self):
        for a, check in zip(self.actors, self.filters):
            a.SetVisibility(self.selected is None and check.isChecked())
        if self.canvas:
            self.renderer.ResetCameraClippingRange()
            self.canvas.GetRenderWindow().Render()

    def overview(self):
        if not self.actors:
            return
        self.table.setCurrentCell(-1, -1)
        if self.selected:
            self.renderer.RemoveActor(self.selected)
            self.selected = None
        self.detail.setText("Bir hücre seçerek yakından inceleyin. Sarı renk seçili hücreyi gösterir.")
        camera = self.renderer.GetActiveCamera()
        camera.SetFocalPoint(0, 0, 0)
        camera.SetPosition(1, -2, 1)
        camera.SetViewUp(0, 0, 1)
        self.renderer.ResetCamera(self.actors[0].GetBounds())
        self.controls()
        self.update_visibility()

    def focus_cell(self, row, *_):
        if row < 0 or not self.actors:
            return
        c = self.order[row]
        info = self.rows[c]
        names = ("tet ayrıştırması", "açı ≥65°", "düşük determinant", "içbükeylik")
        issues = ", ".join(name for j, name in enumerate(names) if int(info["mask20"]) & (1 << j))
        self.detail.setText(f"Hücre {c} · Katman {info['level']}\n{issues}")
        if self.selected:
            self.renderer.RemoveActor(self.selected)
        self.selected = self.actor(preview.surface(self.result[0], self.incident[c]), (1., .83, .14))
        self.selected.GetProperty().EdgeVisibilityOn()
        self.selected.GetProperty().SetEdgeColor(.20, .13, .04)
        self.selected.GetProperty().SetLineWidth(2.)
        self.renderer.ResetCamera(self.selected.GetBounds())
        self.controls()
        self.update_visibility()

    def reject(self):
        if self.job is None:
            super().reject()

    def closeEvent(self, event):
        if self.job is not None:
            event.ignore()
        else:
            super().closeEvent(event)

    def done(self, code):
        if self.job is not None:
            return
        if self.canvas:
            self.canvas.Finalize()
        self.result = None
        super().done(code)


def show(parent):
    if getattr(parent, "proc", None) is not None:
        W.QMessageBox.information(parent, "Review20", "Devam eden ağ işleminin bitmesini bekleyin.")
        return
    try:
        dialog = ReviewDialog(parent)
        dialog.exec_()
        dialog.deleteLater()
    except Exception as exc:
        W.QMessageBox.warning(parent, "Review20", str(exc))

