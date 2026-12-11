"""Windows görev çubuğu kimliği (MiHAD paketi ortak yardımcısı; Qt bağlamasından bağımsız, yalnız ctypes).

Windows 11, açık AppUserModelID'li pencerelerde görev çubuğu ikonunu pencere ikonundan değil pencerenin özellik
deposundan (RelaunchIconResource) alır; bu yoksa pythonw.exe'nin Python ikonunu gösterir. Burada pencereye kimlik,
.ico yolu, yeniden başlatma komutu ve görünen ad yazılır; görev çubuğuna sabitlenen kısayol da bunlarla oluşur.

Kullanım:
    set_process_app_id("MiHAD.OSCAR")                       # QApplication'dan ÖNCE
    apply_to_window(win, "MiHAD.OSCAR", ico, "OSCAR", cmd)  # pencere oluşturulunca (show'dan önce/sonra)
"""
from __future__ import annotations

import os
import sys


def set_process_app_id(app_id: str) -> None:
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception as exc:  # noqa: BLE001 - ikon kozmetik; başlatmayı engellemesin
        print(f"[ikon] AppUserModelID atanamadı: {exc}")


def python_command(script: str, *args: str) -> str:
    """Görev çubuğundan yeniden başlatma komutu: konsolsuz Python + betik."""
    pyw = sys.executable
    if pyw.lower().endswith("python.exe"):
        cand = pyw[:-len("python.exe")] + "pythonw.exe"
        if os.path.isfile(cand):
            pyw = cand
    if getattr(sys, "frozen", False):          # PyInstaller exe: exe'nin kendisi
        return " ".join([f'"{sys.executable}"', *args])
    return " ".join([f'"{pyw}"', f'"{os.path.abspath(script)}"', *args])


def apply_to_window(widget, app_id: str, ico_path: str, display_name: str, command: str) -> None:
    """Özellikleri şimdi yazar ve pencere her gösterildiğinde / yerel tutamacı değiştiğinde yeniden yazar.
    Qt, pencereye OpenGL/VTK görünümü eklenince yerel pencereyi yeniden oluşturur (yeni HWND, özellikler yok);
    bu yüzden tek seferlik yazmak yetmez."""
    if not sys.platform.startswith("win"):
        return
    _write_props(widget, app_id, ico_path, display_name, command)
    _install_refresh(widget, (app_id, ico_path, display_name, command))


def _qt_core(widget):
    for base in type(widget).__mro__:
        root = base.__module__.split(".")[0]
        if root in ("PySide6", "PyQt5", "PyQt6", "PySide2"):
            import importlib
            return importlib.import_module(root + ".QtCore")
    return None


def _install_refresh(widget, args) -> None:
    if getattr(widget, "_mihad_taskbar_filter", None) is not None:
        widget._mihad_taskbar_filter.args = args
        return
    QtCore = _qt_core(widget)
    if QtCore is None:
        return
    E = QtCore.QEvent
    T = getattr(E, "Type", E)
    ev_types = tuple(getattr(T, n, None) or getattr(E, n) for n in ("WinIdChange", "Show"))

    class _Refresh(QtCore.QObject):
        def eventFilter(self, obj, ev):  # noqa: N802 (Qt adı)
            try:
                if ev.type() in ev_types:
                    _write_props(obj, *self.args)
            except Exception:  # noqa: BLE001
                pass
            return False

    f = _Refresh(widget)
    f.args = args
    widget.installEventFilter(f)
    widget._mihad_taskbar_filter = f


def _write_props(widget, app_id: str, ico_path: str, display_name: str, command: str) -> None:
    try:
        import ctypes
        from ctypes import POINTER, Structure, byref, c_ulong, c_ulonglong, c_ushort, c_void_p, c_wchar_p
        from ctypes import wintypes

        class GUID(Structure):
            _fields_ = [("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort),
                        ("Data4", ctypes.c_ubyte * 8)]

            def __init__(self, s):
                super().__init__()
                ctypes.oledll.ole32.CLSIDFromString(c_wchar_p(s), byref(self))

        class PROPERTYKEY(Structure):
            _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

        class PROPVARIANT(Structure):
            _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort),
                        ("pwszVal", c_wchar_p), ("pad", c_ulonglong)]

        VT_LPWSTR = 31
        fmt = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"            # PKEY_AppUserModel_*
        iid = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")      # IPropertyStore
        store = c_void_p()
        hwnd = wintypes.HWND(int(widget.winId()))
        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, POINTER(GUID), POINTER(c_void_p)]
        hr = shell32.SHGetPropertyStoreForWindow(hwnd, byref(iid), byref(store))
        if hr != 0 or not store:
            print(f"[ikon] SHGetPropertyStoreForWindow başarısız: hr={hr:#x}")
            return
        vtbl = ctypes.cast(ctypes.cast(store, POINTER(c_void_p))[0], POINTER(c_void_p))
        set_value = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(vtbl[6])
        commit = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p)(vtbl[7])
        release = ctypes.WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])
        try:
            for pid, val in ((2, command),                 # RelaunchCommand
                             (4, display_name),            # RelaunchDisplayNameResource
                             (3, f"{ico_path},0"),         # RelaunchIconResource
                             (5, app_id)):                 # ID
                key = PROPERTYKEY(GUID(fmt), pid)
                pv = PROPVARIANT(VT_LPWSTR, 0, 0, 0, val, 0)
                set_value(store, byref(key), byref(pv))
            commit(store)
        finally:
            release(store)
    except Exception as exc:  # noqa: BLE001
        print(f"[ikon] görev çubuğu kimliği atanamadı: {exc}")
