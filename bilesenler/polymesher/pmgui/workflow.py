"""Workflow model of the watertight meshing flow: task names, dependencies, status presentation and the
workflow tree widget.

Stored task status (MainWindow.status[i], also used by the tests): "todo", "done", "stale", "failed".
Displayed status adds two derived states: "running" (the backend job of this task runs) and "blocked"
(a prerequisite is missing); a "todo" task that is not blocked is shown as "pending" (needs action)."""
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from . import icons

T_IMPORT, T_ZONES, T_PERIODIC, T_LOCAL, T_SURFACE, T_LAYERS, T_VOLUME = range(7)

TASKS_EN = ["Import Geometry", "Define Boundary Zones", "Set Up Periodic Boundaries", "Add Local Sizing",
            "Generate the Surface Mesh", "Add Boundary Layers", "Generate the Volume Mesh"]
TASKS_TR = ["Geometriyi İçe Aktar", "Sınır Bölgelerini Tanımla", "Periyodik Sınırları Kur", "Yerel Boyutlandırma Ekle",
            "Yüzey Ağını Üret", "Sınır Tabakaları Ekle", "Hacim Ağını Üret"]
TASK_ICONS = ["task_import", "task_zones", "task_periodic", "task_local", "task_surface", "task_layers", "task_volume"]
OPTIONAL = {T_PERIODIC, T_LOCAL, T_LAYERS}
RESULT_TASKS = {T_IMPORT, T_SURFACE, T_VOLUME}  # tasks that produce a file result
ROOT_TITLE = "İş Akışı"


def task_title(i):
    return f"{TASKS_TR[i]} ({TASKS_EN[i]})"


# results that depend on the settings / result of a task (direct and indirect)
DEPENDENTS = {
    T_IMPORT: (T_ZONES, T_PERIODIC, T_LOCAL, T_SURFACE, T_LAYERS, T_VOLUME),
    T_ZONES: (T_VOLUME,),  # + T_SURFACE when periodic pairs / face sizes refer to zones (decided by the window)
    T_PERIODIC: (T_SURFACE, T_VOLUME),
    T_LOCAL: (T_SURFACE, T_VOLUME),
    T_SURFACE: (T_VOLUME,),
    T_LAYERS: (T_VOLUME,),
    T_VOLUME: (),
}

STATUS_TEXT = {
    "done": "Tamam",
    "pending": "İşlem bekliyor",
    "running": "Çalışıyor",
    "stale": "Güncel değil",
    "failed": "Başarısız",
    "blocked": "Engelli",
}
STATUS_HELP = {
    "done": "Tamamlandı; sonuç güncel.",
    "pending": "Bu adımın yapılması gerekiyor.",
    "running": "Arka uç (backend) bu adım için çalışıyor.",
    "stale": "Bir üst adımın parametresi değişti; sonuç güncel değil, yeniden üretin.",
    "failed": "Son çalıştırma başarısız oldu; konsoldaki hata özetine bakın.",
    "blocked": "Önkoşul eksik.",
}
OPTIONAL_PENDING_TEXT = "İsteğe bağlı"
# tree look of an optional task that is not used (nothing defined / switched off): neither "needs action" nor a fault
UNUSED_ICON = "unused"
UNUSED_TEXT = "Kullanılmıyor"
MUTED_COLOR = "#7A828C"


def display_status(base, running=False, blocked_reason=""):
    if running:
        return "running"
    if base in ("done", "stale", "failed"):
        return base
    return "blocked" if blocked_reason else "pending"


class WorkflowTree(QtWidgets.QTreeWidget):
    """Task tree: one collapsible root ("İş Akışı"), below it the tasks, below a task the entries of the project
    (periodic pairs, local sizes, boundary-layer setting). Offers the QListWidget-like API used by the existing
    code and tests: currentRow(), setCurrentRow(i), item(i), count(), signal currentRowChanged(int).
    Right click on a task emits taskMenuRequested(task, global position)."""
    currentRowChanged = QtCore.pyqtSignal(int)
    childSelected = QtCore.pyqtSignal(int, int)  # task, child index
    taskMenuRequested = QtCore.pyqtSignal(int, QtCore.QPoint)

    def __init__(self, sizes, parent=None):
        super().__init__(parent)
        self.setObjectName("workflowTree")
        self.sizes = sizes
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setIndentation(sizes.em(1.0))
        self.setIconSize(QtCore.QSize(2 * sizes.icon + 3, sizes.icon))
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setAccessibleName("İş akışı görevleri")
        hdr = self.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self._row = -1
        self.root = QtWidgets.QTreeWidgetItem([ROOT_TITLE, ""])
        self.root.setData(0, Qt.UserRole, (-1, -1))
        self.root.setFlags(Qt.ItemIsEnabled)  # a heading: collapses / expands, is never the current task
        self.root.setIcon(0, icons.icon("workflow", sizes.icon))
        self.root.setToolTip(0, "İş akışı (Workflow): görevler yukarıdan aşağıya yapılır. Sağ tık: görev menüsü.")
        f = self.root.font(0)
        f.setBold(True)
        self.root.setFont(0, f)
        self.addTopLevelItem(self.root)
        for i, name in enumerate(TASKS_TR):
            it = QtWidgets.QTreeWidgetItem([name, ""])
            it.setData(0, Qt.UserRole, (i, -1))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.root.addChild(it)
        self.root.setExpanded(True)
        self.currentItemChanged.connect(self._current_changed)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu_requested)

    # QListWidget-compatible API
    def currentRow(self):
        it = self.currentItem()
        if it is None:
            return -1
        return it.data(0, Qt.UserRole)[0]

    def setCurrentRow(self, row):
        if 0 <= row < self.root.childCount():
            self.root.setExpanded(True)
            self.setCurrentItem(self.root.child(row))

    def count(self):
        return self.root.childCount()

    def item(self, row):
        return self.root.child(row)

    def task_at(self, pos):
        """Task index of the row at a viewport position (a task or one of its entries); -1 elsewhere."""
        it = self.itemAt(pos)
        return it.data(0, Qt.UserRole)[0] if it is not None else -1

    def _menu_requested(self, pos):
        task = self.task_at(pos)
        if task >= 0:
            self.setCurrentRow(task)
            self.taskMenuRequested.emit(task, self.viewport().mapToGlobal(pos))

    def _current_changed(self, cur, _prev):
        if cur is None:
            return
        task, child = cur.data(0, Qt.UserRole)
        if task < 0:
            return
        if task != self._row:
            self._row = task
            self.currentRowChanged.emit(task)
        if child >= 0:
            self.childSelected.emit(task, child)

    def set_task(self, i, status, tooltip, children=(), status_text=None, icon=None, muted=False):
        """status: displayed status key (kept for status_of). icon: status icon shown instead of the one of the
        status (an optional task that is not used is drawn as 'skipped', not as 'needs action'); muted: grey row."""
        it = self.item(i)
        mark = icon or status
        it.setIcon(0, icons.combined([mark, TASK_ICONS[i]], self.sizes.icon))
        txt = status_text or STATUS_TEXT[status]
        it.setText(1, txt)
        it.setToolTip(0, tooltip)
        it.setToolTip(1, tooltip)
        it.setData(0, Qt.AccessibleTextRole, f"{TASKS_TR[i]}: {txt}")
        it.setData(1, Qt.UserRole + 1, status)
        col = QtGui.QColor(MUTED_COLOR if muted or status == "blocked" else "#1F2A38")
        it.setForeground(0, col)
        it.setForeground(1, QtGui.QColor("#1F7A3D" if mark == "done" else "#B4232A" if mark == "failed"
                                         else "#5B6470"))
        # children: kept as items, only texts / icons updated
        children = list(children)
        while it.childCount() > len(children):
            it.removeChild(it.child(it.childCount() - 1))
        for k, (text, tip) in enumerate(children):
            if k < it.childCount():
                ch = it.child(k)
            else:
                ch = QtWidgets.QTreeWidgetItem(["", ""])
                ch.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                it.addChild(ch)
            ch.setData(0, Qt.UserRole, (i, k))
            ch.setText(0, text)
            ch.setToolTip(0, tip)
            ch.setIcon(0, icons.combined(["none", TASK_ICONS[i]], self.sizes.icon))
            ch.setForeground(0, col)
            ch.setFirstColumnSpanned(True)  # an entry has no status of its own: its text may use the whole row
        if children and not it.isExpanded():
            it.setExpanded(True)

    def status_of(self, i):
        return self.item(i).data(1, Qt.UserRole + 1)
