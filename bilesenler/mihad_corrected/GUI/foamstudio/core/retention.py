"""Yalnız en yeni sonuç zamanlarını saklar (Calculation Activities > Retain Only the Most Recent Files).

Çözücünün `purgeWrite` ayarı tek başına yetmez:
  - yalnız kendi koşusunda yazdığı zamanları siler; durdurulup sürdürülen bir vakada her koşudan N zaman daha kalır;
  - v2106 Time::writeObject, kayıtlı nesnelerden biri yazmada false dönerse silme adımını hiç çalıştırmaz. Sprey
    bulutu (0 baytlık <zaman>/sprayCloud) her yazmada false döndürür: spreyli koşuda purgeWrite hiçbir şey silmez.
Bu modül kök dizindeki ve processor* klasörlerindeki eski zamanları koşu sürerken (Watcher) ve temiz bitince siler.

Silinmeyenler:
  - 0 zamanı ve en yeni N *eksiksiz* zaman (yarım yazılmış bir zaman sayıya girmez; restart, Patch ve önceki sonuçtan
    başlatma hep en yeni eksiksiz zamanı kullanır);
  - bu kural vakada ilk kez uygulanmadan önce var olan ya da "keep all" ile yazılmış zamanlar (LEDGER).
"""
from __future__ import annotations

import json
import math
import re
import shutil
import threading
import time
from pathlib import Path

from . import debugmode

LEDGER = "sonuc_saklama.json"       # {"korunan": ["0.01", ...]}
TRASH = ".silinecek"                # silmeden önce yeniden adlandırılır: yarım silinmiş zaman dizini kalmaz
SETTLE = 20.0                       # sn: koşu sürerken bu kadar süredir değişmeyen zaman "yazılmış" sayılır
SPRAY_HISTORY = "uniform/lagrangian/sprayCloud/sprayCloudOutputProperties"


def keep_count(run) -> int:
    """controlDict purgeWrite ile aynı sayı (debug ara sonuç halkası açıksa onunki); 0 = hepsini sakla."""
    snap = debugmode.snapshot_controls(getattr(run, "debug_level", "off"), getattr(run, "debug_snapshot_every", 0),
                                       getattr(run, "debug_snapshot_keep", 3))
    return int(snap["purgeWrite"] if snap else run.retain_files)


def _times(folder: Path) -> dict[float, Path]:
    out = {}
    for d in folder.iterdir():
        try:
            t = float(d.name)
        except ValueError:
            continue
        if math.isfinite(t) and t > 0 and d.is_dir():
            out[t] = d
    return out


def _processors(case: Path) -> list[Path]:
    return [p for p in case.glob("processor*") if p.is_dir() and re.fullmatch(r"processor\d+", p.name)]


def _written(path: Path) -> bool:
    return any(p.is_file() and p.stat().st_size > 0 for p in (path, path.with_name(path.name + ".gz")))


def _read(case: Path) -> set[float] | None:
    """Korunan zamanlar; dosya yoksa None. Bozuk dosya OSError/ValueError verir (o zaman hiçbir şey silinmez)."""
    path = case / LEDGER
    if not path.is_file():
        return None
    return {float(t) for t in json.loads(path.read_text(encoding="utf-8"))["korunan"]}


def _write(case: Path, times) -> None:
    (case / LEDGER).write_text(json.dumps({"korunan": [f"{t:.12g}" for t in sorted(times)]}), encoding="utf-8")


def _all_times(case: Path) -> set[float]:
    return {float(f"{t:.12g}") for folder in (case, *_processors(case)) for t in _times(folder)}


def begin(writer) -> None:
    """Koşudan hemen önce: kuraldan önceki zamanları korunan olarak kaydeder."""
    case = Path(writer.case)
    present = _all_times(case)
    old = _read(case)
    # Reset / Initialize sonrası aynı adla yeniden yazılacak zamanlar korunan kalmasın.
    _write(case, present if old is None else old & present)


def _required(writer) -> list[str]:
    # Ydefault.carrier yalnız 0 zamanında bulunan bir şablondur.
    # Çok bölgeli (CHT) vakada alanlar <zaman>/<bölge> altındadır; laminer FGM alphat yazmaz.
    skip = {"Ydefault.carrier"}
    if writer.multi_region and writer.fgm and writer.m.models.viscous.model == "laminar":
        skip.add("alphat")
    return [f"{w.region}/{f}" if w.region else f for w in (writer.region_writers() or [writer])
            for f in w.field_names() if f not in skip]


def _history(writer) -> str:
    """Enjeksiyon geçmişinin zaman klasöründeki yolu; spreysiz vakada boş."""
    if not writer.spray:
        return ""
    regions = writer.m.mesh_regions
    return f"{regions[0].region}/{SPRAY_HISTORY}" if regions else SPRAY_HISTORY


def prune(writer) -> list[str]:
    """Temiz biten koşudan sonra: en yeni N eksiksiz zaman dışındakileri siler, silinen zaman adlarını döndürür."""
    case, keep = Path(writer.case), keep_count(writer.m.run)
    if keep <= 0:                       # "keep all" ile yazılanlar sonraki koşularda da silinmez
        if _read(case) is not None:
            _write(case, _all_times(case))
        return []
    return _prune(case, keep, _required(writer), _history(writer))


def _prune(case: Path, keep: int, required: list[str], spray: str, settle: float = 0.0) -> list[str]:
    protected = _read(case)
    if protected is None:
        return []
    processors = _processors(case)
    now = time.time()

    def complete(d: Path, history: str) -> bool:
        if not all(_written(d / f) for f in required) or (history and not _written(d / history)):
            return False
        return not settle or now - max(p.stat().st_mtime for p in (*d.iterdir(), *d.glob("*/*"))) >= settle

    removed: set[str] = set()
    for group in ([case], processors):
        if not group:
            continue
        history = spray if group is processors or not processors else ""
        listed = [_times(folder) for folder in group]
        common = set.intersection(*({t for t, d in times.items() if complete(d, history)} for times in listed))
        if len(common) < keep:
            continue
        oldest_kept = sorted(common)[-keep]
        for times in listed:
            for t, d in times.items():
                if t >= oldest_kept or float(f"{t:.12g}") in protected:
                    continue
                try:
                    d.rename(d.with_name(d.name + TRASH))
                except OSError:         # Windows: dosya açık; sonraki koşunun sonunda yeniden denenir
                    continue
                removed.add(d.name)
    for folder in (case, *processors):
        for d in folder.glob("*" + TRASH):
            shutil.rmtree(d, ignore_errors=True)
    return sorted(removed, key=float)


class Watcher:
    """Koşu sürerken eski zamanları arka planda siler (`with Watcher(writer):` ya da start / stop).

    Ayarlar başlangıçta kopyalanır: arayüzde koşu sırasında yapılan değişiklik süren koşuyu etkilemez. Yazılmakta olan
    zaman sayıya girmez (SETTLE), böylece diskte her an N eksiksiz zaman bulunur."""

    def __init__(self, writer, interval: float = 30.0, settle: float = SETTLE):
        self.case, self.keep = Path(writer.case), keep_count(writer.m.run)
        self.required, self.spray = _required(writer), _history(writer)
        self.interval, self.settle = interval, settle
        self.removed: list[str] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.removed += _prune(self.case, self.keep, self.required, self.spray, self.settle)
            except (OSError, ValueError, KeyError, TypeError):
                pass                    # çözücü aynı anda yazıyor olabilir; sonraki turda yeniden denenir

    def start(self) -> "Watcher":
        if self.keep > 0:
            self._thread.start()
        return self

    def stop(self) -> list[str]:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join()
        return self.removed

    def __enter__(self) -> "Watcher":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()
