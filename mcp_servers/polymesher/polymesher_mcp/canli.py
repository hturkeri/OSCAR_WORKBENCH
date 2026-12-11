"""polyMesher arayüzünün canlı yayınını okur (yazan: bilesenler/polymesher/pmgui/live_feed.py).

Her açık arayüz (MCP ile ya da elle açılmış) ``<kök>/<pid>/`` altına yazar: oturum.json, durum.json, olaylar.jsonl,
konsol.log.  Kök: ``PM_CANLI_DIR`` ya da Windows'ta ``%LOCALAPPDATA%/MiHAD/polyMesher/canli``, diğerlerinde
``~/.cache/polyMesher/canli`` (live_feed.default_root ile aynı kural).

Komut satırı (Claude Code'da arka planda izlemek için; her olay bir satır):
    python -m polymesher_mcp.canli            # canlı arayüzleri listeler
    python -m polymesher_mcp.canli --takip    # en yeni arayüzün olaylarını yazar, yenilerini bekler (Ctrl+C)
    python -m polymesher_mcp.canli --takip --pid 1234 --seq 40
Yalnız standart kütüphane.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional

SCHEMA = "polyMesher.canli/1"
EVENT_TYPES = ("oturum_basladi", "ayar", "gorev", "gorev_durumu", "is_basladi", "is_bitti", "proje", "geometri",
               "secim", "konsol", "hata", "oturum_kapandi")


def default_root() -> Path:
    env = os.environ.get("PM_CANLI_DIR", "").strip()
    if env:
        return Path(env)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return Path(base) / "MiHAD" / "polyMesher" / "canli"
    return Path(os.path.expanduser("~")) / ".cache" / "polyMesher" / "canli"


def _pid_alive(pid: int) -> bool:
    try:
        from . import procutil
        return bool(procutil.pid_alive(pid))
    except Exception:  # noqa: BLE001  (komut satırında paket dışı)
        if os.name == "nt":
            return True
        try:
            os.kill(pid, 0)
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
    root = Path(root or default_root())
    out = []
    try:
        names = os.listdir(root)
    except OSError:
        return []
    for n in names:
        if not n.isdigit():
            continue
        d = root / n
        o = _read_json(d / "oturum.json")
        if not o or o.get("sema") != SCHEMA:
            continue
        alive = not o.get("kapandi") and _pid_alive(int(o.get("pid", n)))
        if not alive and not include_closed:
            continue
        s = _read_json(d / "durum.json") or {}
        out.append({"pid": int(o.get("pid", n)), "canli": alive, "klasor": str(d), "son_seq": o.get("son_seq"),
                    "guncelle": o.get("guncelle"), "basla": o.get("basla"), "proje": s.get("proje"),
                    "geometri": s.get("geometri"), "gorev": s.get("gorev"), "mesgul": s.get("mesgul"),
                    "pencere": s.get("pencere")})
    out.sort(key=lambda x: -(x.get("guncelle") or 0))
    return out


def pick(pid: Optional[int], root: Optional[Path] = None) -> dict:
    ss = sessions(root, include_closed=pid is not None)
    if pid is not None:
        for s in ss:
            if s["pid"] == int(pid):
                return s
        raise LookupError(f"pid {pid} için canlı arayüz yayını yok")
    if not ss:
        raise LookupError("Açık polyMesher arayüzü yok (ya da canlı yayın kapalı: PM_GUI_CANLI=0). Arayüzü açın ya da open_gui çağırın.")
    return ss[0]


def read_events(folder: Path, since_seq: int = 0, types: Optional[list[str]] = None, max_events: int = 200) -> tuple[list[dict], int]:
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
    if len(evs) > max_events:
        evs = evs[-max_events:]
    return evs, last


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


def console_tail(folder: Path, lines: int = 80) -> list[str]:
    p = Path(folder) / "konsol.log"
    try:
        with open(p, "rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - 256 * 1024))
            data = f.read().decode("utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    return data[-lines:]


def describe(e: dict) -> str:
    """Bir olayın tek satırlık Türkçe metni (komut satırı takibi ve özetler)."""
    t, k = e.get("zaman", ""), e.get("tur")
    if k == "ayar":
        ch = e.get("degisen") or []
        parts = [f"{c['yol']}: {json.dumps(c.get('eski'), ensure_ascii=False)} -> {json.dumps(c.get('yeni'), ensure_ascii=False)}" for c in ch[:6]]
        more = f" (+{e.get('adet', len(ch)) - 6})" if e.get("adet", len(ch)) > 6 else ""
        return f"{t} #{e['seq']} ayar [{e.get('gorev')}] " + "; ".join(parts) + more
    if k == "gorev":
        return f"{t} #{e['seq']} görev {e.get('eski')} -> {e.get('yeni')}"
    if k == "gorev_durumu":
        return f"{t} #{e['seq']} görev durumu " + ", ".join(f"{a}: {b[0]}->{b[1]}" for a, b in (e.get("degisen") or {}).items())
    if k == "is_basladi":
        return f"{t} #{e['seq']} iş başladı {json.dumps(e.get('is_'), ensure_ascii=False)}"
    if k == "is_bitti":
        dbg = (e.get("debug_raporu") or {}).get("json")
        return f"{t} #{e['seq']} iş bitti ok={e.get('ok')} {e.get('sonuc') or ''}" + (f" debug={dbg}" if dbg else "")
    if k == "konsol":
        imp = e.get("onemli") or []
        return f"{t} #{e['seq']} konsol +{e.get('satir')} satır" + (": " + " | ".join(imp[-3:]) if imp else "")
    if k == "hata":
        return f"{t} #{e['seq']} HATA {e.get('metin')}"
    if k == "secim":
        return f"{t} #{e['seq']} seçim {e.get('yuzler')}"
    rest = {a: b for a, b in e.items() if a not in ("seq", "t", "zaman", "tur")}
    return f"{t} #{e['seq']} {k} {json.dumps(rest, ensure_ascii=False)[:300]}"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m polymesher_mcp.canli", description="polyMesher arayüzü canlı olay izleyici")
    ap.add_argument("--kok", default=None, help="yayın kökü (varsayılan: PM_CANLI_DIR ya da kullanıcı klasörü)")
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
            print(f"Açık polyMesher arayüzü yok (kök: {root or default_root()}).")
            return 1
        for s in ss:
            print(f"pid {s['pid']}  görev={s.get('gorev')}  meşgul={s.get('mesgul')}  proje={s.get('proje')}  son_seq={s.get('son_seq')}")
        return 0
    try:
        s = pick(a.pid, root)
    except LookupError as exc:
        print(str(exc))
        return 1
    folder, seq = Path(s["klasor"]), a.seq
    print(f"# polyMesher arayüzü pid {s['pid']} izleniyor ({folder})")
    while True:
        evs, seq = wait_events(folder, seq, 30.0 if a.takip else 0.0, a.tur)
        for e in evs:
            print(json.dumps(e, ensure_ascii=False) if a.json else describe(e))
            if e.get("tur") == "oturum_kapandi" and a.takip:
                return 0
        if not a.takip:
            return 0
        if not evs and not _pid_alive(int(s["pid"])):
            print("# arayüz kapandı")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
