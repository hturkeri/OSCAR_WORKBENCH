"""Viewer preferences dialog (Görünüm > Tercihler). Preferences are stored per user (settings.ViewerPrefs),
independent of the project file. Applying them never resets the camera, the selection, the opacity or the
clipping state."""
from dataclasses import replace

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from .settings import BG_STYLES, COLOR_SCHEMES, PROJECTIONS, ViewerPrefs


class ColorButton(QtWidgets.QPushButton):
    colorChanged = QtCore.pyqtSignal(str)

    def __init__(self, color, title, parent=None):
        super().__init__(parent)
        self._title = title
        self.setAccessibleName(title)
        self.set_color(color)
        self.clicked.connect(self._pick)
        self.setMinimumWidth(QtGui.QFontMetrics(self.font()).averageCharWidth() * 16)

    def color(self):
        return self._color

    def set_color(self, color):
        self._color = QtGui.QColor(color).name().upper()
        pm = QtGui.QPixmap(28, 14)
        pm.fill(QtGui.QColor(self._color))
        p = QtGui.QPainter(pm)
        p.setPen(QtGui.QColor("#606870"))
        p.drawRect(0, 0, 27, 13)
        p.end()
        self.setIcon(QtGui.QIcon(pm))
        self.setIconSize(QtCore.QSize(28, 14))
        self.setText(self._color)
        self.setToolTip(f"{self._title}: {self._color} (değiştirmek için tıklayın)")
        self.colorChanged.emit(self._color)

    def _pick(self):
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(self._color), self, self._title)
        if c.isValid():
            self.set_color(c.name())


class PreferencesDialog(QtWidgets.QDialog):
    """apply_fn(prefs) applies a ViewerPrefs to the running viewer; supported(style) -> (ok, reason)."""

    def __init__(self, prefs, apply_fn, supported, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tercihler")
        self.setObjectName("prefsDialog")
        self._orig = replace(prefs)
        self._apply_fn = apply_fn
        self._supported = supported
        h = QtWidgets.QHBoxLayout()
        self.pages = QtWidgets.QListWidget()
        self.pages.addItem("Görünüm (Appearance)")
        self.pages.setCurrentRow(0)
        self.pages.setMaximumWidth(QtGui.QFontMetrics(self.font()).averageCharWidth() * 26)
        self.pages.setAccessibleName("Tercih sayfaları")
        h.addWidget(self.pages)
        page = QtWidgets.QWidget()
        page.setObjectName("taskPage")
        f = QtWidgets.QFormLayout(page)
        f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.cb_bg = QtWidgets.QComboBox()
        model = QtGui.QStandardItemModel(self.cb_bg)
        for key, label in BG_STYLES:
            it = QtGui.QStandardItem(label)
            it.setData(key, Qt.UserRole)
            ok, why = supported(key)
            if not ok:
                it.setEnabled(False)
                it.setText(label + " - kullanılamıyor")
                it.setToolTip(why)
            model.appendRow(it)
        self.cb_bg.setModel(model)
        self.cb_bg.setAccessibleName("Arka plan stili")
        self.bt_bg1 = ColorButton(prefs.bg1, "Arka plan rengi 1")
        self.bt_bg2 = ColorButton(prefs.bg2, "Arka plan rengi 2")
        self.bt_fg = ColorButton(prefs.foreground, "Ön plan (yazı) rengi")
        self.bt_wall = ColorButton(prefs.wall, "Duvar yüzeyi rengi")
        self.bt_edge = ColorButton(prefs.edge, "Kenar rengi")
        self.bt_surface = ColorButton(prefs.surface, "Kesit yüzeyi rengi")
        self.sp_width = QtWidgets.QDoubleSpinBox()
        self.sp_width.setRange(0.5, 5.0)
        self.sp_width.setSingleStep(0.5)
        self.sp_width.setDecimals(1)
        self.sp_width.setSuffix(" px")
        self.sp_width.setToolTip("Ağ kenarı çizgi kalınlığı. Geçerli aralık: 0.5 - 5 piksel.")
        self.sp_width.setAccessibleName("Kenar çizgi kalınlığı")
        self.cb_scheme = QtWidgets.QComboBox()
        for key, label in COLOR_SCHEMES:
            self.cb_scheme.addItem(label, key)
        self.cb_scheme.setToolTip("Bölgeye göre: her sınır bölgesi kendi rengini alır.\nSınır türüne göre (Classic): duvarlar "
                                  "duvar rengiyle, giriş/çıkış/simetri/periyodik türleri sabit renklerle çizilir.")
        self.cb_scheme.setAccessibleName("Model renk şeması")
        self.cb_proj = QtWidgets.QComboBox()
        for key, label in PROJECTIONS:
            self.cb_proj.addItem(label, key)
        self.cb_proj.setAccessibleName("Grafik görünümü")
        self.chk_axes = QtWidgets.QCheckBox("Eksen üçlüsünü göster (sağ alt)")
        self.chk_axes.setAccessibleName("Eksen üçlüsü")
        self.sp_big = QtWidgets.QSpinBox()
        self.sp_big.setRange(100_000, 1_000_000_000)
        self.sp_big.setSingleStep(500_000)
        self.sp_big.setGroupSeparatorShown(True)
        self.sp_big.setSuffix(" yüz")
        self.sp_big.setToolTip("Bu yüz sayısından büyük hacim ağları 'büyük ağ' sayılır: ilerleme göstergesiyle yüklenir, "
                               "kesit için gereken hücre verisi ilk kesitte hesaplanır. Daha küçük ağlar eskisi gibi yüklenir.")
        self.sp_big.setAccessibleName("Büyük ağ eşiği (toplam yüz)")
        self.sp_draw = QtWidgets.QSpinBox()
        self.sp_draw.setRange(50_000, 1_000_000_000)
        self.sp_draw.setSingleStep(250_000)
        self.sp_draw.setGroupSeparatorShown(True)
        self.sp_draw.setSuffix(" çokgen")
        self.sp_draw.setToolTip("Büyük bir ağda çizilecek çokgen sayısı bunu aşarsa görüntü seyreltilir (kenarlar kapalı, "
                                "yüz seçimi yok); kesit düzlemiyle veya bölge gizleyerek ayrıntı görülür.")
        self.sp_draw.setAccessibleName("Çizim seyreltme eşiği (çokgen)")
        f.addRow("Arka plan stili", self.cb_bg)
        f.addRow("Arka plan rengi 1 (üst / sol)", self.bt_bg1)
        f.addRow("Arka plan rengi 2 (alt / sağ)", self.bt_bg2)
        f.addRow("Ön plan (yazı) rengi", self.bt_fg)
        f.addRow("Duvar yüzeyi rengi", self.bt_wall)
        f.addRow("Kenar rengi", self.bt_edge)
        f.addRow("Kesit yüzeyi rengi", self.bt_surface)
        f.addRow("Kenar çizgi kalınlığı", self.sp_width)
        f.addRow("Model renk şeması", self.cb_scheme)
        f.addRow("Grafik görünümü", self.cb_proj)
        f.addRow("", self.chk_axes)
        f.addRow("Büyük ağ eşiği", self.sp_big)
        f.addRow("Seyreltme eşiği (çizim)", self.sp_draw)
        note = QtWidgets.QLabel("Zemin ızgarası, yansıma ve gölge bu sürümde yoktur (doğru ve hızlı bir uygulaması "
                                "hazır değil). Tercihler kullanıcıya özeldir, proje dosyasına yazılmaz.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        f.addRow(note)
        h.addWidget(page, 1)
        v = QtWidgets.QVBoxLayout(self)
        v.addLayout(h, 1)
        bb = QtWidgets.QDialogButtonBox()
        self.bt_ok = bb.addButton("Tamam", QtWidgets.QDialogButtonBox.AcceptRole)
        self.bt_ok.setObjectName("primary")
        self.bt_apply = bb.addButton("Uygula", QtWidgets.QDialogButtonBox.ApplyRole)
        self.bt_default = bb.addButton("Varsayılana dön", QtWidgets.QDialogButtonBox.ResetRole)
        self.bt_cancel = bb.addButton("İptal", QtWidgets.QDialogButtonBox.RejectRole)
        self.bt_ok.setToolTip("Tercihleri uygula, kaydet ve pencereyi kapat.")
        self.bt_apply.setToolTip("Tercihleri 3B görünüme uygula ve kaydet (pencere açık kalır).")
        self.bt_default.setToolTip("Ürün varsayılanlarını forma yükle ve uygula.")
        self.bt_cancel.setToolTip("Değişiklikleri geri al ve kapat.")
        self.bt_ok.clicked.connect(self._ok)
        self.bt_apply.clicked.connect(self.apply)
        self.bt_default.clicked.connect(self.reset_defaults)
        self.bt_cancel.clicked.connect(self.reject)
        v.addWidget(bb)
        self.set_prefs(prefs)

    def set_prefs(self, p):
        i = self.cb_bg.findData(p.bg_style, Qt.UserRole)
        self.cb_bg.setCurrentIndex(max(0, i))
        self.bt_bg1.set_color(p.bg1)
        self.bt_bg2.set_color(p.bg2)
        self.bt_fg.set_color(p.foreground)
        self.bt_wall.set_color(p.wall)
        self.bt_edge.set_color(p.edge)
        self.bt_surface.set_color(p.surface)
        self.sp_width.setValue(p.edge_width)
        self.cb_scheme.setCurrentIndex(max(0, self.cb_scheme.findData(p.color_scheme)))
        self.cb_proj.setCurrentIndex(max(0, self.cb_proj.findData(p.projection)))
        self.chk_axes.setChecked(p.axes)
        self.sp_big.setValue(p.big_mesh_faces)
        self.sp_draw.setValue(p.max_draw_faces)

    def prefs(self):
        return ViewerPrefs(bg_style=self.cb_bg.currentData(Qt.UserRole) or "vertical", bg1=self.bt_bg1.color(),
                           bg2=self.bt_bg2.color(), foreground=self.bt_fg.color(), wall=self.bt_wall.color(),
                           edge=self.bt_edge.color(), surface=self.bt_surface.color(),
                           edge_width=self.sp_width.value(), projection=self.cb_proj.currentData(),
                           axes=self.chk_axes.isChecked(), color_scheme=self.cb_scheme.currentData(),
                           big_mesh_faces=self.sp_big.value(), max_draw_faces=self.sp_draw.value()).sanitize()

    def apply(self):
        self._apply_fn(self.prefs(), True)

    def reset_defaults(self):
        self.set_prefs(ViewerPrefs())
        self.apply()

    def _ok(self):
        self.apply()
        self.accept()

    def reject(self):
        self._apply_fn(self._orig, True)
        super().reject()
