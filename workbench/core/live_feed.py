"""MiHAD Workbench penceresinin canlı yayını: kullanıcının arayüzde yaptığı her şey, olduğu anda (Qt'siz).

polyMesher'in canlı yayınıyla (bilesenler/polymesher/pmgui/live_feed.py, şema polyMesher.canli/1) aynı düzendedir.
Pencere ``workbench.ui.live_watch`` içinden 1 sn'lik zamanlayıcıyla ``publish(snapshot)`` çağırır; bu modül önceki
anlık görüntüyle karşılaştırıp olayları yazar.

Bir pencerenin klasörü ``<kök>/<pid>/``; kök ``MIHAD_CANLI_DIR`` ya da Windows'ta
``%LOCALAPPDATA%/MiHAD/Workbench/canli``, diğerlerinde ``~/.cache/MiHAD/Workbench/canli``:

  oturum.json   {sema: "MiHAD.canli/1", pid, basla, guncelle, kapandi, son_seq, klasor}
  durum.json    son anlık görüntü: pencere, proje, kirli, meşgul / süren iş, sekme, seçim, açık iletişim kutusu,
                sistemler, hücre durumları, hücre ayarları, parametreler, tasarım noktaları, birimler, ...
  olaylar.jsonl satır başına bir olay, ``seq`` 1'den artar: {seq, t, zaman, tur, ...};
                tur = oturum_basladi | proje | kaydedildi | sekme | secim | iletisim | sema | hucre_durumu | ayar
                | parametre | tasarim_noktasi | is_basladi | is_bitti | mesaj | hata | mcp | oturum_kapandi
  mesajlar.log  Mesajlar panelinin her satırı (eklenerek)

Okuyucular ``olaylar.jsonl``'ı son ``seq``'ten itibaren yoklar: Workbench MCP sunucusu (gui_sessions, gui_snapshot,
gui_watch), MiHAD canlı MCP'si (ui_watch, pencere içinden bellekteki olaylarla) ve komut satırı izleyicisi
``python -m workbench.core.live_feed --takip``. Kapatmak: ``MIHAD_GUI_CANLI=0``.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

SCHEMA = "MiHAD.canli/1"
EVENT_TYPES = ("oturum_basladi", "proje", "kaydedildi", "sekme", "secim", "iletisim", "sema", "hucre_durumu", "ayar",
               "parametre", "tasarim_noktasi", "is_basladi", "is_bitti", "mesaj", "hata", "mcp", "oturum_kapandi")
MAX_VALUE_CHARS = 400      # olayda bu kadardan uzun değer kesilir (durum.json'da tamamı vardır)
MAX_EVENT_LINES = 25       # bir 'mesaj' olayının taşıdığı satır (hepsi mesajlar.log'da)
MAX_EVENTS_FILE = 4 << 20  # olaylar.jsonl bu boyutun ötesinde döndürülür (olaylar.1.jsonl)
MEMORY_EVENTS = 2000       # pencere içi okuyucular (ui_watch) için bellekte tutulan son olaylar
PRUNE_DAYS = 7
IDLE_WRITE_SEC = 10.0      # değişiklik yokken durum.json / oturum.json en çok bu aralıkla yazılır


def default_root() -> Path:
    env = os.environ.get("MIHAD_CANLI_DIR", "").strip()
    if env:
        return Path(env)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return Path(base) / "MiHAD" / "Workbench" / "canli"
    return Path(os.path.expanduser("~")) / ".cache" / "MiHAD" / "Workbench" / "canli"


def enabled() -> bool:
    return os.environ.get("MIHAD_GUI_CANLI", "1").strip().lower() not in ("0", "off", "false", "no", "kapali",
                                                                        "hayir")


def _write_json(path: Path, obj: Any) -> None:
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: okuyucu dosyayı bir an açık tutuyor
            time.sleep(0.02)


def flatten(obj: Any, prefix: str = "") -> dict:
    """{'a': {'b': 1}, 'c': [1, 2]} -> {'a.b': 1, 'c': [1, 2]} (listeler yapraktır)."""
    out: dict = {}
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


def diff(old: Any, new: Any) -> list[tuple[str, Any, Any]]:
    """Farklı yaprakların [(yol, eski, yeni)] listesi (eklenen / silinen yapraklar da)."""
    a, b = flatten(old or {}), flatten(new or {})
    out = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k) or (k in a) != (k in b):
            out.append((k, a.get(k), b.get(k)))
    return out


def short(v: Any) -> Any:
    s = json.dumps(v, ensure_ascii=False, default=str)
    if len(s) <= MAX_VALUE_CHARS:
        return v
    return s[:MAX_VALUE_CHARS] + " ..."


class LiveFeed:
    """Bir pencerenin yayınını yazar. ``publish(snap)`` önceki anlık görüntüyle karşılaştırıp olayları ekler;
    ``message(level, text)`` Mesajlar satırlarını kuyruğa koyar (sonraki publish yazar); ``event`` doğrudan olay.

    ``write=False`` (ya da klasör yazılamazsa) olaylar yalnız bellekte tutulur: pencere içi ``ui_watch`` yine çalışır.
    """

    def __init__(self, root: Optional[os.PathLike] = None, pid: Optional[int] = None, clock=time.time,
                 write: bool = True):
        self.root = Path(root) if root else default_root()
        self.pid = int(pid or os.getpid())
        self.dir = self.root / str(self.pid)
        self.clock = clock
        self.seq = 0
        self.prev: Optional[dict] = None
        self.memory: list[dict] = []
        self.cond = threading.Condition()
        self._pending: list[str] = []
        self._pending_err: list[str] = []
        self.t0 = clock()
        self._last_write = 0.0
        self.ok = bool(write)
        if self.ok:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                self._prune()
                for n in ("olaylar.jsonl", "olaylar.1.jsonl", "mesajlar.log", "durum.json"):  # aynı pid boş başlar
                    try:
                        (self.dir / n).unlink()
                    except FileNotFoundError:
                        pass
                self._session(closed=False)
            except OSError:
                self.ok = False
        self.event("oturum_basladi", pid=self.pid, klasor=str(self.dir) if self.ok else None)

    # ------------------------------------------------------------------ dosyalar
    def _prune(self) -> None:
        lim = self.clock() - PRUNE_DAYS * 86400
        try:
            names = os.listdir(self.root)
        except OSError:
            return
        for n in names:
            d = self.root / n
            if n == str(self.pid) or not n.isdigit() or not d.is_dir():
                continue
            try:
                if d.stat().st_mtime < lim and (d / "oturum.json").stat().st_mtime < lim:
                    shutil.rmtree(d, ignore_errors=True)
            except OSError:
                pass

    def _session(self, closed: bool) -> None:
        if not self.ok:
            return
        try:
            _write_json(self.dir / "oturum.json",
                        {"sema": SCHEMA, "pid": self.pid, "basla": self.t0, "guncelle": self.clock(),
                         "kapandi": closed, "son_seq": self.seq, "klasor": str(self.dir)})
        except OSError:
            pass

    def event(self, kind: str, **data: Any) -> dict:
        with self.cond:
            self.seq += 1
            t = self.clock()
            ev = {"seq": self.seq, "t": round(t, 3), "zaman": time.strftime("%H:%M:%S", time.localtime(t)),
                  "tur": kind}
            ev.update(data)
            self.memory.append(ev)
            del self.memory[:-MEMORY_EVENTS]
            if self.ok:
                p = self.dir / "olaylar.jsonl"
                try:
                    if p.is_file() and p.stat().st_size > MAX_EVENTS_FILE:
                        os.replace(p, self.dir / "olaylar.1.jsonl")
                    with open(p, "a", encoding="utf-8") as f:
                        f.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
                except OSError:
                    pass
            self.cond.notify_all()
        return ev

    def message(self, level: str, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        for line in (str(text).splitlines() or [""]):
            row = f"{stamp} [{level}] {line}"
            self._pending.append(row)
            if level == "error":
                self._pending_err.append(line)

    def events_since(self, since_seq: int = 0, types: Optional[list[str]] = None,
                     max_events: int = 200) -> tuple[list[dict], int]:
        """Bellekteki olaylardan since_seq'ten sonrakiler ve görülen en büyük seq (pencere içi okuyucu)."""
        with self.cond:
            evs = [e for e in self.memory if e["seq"] > since_seq]
            last = max([since_seq] + [e["seq"] for e in evs])
        if types:
            evs = [e for e in evs if e.get("tur") in types]
        return evs[-max_events:], last

    # ------------------------------------------------------------------ anlık görüntü -> olaylar
    def publish(self, snap: dict) -> list[dict]:
        evs: list[dict] = []
        if self._pending:
            lines, self._pending = self._pending, []
            errs, self._pending_err = self._pending_err, []
            if self.ok:
                try:
                    with open(self.dir / "mesajlar.log", "a", encoding="utf-8") as f:
                        f.write("\n".join(lines) + "\n")
                except OSError:
                    pass
            evs.append(self.event("mesaj", satir=len(lines), son=lines[-MAX_EVENT_LINES:]))
            if errs:
                evs.append(self.event("hata", metin=errs[-1], adet=len(errs)))
        p = self.prev
        if p is not None:
            evs.extend(self._compare(p, snap))
        same = p is not None and p == snap and not evs
        self.prev = snap
        now = self.clock()
        if same and now - self._last_write < IDLE_WRITE_SEC:
            return evs                      # değişiklik yok: diske yazma (oturum.json'u IDLE_WRITE_SEC'te bir tazele)
        self._last_write = now
        if self.ok:
            try:
                _write_json(self.dir / "durum.json", dict(snap, sema=SCHEMA, seq=self.seq, guncelle=self.clock()))
            except OSError:
                pass
            self._session(closed=False)
        return evs

    def _compare(self, p: dict, s: dict) -> list[dict]:
        evs: list[dict] = []
        ev = self.event
        if s.get("proje") != p.get("proje"):
            evs.append(ev("proje", eski=p.get("proje"), yeni=s.get("proje")))
        elif p.get("kirli") and not s.get("kirli"):
            evs.append(ev("kaydedildi", proje=s.get("proje")))
        if s.get("sekme") != p.get("sekme"):
            evs.append(ev("sekme", eski=p.get("sekme"), yeni=s.get("sekme")))
        if s.get("secim") != p.get("secim"):
            evs.append(ev("secim", eski=p.get("secim"), yeni=s.get("secim")))
        if s.get("iletisim") != p.get("iletisim"):
            evs.append(ev("iletisim", eski=p.get("iletisim"), yeni=s.get("iletisim")))
        sema0 = {k: p.get(k) for k in ("sistemler", "baglar")}
        sema1 = {k: s.get(k) for k in ("sistemler", "baglar")}
        if sema0 != sema1:
            ch = diff(sema0, sema1)
            evs.append(ev("sema", degisen=[{"yol": k, "eski": short(a), "yeni": short(b)} for k, a, b in ch[:60]],
                          adet=len(ch)))
        h0, h1 = p.get("hucreler") or {}, s.get("hucreler") or {}
        ch_state = {u: [(h0.get(u) or {}).get("durum"), v.get("durum")] for u, v in h1.items()
                    if (h0.get(u) or {}).get("durum") != v.get("durum") and u in h0}
        if ch_state:
            msgs = {u: (h1.get(u) or {}).get("mesaj") for u in ch_state if (h1.get(u) or {}).get("mesaj")}
            evs.append(ev("hucre_durumu", degisen=ch_state, **({"mesajlar": msgs} if msgs else {})))
        ch = diff(p.get("ayarlar"), s.get("ayarlar"))
        if ch:
            evs.append(ev("ayar", degisen=[{"yol": k, "eski": short(a), "yeni": short(b)} for k, a, b in ch[:60]],
                          adet=len(ch), secim=s.get("secim")))
        ch = diff({"p": p.get("parametreler")}, {"p": s.get("parametreler")})
        if ch:
            evs.append(ev("parametre", degisen=[{"yol": k[2:], "eski": short(a), "yeni": short(b)}
                                                 for k, a, b in ch[:60]], adet=len(ch)))
        ch = diff({"d": p.get("tasarim_noktalari")}, {"d": s.get("tasarim_noktalari")})
        if ch:
            evs.append(ev("tasarim_noktasi", degisen=[{"yol": k[2:], "eski": short(a), "yeni": short(b)}
                                                       for k, a, b in ch[:60]], adet=len(ch)))
        if s.get("mesgul") and not p.get("mesgul"):
            evs.append(ev("is_basladi", is_=s.get("is")))
        if p.get("mesgul") and not s.get("mesgul"):
            evs.append(ev("is_bitti", is_=p.get("is"), ok=(s.get("son_guncelleme") or {}).get("ok"),
                          son_guncelleme=s.get("son_guncelleme")))
        return evs

    def close(self) -> None:
        self.event("oturum_kapandi", pid=self.pid)
        self._session(closed=True)


# ============================================================================================ okuyucu (Qt'siz)
def _pid_alive(pid: int) -> bool:
    try:
        from workbench.core.remote_channel import pid_alive
        return bool(pid_alive(int(pid)))
    except Exception:  # noqa: BLE001
        if os.name == "nt":
            return True
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False


def _read_json(p: Path) -> Optional[dict]:
    for _ in range(3):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (ValueError, OSError):
            time.sleep(0.05)
    return None


def sessions(root: Optional[Path] = None, include_closed: bool = False) -> list[dict]:
    """Yayın klasörleri (en son güncellenen önce). Kapanmış ya da ölü süreçler include_closed ile."""
    r = Path(root) if root else default_root()
    out = []
    try:
        names = sorted(os.listdir(r))
    except OSError:
        return out
    for n in names:
        d = r / n
        if not n.isdigit() or not d.is_dir():
            continue
        o = _read_json(d / "oturum.json")
        if not o:
            continue
        alive = not o.get("kapandi") and _pid_alive(int(o.get("pid", n)))
        if not alive and not include_closed:
            continue
        s = _read_json(d / "durum.json") or {}
        out.append({"pid": int(o.get("pid", n)), "canli": alive, "klasor": str(d), "son_seq": o.get("son_seq"),
                    "guncelle": o.get("guncelle"), "basla": o.get("basla"), "proje": s.get("proje"),
                    "kirli": s.get("kirli"), "mesgul": s.get("mesgul"), "is": s.get("is"),
                    "pencere": s.get("pencere"), "sekme": s.get("sekme")})
    out.sort(key=lambda x: -(x.get("guncelle") or 0))
    return out


def pick(pid: Optional[int], root: Optional[Path] = None) -> dict:
    ss = sessions(root, include_closed=pid is not None)
    if pid is not None:
        for s in ss:
            if s["pid"] == int(pid):
                return s
        raise LookupError(f"pid {pid} için MiHAD canlı yayını yok")
    if not ss:
        raise LookupError("Açık MiHAD penceresi yok (ya da canlı yayın kapalı: MIHAD_GUI_CANLI=0). MiHAD'i açın ya da "
                          "open_workbench çağırın.")
    return ss[0]


def read_events(folder: Path, since_seq: int = 0, types: Optional[list[str]] = None,
                max_events: int = 200) -> tuple[list[dict], int]:
    """since_seq'ten sonraki olaylar (artan) ve görülen en büyük seq."""
    evs: list[dict] = []
    last = since_seq
    for name in ("olaylar.1.jsonl", "olaylar.jsonl"):
        p = Path(folder) / name
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for ln in f:
                    try:
                        e = json.loads(ln)
                    except ValueError:
                        continue  # yarım satır: sonraki okumada
                    s = int(e.get("seq", 0))
                    if s <= since_seq:
                        continue
                    last = max(last, s)
                    if types and e.get("tur") not in types:
                        continue
                    evs.append(e)
        except FileNotFoundError:
            continue
    evs.sort(key=lambda e: e["seq"])
    return evs[-max_events:], last


def wait_events(folder: Path, since_seq: int, wait_sec: float, types: Optional[list[str]] = None,
                max_events: int = 200, poll: float = 0.5) -> tuple[list[dict], int]:
    end = time.monotonic() + max(0.0, wait_sec)
    while True:
        evs, last = read_events(folder, since_seq, types, max_events)
        if evs or time.monotonic() >= end:
            return evs, last
        time.sleep(poll)


def snapshot(folder: Path) -> dict:
    s = _read_json(Path(folder) / "durum.json")
    if s is None:
        raise LookupError(f"durum.json yok: {folder}")
    return s


def messages_tail(folder: Path, lines: int = 80) -> list[str]:
    p = Path(folder) / "mesajlar.log"
    try:
        with open(p, "rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - 256 * 1024))
            data = f.read().decode("utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    return data[-lines:] if lines else []


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def describe(e: dict) -> str:
    """Bir olayın tek satırlık Türkçe metni (komut satırı takibi ve özetler)."""
    t, k, n = e.get("zaman", ""), e.get("tur"), e.get("seq")
    if k in ("ayar", "sema", "parametre", "tasarim_noktasi"):
        ch = e.get("degisen") or []
        parts = [f"{c['yol']}: {_j(c.get('eski'))} -> {_j(c.get('yeni'))}" for c in ch[:6]]
        more = f" (+{e.get('adet', len(ch)) - 6})" if e.get("adet", len(ch)) > 6 else ""
        return f"{t} #{n} {k} " + "; ".join(parts) + more
    if k == "hucre_durumu":
        return f"{t} #{n} hücre durumu " + ", ".join(f"{u}: {a}->{b}" for u, (a, b) in (e.get("degisen") or {}).items())
    if k in ("sekme", "secim", "iletisim", "proje"):
        return f"{t} #{n} {k} {_j(e.get('eski'))} -> {_j(e.get('yeni'))}"
    if k == "is_basladi":
        return f"{t} #{n} iş başladı {e.get('is_') or ''}"
    if k == "is_bitti":
        return f"{t} #{n} iş bitti ok={e.get('ok')} {e.get('is_') or ''}"
    if k == "mesaj":
        son = e.get("son") or []
        return f"{t} #{n} mesaj +{e.get('satir')} satır" + (": " + " | ".join(son[-3:]) if son else "")
    if k == "hata":
        return f"{t} #{n} HATA {e.get('metin')}"
    if k == "mcp":
        return f"{t} #{n} MCP {e.get('arac')} {_j(e.get('ozet') or '')[:200]}"
    rest = {a: b for a, b in e.items() if a not in ("seq", "t", "zaman", "tur")}
    return f"{t} #{n} {k} {_j(rest)[:300]}"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m workbench.core.live_feed", description="MiHAD canlı olay izleyici")
    ap.add_argument("--kok", default=None, help="yayın kökü (varsayılan: MIHAD_CANLI_DIR ya da kullanıcı klasörü)")
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--seq", type=int, default=0, help="bu seq'ten sonrasını yaz")
    ap.add_argument("--takip", action="store_true", help="yeni olayları beklemeyi sürdür")
    ap.add_argument("--json", action="store_true", help="olayları ham JSON satırı olarak yaz")
    ap.add_argument("--tur", action="append", default=None, choices=EVENT_TYPES)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    root = Path(a.kok) if a.kok else None
    if not a.takip and a.pid is None:
        ss = sessions(root)
        if not ss:
            print(f"Açık MiHAD penceresi yok (kök: {root or default_root()}).")
            return 1
        for s in ss:
            print(f"pid {s['pid']}  proje={s.get('proje')}  meşgul={s.get('mesgul')}  sekme={s.get('sekme')}  "
                  f"son_seq={s.get('son_seq')}")
        return 0
    try:
        s = pick(a.pid, root)
    except LookupError as exc:
        print(str(exc))
        return 1
    folder, seq = Path(s["klasor"]), a.seq
    print(f"# MiHAD penceresi pid {s['pid']} izleniyor ({folder})")
    while True:
        evs, seq = wait_events(folder, seq, 30.0 if a.takip else 0.0, a.tur)
        for e in evs:
            print(json.dumps(e, ensure_ascii=False) if a.json else describe(e))
            if e.get("tur") == "oturum_kapandi" and a.takip:
                return 0
        if not a.takip:
            return 0
        if not evs and not _pid_alive(int(s["pid"])):
            print("# pencere kapandı")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
