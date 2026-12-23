"""Widgets of the volume / surface option groups and of their result summaries (driven by pmgui.run_log, which has
no Qt): a collapsed-by-default option group, the face-planarity result, the volume-transition ('Hacim geçişi')
summary, the surface size-field summary and the diagnosis ('Kötü hücreler') summary of pmgui.tani.  Colours come from the theme (style sheet object names, TOKENS); a state is
never shown by colour alone (a warning carries the ⚠ sign and a text)."""
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from . import run_log, tani
from .bl_widgets import _restyle
from .theme import TOKENS


class Collapsible(QtWidgets.QWidget):
    """Toggle button (arrow + title) above a body that is hidden until opened. ``form`` is the body's form layout."""

    def __init__(self, title, tip="", note="", parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.title = title
        self.btn = QtWidgets.QToolButton()
        self.btn.setText(title)
        self.btn.setCheckable(True)
        self.btn.setChecked(False)
        self.btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn.setArrowType(Qt.RightArrow)
        self.btn.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.btn.setAccessibleName(f"{title} bölümünü göster / gizle")
        self.btn.setToolTip(tip or "Seyrek kullanılan ayarları göster / gizle.")
        lay.addWidget(self.btn)
        self.body = QtWidgets.QWidget()
        self.form = QtWidgets.QFormLayout()
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.form.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setContentsMargins(12, 0, 0, 0)
        self.body.setLayout(self.form)
        self.body.setVisible(False)
        if note:
            n = QtWidgets.QLabel(note)
            n.setObjectName("hint")
            n.setWordWrap(True)
            self.form.addRow(n)
        lay.addWidget(self.body)
        self.btn.toggled.connect(self.setExpanded)

    def setExpanded(self, on):
        on = bool(on)
        if self.btn.isChecked() != on:
            self.btn.setChecked(on)
            return
        self.btn.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)

    def isExpanded(self):
        return self.btn.isChecked()


def hint_label(text):
    lab = QtWidgets.QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    return lab


def _fit_table(tbl, stretch=True):
    """Fixed height for the rows; the numeric columns share the width (no horizontal scroll bar in the narrow panel)."""
    hh = tbl.horizontalHeader()
    if stretch and tbl.columnCount() > 1:
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
    tbl.resizeRowsToContents()
    h = 2 * tbl.frameWidth() + (hh.sizeHint().height() if hh.isVisibleTo(tbl) else 0)
    h += sum(tbl.rowHeight(r) for r in range(tbl.rowCount()))
    tbl.setFixedHeight(h)


class _Panel(QtWidgets.QFrame):
    """Base of the summaries: a bold title and a vertical layout; hidden until filled."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.v = QtWidgets.QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(3)
        self.lbl_head = QtWidgets.QLabel(title)
        self.lbl_head.setObjectName("sectionTitle")
        self.v.addWidget(self.lbl_head)
        self.setVisible(False)

    def _label(self, selectable=True):
        lab = QtWidgets.QLabel("")
        lab.setWordWrap(True)
        if selectable:
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.v.addWidget(lab)
        return lab

    def _table(self, name, accessible):
        tbl = QtWidgets.QTableWidget(0, 0)
        tbl.setObjectName(name)
        tbl.setAccessibleName(accessible)
        tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        tbl.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        tbl.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tbl.setWordWrap(False)
        tbl.verticalHeader().setVisible(False)
        self.v.addWidget(tbl)
        return tbl


class PlanarSummary(_Panel):
    """Compact result of the PLANAR stage: faces above the tolerance before / after the point motion / final, faces
    cut and added, worst warp, and why faces were left. Warning style (⚠ + text) when faces remain above the tolerance."""

    ROWS = (("once", "Toleransın üstünde (başlangıç)", "Ağ üretildiğinde W değeri toleransı aşan yüz sayısı."),
            ("tasima_sonrasi", "Nokta taşıma sonrası", "İç noktalar kalite denetimi altında düzlemlere doğru "
                                                         "taşındıktan sonra toleransın üstünde kalan yüz sayısı."),
            ("sonra", "Son (kesmeden sonra)", "Toleransın üstünde kalan yüzler; 0 değilse uyarıdır."),
            ("bolunen", "Kesilen yüz", "Köşegenlerle parçalara bölünen yüz sayısı."),
            ("eklenen", "Eklenen yüz", "Kesimlerin ağa eklediği yüz sayısı (parça sayısı − kesilen yüz)."))

    def __init__(self, parent=None):
        super().__init__("Yüz düzleştirme sonucu", parent)
        self.lbl_off = self._label(False)
        self.lbl_tol = self._label()
        self.tbl = self._table("planarTable", "Yüz düzleştirme sonuç tablosu")
        self.tbl.setColumnCount(2)
        self.tbl.horizontalHeader().setVisible(False)
        self.tbl.setRowCount(len(self.ROWS) + 1)
        self.lbl_why = self._label()
        self.lbl_warn = self._label()
        self.lbl_head.setToolTip("Yüz eğriliği W = d / D_h (d: köşelerin ortalama düzleme uzaklıklarının yarı aralığı, "
                                 "D_h = 4A/P). Kalite ölçülerinden ayrı bir ölçüdür; sıfır toleranslı düzlemsellik "
                                 "iddia edilmez, toleransın üstünde kalan yüzler sayılır.")
        self.clear()

    def clear(self):
        self.setVisible(False)
        self.view = {}

    def show_log(self, log):
        """Fill from a BLLog (a stage skipped as 'kapalı' shows a one-line note; no [PLANAR] line -> hidden)."""
        pl = getattr(log, "planar", [])
        st = log.stages.get("PLANAR")
        if not pl:
            if st is not None and st.state == "atlandi":
                self.view = {"off": True}
                self.lbl_off.setText("Yüz düzleştirme kapalı (planarFaces off): yüzler düzlemsellik için işlenmedi.")
                self.lbl_off.setVisible(True)
                for w in (self.lbl_tol, self.tbl, self.lbl_why, self.lbl_warn):
                    w.setVisible(False)
                self.setVisible(True)
            else:
                self.clear()
            return
        v = run_log.planar_view(pl[-1])
        self.view = v
        self.lbl_off.setVisible(False)
        self.lbl_tol.setText(f"Tolerans: W = d / D_h ≤ {run_log.fmt(v['tolerans'])}; taşınan nokta "
                             f"{run_log.fmt(v['tasinan_nokta'])}")
        self.lbl_tol.setVisible(True)
        c = TOKENS.colors
        for r, (key, label, tip) in enumerate(self.ROWS):
            self._row(r, label, run_log.fmt(v.get(key)), tip, warn=(key == "sonra" and v["warn"]))
        worst = f"{run_log.fmt(v['en_kotu_once'])} → {run_log.fmt(v['en_kotu'])}"
        self._row(len(self.ROWS), "En kötü W (önce → sonra)", worst,
                  "Ağdaki en büyük yüz eğriliği W; toleransla karşılaştırın.", warn=False)
        self.tbl.setVisible(True)
        _fit_table(self.tbl)
        if v["warn"]:
            why = "; ".join(f"{n}: {run_log.fmt(k)}" for n, k, _t in v["nedenler"])
            self.lbl_why.setText("Neden kaldı: " + (why if why else "günlükte neden sayacı yok") +
                                 (f"; kesimden sonra kalite sınırını aşan yüz: {run_log.fmt(v['kalite_asan'])} "
                                  f"(planarStrict)" if v["kalite_asan"] else ""))
            self.lbl_why.setToolTip("\n".join(f"{n}: {t}" for n, _k, t in v["nedenler"]))
            self.lbl_warn.setText(f"⚠ {run_log.fmt(v['sonra'])} yüz toleransın ({run_log.fmt(v['tolerans'])}) üstünde "
                                  f"kaldı.")
            _restyle(self.lbl_warn, "statusWarn")
        else:
            self.lbl_why.setText("")
            self.lbl_warn.setText("")
        self.lbl_why.setVisible(bool(v["warn"]))
        self.lbl_warn.setVisible(bool(v["warn"]))
        self.setVisible(True)

    def _row(self, r, label, value, tip, warn):
        c = TOKENS.colors
        a = QtWidgets.QTableWidgetItem(label)
        b = QtWidgets.QTableWidgetItem(("⚠ " if warn else "") + value)
        b.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for it in (a, b):
            it.setToolTip(tip)
            if warn:
                it.setBackground(QtGui.QColor(c.warn_bg))
                it.setForeground(QtGui.QColor(c.warn_fg))
        self.tbl.setItem(r, 0, a)
        self.tbl.setItem(r, 1, b)

    def rows_text(self):
        return [[self.tbl.item(r, 0).text(), self.tbl.item(r, 1).text()] for r in range(self.tbl.rowCount())
                if self.tbl.item(r, 0) is not None]


class VolRatioSummary(_Panel):
    """'Hacim geçişi': per shared face R and per cell SC as two separate tables (BL-BL / BL-core / core-core where the
    log has it), the BL-core interface numbers and, with a user limit, the count above it (the only coloured number)."""

    R_TIP = ("R: ortak yüz paylaşan iki hücrenin hacim oranı, max(Vi/Vj, Vj/Vi) ≥ 1. PAYLAŞILAN YÜZ başına bir değer; "
             "sayı = yüz sayısı.")
    SC_TIP = ("SC: bir hücrenin tüm komşularına göre en büyük hacim oranı, max_j R_ij. HÜCRE başına bir değer; "
              "sayı = hücre sayısı.")

    def __init__(self, parent=None):
        super().__init__("Hacim geçişi", parent)
        self.lbl_info = self._label(False)
        self.lbl_info.setObjectName("hint")
        self.lbl_r = self._label(False)
        self.lbl_r.setText("Paylaşılan yüz başına R (komşu hücre hacim oranı)")
        self.lbl_r.setToolTip(self.R_TIP)
        self.tbl_r = self._table("volRatioR", "Yüz başına komşu hacim oranı R tablosu")
        self.lbl_sc = self._label(False)
        self.lbl_sc.setText("Hücre başına SC (komşularına en büyük oran)")
        self.lbl_sc.setToolTip(self.SC_TIP)
        self.tbl_sc = self._table("volRatioSC", "Hücre başına komşu hacim geçişi SC tablosu")
        self.lbl_iface = self._label()
        self.lbl_improve = self._label()
        self.lbl_feature = self._label()
        self.lbl_head.setToolTip("Komşu hücre hacim geçişinin ÖLÇÜMÜ. Sayılar iyi / kötü diye sınıflandırılmaz "
                                 "(eşikler henüz belirlenmedi); yalnız sizin girdiğiniz sınırın üstündeki sayı "
                                 "işaretlenir.")
        for lab in (self.lbl_r, self.lbl_sc):
            f = lab.font()
            f.setBold(True)
            lab.setFont(f)
        self.clear()

    def clear(self):
        self.setVisible(False)
        self.view = {}

    def _fill(self, tbl, header, rows, tau, scope_tip, keys):
        tbl.setColumnCount(len(header))
        tbl.setHorizontalHeaderLabels(header)
        tbl.setRowCount(len(rows))
        c = TOKENS.colors
        for r, (label, cells, count) in enumerate(rows):
            it = QtWidgets.QTableWidgetItem(label)
            it.setToolTip(f"{label}: {scope_tip}\n{run_log.SCOPE_TIPS.get(keys[r], '')}")
            tbl.setItem(r, 0, it)
            for k, txt in enumerate(cells):
                last = tau is not None and k == len(cells) - 1
                warn = last and isinstance(count, (int, float)) and count > 0
                cell = QtWidgets.QTableWidgetItem(("⚠ " if warn else "") + txt)
                cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                head = header[k + 1]
                cell.setToolTip(f"{label} - {head}" + (f"\nUyarı: sizin sınırınız τ = {run_log.fmt(tau)} üstünde"
                                                        if warn else ""))
                if warn:
                    cell.setBackground(QtGui.QColor(c.warn_bg))
                    cell.setForeground(QtGui.QColor(c.warn_fg))
                tbl.setItem(r, k + 1, cell)
        tbl.setVisible(bool(rows))
        if rows:
            _fit_table(tbl)

    def show_log(self, log):
        vr = log.volratio
        v = run_log.volratio_view(vr)
        self.view = v
        feat = run_log.feature_edge_text(getattr(log, "surf", []))
        if not v["present"] and not feat:
            self.clear()
            return
        info = ("Komşu hacim oranı sınırı kapalı: yalnız rapor." if v["tau"] is None else
                f"Komşu hacim oranı sınırı τ = {run_log.fmt(v['tau'])}: 'τ üstü' bu sınırı aşan sayıdır.")
        self.lbl_info.setText(info if v["present"] else "")
        self.lbl_info.setVisible(v["present"])
        for w, tbl in ((self.lbl_r, self.tbl_r), (self.lbl_sc, self.tbl_sc)):
            w.setVisible(v["present"])
        self._fill(self.tbl_r, v["r_header"], v["r_rows"], v["tau"], self.R_TIP, v["r_keys"])
        self._fill(self.tbl_sc, v["sc_header"], v["sc_rows"], v["tau"], self.SC_TIP, v["sc_keys"])
        if not v["present"]:
            for tbl in (self.tbl_r, self.tbl_sc):
                tbl.setVisible(False)
        if v["iface"]:
            txt = "BL – çekirdek arayüzü:\n" + "\n".join(f"{lab}: {t}" for lab, t, _tip in v["iface"])
            self.lbl_iface.setText(txt)
            self.lbl_iface.setToolTip("\n\n".join(f"{lab}: {tip}" for lab, _t, tip in v["iface"]))
        self.lbl_iface.setVisible(bool(v["iface"]))
        self.lbl_improve.setText("; ".join(v["improve"]))
        self.lbl_improve.setVisible(bool(v["improve"]))
        self.lbl_feature.setText(feat)
        self.lbl_feature.setVisible(bool(feat))
        self.setVisible(True)

    def table_text(self, which):
        tbl = self.tbl_r if which == "R" else self.tbl_sc
        return [[tbl.item(r, c).text() for c in range(tbl.columnCount())] for r in range(tbl.rowCount())]


class SurfSummary(_Panel):
    """Readable form of the [SURF] lines of a surface run (one line per line type)."""

    def __init__(self, parent=None):
        super().__init__("Yüzey boyut alanı sonucu", parent)
        self.lbl_body = self._label()
        self.lbl_warn = self._label()
        self.lines = []
        self.clear()

    def clear(self):
        self.setVisible(False)
        self.lines = []

    def show_log(self, log):
        lines = run_log.surf_lines_tr(getattr(log, "surf", []))
        self.lines = lines
        if not lines:
            self.clear()
            return
        warns = [t for t, w in lines if w]
        self.lbl_body.setText("\n".join("• " + t for t, w in lines if not w))
        self.lbl_body.setVisible(any(not w for _t, w in lines))
        self.lbl_warn.setText("⚠ " + "\n⚠ ".join(warns) if warns else "")
        _restyle(self.lbl_warn, "statusWarn")
        self.lbl_warn.setVisible(bool(warns))
        self.setVisible(True)


class TaniSummary(_Panel):
    """'Kötü hücreler (tanı)': the diagnosis summary the backend writes next to the mesh (<case>/polymesher_tani.json,
    docs/tani_ciktilari.md).  Counts, a set selector, the worst cells / faces of the chosen set (kind, layer, column,
    value, centre) and a check box that asks the main window to show the set in the 3D view (``changed`` signal; the
    window draws it with the viewer overlay).  Hidden when the case has no such file (older backend, clean mesh)."""

    changed = QtCore.pyqtSignal()  # the set, the selected row or the 'show' box changed

    def __init__(self, parent=None):
        super().__init__("Kötü hücreler (tanı)", parent)
        self.lbl_head.setToolTip("Arka ucun ağın yanına yazdığı tanı özeti (polymesher_tani.json) ve kötü hücre / yüz "
                                 "kümeleri (constant/polyMesh/sets). Ağ dosyaları değişmez; ParaView'da aynı kümeler "
                                 "foamToVTK -cellSet kotuHucreler ile açılır.")
        self.lbl_info = self._label()
        self.cb_set = QtWidgets.QComboBox()
        self.cb_set.setAccessibleName("Tanı kümesi")
        self.cb_set.setToolTip("Gösterilecek küme: sınır dışı hücreler, non-ortogonal / çarpık / geçersiz hücreler ve "
                               "yüzler, ortogonal kalitesi düşük hücreler. Yalnız boş olmayan kümeler listelenir.")
        self.v.addWidget(self.cb_set)
        self.lbl_set = self._label()
        self.tbl = self._table("taniWorst", "En kötü hücreler / yüzler tablosu")
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.chk_show = QtWidgets.QCheckBox("Kümeyi 3B görünümde göster")
        self.chk_show.setToolTip("Seçili kümenin hücrelerini (dış yüzleriyle) ya da yüzlerini 3B görünümde vurgular. "
                                 "Tablodan bir satır seçilirse yalnız o hücre / yüz vurgulanır. İçte kalan hücreler "
                                 "için Saydam gösterimi ya da Kesit Düzlemi'ni kullanın.")
        self.v.addWidget(self.chk_show)
        self.lbl_note = self._label(False)
        self.lbl_note.setObjectName("hint")
        self._sets = []
        self._ids = []
        self.cb_set.currentIndexChanged.connect(self._set_changed)
        self.tbl.itemSelectionChanged.connect(self.changed)
        self.chk_show.toggled.connect(self.changed)
        self.clear()

    def clear(self):
        had = getattr(self, "data", None) is not None
        self.setVisible(False)
        self.data = None
        self._sets, self._ids = [], []
        for w in (self.cb_set, self.chk_show, self.tbl):
            w.blockSignals(True)
        self.cb_set.clear()
        self.chk_show.setChecked(False)
        self.tbl.setRowCount(0)
        for w in (self.cb_set, self.chk_show, self.tbl):
            w.blockSignals(False)
        self.lbl_note.setText("")
        self.lbl_note.setVisible(False)
        if had:
            self.changed.emit()  # the window removes the set from the 3D view

    def show_data(self, data):
        """Fill from a diagnosis dict (pmgui.tani.read); None / no usable set: hidden."""
        sets = tani.sets(data) if data else []
        if not sets:
            self.clear()
            return
        keep = self.current_name()
        self.data, self._sets = data, sets
        self.lbl_info.setText(tani.summary_text(data))
        self.cb_set.blockSignals(True)
        self.cb_set.clear()
        for k in sets:
            self.cb_set.addItem(tani.set_title(k), k["ad"])
        names = [k["ad"] for k in sets]
        self.cb_set.setCurrentIndex(names.index(keep) if keep in names else 0)
        self.cb_set.blockSignals(False)
        self._fill_set()
        self.setVisible(True)
        self.changed.emit()

    def _set_changed(self, *_):
        self._fill_set()
        self.changed.emit()

    def _fill_set(self):
        k = self.current_set()
        self.tbl.blockSignals(True)
        self.tbl.clearSelection()
        if k is None:
            self.tbl.setRowCount(0)
            self.tbl.blockSignals(False)
            return
        header, rows, self._ids, val = tani.worst_rows(k)
        self.lbl_set.setText("\n".join(t for t in (tani.kind_text(k), tani.box_text(k)) if t))
        self.lbl_set.setToolTip("Tür: katman = sınır tabakası hücresi, geçiş = bir katman hücresiyle yüz paylaşan "
                                "çekirdek hücresi, çekirdek = diğerleri. Kutu ve merkez ağ dosyasının (points) "
                                "birimindedir.")
        self.tbl.setColumnCount(len(header))
        self.tbl.setHorizontalHeaderLabels(header)
        self.tbl.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, txt in enumerate(row):
                it = QtWidgets.QTableWidgetItem(txt)
                if c not in (1, len(row) - 1):  # numbers right; kind and centre left
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it.setToolTip(f"{header[c]}: {txt}" + (f" ({val})" if header[c] == "Değer" else ""))
                self.tbl.setItem(r, c, it)
        self.tbl.setVisible(bool(rows))
        if rows:
            _fit_table(self.tbl, stretch=False)
            self.tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
            self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.blockSignals(False)

    def current_name(self):
        return self.cb_set.currentData() if self.cb_set.count() else None

    def current_set(self):
        i = self.cb_set.currentIndex()
        return self._sets[i] if 0 <= i < len(self._sets) else None

    def selected_ids(self):
        """Ids of the selected table row ([id]) or None when no row is selected (= the whole set)."""
        rows = sorted({i.row() for i in self.tbl.selectedIndexes()})
        return [self._ids[r] for r in rows if r < len(self._ids)] or None

    def show_requested(self):
        return self.data is not None and self.chk_show.isChecked()

    def set_note(self, text):
        self.lbl_note.setText(text)
        self.lbl_note.setVisible(bool(text))

    def rows_text(self):
        return [[self.tbl.item(r, c).text() for c in range(self.tbl.columnCount())] for r in range(self.tbl.rowCount())]
