"""MiHAD penceresinin canlı yayını (Qt tarafı): 1 sn'de bir anlık görüntü alır, ``workbench.core.live_feed``'e verir.

Anlık görüntü kullanıcının arayüzde gördüğünü taşır: proje, kirli, meşgul / süren iş, sekme, seçim, açık iletişim
kutusu, sistemler, bağlar, hücre durumları ve ayarları, parametreler, tasarım noktaları, birim sistemi, son güncelleme.
Mesajlar paneline düşen her satır da yayına girer. ``MIHAD_GUI_CANLI=0`` dosya yazımını kapatır (pencere içi canlı
MCP'nin ``ui_watch`` aracı olayları yine bellekten okur).
"""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from workbench.core import live_feed

TICK_MS = 1000


def _enum(v):
    return getattr(v, "value", v)


def dialog_brief(w) -> dict | None:
    """Açık iletişim kutusunun kısa bilgisi (başlık, sınıf, objectName, metin)."""
    if w is None:
        return None
    out = {"baslik": w.windowTitle(), "sinif": type(w).__name__, "ad": w.objectName()}
    txt = getattr(w, "text", None)
    if callable(txt) and type(w).__name__ == "QMessageBox":
        out["metin"] = str(txt())[:500]
    return out


def active_dialog():
    """Açık modal iletişim kutusu (yoksa görünen üst düzey QDialog)."""
    from PySide6.QtWidgets import QDialog
    w = QApplication.activeModalWidget()
    if w is not None:
        return w
    for tl in QApplication.topLevelWidgets():
        if isinstance(tl, QDialog) and tl.isVisible() and tl.isModal():
            return tl
    return None


def snapshot(window, bridge=None) -> dict:
    """Pencerenin anlık görüntüsü (live_feed.publish girdisi)."""
    c = window.controller
    p = c.project
    path = getattr(p, "path", None)
    tabs = getattr(window, "tabs", None)
    sel = getattr(getattr(window, "props", None), "kind", "") or ""
    key = getattr(getattr(window, "props", None), "key", "") or ""
    systems = {}
    for s in list(p.systems.values()):
        systems[s.id] = {"baslik": s.title, "sablon": s.template_id, "hucreler": list(s.cells)}
    links = sorted(f"{l.src}->{l.dst}:{l.kind}" for l in list(p.links.values()))
    cells, settings = {}, {}
    for uid, cell in list(p.cells.items()):
        cells[uid] = {"durum": str(_enum(cell.state)), "tip": str(_enum(cell.type)),
                      **({"mesaj": cell.message} if cell.message else {})}
        settings[uid] = cell.settings or {}
    params = {pid: {"ad": par.name, "deger": par.value, "birim": getattr(par, "unit", ""),
                    "yon": getattr(par, "direction", "")} for pid, par in list(p.parameters.items())}
    dps = {dp.name: {"degerler": dict(dp.values), "durum": dp.state, "sakla": dp.retain}
           for dp in list(p.design_points)}
    ex = getattr(c.settings, "extra", {}) if c.settings is not None else {}
    lu = getattr(bridge, "last_update", None) if bridge is not None else None
    dlg = active_dialog()
    return {
        "pencere": window.windowTitle(), "pid": os.getpid(),
        "proje": str(path) if path else None, "proje_adi": path.name if path else "Adsız",
        "kirli": bool(c.dirty), "mesgul": bool(c.busy), "is": str(getattr(c, "_label", "") or "") if c.busy else "",
        "sekme": tabs.tabText(tabs.currentIndex()) if tabs is not None else None,
        "secim": {"tur": sel, "anahtar": key} if sel else None,
        "iletisim": dialog_brief(dlg),
        "sistemler": systems, "baglar": links, "hucreler": cells, "ayarlar": settings,
        "parametreler": params, "tasarim_noktalari": dps,
        "geri_al": {"var": bool(c.can_undo()), "ileri": bool(c.can_redo())},
        "birimler": (ex or {}).get("units", "si_mm") if isinstance(ex, dict) else None,
        "son_guncelleme": ({k: lu.get(k) for k in ("update_no", "label_tr", "running", "ok", "cancelled")}
                           if lu else None),
    }


class LiveWatcher(QObject):
    """Pencereye bağlı yayın: sinyallerde ve 1 sn'lik zamanlayıcıda ``LiveFeed.publish``."""

    def __init__(self, window, bridge=None, root=None, write: bool | None = None, tick_ms: int = TICK_MS):
        super().__init__(window)
        self.window = window
        self.bridge = bridge
        self.feed = live_feed.LiveFeed(root=root, write=live_feed.enabled() if write is None else write)
        c = window.controller
        c.logMessage.connect(self._on_log)
        c.busyChanged.connect(lambda *_: self.tick())
        c.projectReplaced.connect(self.tick)
        c.updateFinished.connect(lambda *_: QTimer.singleShot(0, self.tick))
        self.timer = QTimer(self)
        self.timer.setInterval(int(tick_ms))
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)
        self._stopped = False
        self.tick()

    def _on_log(self, level, text) -> None:
        self.feed.message(str(level), str(text))

    def tick(self) -> list:
        if self._stopped:
            return []
        try:
            return self.feed.publish(snapshot(self.window, self.bridge))
        except RuntimeError:          # pencere yok edilirken
            return []

    def mcp_event(self, tool: str, summary=None) -> None:
        """Bir canlı MCP aracının değişikliği (kullanıcı yayında ajanın ne yaptığını görür)."""
        self.feed.event("mcp", arac=tool, ozet=live_feed.short(summary))

    def stop(self) -> None:
        if self._stopped:
            return
        self.tick()
        self._stopped = True
        self.timer.stop()
        self.feed.close()
