"""Loading of very large meshes without freezing the window: the work runs in a QThread, a modal progress dialog
keeps the event loop (repaint, cancel button) alive. Small jobs are not routed through here at all."""
from PyQt5 import QtCore, QtWidgets


class LoadCancelled(Exception):
    """Raised inside the worker (from the progress callback) when the user pressed Cancel."""


class _Worker(QtCore.QThread):
    progress = QtCore.pyqtSignal(int, str)  # per mille, text

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn
        self.cancel = False
        self.result = None
        self.error = None

    def _cb(self, frac, text=""):
        if self.cancel:
            raise LoadCancelled("yükleme iptal edildi")
        self.progress.emit(int(max(0.0, min(1.0, frac)) * 1000), text)

    def run(self):
        try:
            self.result = self._fn(self._cb)
        except BaseException as e:  # noqa: BLE001 - handed to the GUI thread and re-raised there
            self.error = e


def run_with_progress(parent, title, fn, label=""):
    """fn(progress) runs in a worker thread (progress(fraction 0..1, text) may raise LoadCancelled); returns its
    result or re-raises its exception in the calling (GUI) thread. Input to the parent window is blocked meanwhile."""
    dlg = QtWidgets.QProgressDialog(label or title, "İptal", 0, 1000, parent)
    dlg.setWindowTitle(title)
    dlg.setWindowModality(QtCore.Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    w = _Worker(fn)
    loop = QtCore.QEventLoop()
    w.progress.connect(lambda v, t: (dlg.setValue(v), dlg.setLabelText(f"{label or title}: {t}" if t else (label or title))))
    w.finished.connect(loop.quit)

    def cancel():
        w.cancel = True
        dlg.setLabelText("İptal ediliyor...")
    dlg.canceled.connect(cancel)
    dlg.show()
    w.start()
    if not w.isFinished():
        loop.exec_()
    w.wait()
    dlg.close()
    dlg.deleteLater()
    if w.error is not None:
        raise w.error
    return w.result
