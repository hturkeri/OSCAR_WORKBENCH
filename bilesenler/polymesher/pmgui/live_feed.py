"""Live feed of the polyMesher GUI for AI tools (Claude Code through the polymesher MCP, or any reader): what the user
changes in the GUI, as it happens.  No Qt here (unit-testable); MainWindow calls ``publish`` from a 1 s timer.

Folder of one GUI process: ``<root>/<pid>/`` where ``root`` is ``PM_CANLI_DIR`` or, by default,
``%LOCALAPPDATA%/MiHAD/polyMesher/canli`` (Windows) / ``~/.cache/polyMesher/canli`` (elsewhere):

  oturum.json   {sema: "polyMesher.canli/1", pid, basla, guncelle, kapandi, son_seq, klasor}
  durum.json    the latest snapshot: task, task status, busy / running job, project, geometry, the project settings
                (zones, sizing, layers, volume, ...), the cfg the next volume run would write, last error, ...
  olaylar.jsonl one event per line, ``seq`` increasing from 1:
                {seq, t, zaman, tur, ...}; tur = oturum_basladi | ayar | gorev | gorev_durumu | is_basladi | is_bitti
                | proje | geometri | secim | konsol | hata | oturum_kapandi
  konsol.log    every console line of the GUI (backend output included), appended

Readers poll ``olaylar.jsonl`` from their last ``seq`` (mcp_servers/polymesher: gui_watch, gui_snapshot; the command
line follower ``python -m polymesher_mcp.canli``).  Switch off with ``PM_GUI_CANLI=0``.
"""
import json
import os
import shutil
import time

SCHEMA = "polyMesher.canli/1"
MAX_VALUE_CHARS = 400      # a changed value longer than this is cut in the event (durum.json has it whole)
MAX_EVENT_LINES = 25       # console lines carried by one 'konsol' event (all of them are in konsol.log)
MAX_EVENTS_FILE = 4 << 20  # olaylar.jsonl is rotated (olaylar.1.jsonl) beyond this size
PRUNE_DAYS = 7


def default_root():
    env = os.environ.get("PM_CANLI_DIR", "").strip()
    if env:
        return env
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, "MiHAD", "polyMesher", "canli")
    return os.path.join(os.path.expanduser("~"), ".cache", "polyMesher", "canli")


def enabled():
    return os.environ.get("PM_GUI_CANLI", "1").strip().lower() not in ("0", "off", "false", "no", "kapali", "hayir")


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: a reader has the file open for a moment
            time.sleep(0.02)


def flatten(obj, prefix=""):
    """{'a': {'b': 1}, 'c': [1, 2]} -> {'a.b': 1, 'c': [1, 2]} (lists are leaves)."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and v:
                out.update(flatten(v, p))
            else:
                out[p] = v
    else:
        out[prefix] = obj
    return out


def _short(v):
    s = json.dumps(v, ensure_ascii=False, default=str)
    if len(s) <= MAX_VALUE_CHARS:
        return v
    return s[:MAX_VALUE_CHARS] + " ..."


def diff_settings(old, new):
    """[(path, old, new)] of the leaves that differ (added / removed leaves too)."""
    a, b = flatten(old or {}), flatten(new or {})
    out = []
    for k in sorted(set(a) | set(b)):
        if a.get(k, None) != b.get(k, None) or (k in a) != (k in b):
            out.append((k, a.get(k), b.get(k)))
    return out


class LiveFeed:
    """Writes the feed of one GUI process.  ``publish(snapshot)`` compares with the previous snapshot and appends the
    events; ``console(text)`` queues console lines (flushed by the next publish)."""

    def __init__(self, root=None, pid=None, clock=time.time):
        self.root = root or default_root()
        self.pid = int(pid or os.getpid())
        self.dir = os.path.join(self.root, str(self.pid))
        self.clock = clock
        self.seq = 0
        self.prev = None
        self._pending = []
        self.ok = True
        self.t0 = clock()
        try:
            os.makedirs(self.dir, exist_ok=True)
            self._prune()
            for n in ("olaylar.jsonl", "olaylar.1.jsonl", "konsol.log", "durum.json"):  # a reused pid starts empty
                try:
                    os.remove(os.path.join(self.dir, n))
                except FileNotFoundError:
                    pass
            self._session(closed=False)
            self.event("oturum_basladi", pid=self.pid, klasor=self.dir)
        except OSError:
            self.ok = False

    # ------------------------------------------------------------------ files
    def _prune(self):
        """Folders of GUI sessions not touched for PRUNE_DAYS days."""
        lim = self.clock() - PRUNE_DAYS * 86400
        try:
            names = os.listdir(self.root)
        except OSError:
            return
        for n in names:
            d = os.path.join(self.root, n)
            if n == str(self.pid) or not n.isdigit() or not os.path.isdir(d):
                continue
            try:
                if os.path.getmtime(d) < lim and os.path.getmtime(os.path.join(d, "oturum.json")) < lim:
                    shutil.rmtree(d, ignore_errors=True)
            except OSError:
                pass

    def _session(self, closed):
        _write_json(os.path.join(self.dir, "oturum.json"),
                    {"sema": SCHEMA, "pid": self.pid, "basla": self.t0, "guncelle": self.clock(), "kapandi": closed,
                     "son_seq": self.seq, "klasor": self.dir})

    def event(self, kind, **data):
        if not self.ok:
            return None
        self.seq += 1
        t = self.clock()
        ev = {"seq": self.seq, "t": round(t, 3), "zaman": time.strftime("%H:%M:%S", time.localtime(t)), "tur": kind}
        ev.update(data)
        p = os.path.join(self.dir, "olaylar.jsonl")
        try:
            if os.path.isfile(p) and os.path.getsize(p) > MAX_EVENTS_FILE:
                os.replace(p, os.path.join(self.dir, "olaylar.1.jsonl"))
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass
        return ev

    def console(self, text):
        if self.ok and text:
            self._pending.extend(str(text).splitlines() or [""])

    # ------------------------------------------------------------------ snapshot -> events
    def publish(self, snap):
        """snap: dict from MainWindow._live_snapshot() (keys below are compared; others only go to durum.json)."""
        if not self.ok:
            return []
        evs = []
        if self._pending:
            lines, self._pending = self._pending, []
            try:
                with open(os.path.join(self.dir, "konsol.log"), "a", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
            except OSError:
                pass
            errs = [l for l in lines if l.startswith(("HATA", "error", "UYARI")) or "RESULT:" in l or "[STAGE]" in l and " fail " in l]
            evs.append(self.event("konsol", satir=len(lines), son=lines[-MAX_EVENT_LINES:], onemli=errs[-MAX_EVENT_LINES:]))
        p = self.prev or {}
        if self.prev is None:
            pass  # the first snapshot is the baseline (in durum.json); events start with the changes after it
        else:
            if snap.get("proje") != p.get("proje"):
                evs.append(self.event("proje", eski=p.get("proje"), yeni=snap.get("proje")))
            if snap.get("geometri") != p.get("geometri") or snap.get("yuz_sayisi") != p.get("yuz_sayisi"):
                evs.append(self.event("geometri", yol=snap.get("geometri"), yuz_sayisi=snap.get("yuz_sayisi"),
                                      hacim_sayisi=snap.get("hacim_sayisi")))
            if snap.get("gorev") != p.get("gorev"):
                evs.append(self.event("gorev", eski=p.get("gorev"), yeni=snap.get("gorev")))
            st0, st1 = p.get("gorev_durumu") or {}, snap.get("gorev_durumu") or {}
            ch = {k: [st0.get(k), v] for k, v in st1.items() if st0.get(k) != v}
            if ch:
                evs.append(self.event("gorev_durumu", degisen=ch))
            ch = diff_settings(p.get("ayarlar"), snap.get("ayarlar"))
            if ch:
                evs.append(self.event("ayar", degisen=[{"yol": k, "eski": _short(a), "yeni": _short(b)} for k, a, b in ch[:60]],
                                      adet=len(ch), gorev=snap.get("gorev")))
            if snap.get("secim") != p.get("secim"):
                evs.append(self.event("secim", yuzler=(snap.get("secim") or [])[:200]))
            if snap.get("mesgul") and not p.get("mesgul"):
                evs.append(self.event("is_basladi", is_=snap.get("is"), cfg=snap.get("cfg_onizleme_yol")))
            if p.get("mesgul") and not snap.get("mesgul"):
                evs.append(self.event("is_bitti", is_=p.get("is"), sonuc=snap.get("son_sonuc"), ok=snap.get("son_ok"),
                                      debug_raporu=snap.get("debug_raporu"), hata=snap.get("son_hata")))
            if snap.get("son_hata") and snap.get("son_hata") != p.get("son_hata"):
                evs.append(self.event("hata", metin=snap.get("son_hata")))
        self.prev = snap
        try:
            _write_json(os.path.join(self.dir, "durum.json"),
                        dict(snap, sema=SCHEMA, pid=self.pid, seq=self.seq, guncelle=round(self.clock(), 3)))
            self._session(closed=False)
        except OSError:
            pass
        return [e for e in evs if e]

    def close(self):
        if not self.ok:
            return
        self.event("oturum_kapandi")
        try:
            self._session(closed=True)
        except OSError:
            pass
        self.ok = False
