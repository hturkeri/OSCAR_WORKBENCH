"""OSCAR (MiHAD CFD) debug raporu: koşan ya da biten işin loglarından teşhis.

Qt'siz; numpy gerekmez. Hem arayüz (Calculate sonrası, debug kipi açıkken) hem OSCAR MCP sunucusu kullanır.
Betik olarak da çalışır::

    python -m foamstudio.core.debugreport <vaka klasörü> [--job <iş klasörü>] [--log <log>]... [--print]

Rapor şeması ``oscar.debug/1`` (alan adları polyMesher'ın ``polyMesher.debug/1`` raporuyla aynı dilde, Türkçe):
``durum`` (calisiyor | bitti | yakinsadi | coktu | iraksadi | takildi | iptal | bilinmiyor), ``ozet``, ``is``
(detjob kaydı ve ``asamalar``), ``sonuc``, ``artiklar``, ``alanlar`` (fieldMinMax/FGM min-max ve yerleri),
``hatalar``, ``uyarilar``, ``cokme`` (sinyal + yığın), ``bulgular`` ([{oncelik 1-3, kod, baslik, asama,
kanit[], oneriler[{metin, arac, args}]}]), ``plan``, ``son_satirlar``, ``hata_cevresi``.
Dosyalar: ``<vaka>/OSCAR_debug.json`` + ``OSCAR_debug.md`` (son rapor) ve ``<vaka>/.oscar_debug/<zaman>.json``.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from .logparse import RES_RE, CONT_RE, EXEC_RE, SolverLogParser

SCHEMA = "oscar.debug/1"
REPORT_JSON = "OSCAR_debug.json"
REPORT_MD = "OSCAR_debug.md"
ARCHIVE_DIR = ".oscar_debug"
TAIL_LINES = 80
AROUND = 30
MAX_LINES_DEFAULT = 5_000_000
LOG_STALL_SEC = 300.0
LINEAR_MAXITER = 1000

UTILITY_APPS = {"checkMesh", "decomposePar", "reconstructPar", "renumberMesh", "transformPoints", "foamToVTK",
                "potentialFoam", "setFields", "blockMesh", "fluentMeshToFoam", "fluent3DMeshToFoam", "gmshToFoam",
                "ideasUnvToFoam", "star4ToFoam", "foamListTimes", "postProcess", "topoSet", "createPatch",
                "mergeMeshes", "splitMeshRegions", "changeDictionary", "mapFields", "surfaceFeatureExtract"}

# ----------------------------------------------------------------------------------------------- desenler
BOUND_RE = re.compile(r"^\s*bounding (\S+), min: (\S+) max: (\S+) average: (\S+)")
MINMAX_RE = re.compile(r"^\s*(min|max)\((?:mag\()?([\w.:]+?)\)?\)\s*=\s*(\S+)"
                       r"(?:\s+in cell\s+(\d+))?(?:\s+at location\s+\(([^)]*)\))?(?:\s+on processor\s+(\d+))?")
TGAS_RE = re.compile(r"^\s*T gas min/max\s*=\s*(\S+)\s+(\S+)")
PMM_RE = re.compile(r"^\s*p min/max\s*=\s*(\S+)\s+(\S+)")
TMM_RE = re.compile(r"^\s*min/max\(T\)\s*=\s*([^,\s]+),?\s+(\S+)")
FGM_BOUNDED_RE = re.compile(r"FGM bounded queries[^:]*:\s*(\d+)")
FGM_C_RE = re.compile(r"FGM C audit:\s*(.*)")
FGM_SPRAY_RE = re.compile(r"FGM spray (?:audit|transfer) \[kg/s\]:\s*(.*)")
FGM_TABLE_RE = re.compile(r"^FGM table:\s*(.*)")
SIG_RE = re.compile(r"(Floating point exception|sigFpe|Segmentation fault|sigSegv|sigBus|Illegal instruction|"
                    r"std::bad_alloc|Killed|Aborted|terminate called|access violation)", re.I)
STACK_RE = re.compile(r"^\s*\[?\d*\]?\s*#(\d+)\s+(.*)")
WARN_RE = re.compile(r"^\s*(?:\[\d+\]\s*)?--> FOAM Warning\s*:?\s*(.*)")
MPI_RE = re.compile(r"(MPI_ABORT|job aborted|mpiexec.*(?:error|failed|abort)|MPI_ERR|ERROR: .*rank)", re.I)
DLL_RE = re.compile(r"(error while loading shared libraries|0xc0000135|The code execution cannot proceed|"
                    r"\.dll was not found|cannot open shared object file)", re.I)
PYTB_RE = re.compile(r"^Traceback \(most recent call last\)")
PYEXC_RE = re.compile(r"^(\w[\w.]*(?:Error|Exception|Interrupt)):\s*(.*)")
HEADER_RES = {
    "build": re.compile(r"^Build\s*:\s*(.*)"),
    "exec": re.compile(r"^Exec\s*:\s*(.*)"),
    "host": re.compile(r"^Host\s*:\s*(.*)"),
    "nprocs": re.compile(r"^nProcs\s*:\s*(\d+)"),
    "date": re.compile(r"^Date\s*:\s*(.*)"),
    "time": re.compile(r"^Time\s*:\s*(\d.*)"),
}
CHECKMESH_RES = {
    "cells": re.compile(r"^\s*cells:\s+(\d+)"),
    "non_ortho_max": re.compile(r"Mesh non-orthogonality Max:\s*(\S+)\s+average:\s*(\S+)"),
    "skewness_max": re.compile(r"Max skewness\s*=\s*([\d.eE+-]+)"),
    "aspect_max": re.compile(r"Max aspect ratio\s*=\s*([\d.eE+-]+)"),
    "failed": re.compile(r"Failed (\d+) mesh checks"),
    "ok": re.compile(r"^Mesh OK\."),
}
# Windows NTSTATUS çıkış kodları
NTSTATUS = {
    3221225477: ("0xC0000005", "erişim ihlali (segmentation fault): bellek hatası, çoğu kez ıraksamış alan ya da "
                               "uyumsuz DLL"),
    3221225781: ("0xC0000135", "DLL bulunamadı: OpenFOAM/MS-MPI çalışma zamanı eksik ya da PATH yanlış"),
    3221225725: ("0xC00000FD", "yığın taşması"),
    3221226505: ("0xC0000409", "yığın arabelleği taşması / abort()"),
    3221225620: ("0xC0000094", "tamsayı sıfıra bölme"),
    3221225614: ("0xC000008E", "kayan nokta sıfıra bölme"),
    3221225617: ("0xC0000091", "kayan nokta taşması"),
    3221226356: ("0xC0000374", "heap bozulması"),
    3221225495: ("0xC0000017", "bellek yetersiz"),
    3221225786: ("0xC000013A", "Ctrl+C / konsol kapatıldı"),
}

# Ölümcül hata sınıflandırması: (desen, kod, başlık, olası nedenler, öneriler[(metin, araç, args)])
FATAL_RULES = [
    (r"Pressure outside single-pressure table tolerance", "OSCAR-FGM-BASINC",
     "Basınç FGM tablosunun tek basınç toleransının dışına çıktı",
     ["Hücrelerde veya sınır yüzlerinde |p/pRef−1| değeri ayarlanan relativePressureTolerance sınırını aştı. Sabit bir basınç farkı da bu duruşa yol açabilir.",
      "Çalışma basıncı ile tablo basıncı farklı ya da çıkış gauge basıncı büyük",
      "Basınç gevşetmesi yüksek / ıraksama başlangıcı"],
     [("Çalışma basıncını tablo basıncına eşitleyin ve çıkış gauge basıncını kontrol edin", "read_setup",
       {"section": "general"}),
      ("Başlangıç ve çıkış mutlak basınçlarını tablo referansıyla karşılaştırın. Ayarlanan toleransı inceleyin.", "read_setup",
       {"section": "models"}),
      ("Önerilen gevşetme katsayılarını uygulayın (rho 0.7, diğerleri 0.5)", "apply_recommended_controls", {})]),
    (r"Table and thermo reference pressures differ", "OSCAR-FGM-TABLOBASINC",
     "Tablo ile termo referans basınçları farklı",
     ["constant/fgmTable eski bir hazırlıktan kalmış ya da çalışma basıncı değişmiş"],
     [("FGM tablosunu çözücü için yeniden hazırlayın", "fgm_table_job", {"kind": "prepare"})]),
    (r"outside the table|outside table bounds|Ignition state outside table|outside available table axes",
     "OSCAR-FGM-TABLODISI", "Durum FGM tablosunun sınırları dışında",
     ["Duvar/giriş sıcaklığı tablonun o bileşimdeki T aralığı dışında (Tmin = min(Tfuel, Tox))",
      "Karışım oranı/varyans ya da ilerleme değişkeni geçersiz (Z>1, Zvar>Z(1-Z))",
      "Iraksayan entalpi alanı"],
     [("Sınır koşullarındaki sıcaklıkları tablo aralığıyla karşılaştırın", "read_setup", {"section": "boundaries"}),
      ("Tabloyu daha geniş sıcaklık aralığıyla yeniden üretin (minimum_temperature, temperature_rise, "
       "defect_number)", "fgm_table_job", {"kind": "both"})]),
    (r"Fixed T requires|Nonpositive FGM wall h\(T\) slope|does not support energy coupling",
     "OSCAR-FGM-DUVAR", "FGM duvar sıcaklık/entalpi koşulu hatası",
     ["Sabit sıcaklıklı duvarda T->h dönüşümü başarısız (sıcaklık tablo aralığı dışında)"],
     [("Duvar sıcaklığını tablo aralığına çekin ya da ısı akısı koşuluna geçin", "read_setup",
       {"section": "boundaries"})]),
    (r"Generate a matching fuel table|Carrier/PDF formation enthalpy mismatch|Pure methanol",
     "OSCAR-FGM-SIVI", "Sıvı yakıt ile FGM tablosu uyumsuz",
     ["DPM sıvısının buharı tablo yakıtında yok ya da oluşum entalpileri uyuşmuyor"],
     [("Enjeksiyon malzemesini tabloyla uyumlu buharlardan seçin ya da tabloyu bu yakıtla üretin", "read_setup",
       {"section": "models.dpm"})]),
    (r"Nonfinite|nonfinite|\bNaN\b|\bnan\b", "OSCAR-NAN", "Alanlarda sonlu olmayan değer (NaN/Inf)",
     ["Çözüm ıraksadı; sonlu olmayan değer tabloya ya da termoya ulaştı"],
     [("Gevşetme katsayılarını düşürün ve birinci mertebe şemayla başlayın", "apply_recommended_controls", {}),
      ("Debug kipini 'full' yapıp ara sonuç halkasıyla yeniden koşun (son sağlıklı alanlar kalır)",
       "set_debug_mode", {"level": "full", "snapshot_every": 10, "snapshot_keep": 3})]),
    (r"Negative species mass fraction|Species mass fractions do not sum", "OSCAR-TUR",
     "Tür kütle kesirleri geçersiz", ["Tablo/karışım tutarsızlığı ya da ıraksama"],
     [("FGM tablosunu yeniden hazırlayın", "fgm_table_job", {"kind": "prepare"})]),
    (r"Cannot find parcel injection cell|No injected parcels|Injection/parcel/gas mass balance",
     "OSCAR-ENJ", "Enjeksiyon hatası",
     ["Enjektör konumu ağın dışında ya da kütle dengesi tutmuyor"],
     [("Enjeksiyon konumu/yönünü ağ sınırlarıyla karşılaştırın", "read_setup", {"section": "models.dpm"})]),
    (r"[Ii]gnition", "OSCAR-ATESLEME", "Ateşleme (spark ignition) ayarı hatası",
     ["Ateşleme bölgesi hücre içermiyor, süre/durum geçersiz ya da kararlı SIMPLE + residualControl ile çakışıyor"],
     [("Ateşleme ayarlarını kontrol edin", "read_setup", {"section": "models.ignition"})]),
    (r"Maximum number of iterations exceeded", "OSCAR-LINEER",
     "Doğrusal çözücü en fazla iterasyona ulaştı",
     ["Kötü koşullu matris: ağ kalitesi, ıraksama ya da yetersiz ön koşullayıcı"],
     [("checkMesh çalıştırın", "run_utility", {"app": "checkMesh", "args": ["-allGeometry", "-allTopology"]})]),
    (r"keyword .* is undefined|Cannot find file|cannot find file|Cannot open|cannot open|Entry .* not found",
     "OSCAR-VAKA-DOSYA", "Vaka dosyası ya da anahtar eksik",
     ["Vaka eksik yazılmış, elle değiştirilmiş ya da başka bir sürümün dosyası"],
     [("Vakayı yeniden yazın", "write_case", {}), ("Kurulumu denetleyin", "check_case", {})]),
    (r"Unknown .*[Tt]ype|not found in table of|Valid .* types", "OSCAR-SURUM",
     "Bilinmeyen model/sınır koşulu türü",
     ["Kütüphane yüklenmemiş (libs) ya da çalışma zamanı sürümü uyumsuz (v2106 gerekli)"],
     [("Sunucu bilgisini ve OpenFOAM sürümünü kontrol edin", "server_info", {})]),
    (r"residualControl|Only non-transonic|Use standard non-transonic|non-consistent PIMPLE",
     "OSCAR-ALGORITMA", "Çözüm algoritması ayarı desteklenmiyor",
     ["FGM çözücüleri yalnız standart (transonic olmayan) SIMPLE/PIMPLE destekler"],
     [("Yöntem ayarlarını kontrol edin", "read_setup", {"section": "methods"})]),
]

SEVERITY_TR = {1: "kritik", 2: "önemli", 3: "bilgi"}


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v


def _finite(v) -> bool:
    return v is not None and math.isfinite(v)


def _num(v, nd=6):
    if v is None:
        return None
    if isinstance(v, float):
        if not math.isfinite(v):
            return str(v)
        return float(f"{v:.{nd}g}")
    return v


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ============================================================================================ log tarama
class LogScan:
    """Bir OpenFOAM / FGM motoru logunu akış halinde tara (büyük loglar için bellek sınırlı)."""

    def __init__(self, path, transient: bool = False, max_lines: int = MAX_LINES_DEFAULT):
        self.path = Path(path)
        self.app = self.path.name[4:] if self.path.name.startswith("log.") else self.path.stem
        self.parser = SolverLogParser(0, transient)
        self.max_lines = max_lines
        self.lines = 0
        self.header: dict = {}
        self.res: dict = {}                 # label -> list[(iter, value)]
        self.courant: list = []             # (iter, max Co)
        self.delta_t: list = []
        self.cont: list = []                # (iter, sum local, global)
        self.clock: list = []               # (iter, clock)
        self.iters = 0
        self.last_time = None
        self.converged_at = None
        self.ended = False
        self.fatal: list = []               # [{line, text}]
        self.warnings: dict = {}            # first text -> {count, first_line, text}
        self.bounding: dict = {}            # field -> {count, first_iter, last, min}
        self.lin_maxiter: dict = {}         # field -> count
        self.fields: dict = {}              # field -> extremes
        self.fgm: dict = {}
        self.signal: dict | None = None
        self.stack: list = []
        self.mpi: list = []
        self.dll: list = []
        self.py_exc: list = []
        self.mesh: dict = {}
        self.tail = deque(maxlen=TAIL_LINES)
        self.before = deque(maxlen=AROUND)
        self.around: list = []
        self._after = 0
        self._warn_open = None
        self._in_stack = False
        self._in_tb = False
        self.truncated = False
        self.size = 0
        self.mtime = None

    # ------------------------------------------------------------------------------------ yardımcılar
    def _mark_failure(self):
        if not self.around:
            self.around = list(self.before)
            self._after = AROUND

    def _field_minmax(self, kind, name, val, cell, loc, proc):
        d = self.fields.setdefault(name, {"min": None, "max": None, "min_yer": None, "max_yer": None,
                                          "min_iter": None, "max_iter": None, "son_min": None, "son_max": None})
        it = self.parser.iteration
        where = None
        if loc:
            where = "(" + loc.strip() + ")" + (f" hücre {cell}" if cell else "") + (f" işlemci {proc}" if proc else "")
        if kind == "min":
            d["son_min"] = val
            if d["min"] is None or (_finite(val) and val < d["min"]) or not _finite(val):
                d["min"], d["min_yer"], d["min_iter"] = val, where, it
        else:
            d["son_max"] = val
            if d["max"] is None or (_finite(val) and val > d["max"]) or not _finite(val):
                d["max"], d["max_yer"], d["max_iter"] = val, where, it

    # ------------------------------------------------------------------------------------ tarama
    def run(self) -> "LogScan":
        try:
            st = self.path.stat()
            self.size, self.mtime = st.st_size, st.st_mtime
        except OSError:
            return self
        with open(self.path, "rb") as fh:
            for raw in fh:
                if self.lines >= self.max_lines:
                    self.truncated = True
                    break
                try:
                    line = raw.decode("utf-8")
                except UnicodeDecodeError:
                    line = raw.decode("cp1254", errors="replace")
                self.feed(line.rstrip("\r\n"))
        for ev in self.parser.close():
            self._event(ev)
        return self

    def _event(self, ev):
        kind = ev[0]
        if kind == "iteration":
            rec = ev[1]
            self.iters += 1
            self.last_time = rec.time
            for lab, v in rec.residuals.items():
                self.res.setdefault(lab, []).append((rec.iteration, v))
            if rec.courant is not None:
                self.courant.append((rec.iteration, rec.courant))
            if rec.delta_t is not None:
                self.delta_t.append((rec.iteration, rec.delta_t))
            if rec.clock is not None:
                self.clock.append((rec.iteration, rec.clock))
        elif kind == "fatal":
            self.fatal.append({"satir": self.lines, "metin": ev[1]})
            self._mark_failure()
        elif kind == "converged":
            self.converged_at = ev[1]
        elif kind == "end":
            self.ended = True

    def feed(self, s: str):
        self.lines += 1
        n = self.lines
        self.tail.append(f"{n}: {s}")
        if self._after > 0:
            self.around.append(f"{n}: {s}")
            self._after -= 1
        self.before.append(f"{n}: {s}")
        for ev in self.parser.feed(s):
            self._event(ev)
        st = s.strip()
        if not st:
            self._warn_open = None
            self._in_stack = False
            return
        if n <= 40:
            for k, rx in HEADER_RES.items():
                m = rx.match(st)
                if m and k not in self.header:
                    self.header[k] = m.group(1).strip()
        # FOAM uyarıları (ilk anlamlı satırla gruplanır)
        m = WARN_RE.match(s)
        if m:
            self._warn_open = {"metin": m.group(1).strip(), "satir": n, "from": ""}
            return
        if self._warn_open is not None:
            w = self._warn_open
            if st.startswith("From"):
                w["from"] = w["from"] or st
                return
            if st.startswith(("in file", "Reading", "at line")):
                return
            if not w["metin"]:
                w["metin"] = st
            key = re.sub(r"[-+]?\d[\d.eE+-]*", "#", w["metin"])[:160]
            e = self.warnings.setdefault(key, {"metin": w["metin"][:400], "sayi": 0, "ilk_satir": w["satir"],
                                               "kaynak": w["from"]})
            e["sayi"] += 1
            self._warn_open = None
        # sinyaller ve yığın izi
        if SIG_RE.search(st) and "sigFpe : Enabling" not in st and "trapping" not in st.lower() and (
                self.signal is None or self.signal.get("yer_tutucu")):
            self.signal = {"satir": (self.signal or {}).get("satir", n), "metin": st}
            self._mark_failure()
        m = STACK_RE.match(s)
        if m and ("Foam::" in s or "in " in s or "at " in s or "??" in s):
            if len(self.stack) < 40:
                self.stack.append(f"#{m.group(1)} {m.group(2).strip()}")
            if self.signal is None:
                self.signal = {"satir": n, "metin": "yığın izi (sinyal satırı görülmedi)", "yer_tutucu": True}
                self._mark_failure()
            return
        if MPI_RE.search(st):
            if len(self.mpi) < 20:
                self.mpi.append({"satir": n, "metin": st[:300]})
            self._mark_failure()
        if DLL_RE.search(st):
            if len(self.dll) < 20:
                self.dll.append({"satir": n, "metin": st[:300]})
            self._mark_failure()
        if PYTB_RE.match(st):
            self._in_tb = True
            self._mark_failure()
            return
        if self._in_tb:
            m = PYEXC_RE.match(st)
            if m:
                self.py_exc.append({"satir": n, "tur": m.group(1), "metin": m.group(2)[:400]})
                self._in_tb = False
            return
        # artık satırları: doğrusal çözücü maxIter
        m = RES_RE.match(s)
        if m:
            if int(m.group(4)) >= LINEAR_MAXITER:
                self.lin_maxiter[m.group(1)] = self.lin_maxiter.get(m.group(1), 0) + 1
            return
        m = CONT_RE.match(st)
        if m:
            self.cont.append((self.parser.iteration, _f(m.group(1)), _f(m.group(2))))
            return
        m = BOUND_RE.match(s)
        if m:
            f = m.group(1)
            b = self.bounding.setdefault(f, {"sayi": 0, "ilk_iter": self.parser.iteration, "son_min": None,
                                             "en_dusuk": None})
            b["sayi"] += 1
            v = _f(m.group(2))
            b["son_min"] = v
            if v is not None and (b["en_dusuk"] is None or v < b["en_dusuk"]):
                b["en_dusuk"] = v
            return
        m = MINMAX_RE.match(s)
        if m and "=" in s:
            self._field_minmax(m.group(1), m.group(2), _f(m.group(3)), m.group(4), m.group(5), m.group(6))
            return
        for rx, name in ((TGAS_RE, "T"), (TMM_RE, "T"), (PMM_RE, "p")):
            m = rx.match(st)
            if m:
                lo, hi = _f(m.group(1)), _f(m.group(2))
                self._field_minmax("min", name, lo, None, None, None)
                self._field_minmax("max", name, hi, None, None, None)
                return
        m = FGM_BOUNDED_RE.search(st)
        if m:
            k = int(m.group(1))
            self.fgm["sinirli_sorgu_son"] = k
            self.fgm["sinirli_sorgu_en_cok"] = max(k, self.fgm.get("sinirli_sorgu_en_cok", 0))
            return
        m = FGM_C_RE.search(st)
        if m:
            self.fgm["c_denetimi_son"] = m.group(1)[:200]
            return
        m = FGM_SPRAY_RE.search(st)
        if m:
            self.fgm["sprey_son"] = m.group(1)[:300]
            return
        m = FGM_TABLE_RE.match(st)
        if m and "tablo" not in self.fgm:
            self.fgm["tablo"] = m.group(1)[:300]
            return
        if st.startswith(("OSCAR_PAUSED", "OSCAR_MEMORY_PAUSED", "OSCAR_RESUMED", "OSCAR_MEMORY_ERROR")):
            self.fgm.setdefault("duraklatma", []).append(st[:120])
            return
        if self.app == "checkMesh" or "Checking geometry" in st:
            for k, rx in CHECKMESH_RES.items():
                m = rx.search(st)
                if m:
                    if k == "non_ortho_max":
                        self.mesh["non_ortho_max"] = _f(m.group(1))
                        self.mesh["non_ortho_ort"] = _f(m.group(2))
                    elif k == "ok":
                        self.mesh["ok"] = True
                    elif k == "failed":
                        self.mesh["basarisiz_denetim"] = int(m.group(1))
                    else:
                        self.mesh[k] = _f(m.group(1))

    # ------------------------------------------------------------------------------------ özet
    def residual_summary(self) -> dict:
        out = {}
        for lab, seq in self.res.items():
            vals = [v for _, v in seq]
            fin = [v for v in vals if _finite(v)]
            d = {"ilk": _num(vals[0]), "son": _num(vals[-1]), "min": _num(min(fin)) if fin else None,
                 "max": _num(max(fin)) if fin else None, "nan": any(not _finite(v) for v in vals),
                 "sayi": len(vals)}
            w = [math.log10(v) for _, v in seq[-100:] if _finite(v) and v > 0]
            if len(w) >= 10:
                n = len(w)
                xm = (n - 1) / 2
                ym = sum(w) / n
                num = sum((i - xm) * (y - ym) for i, y in enumerate(w))
                den = sum((i - xm) ** 2 for i in range(n)) or 1.0
                d["egim_log10_100iter"] = _num(num / den * 100, 3)
                d["salinim_log10"] = _num(max(w) - min(w), 3)
            out[lab] = d
        return out

    def secs_per_iter(self):
        if len(self.clock) >= 2:
            (i0, c0), (i1, c1) = self.clock[max(0, len(self.clock) - 50)], self.clock[-1]
            if i1 > i0:
                return (c1 - c0) / (i1 - i0)
        return None


def residual_history(log_path, transient: bool = False, last_n: int = 0, max_points: int = 400) -> dict:
    """Bir solver logundan artık geçmişi (seyreltilmiş)."""
    sc = LogScan(log_path, transient).run()
    out = {}
    for lab, seq in sc.res.items():
        if last_n:
            seq = seq[-last_n:]
        step = max(1, math.ceil(len(seq) / max(1, max_points)))
        pts = seq[::step]
        if seq and pts[-1] != seq[-1]:
            pts.append(seq[-1])
        out[lab] = [[i, _num(v, 4)] for i, v in pts]
    return {"log": str(log_path), "iterasyon": sc.iters, "artiklar": out,
            "courant": [[i, _num(v, 4)] for i, v in sc.courant[-max_points:]],
            "yakinsadi_iter": sc.converged_at, "bitti": sc.ended}


# ============================================================================================ toplama
def _read_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _job_summary(job_dir) -> tuple[dict | None, list]:
    """detjob işi -> (özet, adım logları)."""
    try:
        from . import detjob
        info = detjob.get(job_dir)
        steps = detjob.job_steps(job_dir)
    except Exception:  # noqa: BLE001
        return None, []
    d = info.to_dict()
    jd = Path(job_dir)
    asamalar, logs = [], []
    for i, s in enumerate(steps):
        log = s.get("log")
        if info.active():
            st = "bitti" if i < info.step else ("calisiyor" if i == info.step else "bekliyor")
        elif info.state == "done":
            st = "bitti"
        else:
            last = info.step
            st = "bitti" if i < last else ({"error": "hata", "lost": "kayip", "cancelled": "iptal"}.get(
                info.state, info.state) if i == last else "calismadi")
        rc = info.rc if (not info.active() and i == info.step) else None
        a = {"ad": s.get("name"), "rol": s.get("role"), "durum": st, "log": log, "cikis_kodu": rc,
             "komut": " ".join(str(x) for x in (s.get("argv") or [])[:12])[:400]}
        if log:
            try:
                a["log_boyut"] = Path(log).stat().st_size
                a["log_degisim"] = datetime.fromtimestamp(Path(log).stat().st_mtime).astimezone().isoformat(
                    timespec="seconds")
            except OSError:
                pass
            logs.append((s.get("name") or "", log, s.get("role") or ""))
        asamalar.append(a)
    runner_err = ""
    try:
        runner_err = (jd / "runner.err").read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        pass
    summ = {"job_id": d["job_id"], "job_dir": d["job_dir"], "baslik": d["title"], "durum": d["state"],
            "takildi": d["stalled"], "cikis_kodu": d["rc"], "neden": d["reason"], "sahip": (d["owner"] or {}).get("app"),
            "basla": d["started_ts"], "bitis": d["ended_ts"], "gecen_s": d["elapsed_s"], "asama_no": d["step"],
            "asama_sayisi": d["step_count"], "evre": d["phase"], "meta": d["meta"], "asamalar": asamalar,
            "calisan_asama": asamalar[info.step]["ad"] if info.active() and info.step < len(asamalar) else None,
            "iptal_istendi": d["cancel_requested"], "runner_err": runner_err.strip()[-2000:] or None}
    return summ, logs


def find_logs(case_dir: Path, solver: str | None = None) -> list:
    """İş kaydı yoksa vaka klasöründeki log.* (yeniden eskiye) ve fgm/log.*."""
    out = []
    for p in list(case_dir.glob("log.*")) + list((case_dir / "fgm").glob("log.*")):
        if p.is_file():
            out.append(p)
    out.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    if solver:
        sp = case_dir / f"log.{solver}"
        if sp in out:
            out.remove(sp)
            out.insert(0, sp)
    return out


def _model_and_writer(case_dir: Path):
    try:
        from .model import CaseModel, PROJECT_FILE
        if not (case_dir / PROJECT_FILE).is_file():
            return None, None
        m = CaseModel.load(case_dir)
    except Exception:  # noqa: BLE001
        return None, None
    try:
        from .casewriter import CaseWriter
        w = CaseWriter(m, case_dir)
    except Exception:  # noqa: BLE001
        w = None
    return m, w


def _setup_summary(m, w) -> dict:
    if m is None:
        return {}
    d = {"baslik": m.title, "zaman": m.general.time, "cozucu_turu": m.general.solver_type,
         "enerji": m.models.energy, "viskoz": m.models.viscous.label(), "turler": m.models.species,
         "dpm": m.models.dpm.enabled, "atesleme": m.models.ignition.enabled, "cekirdek": m.run.cores,
         "iterasyon": m.run.iterations, "calisma_basinci": m.general.operating_pressure,
         "debug_kipi": getattr(m.run, "debug_level", "off"),
         "gevsetme": {k: getattr(m.controls, k) for k in ("urf_pressure", "urf_momentum", "urf_density",
                                                           "urf_turbulence", "urf_energy", "urf_species")},
         "sema": {"momentum": m.methods.momentum, "enerji": m.methods.energy, "turbulans": m.methods.turbulence,
                  "non_orth": m.methods.non_orthogonal, "n_non_orth": m.methods.n_non_orth_correctors}}
    if w is not None:
        for k, attr in (("cozucu", "solver"), ("kararli", "steady"), ("sikistirilamaz", "incompressible")):
            try:
                d[k] = getattr(w, attr)
            except Exception:  # noqa: BLE001
                pass
    return d


def collect(case_dir, job_dir=None, logs=None, max_lines: int = MAX_LINES_DEFAULT) -> dict:
    """Ham olguları topla: iş kaydı, loglar, kurulum."""
    case_dir = Path(case_dir)
    m, w = _model_and_writer(case_dir)
    solver = None
    steady = True
    if w is not None:
        try:
            solver, steady = w.solver, w.steady
        except Exception:  # noqa: BLE001
            pass
    job = None
    step_logs: list = []
    if job_dir is None and logs is None:
        try:
            from . import detjob
            info = detjob.latest(case_dir)
            if info is not None:
                job_dir = info.job_dir
        except Exception:  # noqa: BLE001
            job_dir = None
    if job_dir is not None:
        job, step_logs = _job_summary(job_dir)
        if job and (job.get("meta") or {}).get("solver"):
            solver = job["meta"]["solver"]
            steady = not job["meta"].get("transient", not steady)
    log_paths: list = []
    if logs:
        log_paths = [(Path(p).name[4:] if Path(p).name.startswith("log.") else Path(p).name, str(p), "")
                     for p in logs]
    elif step_logs:
        log_paths = step_logs
    else:
        found = find_logs(case_dir, solver)
        if found:
            log_paths = [(p.name[4:], str(p), "") for p in found[:6]]
    # checkMesh logu her zaman (ağ bilgisi için)
    cm = case_dir / "log.checkMesh"
    if cm.is_file() and str(cm) not in [lp for _, lp, _ in log_paths]:
        log_paths.append(("checkMesh", str(cm), "aux"))
    scans = []
    for name, lp, role in log_paths:
        p = Path(lp)
        if not p.is_file():
            continue
        is_solver = (solver and name == solver) or role == "main" or (
            name not in UTILITY_APPS and not p.parent.name == "fgm" and role != "aux")
        sc = LogScan(p, transient=not steady, max_lines=max_lines if is_solver else 200_000).run()
        sc.role = role or ("main" if is_solver else "aux")
        sc.is_solver = bool(is_solver)
        scans.append(sc)
    return {"case_dir": str(case_dir), "model": m, "writer": w, "solver": solver, "steady": steady,
            "job": job, "scans": scans}


# ============================================================================================ teşhis
def _finding(oncelik, kod, baslik, asama="", kanit=None, nedenler=None, oneriler=None, detay=""):
    return {"oncelik": oncelik, "onem": SEVERITY_TR[oncelik], "kod": kod, "baslik": baslik, "asama": asama,
            "detay": detay, "kanit": list(kanit or [])[:12], "olasi_nedenler": list(nedenler or []),
            "oneriler": [{"metin": t, "arac": a, "args": g} for t, a, g in (oneriler or [])]}


def _classify_fatal(text: str):
    for rx, kod, baslik, nedenler, oneriler in FATAL_RULES:
        if re.search(rx, text):
            return kod, baslik, nedenler, oneriler
    return "OSCAR-OLUMCUL", "OpenFOAM ölümcül hatası", ["Mesajdaki işlev/dosya bilgisine bakın"], [
        ("Kurulumu denetleyin", "check_case", {})]


def diagnose(facts: dict) -> list:
    out: list = []
    m, w, job = facts["model"], facts["writer"], facts["job"]
    solver_scans = [s for s in facts["scans"] if getattr(s, "is_solver", False)]
    main = solver_scans[0] if solver_scans else None

    # ---- iş / süreç
    if job:
        rc = job.get("cikis_kodu")
        if job["durum"] == "lost":
            out.append(_finding(1, "OSCAR-IS-KAYIP", "İş koşucusu beklenmedik şekilde sonlandı",
                                kanit=[job.get("neden") or "", job.get("runner_err") or ""],
                                nedenler=["Bilgisayar yeniden başladı / oturum kapandı / süreç öldürüldü"],
                                oneriler=[("Son ara sonuçtan devam edin", "start_solver_job", {})]))
        if job.get("takildi"):
            out.append(_finding(2, "OSCAR-IS-TAKILDI", "İş koşucusu kalp atışı göndermiyor (takılmış olabilir)",
                                kanit=[f"iş {job['job_id']}"],
                                oneriler=[("İşi iptal edip yeniden başlatın", "cancel_job", {"job": job["job_id"]})]))
        if isinstance(rc, int) and rc != 0:
            code = rc & 0xFFFFFFFF
            if code in NTSTATUS:
                hx, txt = NTSTATUS[code]
                out.append(_finding(1, "OSCAR-CIKIS-" + hx, f"Süreç {hx} ile çöktü: {txt}",
                                    kanit=[f"çıkış kodu {rc}"],
                                    nedenler=[txt],
                                    oneriler=[("server_info ile çalışma zamanını doğrulayın", "server_info", {})]
                                    if code == 3221225781 else
                                    [("Debug kipini 'on' yapıp yeniden koşun (yığın izi alınır)", "set_debug_mode",
                                      {"level": "on"})]))
        if job["durum"] == "cancelled":
            out.append(_finding(3, "OSCAR-IS-IPTAL", "İş kullanıcı/istemci tarafından durduruldu",
                                kanit=[job.get("neden") or ""]))
        if job.get("runner_err") and "Traceback" in (job.get("runner_err") or ""):
            out.append(_finding(2, "OSCAR-KOSUCU-HATA", "Ayrık iş koşucusu Python hatası verdi",
                                kanit=[job["runner_err"][-600:]]))
    # ---- log bazlı
    for sc in facts["scans"]:
        asama = sc.app
        for ft in sc.fatal:
            kod, baslik, nedenler, oneriler = _classify_fatal(ft["metin"])
            out.append(_finding(1, kod, baslik, asama, [f"{sc.path.name}:{ft['satir']}: " + ft["metin"][:900]],
                                nedenler, oneriler))
        if sc.signal:
            ev = [f"{sc.path.name}:{sc.signal['satir']}: {sc.signal['metin']}"] + sc.stack[:8]
            ner = ["Iraksama sonucu sonlu olmayan değer (en sık)", "Kötü ağ hücresi", "Uyumsuz DLL / bellek hatası"]
            oner = [("Debug 'full' (FOAM_SETNAN + ara sonuç halkası) ile yeniden koşup hatadan önceki alanlara "
                     "bakın", "set_debug_mode", {"level": "full", "snapshot_every": 10, "snapshot_keep": 3}),
                    ("Gevşetme katsayılarını düşürün", "apply_recommended_controls", {})]
            if any("FGM" in f or "fgm" in f for f in sc.stack):
                ner.insert(0, "Yığın FGM kodunda: tablo sorgusuna sonlu olmayan/aralık dışı durum gitmiş olabilir")
            out.append(_finding(1, "OSCAR-SINYAL", "Çözücü sinyal ile çöktü (" + sc.signal["metin"][:60] + ")",
                                asama, ev, ner, oner))
        if sc.dll:
            out.append(_finding(1, "OSCAR-DLL", "Paylaşımlı kütüphane (DLL/.so) yüklenemedi", asama,
                                [f"{sc.path.name}:{d['satir']}: {d['metin']}" for d in sc.dll[:4]],
                                ["OpenFOAM çalışma zamanı eksik/yanlış klasör", "MS-MPI kurulu değil"],
                                [("server_info ile çalışma zamanını kontrol edin", "server_info", {})]))
        if sc.mpi:
            out.append(_finding(1, "OSCAR-MPI", "MPI/paralel koşu hatası", asama,
                                [f"{sc.path.name}:{d['satir']}: {d['metin']}" for d in sc.mpi[:4]],
                                ["Bir işlemci (rank) çöktü; asıl hata o işlemcinin çıktısında",
                                 "MS-MPI eksik ya da çekirdek sayısı decomposeParDict ile uyumsuz"],
                                [("Tek çekirdekle kısa bir koşu yapıp hatayı yalıtın", "start_solver_job",
                                  {"cores": 1, "iterations": 20, "debug": "on"})]))
        for e in sc.py_exc:
            out.append(_finding(1, "OSCAR-PY", f"{sc.app}: Python hatası {e['tur']}", asama,
                                [f"{sc.path.name}:{e['satir']}: {e['tur']}: {e['metin']}"],
                                ["FGM motoru (Cantera/SciPy) ortamı ya da girdi hatası"],
                                [("FGM ayarlarını doğrulayın", "check_case", {})]))
        if sc.mesh:
            mm = sc.mesh
            no = mm.get("non_ortho_max")
            if mm.get("basarisiz_denetim"):
                out.append(_finding(2, "OSCAR-AG-KALITE", f"checkMesh {mm['basarisiz_denetim']} denetimde başarısız",
                                    "checkMesh", [json.dumps(mm, ensure_ascii=False)],
                                    ["Yüksek çarpıklık / non-ortogonallik / ters hücre"],
                                    [("Ağ kalitesini polyMesher MCP ile iyileştirin (check_mesh_quality)", "", {})]))
            if no is not None and no > 60 and m is not None and m.methods.n_non_orth_correctors == 0:
                out.append(_finding(2, "OSCAR-NONORTH", f"Ağ non-ortogonalliği {no:.1f}° ama düzeltici sayısı 0",
                                    "kurulum", [f"checkMesh Max non-orthogonality = {no}"],
                                    ["Yüksek non-ortogonallikte düzeltme olmadan basınç denklemi kararsızlaşır"],
                                    [("Limitli düzeltme ve 1-2 düzeltici kullanın", "edit_setup",
                                      {"changes": {"methods.non_orthogonal": "limited-0.5" if no < 70 else
                                                   "limited-0.33",
                                                   "methods.n_non_orth_correctors": 1 if no < 70 else 2}})]))
    if main is not None:
        rs = main.residual_summary()
        crit = (m.residuals.criteria if m is not None else {}) or {}
        div = []
        for lab, d in rs.items():
            if d["nan"]:
                div.append(f"{lab}: NaN/Inf")
                continue
            if d["min"] and d["son"] and isinstance(d["son"], float) and d["min"] > 0:
                ratio = d["son"] / d["min"]
                if (ratio > 1e3 and d["son"] > 1e-3) or d["son"] > 1.0 and d["sayi"] > 5:
                    div.append(f"{lab}: en küçük {d['min']:.3g} -> son {d['son']:.3g} (x{ratio:.3g})")
        if div:
            out.append(_finding(1 if (main.fatal or main.signal) else 2, "OSCAR-IRAKSAMA",
                                "Artıklar ıraksıyor", main.app, div,
                                ["Gevşetme katsayıları yüksek", "İkinci mertebe şemayla erken başlangıç",
                                 "Sınır koşulu / başlangıç alanı tutarsız", "Ağ kalitesi"],
                                [("Önerilen gevşetme katsayılarını uygulayın", "apply_recommended_controls", {}),
                                 ("Birinci mertebe şemalarla başlayın", "edit_setup",
                                  {"changes": {"methods.momentum": "first-order-upwind",
                                               "methods.energy": "first-order-upwind"}}),
                                 ("Hangi alanın nerede patladığını görmek için debug 'on' ile koşun",
                                  "set_debug_mode", {"level": "on"})]))
        elif facts["steady"] and main.iters > 300 and not main.converged_at:
            flat = [f"{lab}: son {d['son']:.3g}, son 100 iterasyonda salınım {d.get('salinim_log10')} dekad"
                    for lab, d in rs.items() if isinstance(d.get("son"), float) and d.get("salinim_log10") is not None
                    and d["salinim_log10"] < 0.3 and d["son"] > crit.get(lab, 1e-3)]
            if flat:
                out.append(_finding(3, "OSCAR-DURGUN", "Artıklar düzleşti, ölçütlere inmiyor", main.app, flat,
                                    ["Ölçüt çok sıkı", "Sözde-kararsız akış (kararsız benzetim gerekebilir)",
                                     "Yerel kötü hücre"],
                                    [("Rapor/ortalama değerlerin oturup oturmadığına bakın", "get_reports", {}),
                                     ("Kararlı ortalama için residuals.average_iterations kullanın", "edit_setup",
                                      {"changes": {"residuals.average_iterations": 200}})]))
        for f, b in main.bounding.items():
            frac = b["sayi"] / max(1, main.iters)
            if b["sayi"] >= 5 and frac > 0.1:
                out.append(_finding(2, "OSCAR-SINIRLAMA", f"'{f}' sık sınırlanıyor (bounding)", main.app,
                                    [f"{b['sayi']} kez (iterasyonların %{100 * frac:.0f}), ilk iterasyon "
                                     f"{b['ilk_iter']}, en düşük {b['en_dusuk']}"],
                                    ["Türbülans büyüklükleri negatife gidiyor: ağ kalitesi, giriş türbülans "
                                     "değerleri, yüksek gevşetme"],
                                    [("Türbülans için birinci mertebe şema ve 0.5 gevşetme", "edit_setup",
                                      {"changes": {"methods.turbulence": "first-order-upwind",
                                                   "controls.urf_turbulence": 0.5}})]))
        for f, c in main.lin_maxiter.items():
            out.append(_finding(2, "OSCAR-LINEER-MAX", f"'{f}' doğrusal çözücüsü {LINEAR_MAXITER} iterasyona "
                                                     f"ulaşıyor", main.app, [f"{c} kez"],
                                ["Kötü koşullanmış basınç denklemi / ıraksama başlangıcı"],
                                [("Basınç gevşetmesini düşürün ve non-orth düzelticileri artırın", "edit_setup",
                                  {"changes": {"controls.urf_pressure": 0.2, "methods.n_non_orth_correctors": 1}})]))
        if main.courant:
            comax = max(v for _, v in main.courant if _finite(v)) if any(_finite(v) for _, v in main.courant) else None
            lim = m.run.max_courant if m is not None else 1.0
            if comax is not None and comax > max(5.0, 5 * lim):
                it = next(i for i, v in main.courant if v == comax)
                out.append(_finding(2, "OSCAR-COURANT", f"Courant sayısı {comax:.3g}'e çıktı (iterasyon {it})",
                                    main.app, [f"izin verilen maxCo {lim}"],
                                    ["Zaman adımı büyük ya da hız alanı patlıyor"],
                                    [("Uyarlamalı zaman adımı ve daha küçük maxCo", "edit_setup",
                                      {"changes": {"run.adaptive": True, "run.max_courant": 0.5}})]))
        if main.cont:
            last = main.cont[-1]
            mx = max((c[1] for c in main.cont if _finite(c[1])), default=None)
            if mx is not None and mx > 1e-2:
                out.append(_finding(2, "OSCAR-SUREKLILIK", "Süreklilik hatası büyük", main.app,
                                    [f"en büyük sum local {mx:.3g}, son {last[1]}"],
                                    ["Basınç-hız eşleşmesi zayıf, düzeltici sayısı az"]))
        # alan uç değerleri
        T = main.fields.get("T")
        if T:
            tmax, tmin = T.get("max"), T.get("min")
            if (tmax is not None and (not _finite(tmax) or tmax > 4000)) or (
                    tmin is not None and (not _finite(tmin) or tmin < 150)):
                out.append(_finding(1 if main.fatal or main.signal else 2, "OSCAR-T-ARALIK",
                                    "Sıcaklık fiziksel aralığın dışına çıktı", main.app,
                                    [f"min {tmin} @ {T.get('min_yer')} (iter {T.get('min_iter')})",
                                     f"max {tmax} @ {T.get('max_yer')} (iter {T.get('max_iter')})"],
                                    ["Enerji denklemi ıraksıyor", "Duvar/giriş sıcaklığı hatalı",
                                     "Yerel kötü hücre (konuma bakın)"],
                                    [("Konumdaki hücre kalitesini kontrol edin; enerji gevşetmesini düşürün",
                                      "edit_setup", {"changes": {"controls.urf_energy": 0.5}})]))
        U = main.fields.get("U")
        if U and U.get("max") is not None and (not _finite(U["max"]) or U["max"] > 2000):
            out.append(_finding(2, "OSCAR-U-ARALIK", "Hız büyüklüğü aşırı yükseldi", main.app,
                                [f"max |U| {U['max']} @ {U.get('max_yer')} (iter {U.get('max_iter')})"],
                                ["Iraksama ya da hatalı giriş/çıkış koşulu"]))
        if main.fgm.get("sinirli_sorgu_en_cok", 0) > 0:
            out.append(_finding(3, "OSCAR-FGM-SINIRLI", "FGM tablo sorguları sınıra kırpılıyor", main.app,
                                [f"en çok {main.fgm['sinirli_sorgu_en_cok']}, son "
                                 f"{main.fgm.get('sinirli_sorgu_son')} hücre/yüz"],
                                ["Durum tablonun kenarında; alan ıraksaması ya da dar tablo aralığı"],
                                [("Tablo aralığını genişletin ya da sınır koşullarını kontrol edin",
                                  "read_setup", {"section": "models.fgm"})]))
        if len(main.warnings) > 0:
            top = sorted(main.warnings.values(), key=lambda e: -e["sayi"])[:3]
            if sum(e["sayi"] for e in top) >= 20:
                out.append(_finding(3, "OSCAR-UYARI", "Çok sayıda OpenFOAM uyarısı", main.app,
                                    [f"{e['sayi']}x (ilk satır {e['ilk_satir']}): {e['metin'][:200]}" for e in top]))
    # ---- kurulum (statik)
    if w is not None:
        try:
            for lv, t in w.check():
                if lv in ("error", "warning"):
                    out.append(_finding(1 if lv == "error" else 3, "OSCAR-DENETIM", t, "kurulum",
                                        oneriler=[("check_case çıktısına bakın", "check_case", {})]))
        except Exception as exc:  # noqa: BLE001
            out.append(_finding(3, "OSCAR-DENETIM-HATA", f"Kurulum denetimi çalışmadı: {exc}", "kurulum"))
        try:
            rec = w.recommended_controls(w.solver, m.methods.p_v_coupling)
            hi = [f"{k}={getattr(m.controls, k)} (önerilen {v})" for k, v in rec.items()
                  if k.startswith("urf_") and isinstance(getattr(m.controls, k, None), (int, float))
                  and getattr(m.controls, k) > v + 1e-9]
            if hi:
                out.append(_finding(3, "OSCAR-GEVSETME", f"Gevşetme katsayıları {w.solver} için önerilenden yüksek",
                                    "kurulum", hi, ["Yüksek gevşetme ilk iterasyonlarda ıraksamaya yol açabilir"],
                                    [("Önerilen değerleri uygulayın", "apply_recommended_controls", {})]))
        except Exception:  # noqa: BLE001
            pass
        try:
            if w.unsteady_particles:
                dt = max(m.models.dpm.particle_time_step, 1e-30)
                for j in m.models.dpm.injections:
                    per = j.parcels * dt / max(j.duration, 1e-30)
                    if per < 1.0:
                        out.append(_finding(2, "OSCAR-PARSEL", f"'{j.name}': adım başına {per:.3g} parsel (hibrit "
                                                                f"sprey)", "kurulum",
                                            [f"parcels={j.parcels}, duration={j.duration} s, dt={dt} s"],
                                            ["Kaynak terimler çok seyrek parsellerle temsil ediliyor; sprey "
                                             "kaynakları gürültülü, çözüm salınabilir"],
                                            [("Parsel sayısını artırın (adım başına >= 20)", "edit_setup",
                                              {"changes": {f"models.dpm.injections[{j.name}].parcels":
                                                           int(math.ceil(20 * j.duration / dt))}})]))
        except Exception:  # noqa: BLE001
            pass
        try:
            if m.models.fgm_on and not m.models.ignition.enabled and m.init.progress <= 0 and not any(
                    b.is_inlet and b.progress > 0 for b in m.boundaries):
                out.append(_finding(3, "OSCAR-TUTUSMA", "Başlangıç c=0 ve ateşleme kapalı: alev tutuşmayabilir",
                                    "kurulum", ["init.progress=0, ateşleme kapalı, girişlerde c=0"],
                                    ["Kaynak terimi c=0'da sıfıra yakın; yanma başlamaz"],
                                    [("Ateşlemeyi açın ya da bir bölgeye c=1 yamalayın", "patch_region",
                                      {"field": "C", "value": 1})]))
        except Exception:  # noqa: BLE001
            pass
        if not getattr(m.run, "debug_level", "off") or getattr(m.run, "debug_level", "off") == "off":
            if any(f["oncelik"] == 1 for f in out):
                out.append(_finding(3, "OSCAR-DEBUG-KAPALI", "Debug kipi kapalı: alan min/max konumları ve yığın izi "
                                                             "yok", "kurulum",
                                    oneriler=[("Bir sonraki koşu için debug 'on' açın", "set_debug_mode",
                                               {"level": "on"})]))
    out.sort(key=lambda f: (f["oncelik"], f["asama"] == "kurulum", f["kod"]))
    # aynı kod + başlık tekrarlarını birleştir
    seen, uniq = set(), []
    for f in out:
        k = (f["kod"], f["baslik"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(f)
    return uniq


def _plan(bulgular: list) -> list:
    plan, seen = [], set()
    for f in bulgular:
        for o in f["oneriler"]:
            k = (o["arac"], json.dumps(o["args"], sort_keys=True), o["metin"])
            if k in seen:
                continue
            seen.add(k)
            plan.append({"adim": len(plan) + 1, "kod": f["kod"], "metin": o["metin"], "arac": o["arac"],
                         "args": o["args"]})
            if len(plan) >= 10:
                return plan
    return plan


def _status(facts, bulgular) -> str:
    job = facts["job"]
    scans = facts["scans"]
    main = next((s for s in scans if getattr(s, "is_solver", False)), None)
    if job and job["durum"] in ("starting", "running", "stopping"):
        if job.get("takildi"):
            return "takildi"
        if main is not None and main.mtime and time.time() - main.mtime > LOG_STALL_SEC:
            return "takildi"
        if any(f["kod"] == "OSCAR-IRAKSAMA" for f in bulgular):
            return "iraksadi"
        return "calisiyor"
    if any(s.fatal or s.signal or s.dll or s.mpi or s.py_exc for s in scans):
        return "coktu"
    if job:
        if job["durum"] == "cancelled":
            return "iptal"
        if job["durum"] in ("error", "lost"):
            return "coktu"
    if any(f["kod"] == "OSCAR-IRAKSAMA" for f in bulgular):
        return "iraksadi"
    if main is not None:
        if main.converged_at:
            return "yakinsadi"
        if main.ended:
            return "bitti"
        if main.mtime and time.time() - main.mtime < LOG_STALL_SEC:
            return "calisiyor"
    if job and job["durum"] == "done":
        return "bitti"
    return "bilinmiyor"


def build_report(case_dir, job_dir=None, logs=None, max_lines: int = MAX_LINES_DEFAULT) -> dict:
    facts = collect(case_dir, job_dir, logs, max_lines)
    bulgular = diagnose(facts)
    durum = _status(facts, bulgular)
    scans = facts["scans"]
    main = next((s for s in scans if getattr(s, "is_solver", False)), None)
    hatalar, uyarilar = [], []
    for sc in scans:
        for ft in sc.fatal:
            hatalar.append({"asama": sc.app, "satir": ft["satir"], "metin": ft["metin"][:1500]})
        if sc.signal:
            hatalar.append({"asama": sc.app, "satir": sc.signal["satir"], "metin": sc.signal["metin"]})
        for e in sc.py_exc:
            hatalar.append({"asama": sc.app, "satir": e["satir"], "metin": f"{e['tur']}: {e['metin']}"})
        for e in sorted(sc.warnings.values(), key=lambda e: -e["sayi"])[:15]:
            uyarilar.append({"asama": sc.app, **e})
    failed = next((s for s in scans if s.around), None)
    sonuc, artiklar, alanlar, fgm, ek = {}, {}, {}, {}, {}
    if main is not None:
        spi = main.secs_per_iter()
        sonuc = {"log": str(main.path), "iterasyon_sayisi": main.iters,
                 "son_iterasyon": main.parser.iteration, "son_zaman": _num(main.last_time),
                 "yakinsadi_iter": main.converged_at, "bitti": main.ended, "sn_per_iter": _num(spi, 4),
                 "log_satir": main.lines, "log_kirpildi": main.truncated, "baslik": main.header}
        if facts["job"] and (facts["job"].get("meta") or {}).get("run_target") and spi and main.parser.iteration:
            kalan = int(facts["job"]["meta"]["run_target"]) - main.parser.iteration
            if kalan > 0 and durum == "calisiyor":
                sonuc["tahmini_kalan_s"] = round(kalan * spi, 1)
        artiklar = main.residual_summary()
        alanlar = {k: {kk: _num(vv) if isinstance(vv, float) else vv for kk, vv in v.items()}
                   for k, v in main.fields.items()}
        fgm = main.fgm
        ek = {"sinirlama": main.bounding, "lineer_cozucu_maxiter": main.lin_maxiter,
              "courant": {"max": _num(max((v for _, v in main.courant if _finite(v)), default=None)),
                          "son": _num(main.courant[-1][1]) if main.courant else None},
              "sureklilik_son": list(main.cont[-1]) if main.cont else None}
    mesh = next((s.mesh for s in scans if s.mesh), {})
    m, w = facts["model"], facts["writer"]
    n1 = sum(1 for f in bulgular if f["oncelik"] == 1)
    n2 = sum(1 for f in bulgular if f["oncelik"] == 2)
    lead = bulgular[0]["baslik"].rstrip(".") if bulgular else "sorun bulunmadı"
    durum_tr = {"calisiyor": "çalışıyor", "bitti": "bitti", "yakinsadi": "yakınsadı", "coktu": "çöktü",
                "iraksadi": "ıraksıyor", "takildi": "takılmış görünüyor", "iptal": "iptal edildi",
                "bilinmiyor": "durum bilinmiyor"}[durum]
    it = f", {main.parser.iteration}. iterasyon" if main is not None and main.iters else ""
    ozet = f"{facts['solver'] or 'çözücü'} {durum_tr}{it}; {n1} kritik, {n2} önemli bulgu. Öncelikli: {lead}."
    rep = {
        "schema": SCHEMA, "arac": "oscar", "uretildi": _now_iso(), "vaka": str(facts["case_dir"]),
        "durum": durum, "ozet": ozet, "cozucu": facts["solver"], "kararli": facts["steady"],
        "debug_kipi": getattr(m.run, "debug_level", "off") if m is not None else None,
        "is": facts["job"], "kurulum": _setup_summary(m, w), "sonuc": sonuc, "artiklar": artiklar,
        "alanlar": alanlar, "fgm": fgm, "ag": mesh, **ek,
        "hatalar": hatalar, "uyarilar": uyarilar,
        "cokme": ({"tur": main.signal["metin"] if main and main.signal else (hatalar[0]["metin"][:200] if hatalar
                                                                              else None),
                   "satir": (failed.around[0].split(":")[0] if failed and failed.around else None),
                   "yigin": main.stack if main else []} if durum == "coktu" else None),
        "loglar": [{"asama": s.app, "dosya": str(s.path), "rol": getattr(s, "role", ""), "satir": s.lines,
                    "boyut": s.size, "degisim": datetime.fromtimestamp(s.mtime).astimezone().isoformat(
                        timespec="seconds") if s.mtime else None} for s in scans],
        "bulgular": bulgular, "plan": _plan(bulgular),
        "hata_cevresi": {"log": str(failed.path), "satirlar": failed.around} if failed else None,
        "son_satirlar": {"log": str(main.path), "satirlar": list(main.tail)[-40:]} if main else (
            {"log": str(scans[0].path), "satirlar": list(scans[0].tail)[-40:]} if scans else None),
    }
    return rep


# ============================================================================================ çıktı
def to_markdown(rep: dict) -> str:
    L = [f"# OSCAR debug raporu", "", f"- **Durum:** {rep['durum']}", f"- **Özet:** {rep['ozet']}",
         f"- **Vaka:** `{rep['vaka']}`", f"- **Çözücü:** {rep.get('cozucu')}  |  debug kipi: {rep.get('debug_kipi')}",
         f"- **Üretildi:** {rep['uretildi']}"]
    job = rep.get("is")
    if job:
        L += [f"- **İş:** {job['job_id']} ({job['durum']}, çıkış kodu {job.get('cikis_kodu')}, "
              f"{job.get('gecen_s')} s, sahibi {job.get('sahip')})", "", "## Aşamalar", "",
              "| # | Aşama | Rol | Durum | Çıkış | Log |", "|---|---|---|---|---|---|"]
        for i, a in enumerate(job.get("asamalar") or []):
            L.append(f"| {i} | {a['ad']} | {a.get('rol')} | {a['durum']} | {a.get('cikis_kodu')} | "
                     f"`{Path(a['log']).name if a.get('log') else ''}` |")
    s = rep.get("sonuc") or {}
    if s:
        L += ["", "## Sonuç", "", f"iterasyon {s.get('son_iterasyon')} (logda {s.get('iterasyon_sayisi')}), "
              f"son zaman {s.get('son_zaman')}, yakınsama {s.get('yakinsadi_iter')}, End {s.get('bitti')}, "
              f"{s.get('sn_per_iter')} s/iter" + (f", tahmini kalan {s['tahmini_kalan_s']} s"
                                                if s.get("tahmini_kalan_s") else "")]
    L += ["", "## Bulgular", ""]
    if not rep["bulgular"]:
        L.append("Sorun bulunmadı.")
    for f in rep["bulgular"]:
        L.append(f"### [{f['onem']}] {f['kod']}: {f['baslik']}" + (f" ({f['asama']})" if f.get("asama") else ""))
        for k in f["kanit"]:
            if k:
                L.append(f"- kanıt: `{str(k)[:400]}`")
        for n in f["olasi_nedenler"]:
            L.append(f"- olası neden: {n}")
        for o in f["oneriler"]:
            L.append(f"- öneri: {o['metin']}" + (f" (araç `{o['arac']}` {json.dumps(o['args'], ensure_ascii=False)})"
                                                 if o.get("arac") else ""))
        L.append("")
    if rep.get("plan"):
        L += ["## Plan", ""] + [f"{p['adim']}. {p['metin']}" + (f" (`{p['arac']}`)" if p['arac'] else "")
                                for p in rep["plan"]] + [""]
    if rep.get("artiklar"):
        L += ["## Artıklar", "", "| Denklem | ilk | min | son | eğim (log10/100 it) |", "|---|---|---|---|---|"]
        for k, d in rep["artiklar"].items():
            L.append(f"| {k} | {d['ilk']} | {d['min']} | {d['son']} | {d.get('egim_log10_100iter')} |")
        L.append("")
    if rep.get("alanlar"):
        L += ["## Alan uç değerleri", "", "| Alan | min | yer | max | yer |", "|---|---|---|---|---|"]
        for k, d in rep["alanlar"].items():
            L.append(f"| {k} | {d.get('min')} | {d.get('min_yer') or ''} | {d.get('max')} | {d.get('max_yer') or ''} |")
        L.append("")
    hc = rep.get("hata_cevresi")
    if hc:
        L += ["## Hata çevresi", "", f"`{hc['log']}`", "", "```"] + hc["satirlar"][-60:] + ["```", ""]
    st = rep.get("son_satirlar")
    if st:
        L += ["## Son satırlar", "", f"`{st['log']}`", "", "```"] + st["satirlar"][-30:] + ["```", ""]
    return "\n".join(L)


def write_report(case_dir, job_dir=None, logs=None, out_dir=None) -> dict:
    case_dir = Path(case_dir)
    rep = build_report(case_dir, job_dir, logs)
    od = Path(out_dir) if out_dir else case_dir
    od.mkdir(parents=True, exist_ok=True)
    jp, mp = od / REPORT_JSON, od / REPORT_MD
    rep["files"] = {"json": str(jp), "md": str(mp)}
    txt = json.dumps(rep, ensure_ascii=False, indent=1, default=str)
    jp.write_text(txt, encoding="utf-8")
    mp.write_text(to_markdown(rep), encoding="utf-8")
    try:
        arch = od / ARCHIVE_DIR
        arch.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        jid = (rep.get("is") or {}).get("job_id") or "log"
        (arch / f"{stamp}_{jid}.json").write_text(txt, encoding="utf-8")
        olds = sorted(arch.glob("*.json"))
        for p in olds[:-20]:
            p.unlink(missing_ok=True)
    except OSError:
        pass
    return rep


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="OSCAR debug raporu")
    ap.add_argument("case")
    ap.add_argument("--job")
    ap.add_argument("--log", action="append")
    ap.add_argument("--print", action="store_true", help="Markdown'u stdout'a da yaz")
    a = ap.parse_args(argv)
    rep = write_report(a.case, a.job, a.log)
    if a.print:
        sys.stdout.write(to_markdown(rep) + "\n")
    else:
        sys.stdout.write(rep["ozet"] + "\n" + rep["files"]["md"] + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
