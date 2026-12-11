"""Gömülü bileşenleri (bilesenler/) geliştirme klasörlerinden kendiliğinden günceller; persistCAD'i gerekirse derler.

Kullanıcının hiçbir .bat çalıştırması gerekmez: Workbench açılışta (ve Araçlar > Bileşenleri Derle ve Güncelle ile)
  1. persistCAD: geliştirme klasöründeki kaynak (src/, CMakeLists.txt) derlenmiş runner'dan yeniyse MSYS2 CLANG64 ile
     `ninja -C build-clang64 <hedefler>` (artımlı; yalnız değişen dosyalar derlenir),
  2. persistCAD exe'leri + share/src/docs/samples, polyMesher ve OSCAR dosyalarını yalnız DEĞİŞENLERİ kopyalayarak
     bilesenler/ altına taşır (silme yapmaz; .venv, yedek_*, derleme ağaçları atlanır).
Dış eşitleme kapalıyken (varsayılan; kaynakların tek yeri depo) Araçlar > Bileşenleri Derle ve Güncelle GÖMÜLÜ kaynağı
(bilesenler/persistcad/src) derler: `scripts/windows/derle_ve_kur.sh` (MSYS2 CLANG64; build-clang64/ yoksa yapılandırır,
artımlı derler, exe'leri bin/'e kurar). Kaynak özeti bin/.pc_build_stamp.json'a yazılır; özet değişmediyse derlenmez.
Açılıştaki kendiliğinden eşitleme gömülü kaynağı derlemez (ilk derleme uzun sürer; yalnız menüden).
Qt'siz; arayüz bunu iş parçacığında çağırır. Geliştirme klasörü yoksa o bileşen sessizce atlanır.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .fsutil import retry_on_lock
from .settings import app_root

Log = Callable[[str, str], None]

PC_TARGETS = ("persistcad", "persistcad_runner", "pc_mkapp", "pc_kesit", "pc_drawing_cli")
SKIP_DIRS = {".venv", "__pycache__", ".git", ".pytest_cache", "build", "dist", "build-clang64", "build-ucrt64",
             "logs", "_to_delete", "_ek", "_ek2", "graphify-out"}


@dataclass
class SyncReport:
    built: bool = False
    copied: dict = field(default_factory=dict)      # bileşen -> kopyalanan dosya sayısı
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)    # kopyalanmayan çakışmalar (ör. swirler'da Workbench değişikliği)

    @property
    def ok(self) -> bool:
        return not self.errors


def _downloads() -> Path:
    return Path.home() / "Downloads"


def external_sync_enabled(settings) -> bool:
    """Bileşenlerin dış geliştirme klasörlerinden (Downloads\\designLoop, Claude_Mesher_BL...) eşitlenmesi.

    Depo (OSCAR_WORKBENCH) kaynakların tek yeri olduğundan varsayılan KAPALI: yalnız Seçenekler'de
    ``sync_external: true`` ya da ortam değişkeni ``MTAGWB_SYNC_EXTERNAL=1`` ile açılır. Tek tek
    ``*_dev_dir`` ayarı verilmiş bileşenler her zaman eşitlenir."""
    ex = getattr(settings, "extra", {}) or {}
    return bool(ex.get("sync_external")) or os.environ.get("MTAGWB_SYNC_EXTERNAL", "") in ("1", "true", "evet")


#: Dış (geliştirme) klasörden eşitlenMEYEN gömülü bileşenler: oscar_private kaynağı depodadır (tek yer), ikilisi
#: bilesenler/oscar_private/bin altında üretilir; eşitleme ve bilesenleri_guncelle.bat ona dokunmaz.
NEVER_SYNCED: tuple[str, ...] = ("oscar_private",)


def dev_dirs(settings) -> dict[str, Path | None]:
    ex = getattr(settings, "extra", {}) or {}
    dflt = external_sync_enabled(settings)
    dl = _downloads()
    defaults = {"persistcad": ("persistcad_dev_dir", dl / "designLoop" / "components" / "persistcad"),
                "polymesher": ("mesher_dev_dir", dl / "Claude_Mesher_BL"),
                "oscar": ("solver_dev_dir", dl / "designLoop" / "components" / "solver"),
                "swirler": ("swirler_dev_dir", dl / "designLoop" / "components" / "cad")}
    out: dict[str, Path | None] = {}
    for name, (key, path) in defaults.items():
        if name in NEVER_SYNCED:                         # dış eşitleme yok (depo tek kaynak)
            continue
        if ex.get(key):
            out[name] = Path(ex[key])
        else:
            out[name] = path if dflt else None
    return out


def bundled(name: str) -> Path:
    return app_root() / "bilesenler" / name


def _newest(paths, patterns=("*",)) -> float:
    t = 0.0
    for base in paths:
        base = Path(base)
        if base.is_file():
            t = max(t, base.stat().st_mtime)
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                if any(fnmatch.fnmatch(f, p) for p in patterns):
                    try:
                        t = max(t, os.stat(os.path.join(root, f)).st_mtime)
                    except OSError:
                        pass
    return t


def _differs(src: Path, dst: Path) -> bool:
    try:
        a = src.stat()
    except OSError:
        return False
    try:
        b = dst.stat()
    except OSError:
        return True
    return a.st_size != b.st_size or a.st_mtime > b.st_mtime + 2


def mirror_newer(src: Path, dst: Path, *, include=("*",), exclude_dirs=SKIP_DIRS, exclude_files=(),
                 log: Log | None = None, cancel: threading.Event | None = None) -> tuple[int, list[str]]:
    """src'deki değişen/eksik dosyaları dst'ye kopyalar (zaman damgası korunur). Silme yapmaz."""
    n, errs = 0, []
    if not src.exists():
        return 0, []
    items = [src] if src.is_file() else None
    if items:
        walk = [(str(src.parent), [], [src.name])]
        dst_root = dst.parent
        src_root = src.parent
    else:
        walk = os.walk(src)
        dst_root, src_root = dst, src
    for root, dirs, files in walk:
        if cancel is not None and cancel.is_set():
            break
        dirs[:] = [d for d in dirs if d not in exclude_dirs and not any(fnmatch.fnmatch(d, p) for p in exclude_dirs)]
        rel = Path(root).relative_to(src_root)
        for f in files:
            if not any(fnmatch.fnmatch(f, p) for p in include) or any(fnmatch.fnmatch(f, p) for p in exclude_files):
                continue
            s, d = Path(root) / f, dst_root / rel / f
            if not _differs(s, d):
                continue
            try:
                d.parent.mkdir(parents=True, exist_ok=True)
                tmp = d.with_name(d.name + ".wbnew")
                shutil.copy2(s, tmp)
                retry_on_lock(lambda: os.replace(tmp, d))
                n += 1
            except OSError as exc:      # açık exe (persistCAD / polyMesher çalışıyor) vb.
                errs.append(f"{d}: {exc}")
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
    return n, errs


# --------------------------------------------------------------------------------------------- manifestli aynalama (swirler)
MANIFEST = ".wb_sync_manifest.json"
SWIRLER_SKIP_FILES = ("*.pyc", MANIFEST, "kurulum_test_sonucu.txt")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _walk_files(root: Path, exclude_dirs=SKIP_DIRS, exclude_files=SWIRLER_SKIP_FILES):
    for r, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in exclude_dirs and not any(fnmatch.fnmatch(d, x) for x in exclude_dirs))
        for f in sorted(files):
            if any(fnmatch.fnmatch(f, x) for x in exclude_files):
                continue
            yield (Path(r) / f).relative_to(root).as_posix()


def read_manifest(dst: Path) -> dict:
    try:
        data = json.loads((dst / MANIFEST).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("files"), dict) else {"files": {}}
    except (OSError, ValueError):
        return {"files": {}}


def write_manifest(dst: Path, man: dict) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    tmp = dst / (MANIFEST + ".tmp")
    tmp.write_text(json.dumps(man, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    retry_on_lock(lambda: os.replace(tmp, dst / MANIFEST))


def build_manifest(src: Path, dst: Path) -> dict:
    """Paketleme anı kaydı: her dosya için kaynak ve paket kopyasının SHA-256'sı (yalnız paket dosyaları)."""
    files = {}
    for rel in _walk_files(dst):
        s, d = src / rel, dst / rel
        files[rel] = {"src": _sha(s) if s.is_file() else "", "dst": _sha(d)}
    man = {"format": "mtagwb-sync/1", "source": str(src), "files": files}
    write_manifest(dst, man)
    return man


def mirror_with_manifest(src: Path, dst: Path, log: Log | None = None,
                         cancel: threading.Event | None = None) -> tuple[int, list[str], list[str]]:
    """Kaynaktaki dosya yalnız (a) pakette yoksa ya da (b) son eşitlemeden beri KAYNAKTA değişmiş VE paket kopyası
    değişmemiş (son eşitlemede kaynakla aynıymış) ise kopyalanır. İkisi de değiştiyse (paketteki Workbench uyarlamaları: params.py, wb_bridge.py ...)
    kopyalanmaz, uyarı verilir. Silme yapmaz. (kopyalanan sayı, hatalar, çakışmalar)"""
    n, errs, conflicts = 0, [], []
    if not src.is_dir():
        return 0, [], []
    man = read_manifest(dst)
    files = man.setdefault("files", {})
    changed = False
    for rel in _walk_files(src):
        if cancel is not None and cancel.is_set():
            break
        s, d = src / rel, dst / rel
        try:
            ss = _sha(s)
        except OSError as exc:
            errs.append(f"{s}: {exc}")
            continue
        rec = files.get(rel)
        if d.is_file():
            ds = _sha(d)
            if ds == ss:
                if rec != {"src": ss, "dst": ds}:
                    files[rel] = {"src": ss, "dst": ds}
                    changed = True
                continue
            if rec is not None and ss == rec.get("src"):
                continue                     # kaynak değişmedi (paket kopyası Workbench'e uyarlanmış olabilir)
            # kaynak değişti: yalnız paket kopyası son eşitlemedeki KAYNAK ile aynıysa (uyarlanmamışsa) kopyalanır
            diverged = rec is None or bool(rec.get("diverged")) or ds != rec.get("dst") or rec.get("src") != rec.get("dst")
            if diverged:
                # çakışma (ya da geçmişi bilinmeyen farklı kopya): kopyalama; aynı kaynak sürümü için uyarı bir kez
                if (rec or {}).get("warned") != ss:
                    why = ("paket kopyası kaynaktan farklı ve eşitleme kaydı yok" if rec is None
                           else "hem kaynakta hem pakette (Workbench uyarlaması) değişmiş")
                    conflicts.append(f"{rel}: {why} — kopyalanmadı; değişikliği elle birleştirin")
                files[rel] = {"src": (rec or {}).get("src", ss), "dst": ds, "diverged": True, "warned": ss}
                changed = changed or files[rel] != rec
                continue
        try:
            d.parent.mkdir(parents=True, exist_ok=True)
            tmp = d.with_name(d.name + ".wbnew")
            shutil.copy2(s, tmp)
            retry_on_lock(lambda: os.replace(tmp, d))
            files[rel] = {"src": ss, "dst": ss}
            changed = True
            n += 1
        except OSError as exc:
            errs.append(f"{d}: {exc}")
    if changed:
        try:
            write_manifest(dst, man)
        except OSError as exc:
            errs.append(f"{dst / MANIFEST}: {exc}")
    return n, errs, conflicts


# --------------------------------------------------------------------------------------------- persistCAD derleme
def msys_bash(settings) -> Path | None:
    ex = getattr(settings, "extra", {}) or {}
    root = Path(ex.get("msys_dir") or os.environ.get("PC_MSYS") or Path.home() / "msys64")
    b = root / "usr" / "bin" / ("bash.exe" if os.name == "nt" else "bash")
    return b if b.is_file() else None


def persistcad_needs_build(dev: Path) -> bool:
    runner = dev / "build-clang64" / "bin" / ("persistcad_runner.exe" if os.name == "nt" else "persistcad_runner")
    if not (dev / "build-clang64" / "build.ninja").is_file():
        return False                     # derleme ağacı yok: kurulum kullanıcının (1_kurulum.bat)
    if not runner.is_file():
        return True
    src_t = _newest([dev / "src", dev / "CMakeLists.txt"],
                    patterns=("*.cpp", "*.h", "*.hpp", "*.cmake", "CMakeLists.txt", "*.qrc", "*.ui"))
    return src_t > runner.stat().st_mtime + 1


def build_persistcad(dev: Path, settings, log: Log, cancel: threading.Event | None = None) -> bool:
    bash = msys_bash(settings)
    if bash is None:
        log("error", "persistCAD derlenemedi: MSYS2 bulunamadı (%USERPROFILE%\\msys64).")
        return False
    env = dict(os.environ, MSYSTEM="CLANG64", CHERE_INVOKING="1")
    cmd = [str(bash), "-lc", "ninja -C build-clang64 " + " ".join(PC_TARGETS)]
    log("info", f"persistCAD derleniyor (artımlı): {dev}")
    flags = {}
    if os.name == "nt":
        flags["creationflags"] = 0x08000000      # CREATE_NO_WINDOW
    try:
        p = subprocess.Popen(cmd, cwd=dev, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, **flags)
    except OSError as exc:
        log("error", f"persistCAD derlemesi başlatılamadı: {exc}")
        return False
    assert p.stdout is not None
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        if line:
            log("info", "[persistCAD derleme] " + line)
        if cancel is not None and cancel.is_set():
            p.kill()
            log("warning", "persistCAD derlemesi durduruldu.")
            return False
    rc = p.wait()
    if rc != 0:
        log("error", f"persistCAD derlemesi başarısız (çıkış {rc}); ayrıntı yukarıda.")
        return False
    log("info", "persistCAD derlendi.")
    return True


# --------------------------------------------------------------------------------------------- gömülü kaynaktan derleme
BUILD_STAMP = ".pc_build_stamp.json"
BUNDLED_SCRIPT = "scripts/windows/derle_ve_kur.sh"
_SRC_PATTERNS = ("*.cpp", "*.h", "*.hpp", "*.cmake", "CMakeLists.txt", "*.qrc", "*.ui", "*.json", "*.svg", "*.png")


def source_digest(root: Path) -> str:
    """persistCAD kaynağının (src/, tests dışı CMake dosyaları) içerik özeti: dosya adı + SHA-256, sıralı."""
    h = hashlib.sha256()
    files = []
    for base in (root / "src", root / "CMakeLists.txt"):
        if base.is_file():
            files.append(base)
            continue
        if not base.is_dir():
            continue
        for r, dirs, fs in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for f in sorted(fs):
                if any(fnmatch.fnmatch(f, p) for p in _SRC_PATTERNS):
                    files.append(Path(r) / f)
    for f in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        h.update(f.relative_to(root).as_posix().encode("utf-8") + b"\0")
        try:
            h.update(_sha(f).encode("ascii"))
        except OSError:
            pass
    return h.hexdigest()


def bundled_build_stamp(root: Path | None = None) -> dict:
    root = root or bundled("persistcad")
    try:
        d = json.loads((root / "bin" / BUILD_STAMP).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def bundled_persistcad_needs_build(root: Path | None = None) -> bool:
    """Gömülü persistCAD exe'leri gömülü kaynaktan derlenmemiş ya da kaynak o derlemeden beri değişmiş mi?"""
    root = root or bundled("persistcad")
    if not (root / "src").is_dir() or not (root / "CMakeLists.txt").is_file():
        return False                     # kaynak yok (yalnız ikili dağıtım)
    exe = ".exe" if os.name == "nt" else ""
    if not (root / "bin" / ("persistcad_runner" + exe)).is_file():
        return True
    return bundled_build_stamp(root).get("source") != source_digest(root)


def build_bundled_persistcad(settings, log: Log, cancel: threading.Event | None = None,
                             root: Path | None = None) -> bool:
    """Gömülü kaynağı MSYS2 CLANG64 ile derle ve exe'leri bin/'e kur (scripts/windows/derle_ve_kur.sh)."""
    root = root or bundled("persistcad")
    bash = msys_bash(settings)
    if bash is None:
        log("error", "persistCAD derlenemedi: MSYS2 bulunamadı (%USERPROFILE%\\msys64). "
                     "bilesenler\\persistcad\\scripts\\windows\\1_kurulum.bat ile kurun, sonra yeniden deneyin.")
        return False
    script = root / BUNDLED_SCRIPT
    if not script.is_file():
        log("error", f"persistCAD derleme betiği yok: {script}")
        return False
    digest = source_digest(root)
    env = dict(os.environ, MSYSTEM="CLANG64", CHERE_INVOKING="1")
    cmd = [str(bash), "-lc", "./" + BUNDLED_SCRIPT]
    log("info", f"persistCAD gömülü kaynaktan derleniyor (artımlı; ilk derleme 10-30 dk sürebilir): {root}")
    flags = {}
    if os.name == "nt":
        flags["creationflags"] = 0x08000000      # CREATE_NO_WINDOW
    try:
        p = subprocess.Popen(cmd, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, **flags)
    except OSError as exc:
        log("error", f"persistCAD derlemesi başlatılamadı: {exc}")
        return False
    assert p.stdout is not None
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        if line:
            log("info", "[persistCAD derleme] " + line)
        if cancel is not None and cancel.is_set():
            p.kill()
            log("warning", "persistCAD derlemesi durduruldu.")
            return False
    rc = p.wait()
    if rc != 0:
        log("error", f"persistCAD derlemesi başarısız (çıkış {rc}); ayrıntı yukarıda "
                     "(persistCAD açıksa kapatıp yeniden deneyin).")
        return False
    # betik exe'leri bin/'e kurar; yine de derleme ağacından eksik/yeni olanları al (betiğin eski sürümü vb.)
    exe = ".exe" if os.name == "nt" else ""
    for t in PC_TARGETS:
        mirror_newer(root / "build-clang64" / "bin" / (t + exe), root / "bin" / (t + exe), cancel=cancel)
    if not (root / "bin" / ("persistcad_runner" + exe)).is_file():
        log("error", "persistCAD derlendi ama bin/persistcad_runner kurulmadı.")
        return False
    try:
        import datetime
        (root / "bin" / BUILD_STAMP).write_text(json.dumps(
            {"source": digest, "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
             "msystem": "CLANG64"}, indent=1), encoding="utf-8")
    except OSError as exc:
        log("warning", f"derleme damgası yazılamadı: {exc}")
    log("info", "persistCAD gömülü kaynaktan derlendi ve bin/'e kuruldu.")
    return True


# --------------------------------------------------------------------------------------------- ana akış
def sync_components(settings, log: Log, cancel: threading.Event | None = None, build: bool = True,
                    bundled_build: bool = False) -> SyncReport:
    """bundled_build=True (Araçlar > Bileşenleri Derle ve Güncelle): persistCAD geliştirme klasörü tanımlı değilse
    gömülü kaynak (bilesenler/persistcad) derlenir (kaynak özeti değişmediyse hiçbir şey yapılmaz)."""
    rep = SyncReport()
    dev = {k: v for k, v in dev_dirs(settings).items() if k not in NEVER_SYNCED}

    # 0) persistCAD gömülü kaynaktan (dış eşitleme kapalı / geliştirme klasörü yok)
    d = dev["persistcad"]
    if build and bundled_build and (d is None or not d.is_dir()):
        if bundled_persistcad_needs_build():
            if build_bundled_persistcad(settings, log, cancel):
                rep.built = True
            else:
                rep.errors.append("persistCAD derlemesi (gömülü kaynak)")
        else:
            log("info", "persistCAD güncel: gömülü kaynak son derlemeden beri değişmedi.")

    # 1) persistCAD
    d = dev["persistcad"]
    if d is not None and d.is_dir():
        if build and persistcad_needs_build(d):
            if build_persistcad(d, settings, log, cancel):
                rep.built = True
            else:
                rep.errors.append("persistCAD derlemesi")
        n = 0
        exe = ".exe" if os.name == "nt" else ""
        for t in PC_TARGETS:
            k, e = mirror_newer(d / "build-clang64" / "bin" / (t + exe), bundled("persistcad") / "bin" / (t + exe),
                                cancel=cancel)
            n += k
            rep.errors += e
        for sub, inc in (("build-clang64/share", ("*",)), ("share", ("*",)), ("src", ("*",)), ("docs", ("*",)),
                         ("samples", ("*",))):
            tgt = "share" if sub.endswith("share") else sub
            k, e = mirror_newer(d / sub, bundled("persistcad") / tgt, include=inc, cancel=cancel)
            n += k
            rep.errors += e
        rep.copied["persistcad"] = n

    # 2) polyMesher (yedekler, ortam, örnek çıktıları hariç)
    d = dev["polymesher"]
    if d is not None and d.is_dir():
        n, e = mirror_newer(d, bundled("polymesher"), exclude_dirs=SKIP_DIRS | {"yedek_*", "ornek", "run"},
                            exclude_files=("*.tar.gz", "*.log"), cancel=cancel)
        k, e2 = mirror_newer(d / "ornek", bundled("polymesher") / "ornek",
                             include=("*.step", "*.stp", "*.scdoc", "*.cfg"), exclude_dirs={"*"}, cancel=cancel)
        rep.copied["polymesher"] = n + k
        rep.errors += e + e2

    # 3) OSCAR
    d = dev["oscar"]
    if d is not None and d.is_dir():
        n, e = mirror_newer(d, bundled("oscar"), cancel=cancel)
        rep.copied["oscar"] = n
        rep.errors += e

    # 4) Swirler Designer (Tasarım Araçları): manifestli — paketteki Workbench değişiklikleri ezilmez
    d = dev["swirler"]
    if d is not None and d.is_dir():
        n, e, conf = mirror_with_manifest(d, bundled("swirler"), cancel=cancel)
        rep.copied["swirler"] = n
        rep.errors += e
        rep.warnings += conf

    for nm in NEVER_SYNCED:                              # güvence: hiçbir adım bu bileşene yazmamış olmalı
        rep.copied.pop(nm, None)
    total = sum(rep.copied.values())
    if total:
        log("info", "Bileşenler güncellendi: " + ", ".join(f"{k} {v} dosya" for k, v in rep.copied.items() if v))
    for w in rep.warnings[:10]:
        log("warning", "Bileşen güncellemesi (Swirler Designer): " + str(w))
    if len(rep.warnings) > 10:
        log("warning", f"… ve {len(rep.warnings) - 10} çakışma daha")
    for err in rep.errors[:10]:
        log("warning", "Bileşen güncellemesi: " + str(err))
    return rep
