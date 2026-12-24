"""Panel of the multi-region (CHT) mesh in the import task: one row per solid (region name, fluid / solid, size, cells
through the thickness, shown or not) and the list of the shared walls found by the backend.  Logic: pmgui.cht."""
from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt

from . import cht

COLS = ("Katı", "Bölge", "Tür", "Boy", "Hücre")
COL_TIPS = ("CAD katısının numarası; kutucuk katıyı 3B görünümde gösterir / gizler",
            "Bölge adı (aynı adı verilen katılar tek bölge olur)", "Akışkan ya da katı",
            "Bölgenin en büyük yüzey boyu (CAD birimi)", "Katının kalınlığı boyunca istenen en az hücre sayısı")


class RegionPanel(QtWidgets.QGroupBox):
    changed = QtCore.pyqtSignal()           # a setting that changes the mesh
    visibilityChanged = QtCore.pyqtSignal()  # shown / hidden solids (display only)
    wallPicked = QtCore.pyqtSignal(list)     # CAD faces of the chosen shared wall
    findRequested = QtCore.pyqtSignal()      # search the shared walls again after a failure

    def __init__(self, parent=None):
        super().__init__("Çok bölgeli ağ (akışkan + katı, CHT)", parent)
        self.setCheckable(True)
        self.setChecked(False)
        self.setToolTip("Her katı kendi ağını alır (constant/<bölge>/polyMesh). Ortak duvarda iki tarafın yüzleri bire bir "
                        "aynıdır ve çözücü için mappedWall çifti olarak yazılır.")
        self._loading = False
        self._volumes, self._names = [], {}
        v = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setAccessibleName("Bölge tablosu")
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        for c, tip in enumerate(COL_TIPS):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        hh = self.table.horizontalHeader()
        hh.setMinimumSectionSize(20)
        for c in range(len(COLS)):
            hh.setSectionResizeMode(c, QtWidgets.QHeaderView.Stretch if c == 1 else QtWidgets.QHeaderView.ResizeToContents)
        self.table.setToolTip("Aynı adı verilen katılar tek bölge olur. Kutucuk katıyı 3B görünümde gösterir / gizler.")
        self.table.itemChanged.connect(self._item_changed)
        v.addWidget(self.table)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setAccessibleName("Önerinin nedenleri")
        v.addWidget(self.note)
        row = QtWidgets.QHBoxLayout()
        self.btn_ok = QtWidgets.QPushButton("Öneriyi Onayla")
        self.btn_ok.setToolTip("Tablodaki bölge adlarını ve türlerini kabul eder; onaydan önce hacim ağı üretilmez.")
        self.btn_ok.clicked.connect(self.accept_proposal)
        row.addWidget(self.btn_ok)
        self.btn_again = QtWidgets.QPushButton("Yeniden Öner")
        self.btn_again.setToolTip("Bölge adlarını ve türlerini CAD adlarından, giriş / çıkış bölgelerinden ve geometriden yeniden önerir.")
        self.btn_again.clicked.connect(self.propose)
        row.addWidget(self.btn_again)
        v.addLayout(row)
        f = QtWidgets.QFormLayout()
        self.sp_tol = QtWidgets.QDoubleSpinBox()
        self.sp_tol.setDecimals(5)
        self.sp_tol.setRange(0.0, 1e3)
        self.sp_tol.setKeyboardTracking(False)
        self.sp_tol.setSpecialValueText("yok")
        self.sp_tol.setAccessibleName("Temas toleransı")
        self.sp_tol.setToolTip("Katılar arasında CAD'den kalan küçük boşluk varsa bu mesafeye kadar temas sayılır (CAD birimi).")
        self.sp_tol.valueChanged.connect(self._edited)
        f.addRow("Temas toleransı", self.sp_tol)
        v.addLayout(f)
        self.btn_find = QtWidgets.QPushButton("Yeniden Dene")
        self.btn_find.setToolTip("Ortak duvarları yeniden arar (ağ üretmez).")
        self.btn_find.clicked.connect(self.findRequested)
        self.btn_find.setVisible(False)  # the walls are found without it; shown after a failure
        v.addWidget(self.btn_find)
        self.walls = QtWidgets.QListWidget()
        self.walls.setAccessibleName("Ortak duvarlar")
        self.walls.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # long rows are cut; the full text is the tooltip
        self.walls.itemClicked.connect(lambda it: self.wallPicked.emit(it.data(Qt.UserRole)))
        self.walls.setVisible(False)
        v.addWidget(self.walls)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.toggled.connect(self._toggled)
        self.suggest = lambda: ([], {})  # set by the window: proposed regions and {solid: {sure, why}} (pmgui.cht.suggest)
        self._pending = False  # the table is a proposal the user has not accepted
        self._proposal = None  # (regions, notes) shown last

    # ---------------------------------------------------------------- filling
    def set_geometry(self, volumes, names, regions):
        """volumes: ids of the meshed solids; regions: project setting (normalised for these solids)."""
        self._volumes, self._names = list(volumes), dict(names)
        self._loading = True
        self.setChecked(bool(regions["on"]))
        self.sp_tol.setValue(regions["tol"])
        self._loading = False
        self._pending = bool(regions.get("pending"))
        several = len(self._volumes) > 1
        if several and not regions["list"] or self._pending and self._proposal and regions["list"] == self._proposal[0]:
            self._show_proposal()  # untouched so far: follow the current boundary zones
        else:
            if self._pending:
                self._proposal = self.suggest()
            self._fill(regions["list"])
        self._show_notes()
        self.setVisible(several or regions["on"])

    # ---------------------------------------------------------------- proposal
    def _show_proposal(self):
        self._proposal, self._pending = self.suggest(), True
        self._fill(self._proposal[0])

    def propose(self):
        self._show_proposal()
        self._edited()

    def accept_proposal(self):
        self._pending = False
        self._edited()

    def _show_notes(self):
        """Why each solid was proposed as fluid / solid; a row whose type the user changed has no reason to show."""
        self.btn_ok.setVisible(self._pending)
        self.note.setVisible(self._pending)
        if not self._pending:
            return
        regions, notes = self._proposal
        typ = {v: r["type"] for r in regions for v in r["volumes"]}
        lines = []
        for row, vid in enumerate(self._volumes):
            now = self.table.cellWidget(row, 2).currentData()
            x = notes.get(vid)
            text = "siz seçtiniz" if x is None or typ[vid] != now else x["why"] + ("" if x["sure"] else " (<b>emin değilim</b>)")
            lines.append((x is not None and typ[vid] == now and not x["sure"], f"Katı {vid}, {cht.TYPE_TR[now]}: {text}"))
        first = sorted(lines, key=lambda x: not x[0])[:8]  # the uncertain ones must not be cut off
        more = len(lines) - len(first)
        self.note.setText("<b>Öneri, onayınızı bekliyor.</b><br>" + "<br>".join(t for _u, t in first)
                          + (f"<br>... ve {more} katı daha" if more else ""))
        self.note.setToolTip("<br>".join(t for _u, t in lines) if more else "")

    def _fill(self, regions):
        hidden = self.hidden_volumes()
        self._loading = True
        of = {v: r for r in regions for v in r["volumes"]}
        self.table.setRowCount(len(self._volumes))
        for row, vid in enumerate(self._volumes):
            r = of.get(vid)
            it = QtWidgets.QTableWidgetItem(str(vid))
            it.setToolTip(self._names.get(vid, "") or f"Katı {vid}")
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if vid in hidden else Qt.Checked)
            it.setData(Qt.UserRole, vid)
            self.table.setItem(row, 0, it)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(r["name"] if r else ""))
            self.table.item(row, 1).setToolTip(r["name"] if r else "")
            cb = QtWidgets.QComboBox()
            for t, tr in cht.TYPES:
                cb.addItem(tr, t)
            cb.setCurrentIndex(max(0, cb.findData(r["type"] if r else "solid")))
            cb.currentIndexChanged.connect(lambda _i, k=row: self._row_edited(k))
            self.table.setCellWidget(row, 2, cb)
            h = QtWidgets.QDoubleSpinBox()
            h.setDecimals(3)
            h.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
            h.setMaximumWidth(h.fontMetrics().horizontalAdvance("00000.000") + 12)
            h.setRange(0.0, 1e9)
            h.setSpecialValueText("genel")
            h.setKeyboardTracking(False)
            h.setToolTip("Bu bölgenin en büyük yüzey boyu (CAD birimi). 'genel': Yüzey Ağı görevindeki değer.")
            h.setValue(r["maxSize"] if r else 0.0)
            h.valueChanged.connect(lambda _x, k=row: self._row_edited(k))
            self.table.setCellWidget(row, 3, h)
            n = QtWidgets.QSpinBox()
            n.setRange(1, 50)
            n.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
            n.setMaximumWidth(n.fontMetrics().horizontalAdvance("0000") + 14)
            n.setSpecialValueText("yok")
            n.setKeyboardTracking(False)
            n.setToolTip("Katının kalınlığı boyunca istenen en az hücre sayısı; ortak duvarın yüzey boyunu gerekirse küçültür.")
            n.setValue(r["thicknessCells"] if r and r["thicknessCells"] >= 2 else 1)
            n.valueChanged.connect(lambda _x, k=row: self._row_edited(k))
            n.setEnabled(cb.currentData() == "solid")
            self.table.setCellWidget(row, 4, n)
            for c in (2, 3, 4):  # a wheel turn over the panel scrolls it, it does not change a value
                self.table.cellWidget(row, c).setFocusPolicy(Qt.StrongFocus)
        self.table.resizeRowsToContents()
        h = self.table.horizontalHeader().height() + sum(self.table.rowHeight(k) for k in range(min(len(self._volumes), 8))) + 6
        self.table.setFixedHeight(max(h, 40))
        self._loading = False

    # ---------------------------------------------------------------- reading
    def value(self):
        out = {"on": self.isChecked(), "tol": self.sp_tol.value(), "list": []}
        if self._pending:
            if not out["on"]:  # an unused proposal is not a setting
                return out
            out["pending"] = True
        by = {}
        for row, vid in enumerate(self._volumes):
            name = self.table.item(row, 1).text().strip()
            if not name:
                continue
            typ = self.table.cellWidget(row, 2).currentData()
            if name in by:
                by[name]["volumes"].append(vid)
                continue
            n = self.table.cellWidget(row, 4).value()
            by[name] = {"name": name, "type": typ, "volumes": [vid], "maxSize": self.table.cellWidget(row, 3).value(),
                        "thicknessCells": n if typ == "solid" and n >= 2 else 0}
            out["list"].append(by[name])
        return out

    def hidden_volumes(self):
        t = self.table
        return {t.item(r, 0).data(Qt.UserRole) for r in range(t.rowCount())
                if t.item(r, 0) is not None and t.item(r, 0).checkState() == Qt.Unchecked}

    # ---------------------------------------------------------------- edits
    def _toggled(self, on):
        if self._loading:
            return
        if on and (self._pending or not self.value()["list"]):
            self._show_proposal()
        self._edited()

    def _item_changed(self, it):
        if self._loading:
            return
        if it.column() == 0:
            self.visibilityChanged.emit()
        elif it.column() == 1:
            t = it.text().strip()
            name = cht.clean_name(t) if t else ""
            if name != it.text():
                self._loading = True
                it.setText(name)
                self._loading = False
            for row in range(self.table.rowCount()):  # joined to an existing region: its settings apply
                if row != it.row() and name and self.table.item(row, 1).text() == name:
                    self._copy(row, it.row())
                    break
            self._edited()

    def _copy(self, a, b):
        self._loading = True
        t = self.table
        t.cellWidget(b, 2).setCurrentIndex(t.cellWidget(a, 2).currentIndex())
        t.cellWidget(b, 3).setValue(t.cellWidget(a, 3).value())
        t.cellWidget(b, 4).setValue(t.cellWidget(a, 4).value())
        t.cellWidget(b, 4).setEnabled(t.cellWidget(a, 4).isEnabled())
        self._loading = False

    def _row_edited(self, row):
        if self._loading:
            return
        self.table.cellWidget(row, 4).setEnabled(self.table.cellWidget(row, 2).currentData() == "solid")
        name = self.table.item(row, 1).text()
        for k in range(self.table.rowCount()):  # solids of one region share its settings
            if k != row and name and self.table.item(k, 1).text() == name:
                self._copy(row, k)
        self._edited()

    def _edited(self, *_):
        if self._loading:
            return
        self.set_walls(None)
        self._show_notes()
        self.changed.emit()

    # ---------------------------------------------------------------- shared walls
    def set_wall_status(self, text, retry=False):
        """Search running, or why no walls can be shown."""
        self.set_walls(None)
        self.lbl.setText(text)
        self.btn_find.setVisible(retry)

    def set_walls(self, walls, unit=""):
        self.btn_find.setVisible(False)
        self.walls.clear()
        self.walls.setVisible(bool(walls))
        if walls is None:
            self.lbl.setText("")
            return
        for w in walls:
            text = f"{w['region']}.{w['patch']}  ↔  {w['neighbourRegion']}.{w['neighbourPatch']}   alan {w['area']:.4g} {unit}²"
            if w["thickness"] > 0:
                text += f", {w['neighbourRegion']} kalınlığı en az {w['thickness']:.4g} {unit}"
            it = QtWidgets.QListWidgetItem(text)
            it.setToolTip(text)
            it.setData(Qt.UserRole, w["faces"])
            self.walls.addItem(it)
        self.walls.setFixedHeight(min(len(walls), 6) * (self.walls.sizeHintForRow(0) + 2) + 8 if walls else 0)
        self.lbl.setText(f"{len(walls)} ortak duvar bulundu." if walls else
                         "Ortak duvar bulunamadı: katılar birbirine değmiyor. Küçük bir boşluk varsa temas toleransı verin.")
