"""Çözüm (Solution) hücresi: OSCAR (OpenFOAM v2106 Windows çalışma zamanı).

FoamStudio'nun `ui/mainwindow.calculate / _parallel_solver_jobs` dizisi taklit edilir:
  seri:      <bin>/<çözücü>.exe -case <vaka>
  paralel:   decomposePar -force -case <vaka>  [renumberMesh (mpiexec, -parallel)]
             <mpi>/mpiexec.exe -n N <bin>/<çözücü>.exe -parallel -case <vaka>   ->   reconstructPar -latestTime
  durdur:    nazik durdurma; parçalar birleştirilmez (wb_kosu.json "durduruldu")
  devam:     Kurulum değişmediyse vaka silinmez, decomposePar yapılmaz, son ortak kayıttan sürer
Ortam `foamstudio.core.foamenv.FoamInstallation.environment()` (WM_PROJECT_DIR, PATH vb.).
Günlük `foamstudio.core.logparse.SolverLogParser` ile çözülür (kalıntılar, yakınsama, ölümcül hata).
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from workbench.core import hpc
from workbench.core.registry import CellType

from .base import (tool_setting, launch_gui, publish, CellEngine, EngineCancelled, EngineContext, EngineError, EngineResult,
                   check_cancel, guarded, num, run_process, upstream_output)
from . import freestream as fsx
from .foamtools import latest_time_dir, read_counts, read_boundary, region_names
from .oscar_common import foamstudio_command, foamstudio_env, gui_dir, app_cmd, load_foamstudio, native, require_installation, find_installation, sanitize_key

STOP_FILE = "foamstudio.stop"     # = foamstudio casewriter.STOP_FILE (foamstudioStop abort fonksiyon objesi)
STOP_GRACE_S = 120.0              # nazik durdurmada çözücünün yazıp çıkması için azami bekleme (hücre ayarı stop_grace_s)

# fgmEWT'li durağan vakada yakınsama sonrası ortalama (designLoop specs/ornek_swirler.json: average_iterations 300).
# fgmEWT ile epsilon residualControl'dan çıkarıldığı için ölçüt artık sağlanabiliyor; ortalamasız durmak swirl_chamber'ı
# 2400 iterasyonluk çözüme göre ~-0.20 % kaydırıyordu (sınır 0.1 %).
EWT_AVERAGE_DEFAULT = 300

# Başlangıç alanı kaynağı (hücre ayarı init_source)
INIT_SOURCES = ("auto", "self", "linked", "none")
# Varsayılan: önceki sonuç kullanılmaz (olağan davranış). Önceki sonuçtan başlatma "Yerel Güncelleme" kipiyle ya da
# hücrede init_source seçilerek açılır (core/yerel_guncelleme.py).
INIT_SOURCE_DEFAULT = "none"
INIT_SOURCE_LABELS = {"auto": "Otomatik (önceki sonuç varsa ondan)", "self": "Bu hücrenin önceki sonucu",
                      "linked": "Bağlı çözüm hücresi", "none": "Varsayılan başlangıç değerleri"}
# Aktarımda geometri takibi (hücre ayarı init_geometry_follow): taşınan delik / kayan duvar saptanırsa alanlar
# geometriyle birlikte taşınır (alan_aktarim.aktar(geometri_takip=...)).
INIT_GEOMETRY_FOLLOW = ("auto", "off")
INIT_GEOMETRY_FOLLOW_DEFAULT = "auto"
INIT_GEOMETRY_FOLLOW_LABELS = {"auto": "Otomatik (taşınan delik / duvar saptanırsa alanı birlikte taşı)",
                               "off": "Kapalı (her hücre kendi konumundaki eski değeri alır)"}
PREV_DIR = "onceki_sonuc"          # <workdir>/onceki_sonuc: bu hücrenin bir önceki sonucu (son zaman + polyMesh)
PREV_INFO = "bilgi.json"
INVALID_MARK = "wb_sonuc_gecersiz"  # <case>/wb_sonuc_gecersiz: bu vakadaki sonuç sonraki koşuya başlangıç olmaz
MAP_REPORT = "alan_aktarim.json"   # alan_aktarim.aktar'ın <case>/ altına yazdığı rapor
# <case>/wb_kosu.json: son koşunun Kurulum girdi imzası, işlemci sayısı ve durumu. Durdurulan (ya da yarıda kalan)
# koşu, girdiler aynıysa bir sonraki güncellemede vaka silinmeden ve yeniden ayrıştırılmadan son ortak kayıttan sürer.
RUN_STATE = "wb_kosu.json"
RESUMABLE = ("durduruldu", "calisiyor")

_SKIP = re.compile(r"^(processor\d+|postProcessing|log\..*|foamstudio_residuals\.json|foamstudio\.stop)$")


def _copy_case(src: Path, dst: Path) -> None:
    """Kurulum vakasını kopyalar; sonuç zamanları (>0), processor*, postProcessing ve günlükler atlanır."""
    shutil.rmtree(dst, ignore_errors=True)

    def ignore(d, names):
        out = []
        if Path(d) == src / "constant":      # polyMesher yerel yeniden ağlamanın sakladığı eski ağ: çözüm vakasında gereksiz
            return [n for n in names if n == "polyMesh.onceki"]
        for n in names:
            p = Path(d) / n
            if Path(d) == src:
                if _SKIP.match(n):
                    out.append(n)
                    continue
                try:
                    if p.is_dir() and float(n) > 0:
                        out.append(n)
                except ValueError:
                    pass
        return out

    shutil.copytree(src, dst, ignore=ignore)


def init_source_of(settings) -> str:
    """Hücre ayarlarından başlangıç alanı kaynağı: "auto" | "self" | "linked" | "none".

    `init_source` açıkça (geçerli bir değerle) verilmişse o geçerlidir. Verilmemişse eski projelerdeki
    `init_from_previous` (true -> "auto", false -> "none") kullanılır; ikisi de yoksa "none" (olağan davranış:
    varsayılan başlangıç değerleri; açmak için Yerel Güncelleme kipi)."""
    st = settings or {}
    v = str(st.get("init_source") or "").strip().lower()
    if v in INIT_SOURCES:
        return v
    if "init_from_previous" in st:
        return "auto" if st.get("init_from_previous") else "none"
    return INIT_SOURCE_DEFAULT


def init_geometry_follow_of(settings) -> str:
    """Hücre ayarlarından geometri takibi: "auto" | "off" (geçersiz / verilmemiş değer "auto")."""
    v = (settings or {}).get("init_geometry_follow")
    if v is False:
        return "off"
    v = str(v or "").strip().lower()
    return v if v in INIT_GEOMETRY_FOLLOW else INIT_GEOMETRY_FOLLOW_DEFAULT


def _positive_time(name) -> bool:
    try:
        return float(name) > 0
    except (TypeError, ValueError):
        return False


def _has_polymesh(case: Path) -> bool:
    return (Path(case) / "constant" / "polyMesh").is_dir()


def region_args(case: Path) -> list[str]:
    """decomposePar / reconstructPar / renumberMesh'in çok bölgeli (CHT) vakadaki ek seçeneği."""
    return ["-allRegions"] if region_names(case) else []


def _mark_invalid(case: Path, reason: str) -> None:
    """Vakadaki sonucu "sonraki koşuya başlangıç olmaz" diye işaretler (onceki_sonuc korunur)."""
    try:
        (Path(case) / INVALID_MARK).write_text(reason + "\n", encoding="utf-8")
    except OSError:
        pass


def previous_result(workdir: Path) -> tuple[Path, str] | None:
    """<workdir>/onceki_sonuc geçerliyse (polyMesh + alanlı zaman dizini > 0) (dizin, zaman); değilse None."""
    prev = Path(workdir) / PREV_DIR
    if not _has_polymesh(prev):
        return None
    t = None
    try:
        t = str(json.loads((prev / PREV_INFO).read_text(encoding="utf-8")).get("time") or "") or None
    except (OSError, ValueError, AttributeError):
        t = None
    if not t or not (prev / t).is_dir():
        t = latest_time_dir(prev)
    if not t or not _positive_time(t) or not (prev / t).is_dir():
        return None
    return prev, t


def preserve_previous_result(workdir: Path, case: Path, log, solver: str = "") -> bool:
    """`case` silinmeden önce içindeki geçerli sonucu <workdir>/onceki_sonuc altına TAŞIR (kopyalamaz: vakalar birkaç
    GB, aynı birimde os.replace). Taşınan: son zaman dizini ve constant/polyMesh; yanına bilgi.json yazılır.

    Geçerli sonuç yoksa (hiç çözülmemiş, önceki koşu hatayla bitmiş, paralel sonuç birleştirilmemiş) var olan
    onceki_sonuc'a dokunulmaz. Eski onceki_sonuc ancak yenisi tümüyle hazır olunca silinir. True = taşındı."""
    workdir, case = Path(workdir), Path(case)
    prev, tmp = workdir / PREV_DIR, workdir / (PREV_DIR + ".yeni")
    if tmp.is_dir():        # yarıda kalmış bir taşıma: tamamsa (bilgi.json en son yazılır) ve eskisi yoksa onu kullan
        if not prev.exists() and (tmp / PREV_INFO).is_file():
            try:
                os.replace(tmp, prev)
            except OSError:
                pass
        shutil.rmtree(tmp, ignore_errors=True)
    if not case.is_dir():
        return False
    mark = case / INVALID_MARK
    if mark.is_file():
        try:
            why = mark.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            why = ""
        log("NOT: bu hücrenin son koşusunun sonucu başlangıç alanı olarak kullanılmayacak"
            + (f" ({why})" if why else "") + (f"; {PREV_DIR} korunuyor." if prev.is_dir() else "."))
        return False
    t = latest_time_dir(case)
    t_ok = bool(t) and _positive_time(t)
    t_proc = None
    for pd in sorted(case.glob("processor[0-9]*")):
        if pd.is_dir():
            t_proc = latest_time_dir(pd)
            break
    if t_proc and _positive_time(t_proc) and (not t_ok or float(t_proc) > float(t)):
        log(f"NOT: önceki paralel sonuç birleştirilmemiş (processor*/{t_proc}); başlangıç alanı için saklanmadı.")
        return False
    if not t_ok or not _has_polymesh(case):
        return False
    try:
        n_cells = read_counts(case).get("nCells")
    except Exception:  # noqa: BLE001
        n_cells = None
    try:
        (tmp / "constant").mkdir(parents=True)
        os.replace(case / "constant" / "polyMesh", tmp / "constant" / "polyMesh")
        os.replace(case / t, tmp / t)
        (tmp / PREV_INFO).write_text(json.dumps(
            {"time": t, "nCells": n_cells, "solver": solver or "", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "source_case": str(case)}, ensure_ascii=False, indent=1), encoding="utf-8")
        shutil.rmtree(prev, ignore_errors=True)
        if prev.exists():
            raise OSError(f"eski {PREV_DIR} silinemedi")
        os.replace(tmp, prev)
    except OSError as exc:
        log(f"UYARI: önceki sonuç {PREV_DIR} klasörüne taşınamadı ({exc}).")
        shutil.rmtree(tmp, ignore_errors=True)
        return False
    log(f"Önceki sonuç saklandı: {PREV_DIR} (t={t}" + (f", {n_cells} hücre" if n_cells else "") + ").")
    return True


# ---------------------------------------------------------------------- durdur / kaldığı yerden devam
def input_signature(setup_case: Path) -> str:
    """Kurulum vakasının (çözüme kopyalanan dosyalar: ağ, 0/, system/, foamstudio.json …) imzası.

    Dosya yolu + boyut + değişiklik zamanı; içerik okunmaz (ağ dosyaları GB olabilir). Kurulum hücresi vakayı yeniden
    yazınca imza değişir ve durdurulan çözüm kaldığı yerden sürdürülmez (baştan başlar)."""
    root = Path(setup_case)
    h = hashlib.sha1(str(root.resolve()).encode("utf-8", "replace"))
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        rel = d.relative_to(root)
        if d == root:            # _copy_case'in atladıkları: sonuç zamanları, processor*, günlükler
            dirnames[:] = [n for n in dirnames if not _SKIP.match(n) and not _positive_time(n)]
            filenames = [n for n in filenames if not _SKIP.match(n)]
        elif rel == Path("constant"):
            dirnames[:] = [n for n in dirnames if n != "polyMesh.onceki"]
        dirnames.sort()
        for n in sorted(filenames):
            try:
                s = (d / n).stat()
            except OSError:
                continue
            h.update(f"{(rel / n).as_posix()}|{s.st_size}|{s.st_mtime_ns}\n".encode("utf-8", "replace"))
    return h.hexdigest()


def read_run_state(case: Path) -> dict:
    try:
        d = json.loads((Path(case) / RUN_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def write_run_state(case: Path, **kw) -> None:
    """<case>/wb_kosu.json'u günceller (var olan anahtarlar korunur)."""
    d = read_run_state(case)
    d.update(kw)
    d["zaman"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        (Path(case) / RUN_STATE).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def processor_dirs(case: Path) -> list[Path]:
    """processor0..N-1 (sıralı ve eksiksizse); yoksa ya da numaralar delikliyse boş liste."""
    procs = [p for p in Path(case).glob("processor[0-9]*") if p.is_dir() and re.fullmatch(r"processor\d+", p.name)]
    if {p.name for p in procs} != {f"processor{i}" for i in range(len(procs))}:
        return []
    return sorted(procs, key=lambda p: int(p.name[9:]))


def _truthy(v, default: bool = True) -> bool:
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() not in ("0", "false", "hayır", "hayir", "no", "off", "kapali", "kapalı")


class SolutionLog:
    """Çözücü çıktısını izler: kalıntılar, yakınsama, ölümcül hata; günlüğe seyreltilmiş aktarım."""

    def __init__(self, fs, log, every: int = 10, start_iteration: int = 0, transient: bool = False):
        self.parser = fs.logparse.SolverLogParser(start_iteration=start_iteration, transient=transient)
        self.log = log
        self.every = max(1, every)
        self.last = None            # son IterationRecord
        self.converged_at = None
        self.fatal = None
        self.ended = False
        self.reports: dict = {}
        self._emit = True

    def feed(self, line: str) -> None:
        for ev in self.parser.feed(line):
            kind = ev[0]
            if kind == "iteration":
                self.last = ev[1]
            elif kind == "converged":
                self.converged_at = ev[1]
            elif kind == "fatal":
                self.fatal = ev[1]
            elif kind == "end":
                self.ended = True
            elif kind == "report":
                self.reports[ev[1].name] = ev[1]
        if line.startswith("Time = "):
            self._emit = (self.parser.iteration % self.every == 0) or self.parser.time_step <= 1
        if self._emit or self.parser.fatal_lines is not None or "solution converged" in line or "FOAM" in line:
            self.log(line)

    def close(self) -> None:
        for ev in self.parser.close():
            if ev[0] == "iteration":
                self.last = ev[1]
            elif ev[0] == "fatal":
                self.fatal = ev[1]


def request_graceful_stop(case: Path) -> None:
    """Çözücüye nazik durdurma: foamstudio.stop (abort fonksiyon objesi, writeNow) + controlDict stopAt writeNow."""
    try:
        (case / STOP_FILE).write_text("stop\n", encoding="utf-8")
    except OSError:
        pass
    cd = case / "system" / "controlDict"
    try:
        txt = cd.read_text(encoding="utf-8", errors="replace")
        new = re.sub(r"(?m)^(\s*stopAt\s+)\S+;", r"\g<1>writeNow;", txt, count=1)
        if new != txt:
            cd.write_text(new, encoding="utf-8")
    except OSError:
        pass


class _GracefulStop:
    """ctx.cancel kurulunca çözücüye nazik durdurma gönderir; `grace` sn içinde bitmezse `kill` olayını kurar
    (run_process süreç ağacını öldürür). solution_oscar_private'taki izleyici kalıbı."""

    def __init__(self, ctx, case: Path, grace: float):
        self.ctx, self.case, self.grace = ctx, case, float(grace)
        self.kill = threading.Event()
        self.done = threading.Event()
        self.requested = False
        self._t = threading.Thread(target=self._watch, daemon=True)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self._t.join(timeout=2)
        try:
            (self.case / STOP_FILE).unlink(missing_ok=True)
        except OSError:
            pass
        return False

    def _watch(self):
        while not self.done.is_set():
            if self.ctx.cancel.wait(0.1):
                self.requested = True
                self.ctx.log(f"Nazik durdurma: çözücü güncel adımı yazıp duracak (en çok {self.grace:g} s)")
                request_graceful_stop(self.case)
                if not self.done.wait(self.grace):
                    self.ctx.log("UYARI: çözücü nazik durdurmaya yanıt vermedi; süreç ağacı sonlandırılıyor")
                    self.kill.set()
                return


class OscarSolutionEngine(CellEngine):
    engine_id = "oscar_solution"
    cell_type = CellType.SOLUTION
    title = "MiHAD CFD Çözüm"
    input_types = (CellType.SETUP, CellType.SOLUTION)
    #: update() ayrık hücre işçisinde (MiHAD kapansa da çözüm sürer; CANLI_IZLEME_PLAN §3)
    detached_update = True

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        return src.type in (CellType.SETUP, CellType.SOLUTION)

    def validate(self, ctx) -> list[str]:
        msgs = []
        mode, _n = self.run_loc(ctx)
        if mode == "hpc":
            msgs += hpc.load_profile(ctx.settings).validate()
        try:
            fs = load_foamstudio(ctx.settings)
        except EngineError as exc:
            return [str(exc)]
        if mode == "hpc":
            return msgs                     # çözücü kümede çalışır; yerel OpenFOAM gerekmez
        inst = find_installation(ctx.settings, fs)
        if inst is None:
            msgs.append("OpenFOAM çalışma zamanı bulunamadı (Seçenekler > MiHAD CFD çözücü klasörü).")
        elif self.nprocs(ctx) > 1 and not inst.parallel_available:
            msgs.append("Çok çekirdekli çalıştırma MS-MPI'li MiHAD CFD kurulumu gerektirir.")
        return msgs

    def run_loc(self, ctx) -> tuple[str, int]:
        """Çalıştırma konumu: ("serial" | "parallel" | "hpc", işlemci sayısı >= 1)."""
        mode, n = hpc.run_location(ctx.cell.settings, ctx.params, default_mode="serial", default_n=1)
        return mode, max(1, n)

    def nprocs(self, ctx) -> int:
        return self.run_loc(ctx)[1]

    def available_parameters(self, ctx) -> list[dict]:
        st = ctx.cell.settings or {}
        m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        out = [{"key": "iterations", "name": "İterasyon sayısı (üst sınır)", "value": st.get("iterations", 200),
                "unit": "", "direction": "input"},
               {"key": "nprocs", "name": "İşlemci sayısı", "value": st.get("nprocs", 1), "unit": "", "direction": "input"},
               {"key": "average_iterations", "name": "Yakınsama sonrası ortalama (iterasyon)",
                "value": st.get("average_iterations", EWT_AVERAGE_DEFAULT), "unit": "", "direction": "input"},
               {"key": "iterations_done", "name": "Yapılan iterasyon", "value": m.get("iterations_done", 0), "unit": "",
                "direction": "output"},
               {"key": "converged", "name": "Yakınsadı (1/0)", "value": m.get("converged", 0), "unit": "",
                "direction": "output"},
               {"key": "init_mapped", "name": "Başlangıç alanı önceki sonuçtan aktarıldı (1/0)",
                "value": m.get("init_mapped", 0), "unit": "", "direction": "output"}]
        for k, v in m.items():
            if k.startswith("res_"):
                out.append({"key": k, "name": f"Son kalıntı {k[4:]}", "value": v, "unit": "", "direction": "output"})
        return out

    # ------------------------------------------------------------------ ön hazırlık
    def _linked_source(self, ctx, quiet: bool = False) -> tuple[Path, str] | None:
        """Bağlı (üst) Çözüm hücresinin sonucu: (vaka dizini, zaman) ya da None."""
        prev_cell, prev_case = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))
        if not prev_cell:
            return None
        prev_time = (prev_cell.outputs or {}).get("latest_time")
        if not prev_time or not (Path(prev_case) / str(prev_time)).is_dir():
            # vaka MiHAD'da sürdürülmüş olabilir: kayıtlı zaman silinmiştir, en yeni sonuç kullanılır
            prev_time = latest_time_dir(prev_case)
        if not prev_time or not _positive_time(prev_time) or not (Path(prev_case) / str(prev_time)).is_dir():
            if not quiet:
                ctx.log("NOT: bağlı çözüm hücresinin sonuç zaman dizini yok.")
            return None
        return Path(prev_case), str(prev_time)

    def _initial_fields(self, ctx, inst, case: Path, env, mode: str, setup_case: Path,
                        geometry_follow: str = INIT_GEOMETRY_FOLLOW_DEFAULT) -> tuple[str, str, bool]:
        """Başlangıç alanını `mode`'a (init_source) göre önceki bir sonuçtan `case/0`'a aktarır.

        `geometry_follow` (init_geometry_follow): "auto" = taşınan geometri / kayan duvar saptanırsa alanlar
        geometriyle birlikte taşınır; "off" = her hücre kendi konumunda örneklenir.

        Dönüş: (kullanılan kaynak "self" | "linked" | "none", rapor yolu ya da "", aktarıldı mı).
        Aktarım `workbench.engines.alan_aktarim.aktar` ile yapılır (OpenFOAM gerektirmez; HPC kipinde de çalışır).
        Başarısız olursa UYARI yazılır, `case/0` Kurulum vakasından geri yüklenir; yalnız bağlı kaynakta ve mapFields
        varsa eski mapFields yolu denenir; o da olmazsa varsayılan başlangıç alanıyla devam edilir."""
        if mode == "none":
            return "none", "", False
        if region_names(case):
            ctx.log("NOT: çok bölgeli (CHT) vakada önceki sonuçtan başlangıç alanı aktarılmaz; Kurulum'un başlangıç "
                    "değerleri kullanılıyor.")
            return "none", "", False
        src, kind = None, "none"
        if mode in ("auto", "linked"):
            src = self._linked_source(ctx)
            kind = "linked" if src else "none"
        if src is None and mode in ("auto", "self"):
            src = previous_result(ctx.workdir)
            kind = "self" if src else "none"
        if src is None:
            ctx.log({"self": "NOT: bu hücrenin saklanmış önceki sonucu yok; varsayılan başlangıç alanı kullanılacak.",
                     "linked": "NOT: bağlı çözüm hücresi sonucu yok; varsayılan başlangıç alanı kullanılacak.",
                     }.get(mode, "Başlangıç alanı: önceki sonuç yok; varsayılan başlangıç değerleri kullanılacak."))
            return "none", "", False
        src_case, src_time = src
        nereden = "bağlı çözüm hücresinden" if kind == "linked" else "bu hücrenin önceki sonucundan"
        ctx.log(f"Başlangıç alanı {nereden} aktarılıyor (t={src_time}, kaynak: {src_case}) …")
        try:
            mod = importlib.import_module("workbench.engines.alan_aktarim")   # geç içe aktarma: scipy yoksa yalnız uyarı
            rep = mod.aktar(src_case, src_time, case, dst_time="0", log=ctx.log, cancel=ctx.cancel,
                            geometri_takip=geometry_follow) or {}
            check_cancel(ctx)
        except EngineCancelled:
            raise
        except Exception as exc:  # noqa: BLE001  - AktarimHatasi, ImportError (modül / scipy yok), beklenmeyen hata
            check_cancel(ctx)
            ctx.log(f"UYARI: başlangıç alanı aktarılamadı ({type(exc).__name__}: {exc}).")
            self._restore_zero(ctx, case, setup_case)
            if kind == "linked" and inst is not None and inst.has_app("mapFields"):
                if self._map_fields(ctx, inst, case, env, src_case, src_time):
                    return "linked", "", True
            if kind == "self":      # saklanan sonuç bu koşu başarıyla bitene dek korunur (bkz. preserve_previous_result)
                _mark_invalid(case, "önceki sonuçtan aktarım başarısız; koşu varsayılan başlangıç alanıyla yapıldı")
            ctx.log("Varsayılan başlangıç alanıyla devam ediliyor.")
            return "none", "", False
        alanlar = rep.get("alanlar") or []
        atlanan = rep.get("atlanan") or []
        ctx.log(f"Başlangıç alanı {nereden} aktarıldı (t={src_time}): {len(alanlar)} alan; "
                f"{rep.get('n_hucre_eski', '?')} → {rep.get('n_hucre_yeni', '?')} hücre; "
                f"kopya {rep.get('n_kopya', 0)}, enterpolasyon {rep.get('n_enterpolasyon', 0)}, "
                f"dışarıda {rep.get('n_disarida', 0)} hücre; {num(rep.get('sure_s'), 0.0):.1f} s.")
        if rep.get("geometri_takip"):
            ctx.log(f"Geometri takibi: {len(rep.get('tasinan') or [])} taşınan bölge, "
                    f"{rep.get('n_tasinan_hucre', 0)} hücrenin kaynağı ötelendi, "
                    f"{rep.get('n_duvar_duzeltme', 0)} hücrede duvar uzaklığı korundu.")
        if atlanan:
            ctx.log("NOT: aktarılmayan alanlar (varsayılan değerleriyle kaldı): " + ", ".join(
                f"{a.get('ad', '?')} ({a.get('neden', '')})" if isinstance(a, dict) else str(a) for a in atlanan[:30]))
        report = case / MAP_REPORT
        return kind, (str(report) if report.is_file() else ""), True

    @staticmethod
    def _restore_zero(ctx, case: Path, setup_case: Path) -> None:
        """Yarıda kalan aktarım `0/`'ı karışık bırakmasın: `0/` Kurulum vakasından yeniden kopyalanır."""
        src = Path(setup_case) / "0"
        if not src.is_dir():
            return
        try:
            shutil.rmtree(case / "0", ignore_errors=True)
            shutil.copytree(src, case / "0")
        except OSError as exc:
            ctx.log(f"UYARI: 0/ Kurulum vakasından geri yüklenemedi ({exc}).")

    def _map_fields(self, ctx, inst, case: Path, env, prev_case: Path, prev_time: str) -> bool:
        """Eski yol: OpenFOAM mapFields (yalnız bağlı çözüm hücresi kaynağı ve mapFields kuruluysa)."""
        (case / "system").mkdir(exist_ok=True)
        (case / "system" / "mapFieldsDict").write_text(
            "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       dictionary;\n"
            "    object      mapFieldsDict;\n}\n\npatchMap ();\ncuttingPatches ();\n", encoding="utf-8")
        same = (read_counts(prev_case).get("nCells") == read_counts(case).get("nCells")
                and [p["name"] for p in read_boundary(prev_case)] == [p["name"] for p in read_boundary(case)])
        args = [native(prev_case), "-sourceTime", str(prev_time), "-case", native(case)]
        if same:
            args.insert(-2, "-consistent")
        rc = run_process(app_cmd(inst, "mapFields", args), cwd=case, env=env, log=ctx.log, cancel=ctx.cancel,
                         log_file=case / "log.mapFields")
        check_cancel(ctx)
        if rc != 0:
            ctx.log(f"UYARI: mapFields başarısız (kod {rc}); varsayılan başlangıç alanıyla devam.")
            return False
        ctx.log(f"Başlangıç alanı önceki çözümden eşlendi (mapFields, t={prev_time}, "
                f"{'tutarlı' if same else 'enterpolasyon'}).")
        return True

    # ------------------------------------------------------------------ güncelle
    # ------------------------------------------------------------------ düzenle = vakayı FoamStudio'da aç
    def edit(self, ctx):
        """Çözüm hücresi: vakayı (çözülmüşse sonuçlarıyla) FoamStudio'da açar — kalıntılar, raporlar, alanlar."""
        case = (ctx.cell.outputs or {}).get("case_dir")
        if not case or not os.path.isdir(case):
            _c, case = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not case or not os.path.isdir(case):
            raise EngineError("Vaka dizini yok; önce Kurulum hücresini güncelleyin.")
        cmd = foamstudio_command(ctx.settings, case)
        ctx.log("> " + " ".join(cmd))
        launch_gui(cmd, env=foamstudio_env(ctx.settings, cores=self._gui_cores(ctx)), cwd=gui_dir(ctx.settings))
        return None                          # ayar geri alınmaz (yalnız izleme)

    def _gui_cores(self, ctx) -> int | None:
        """MiHAD CFD'ye geçirilecek işlemci sayısı: hücrenin Çalıştırma Konumu (yerel seri/paralel); HPC'de yok."""
        mode, n = self.run_loc(ctx)
        return None if mode == "hpc" else n

    def watch(self, ctx, job):
        """Süren çözüm işini MiHAD CFD'de izleme kipinde aç (DETJOB_WATCH; kalıntı/rapor geçmişi + canlı)."""
        w = dict(getattr(job, "watch", None) or {})
        case = w.get("case_dir") or str(ctx.workdir / "case")
        if not os.path.isdir(case):
            raise EngineError("Çözüm vakası henüz hazırlanmadı; biraz sonra yeniden deneyin.")
        cmd = foamstudio_command(ctx.settings, case)
        env = foamstudio_env(ctx.settings, cores=self._gui_cores(ctx))
        env.pop("DESIGNLOOP_SAVE_TO", None)
        env["DETJOB_WATCH"] = str(getattr(job, "job_dir", job))
        ctx.log("> " + " ".join(cmd) + f"   (izleme: DETJOB_WATCH={env['DETJOB_WATCH']})")
        return launch_gui(cmd, env=env, cwd=gui_dir(ctx.settings))

    @guarded
    def update(self, ctx) -> EngineResult:
        fs = load_foamstudio(ctx.settings)
        mode, nprocs = self.run_loc(ctx)
        on_hpc = mode == "hpc"
        prof = hpc.load_profile(ctx.settings) if on_hpc else None
        # HPC: yerel OpenFOAM gerekmez (başlangıç alanı aktarımı OpenFOAM'sız çalışır)
        inst = find_installation(ctx.settings, fs) if on_hpc else require_installation(ctx.settings, fs)
        st = ctx.cell.settings or {}
        ctx.log("Çalıştırma konumu: " + hpc.describe(mode, nprocs, prof))
        setup_cell, setup_case = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not setup_case or not Path(setup_case).is_dir():
            raise EngineError("Üst hücrede kurulmuş vaka yok (önce Kurulum hücresini güncelleyin).")
        solver = (setup_cell.outputs or {}).get("solver") or ""
        case = ctx.workdir / "case"
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        # FoamStudio'nun bu vakada kendi başlattığı (ayrık) hesap sürüyorsa vaka silinip yeniden kurulmaz
        try:
            from workbench.core import detjob
            own = detjob.find_active(case) if (case / detjob.DIRNAME).is_dir() else None
        except Exception:  # noqa: BLE001
            own = None
        if own is not None:
            raise EngineError(f"Bu çözüm vakasında MiHAD CFD'den başlatılmış bir hesap sürüyor ({own.title or own.job_id}); "
                              "önce onu MiHAD CFD'de durdurun ya da bitmesini bekleyin.")
        iters = (ctx.params or {}).get("iterations", st.get("iterations"))
        signature = input_signature(Path(setup_case))
        # durdurulan koşu, Kurulum girdileri aynıysa kaldığı yerden sürer: vaka silinmez, yeniden ayrıştırılmaz
        resume = None if on_hpc else self._resume_plan(ctx, fs, inst, case, signature, nprocs, iters)
        init_mode = init_source_of(st)
        if resume is None:
            # başlangıç alanı kaynağı; bu hücrenin önceki sonucu gerekebilecekse vaka silinmeden önce saklanır (taşınır)
            if init_mode == "self" or (init_mode == "auto" and self._linked_source(ctx, quiet=True) is None):
                if inst is not None:
                    self._reconstruct_for_seed(ctx, inst, case)
                preserve_previous_result(ctx.workdir, case, ctx.log,
                                         solver=(ctx.cell.outputs or {}).get("solver") or solver)
            _copy_case(Path(setup_case), case)
        publish(ctx, phase="prepare", gui_ready=True, case_dir=case)
        # modeli çözüm ayarlarıyla yeniden yaz (iterasyon, çekirdek sayısı -> controlDict, decomposeParDict)
        model = fs.model.CaseModel.load(case)
        if iters is not None:
            model.run.iterations = int(round(float(iters)))
        model.run.cores = nprocs
        pick = None if on_hpc else getattr(inst, "decomposition_method", None)   # Linux: scotch yoksa hierarchical
        if nprocs > 1 and pick is not None:
            m0 = getattr(model.run, "decomposition_method", "scotch")
            m1 = pick(m0)
            if m1 != m0:
                ctx.log(f"NOT: '{m0}' ayrıştırma yöntemi bu OpenFOAM'da yok; '{m1}' kullanılıyor.")
                model.run.decomposition_method = m1
        info = fs.polymesh.read_mesh_info(case)
        if on_hpc:          # küme: Linux OpenFOAM (lib*.so), profildeki sürüm
            w = fs.casewriter.CaseWriter(model, case, mesh=info, version=prof.foam_version or "v2106", windows=False)
        else:
            w = fs.casewriter.CaseWriter(model, case, mesh=info, version=inst.version, windows=inst.windows_binaries)
        if solver and solver != w.solver:   # Kurulum çıktısı eski kalmış olabilir (model FoamStudio'da değişti)
            ctx.log(f"NOT: vaka modeli {w.solver} gerektiriyor (Kurulum hücresi {solver} demişti); {w.solver} kullanılıyor.")
        solver = w.solver or solver
        flags = [] if on_hpc else list(getattr(inst, "solver_flags", []) or [])
        self._set_average(ctx, model, w, flags)
        self._set_live(ctx, model, w, None if on_hpc else inst)
        if resume is not None:
            w.restart_time = resume["time"]          # startFrom startTime; renumberMesh yapılmaz
            w.write_system(end_time=resume["end"])   # iterasyon üst sınırı toplamdır: kaldığı yerden sınıra kadar
        else:
            w.write_system()
        fsx.inject_functions(case)       # Kurulum'un ek fonksiyon objeleri (forceCoeffs) controlDict'e yeniden bağlanır
        model.save(case)
        if not on_hpc:
            if not inst.has_app(solver):
                raise EngineError(f"Çözücü bulunamadı: {inst.exe(solver)}")
            if getattr(w, "radiation_on", False) and not inst.has_lib("fgmRadiation"):
                raise EngineError(f"Işınım açık ama {w.lib_name('fgmRadiation')} kurulumda yok: {inst.bin_dir}. "
                                  "Kütüphaneyi kurun ya da Models > Radiation ayarını kapatın.")
            if getattr(w, "soot_on", False) and not inst.has_lib("fgmSoot"):
                raise EngineError(f"İs modeli açık ama {w.lib_name('fgmSoot')} kurulumda yok: {inst.bin_dir}. "
                                  "Kütüphaneyi kurun ya da Models > Soot ayarını kapatın.")
            emis = getattr(model.models, "emissions", None)      # emekli çözücülerin modelinde yok
            if emis is not None and emis.enabled and not inst.has_lib("fgmEmissions"):
                raise EngineError(f"Emisyon hesabı açık ama {w.lib_name('fgmEmissions')} kurulumda yok: "
                                  f"{inst.bin_dir}. Kütüphaneyi kurun ya da Models > Emissions ayarını kapatın.")
            if nprocs > 1 and not inst.parallel_available:
                raise EngineError("Çok çekirdekli çalıştırma için MS-MPI'li MiHAD CFD kurulumu gerekli.")
        env = inst.environment() if inst is not None else None
        logfile = case / f"log.{solver}"
        start_iteration = 0
        if resume is not None:
            init_used, init_report, init_mapped = "devam", "", False
            try:
                self._prepare_resume(ctx, inst, w, case, env, resume, nprocs)
            except EngineCancelled:
                raise
            except Exception as exc:
                write_run_state(case, durum="hata")
                _mark_invalid(case, f"kaldığı yerden devam hazırlığı başarısız: {str(exc)[:200]}")
                raise
            if w.steady:
                start_iteration = int(round(float(resume["time"]) / resume["dt"]))
            if logfile.is_file():       # önceki parçanın günlüğü korunur (run_process günlüğü baştan yazar)
                try:
                    os.replace(logfile, case / f"log.{solver}.onceki")
                except OSError:
                    pass
        else:
            # decomposePar / HPC yüklemesinden önce: 0/ aktarılmış alanları taşımalı. Bundan sonra bu motorda 0/'ı
            # yeniden yazan adım yoktur (potentialFoam / setFields yalnız MiHAD CFD arayüzünden çalışır).
            init_used, init_report, init_mapped = self._initial_fields(ctx, inst, case, env, init_mode,
                                                                       Path(setup_case), init_geometry_follow_of(st))
            if init_mapped and getattr(getattr(model, "init", None), "method", "") == "hybrid":
                ctx.log("NOT: Kurulum'da hibrit başlatma (potentialFoam) seçili; başlangıç alanı önceki sonuçtan "
                        "aktarıldığı için uygulanmaz.")
        check_cancel(ctx)
        slog = SolutionLog(fs, ctx.log, every=int(st.get("log_every", 10)), start_iteration=start_iteration,
                           transient=not w.steady)
        cn = native(case)
        if flags:       # writeFinal fonksiyon objesi kapalı: son iterasyonda yazılması için writeInterval = üst sınır
            cd = case / "system" / "controlDict"
            txt = cd.read_text(encoding="utf-8", errors="replace")
            n_it = int(model.run.iterations)
            cd.write_text(re.sub(r"(?m)^(\s*writeInterval\s+)\S+;", rf"\g<1>{n_it};", txt, count=1), encoding="utf-8")
        grace = num(st.get("stop_grace_s"), STOP_GRACE_S)
        if not on_hpc:
            self._retention(ctx, fs, w, "begin")
        try:
            (case / STOP_FILE).unlink(missing_ok=True)       # eski durdurma işareti yeni koşuyu durdurmasın
        except OSError:
            pass
        if not on_hpc:
            write_run_state(case, imza=signature, nprocs=nprocs, durum="hazirlaniyor", solver=solver)
        try:
            if on_hpc:
                rc = self._run_hpc(ctx, prof, w, solver, nprocs, case, slog)
            elif nprocs == 1:
                write_run_state(case, durum="calisiyor")
                publish(ctx, phase="solver", log=logfile, solver=solver, start_iteration=start_iteration,
                        transient=not w.steady)
                with self._retention_watch(ctx, w), _GracefulStop(ctx, case, grace) as gs:
                    rc = run_process(app_cmd(inst, solver, [*flags, "-case", cn]), cwd=case, env=env, log=slog.feed,
                                     cancel=gs.kill, log_file=logfile)
                if gs.kill.is_set():
                    _mark_invalid(case, "çözücü zorla sonlandırıldı")
                if ctx.cancel.is_set():
                    raise EngineCancelled()
            else:
                rc = self._parallel(ctx, inst, w, solver, nprocs, case, env, slog, logfile, grace=grace,
                                    decompose=resume is None, start_iteration=start_iteration)
        except EngineCancelled:
            if not on_hpc and read_run_state(case).get("durum") == "calisiyor":
                write_run_state(case, durum="durduruldu")
                if not (case / INVALID_MARK).is_file():
                    self._retention(ctx, fs, w, "prune")
                ctx.log("Koşu durduruldu; vaka olduğu gibi bırakıldı" + (" (paralel parçalar birleştirilmedi)"
                        if nprocs > 1 else "") + ". Hücre yeniden güncellenince Kurulum değişmediyse son kayıttan "
                        "devam edilir.")
            raise
        except Exception as exc:        # decomposePar / reconstructPar / küme hatası: sonuç başlangıç alanı olmasın
            _mark_invalid(case, f"koşu hatayla bitti: {str(exc)[:200]}")
            if not on_hpc:
                write_run_state(case, durum="hata")
            raise
        if not on_hpc:
            write_run_state(case, durum="tamam" if (rc == 0 and not slog.fatal) else "hata")
        if slog.fatal or rc != 0:
            _mark_invalid(case, "çözücü hatayla bitti")
        if flags and rc == 0 and not slog.fatal and not ctx.cancel.is_set():
            from .foam_fallback import write_surface_reports
            write_surface_reports(case, tool_setting(ctx.settings, "mesher_dir"), ctx.log)
        slog.close()
        averaged = False
        if not flags and not region_names(case) and rc == 0 and not slog.fatal and w.average_iterations() and slog.converged_at is not None:
            from .foam_fallback import write_mean_reports
            try:
                averaged = bool(write_mean_reports(case, tool_setting(ctx.settings, "mesher_dir"), ctx.log))
            except Exception as exc:  # noqa: BLE001  - anlık rapor değerleriyle devam
                ctx.log(f"UYARI: ortalama alanlardan rapor hesaplanamadı ({exc}); anlık değerler kullanılıyor.")
        check_cancel(ctx)
        if slog.fatal:
            raise EngineError("Çözücü ölümcül hata verdi: " + " ".join(
                [l.strip() for l in slog.fatal.splitlines() if l.strip()][:3])[:300])
        if rc != 0:
            raise EngineError(f"{solver} başarısız (çıkış kodu {rc}); bkz. {logfile}")
        if not on_hpc:
            self._retention(ctx, fs, w, "prune")
        t = latest_time_dir(case) or "0"
        # koşu başarılı: bu vakadaki sonuç artık en güncel; saklanan önceki sonuç gereksiz (disk yeri geri verilir)
        try:
            (case / INVALID_MARK).unlink(missing_ok=True)
        except OSError:
            pass
        if _positive_time(t) and (ctx.workdir / PREV_DIR).is_dir():
            shutil.rmtree(ctx.workdir / PREV_DIR, ignore_errors=True)
            ctx.log(f"{PREV_DIR} silindi (yeni sonuç hazır: t={t}).")
        converged = slog.converged_at is not None
        metrics: dict = {"iterations_done": float(slog.parser.iteration), "converged": 1.0 if converged else 0.0,
                         "init_mapped": 1.0 if init_mapped else 0.0}
        if slog.last is not None:
            for label, v in slog.last.residuals.items():
                metrics["res_" + sanitize_key(label)] = float(v)
        outputs = {"case_dir": str(case), "log": str(logfile), "latest_time": t, "converged": converged,
                   "averaged_reports": averaged, "init_source_used": init_used, "init_report": init_report,
                   "solver": solver, "model": str(case / fs.model.PROJECT_FILE), "metrics": metrics}
        msg = (f"{solver}: {int(metrics['iterations_done'])} iterasyon, "
               + ("yakınsadı" if converged else "yakınsama ölçütü sağlanmadı"))
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    @staticmethod
    @contextmanager
    def _retention_watch(ctx, w):
        """Çözücü koşarken eski sonuçları siler (foamstudio.core.retention.Watcher); emekli çözücülerde yok."""
        mod = getattr(load_foamstudio(ctx.settings), "retention", None)
        if mod is None:
            yield
            return
        with mod.Watcher(w) as watcher:
            yield
        if watcher.removed:
            ctx.log(f"Koşu sırasında eski sonuçlar silindi (son {watcher.keep} saklandı): "
                    + ", ".join(watcher.removed))

    @staticmethod
    def _retention(ctx, fs, w, step: str) -> None:
        """Yalnız son N sonucu sakla (foamstudio.core.retention begin / prune); emekli çözücülerde yok."""
        mod = getattr(fs, "retention", None)
        if mod is None:
            return
        try:
            removed = getattr(mod, step)(w)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            ctx.log(f"UYARI: eski sonuçlar temizlenemedi ({exc}).")
            return
        if removed:
            ctx.log(f"Eski sonuçlar silindi (son {mod.keep_count(w.m.run)} saklandı): " + ", ".join(removed))

    def _set_average(self, ctx, model, w, flags: list) -> None:
        """Yakınsama sonrası ortalama: hücre ayarı/parametresi varsa o; yoksa fgmEWT'li durağan vakada (FoamStudio'da 0
        bırakılmışsa) EWT_AVERAGE_DEFAULT. Diğer vakalarda FoamStudio modelindeki değer korunur."""
        res = model.residuals
        v = (ctx.params or {}).get("average_iterations", (ctx.cell.settings or {}).get("average_iterations"))
        if v not in (None, ""):
            res.average_iterations = max(0, int(round(num(v, 0))))
        elif w.steady and w.ewt and not int(getattr(res, "average_iterations", 0) or 0):
            res.average_iterations = EWT_AVERAGE_DEFAULT
            ctx.log(f"NOT: fgmEWT'li durağan vaka: yakınsama ölçütü sağlanınca {EWT_AVERAGE_DEFAULT} iterasyon daha "
                    "çözülüp ortalama alınacak (Çözüm hücresi > Yakınsama sonrası ortalama).")
        if w.steady and w.ewt and w.residual_control() and not w.average_iterations():
            ctx.log("UYARI: fgmEWT ile epsilon yakınsama ölçütünde değil; ortalama kapalıyken çözüm ölçüt sağlanır "
                    "sağlanmaz ortalamasız durur (metriklerde ~0.2 % sapma görülebilir).")
        if flags and w.average_iterations():
            ctx.log("UYARI: bu OpenFOAM kurulumunda fonksiyon objeleri kapalı; yakınsama sonrası ortalama ve erken "
                    "durdurma çalışmaz, çözüm iterasyon üst sınırına kadar sürer.")

    def _set_live(self, ctx, model, w, inst) -> None:
        """Canlı alan kanalı: çözücü seçilen alanları seçilen yüzeyde belleğe kopyalar, MiHAD CFD grafiği oradan
        okur (dosya yok). Hücre ayarları (isteğe bağlı) FoamStudio modelindeki `live` değerlerini ezer:
        live_enabled, live_interval, live_fields ("U p T"), live_plane ("px py pz nx ny nz"), live_patches ("a b")."""
        live = getattr(model, "live", None)
        if live is None:
            return
        st = ctx.cell.settings or {}
        if st.get("live_enabled") not in (None, ""):
            live.enabled = str(st["live_enabled"]).strip().lower() not in ("0", "false", "hayır", "hayir", "no", "off")
        if st.get("live_interval") not in (None, ""):
            live.interval = max(1, int(round(num(st["live_interval"], live.interval))))
        fields = st.get("live_fields")
        if fields:
            live.fields = fields.replace(",", " ").split() if isinstance(fields, str) else [str(f) for f in fields]
        plane, patches = st.get("live_plane"), st.get("live_patches")
        if plane:
            v = [num(x, 0.0) for x in (plane.replace(",", " ").split() if isinstance(plane, str) else plane)]
            if len(v) != 6 or not any(v[3:]):
                raise EngineError("live_plane altı sayı olmalı: nokta (x y z) ve sıfırdan farklı normal (nx ny nz).")
            live.surfaces = [{"name": "live_plane", "type": "plane", "point": v[:3], "normal": v[3:]}]
        elif patches:
            names = patches.replace(",", " ").split() if isinstance(patches, str) else [str(p) for p in patches]
            live.surfaces = [{"name": "live_zones", "type": "patch", "patches": names}]
        has_lib = getattr(inst, "has_lib", None)
        w.live_lib = bool(live.enabled and has_lib is not None and has_lib("oscarLive"))
        if not live.enabled:
            return
        if inst is None:
            ctx.log("NOT: canlı alan kanalı (çözücü belleğinden grafik) küme koşusunda kullanılamaz; yalnız yerel koşuda.")
        elif not w.live_lib:
            ctx.log("NOT: bu OpenFOAM kurulumunda liboscarLive yok; canlı alan kanalı kapalı.")
        else:
            what = ", ".join(s.get("name", "?") for s in live.surfaces) or "yüzey seçilmedi (MiHAD CFD > Results > Live Field)"
            ctx.log(f"Canlı alan kanalı açık: her {live.interval} iterasyonda {' '.join(live.fields)} -> bellek ({what}).")

    def _run_hpc(self, ctx, prof, w, solver: str, n: int, case: Path, slog) -> int:
        """Vakayı kümeye yükle, (paralelde decomposePar + mpirun + reconstructPar) çöz, sonuçları indir."""
        from . import remote
        log_name = f"log.{solver}"
        body = []
        regions = " -allRegions" if region_names(case) else ""
        if n > 1:
            body += ['echo "[WB] decomposePar"',
                     f'decomposePar -force{regions} > log.decomposePar 2>&1 || {{ echo "[WB] HATA: decomposePar başarısız"; exit 11; }}']
            renum = getattr(w, "renumber_after_decompose", None)
            if renum is not None and renum():
                cmd = remote.mpi_launch(prof, n, "renumberMesh -parallel -overwrite -latestTime "
                                                 "-dict system/renumberMeshDict" + regions)
                body += ['echo "[WB] renumberMesh"',
                         f'{cmd} > log.renumberMesh 2>&1 || {{ echo "[WB] HATA: renumberMesh başarısız"; exit 12; }}']
            body += [f'echo "[WB] {solver} ({n} süreç)"',
                     f"{remote.mpi_launch(prof, n, solver + ' -parallel')} 2>&1 | tee {log_name}",
                     "rc=$?; [ $rc -eq 0 ] || exit $rc",
                     'echo "[WB] reconstructPar"',
                     f'reconstructPar -latestTime{regions} > log.reconstructPar 2>&1 || '
                     '{ echo "[WB] HATA: reconstructPar başarısız"; exit 13; }']
        else:
            body += [f'echo "[WB] {solver} (seri)"', f"{solver} 2>&1 | tee {log_name}"]

        def sink(line: str) -> None:
            if line.startswith("[WB]"):
                ctx.log(line)
            else:
                slog.feed(line)
        upload = sorted(p.name for p in case.iterdir())
        return remote.run_on_hpc(
            ctx, kind="cozum", local_dir=case, upload=upload, body="\n".join(body), download=["."], nprocs=n,
            sink=sink, mpi=True,
            exclude_download=("processor[0-9]*", "wb_in.tgz", "wb_out.tgz", "./constant"),
            download_on_failure=(log_name, "log.decomposePar", "log.renumberMesh", "log.reconstructPar",
                                 remote.RUN_LOG, remote.RUN_SCRIPT, remote.SCHED_OUT))

    def _parallel(self, ctx, inst, w, solver: str, n: int, case: Path, env, slog, logfile: Path,
                  grace: float = STOP_GRACE_S, decompose: bool = True, start_iteration: int = 0) -> int:
        """decomposePar (yalnız taze koşuda) -> [renumberMesh] -> mpiexec çözücü -> reconstructPar -latestTime.

        `decompose=False`: vaka kaldığı yerden sürüyor, processor* hazır (_prepare_resume). Nazik durdurmada
        reconstructPar ÇALIŞTIRILMAZ: parçalar yerinde kalır, sonraki güncelleme onlardan devam eder (MiHAD CFD de
        ayrıştırılmış sonucu doğrudan gösterir)."""
        cn = native(case)
        for app in ("decomposePar", "reconstructPar"):
            if not inst.has_app(app):
                raise EngineError(f"OpenFOAM aracı bulunamadı: {app}")
        mpi_cmd = getattr(inst, "mpi_command", None)       # Linux: mpirun --allow-run-as-root --oversubscribe -np N
        mpiexec = str(inst.mpi_bin / ("mpiexec.exe" if inst.windows_binaries else "mpiexec"))
        if decompose:
            rc = run_process(app_cmd(inst, "decomposePar", ["-force", *region_args(case), "-case", cn]), cwd=case, env=env, log=ctx.log,
                             cancel=ctx.cancel, log_file=case / "log.decomposePar")
            check_cancel(ctx)
            if rc != 0:
                raise EngineError(f"decomposePar başarısız (kod {rc})")
            renum = getattr(w, "renumber_after_decompose", None)
            if renum is not None and renum() and inst.has_app("renumberMesh"):
                rargs = ["-parallel", "-overwrite", "-latestTime", "-dict", f"{cn}/system/renumberMeshDict", *region_args(case),
                         "-case", cn]
                rc = run_process(mpi_cmd(n, "renumberMesh", rargs) if mpi_cmd else
                                 [mpiexec, "-n", str(n), str(inst.exe("renumberMesh")), *rargs], cwd=case, env=env,
                                 log=ctx.log, cancel=ctx.cancel, log_file=case / "log.renumberMesh")
                check_cancel(ctx)
                if rc != 0:
                    raise EngineError(f"renumberMesh başarısız (kod {rc})")
        sargs = [*(getattr(inst, "solver_flags", []) or []), "-parallel", "-case", cn]
        write_run_state(case, durum="calisiyor")
        publish(ctx, phase="solver", log=logfile, solver=solver, start_iteration=start_iteration,
                transient=not w.steady)
        with self._retention_watch(ctx, w), _GracefulStop(ctx, case, grace) as gs:
            rc = run_process(mpi_cmd(n, solver, sargs) if mpi_cmd else
                             [mpiexec, "-n", str(n), str(inst.exe(solver)), *sargs],
                             cwd=case, env=env, log=slog.feed, cancel=gs.kill, log_file=logfile)
        if gs.kill.is_set():
            _mark_invalid(case, "çözücü zorla sonlandırıldı")
        if ctx.cancel.is_set():
            raise EngineCancelled()
        if rc != 0:
            return rc
        publish(ctx, phase="post")
        rc2 = run_process(app_cmd(inst, "reconstructPar", ["-latestTime", *region_args(case), "-case", cn]), cwd=case, env=env, log=ctx.log,
                          cancel=ctx.cancel, log_file=case / "log.reconstructPar")
        check_cancel(ctx)
        if rc2 != 0:
            raise EngineError(f"reconstructPar başarısız (kod {rc2})")
        return 0

    # ------------------------------------------------------------------ durdur / devam
    @staticmethod
    def _end_total(w, model) -> tuple[float, float]:
        """(endTime, adım) — taze koşuyla aynı üst sınır (iterasyon / zaman adımı sayısı toplamdır, 0'dan sayılır)."""
        run = model.run
        if w.steady:
            dt = float(model.models.dpm.particle_time_step) if w.unsteady_particles else 1.0
            return float(run.iterations) * dt, dt
        return float(run.time_step) * float(run.n_time_steps), float(run.time_step)

    def _resume_plan(self, ctx, fs, inst, case: Path, signature: str, nprocs: int, iters) -> dict | None:
        """Durdurulan koşu sürdürülebilir mi? Koşul: hücre ayarı resume_after_stop kapalı değil, wb_kosu.json
        "durduruldu"/"calisiyor", Kurulum imzası aynı, root ya da processor* içinde eksiksiz bir kayıt (>0) var ve
        iterasyon üst sınırına ulaşılmamış. Dönüş: {"time", "src": "processor"|"root", "n_proc", "end", "dt"} ya da None."""
        st = ctx.cell.settings or {}
        state = read_run_state(case)
        if not _truthy(st.get("resume_after_stop"), True) or state.get("durum") not in RESUMABLE:
            return None
        if (case / INVALID_MARK).is_file():     # varsayılan alandan başlamış / zorla kesilmiş yarım sonuç sürdürülmez
            ctx.log("NOT: yarıda kalan koşunun sonucu geçersiz işaretli; çözüm baştan başlıyor.")
            return None
        if state.get("imza") != signature:
            ctx.log("NOT: önceki koşu yarıda kalmıştı ama Kurulum vakası o zamandan beri değişti; çözüm baştan başlıyor.")
            return None
        try:
            model = fs.model.CaseModel.load(case)
            if iters is not None:
                model.run.iterations = int(round(float(iters)))
            w = fs.casewriter.CaseWriter(model, case, mesh=None, version=getattr(inst, "version", "v2106"),
                                         windows=getattr(inst, "windows_binaries", True))
            procs = processor_dirs(case)
            t_proc = None
            if procs:
                try:
                    t_proc = w.parallel_restart_time(len(procs))
                except ValueError as exc:
                    ctx.log(f"NOT: processor klasörlerinde kullanılabilir kayıt yok ({exc}).")
            t_root = w.latest_time_dir()
            end, dt = self._end_total(w, model)
        except Exception as exc:  # noqa: BLE001  - bozuk model / vaka: baştan
            ctx.log(f"NOT: yarıda kalan koşu okunamadı ({type(exc).__name__}: {exc}); çözüm baştan başlıyor.")
            return None
        cands = []
        if t_proc and _positive_time(t_proc):
            cands.append((float(t_proc), 1 if len(procs) == nprocs else 0, "processor", t_proc))
        if t_root and _positive_time(t_root):
            cands.append((float(t_root), 1 if nprocs == 1 else 0, "root", t_root))
        if not cands:
            ctx.log("NOT: yarıda kalan koşunun yazılmış bir kaydı yok; çözüm baştan başlıyor.")
            return None
        tv, _pref, src, t = max(cands)       # en yeni kayıt; eşitse ek iş gerektirmeyen
        if tv >= end - 1e-9 * max(1.0, abs(end)):
            ctx.log(f"NOT: yarıda kalan koşu üst sınıra ulaşmış (t={t}); çözüm baştan başlıyor. "
                    "Sürdürmek için iterasyon sayısını artırın.")
            return None
        return {"time": t, "src": src, "n_proc": len(procs), "end": end, "dt": dt}

    def _prepare_resume(self, ctx, inst, w, case: Path, env, plan: dict, nprocs: int) -> None:
        """Kaldığı yerden devam için vakayı hazırlar; yalnız gereken dönüşüm yapılır:
        aynı çekirdek sayısı + processor kaydı -> hiçbir şey; çekirdek sayısı değişti -> reconstructPar -time t +
        decomposePar -time t; seri devam processor kaydından -> reconstructPar -time t."""
        cn, t = native(case), plan["time"]
        need = []
        if plan["src"] == "processor" and plan["n_proc"] != nprocs:
            need.append("reconstructPar")
        if nprocs > 1 and not (plan["src"] == "processor" and plan["n_proc"] == nprocs):
            need.append("decomposePar")
        for app in need:
            if not inst.has_app(app):
                raise EngineError(f"OpenFOAM aracı bulunamadı: {app}")
        if "reconstructPar" in need:
            ctx.log(f"Kaldığı yerden devam: {plan['n_proc']} parçalı kayıt birleştiriliyor (t={t}) …")
            rc = run_process(app_cmd(inst, "reconstructPar", ["-time", str(t), *region_args(case), "-case", cn]), cwd=case, env=env,
                             log=ctx.log, cancel=ctx.cancel, log_file=case / "log.reconstructPar")
            check_cancel(ctx)
            if rc != 0:
                raise EngineError(f"reconstructPar başarısız (kod {rc})")
            if nprocs == 1:
                for p in processor_dirs(case):
                    shutil.rmtree(p, ignore_errors=True)
        if "decomposePar" in need:
            ctx.log(f"Kaldığı yerden devam: t={t} kaydı {nprocs} parçaya ayrıştırılıyor …")
            rc = run_process(app_cmd(inst, "decomposePar", ["-force", "-time", str(t), *region_args(case), "-case", cn]), cwd=case,
                             env=env, log=ctx.log, cancel=ctx.cancel, log_file=case / "log.decomposePar")
            check_cancel(ctx)
            if rc != 0:
                raise EngineError(f"decomposePar başarısız (kod {rc})")
        if not need:
            ctx.log(f"Kaldığı yerden devam: t={t}" + (f", {nprocs} parça hazır (decomposePar / reconstructPar yok)."
                                                     if nprocs > 1 else " (seri)."))
        ensure = getattr(w, "ensure_carrier_restart_templates", None)
        if ensure is not None and nprocs > 1:
            restored = ensure()
            if restored:
                ctx.log(f"Eksik {len(restored)} taşıyıcı başlangıç şablonu processor*/0 altına yazıldı.")

    def _reconstruct_for_seed(self, ctx, inst, case: Path) -> None:
        """Vaka silinmeden önce: önceki koşu paralel durdurulmuş ve sonucu yalnız processor* içindeyse, başlangıç
        alanı olarak saklanabilmesi için son kayıt birleştirilir (yalnız gerektiğinde; normal koşuda birleştirme
        zaten koşu sonunda yapılır)."""
        procs = processor_dirs(case)
        if not procs or (case / INVALID_MARK).is_file() or not inst.has_app("reconstructPar"):
            return
        t_proc = latest_time_dir(procs[0])
        t_root = latest_time_dir(case)
        if not t_proc or not _positive_time(t_proc) or (t_root and _positive_time(t_root)
                                                         and float(t_root) >= float(t_proc)):
            return
        ctx.log(f"Önceki paralel sonuç başlangıç alanı için birleştiriliyor (t={t_proc}) …")
        rc = run_process(app_cmd(inst, "reconstructPar", ["-latestTime", *region_args(case), "-case", native(case)]), cwd=case,
                         env=inst.environment(), log=ctx.log, cancel=ctx.cancel,
                         log_file=case / "log.reconstructPar")
        check_cancel(ctx)
        if rc != 0:
            ctx.log(f"UYARI: reconstructPar başarısız (kod {rc}); önceki sonuç başlangıç alanı olarak saklanamayacak.")
