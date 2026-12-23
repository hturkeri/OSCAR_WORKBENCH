"""Yalnız en yeni sonuç zamanlarını saklar (Calculation Activities > Retain Only the Most Recent Files).

Çözücünün `purgeWrite` ayarı yalnız kendi koşusunda yazdığı zamanları siler; durdurulup sürdürülen bir vakada her
koşudan N zaman daha kalır. Bu modül koşu temiz bitince kalanı siler: kök dizinde ve processor* klasörlerinde.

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
from pathlib import Path

from . import debugmode

LEDGER = "sonuc_saklama.json"       # {"korunan": ["0.01", ...]}
TRASH = ".silinecek"                # silmeden önce yeniden adlandırılır: yarım silinmiş zaman dizini kalmaz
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


def prune(writer) -> list[str]:
    """Temiz biten koşudan sonra: en yeni N eksiksiz zaman dışındakileri siler, silinen zaman adlarını döndürür."""
    case, keep = Path(writer.case), keep_count(writer.m.run)
    protected = _read(case)
    if protected is None:
        return []
    if keep <= 0:                       # "keep all" ile yazılanlar sonraki koşularda da silinmez
        _write(case, _all_times(case))
        return []
    # Ydefault.carrier yalnız 0 zamanında bulunan bir şablondur.
    required = [f for f in writer.field_names() if f != "Ydefault.carrier"]
    processors = _processors(case)

    def complete(d: Path, history: bool) -> bool:
        return all(_written(d / f) for f in required) and (not history or _written(d / SPRAY_HISTORY))

    removed: set[str] = set()
    for group in ([case], processors):
        if not group:
            continue
        history = bool(writer.spray) and (group is processors or not processors)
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
