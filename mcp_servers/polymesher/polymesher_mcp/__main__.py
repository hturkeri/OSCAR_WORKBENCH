"""Giriş noktası (run_polymesher_mcp.py çağırır).

Kipler:
  (varsayılan)            stdio MCP sunucusu  -> server.build_server(load_config(argv)).run("stdio")
  --runner <job_dir>      ayrık iş koşucusu   -> runner.main
  --worker <tür> ...      worker süreci       -> worker.main(argv_rest)   (WP2)
  --canli [--takip ...]   polyMesher arayüzünün canlı olaylarını yazar (canli.main)
  --selftest              kurulum denetimi (stdout'a yazar; yalnız bu kipte)

Sunucu kipinde stdout'a ASLA yazılmaz (JSON-RPC akışı); günlük stderr'e ve state_dir/server.log'a gider.
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import threading
from pathlib import Path

from . import __version__

log = logging.getLogger("polymesher_mcp")


def _setup_logging(cfg) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(fmt)
    root.addHandler(h)
    try:
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(cfg.server_log, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass


def _serve(argv: list[str]) -> int:
    from .config import load_config
    from .errors import PmMcpError
    try:
        cfg = load_config(argv)
        cfg.ensure_dirs()
    except PmMcpError as exc:
        sys.stderr.write(f"polymesher_mcp: yapılandırma hatası: {exc.message_tr}\n")
        return 2
    _setup_logging(cfg)
    for w in cfg.warnings_tr:
        log.warning(w)

    def _prune() -> None:
        try:
            from .jobs import JobStore
            n = JobStore(cfg).prune()
            if n:
                log.info("%d eski iş klasörü temizlendi", n)
        except Exception:  # noqa: BLE001
            log.exception("eski işler temizlenemedi")

    threading.Thread(target=_prune, name="pm-mcp-prune", daemon=True).start()
    try:
        from .server import build_server
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("polymesher_mcp: MCP sunucu modülü yüklenemedi (server.py eksik ya da 'mcp' paketi kurulu "
                         f"değil: pip install -r requirements.txt): {exc}\n")
        return 2
    try:
        build_server(cfg).run("stdio")
    except KeyboardInterrupt:
        return 0
    return 0


# --------------------------------------------------------------------------------------------- selftest
def _selftest(argv: list[str]) -> int:
    from .config import _is_repo, load_config
    from .errors import PmMcpError

    fatal = 0
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    def line(kind: str, msg: str) -> None:
        nonlocal fatal
        if kind == "HATA":
            fatal += 1
        print(f"[{kind:5}] {msg}", flush=True)

    print(f"polyMesher MCP sunucusu {__version__} - kurulum denetimi", flush=True)
    line("OK", f"Python {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info < (3, 10):
        line("HATA", "Python 3.10 ya da üstü gerekli")
    try:
        cfg = load_config(argv)
    except PmMcpError as exc:
        line("HATA", f"Yapılandırma: {exc.message_tr}")
        return 1
    for w in cfg.warnings_tr:
        if str(cfg.polymesher_exe) not in w:  # exe aşağıda ayrıca denetleniyor
            line("UYARI", w)

    line("OK" if _is_repo(cfg.repo_root) else "HATA", f"Depo kökü: {cfg.repo_root}")
    line("OK" if cfg.mesher_dir.is_dir() else "HATA", f"polyMesher klasörü: {cfg.mesher_dir}")
    if cfg.exe_prefix:
        line("UYARI", f"PM_MCP_POLYMESHER_PREFIX etkin (test/geliştirme): {list(cfg.exe_prefix)}")
    elif cfg.polymesher_exe.is_file():
        line("OK", f"polyMesher: {cfg.polymesher_exe}")
    else:
        line("HATA", f"polyMesher yürütülebilir dosyası bulunamadı: {cfg.polymesher_exe} "
                     "(POLYMESHER / PM_MCP_POLYMESHER ya da --polymesher ile verin)")
    exe_dir = cfg.polymesher_exe.parent
    dlls = sorted(p.name for p in exe_dir.glob("gmsh*.dll")) if exe_dir.is_dir() else []
    if dlls:
        line("OK", f"gmsh DLL: {', '.join(dlls)}")
    elif sys.platform == "win32" and not cfg.exe_prefix:
        line("UYARI", f"gmsh DLL (gmsh-*.dll) {exe_dir} içinde bulunamadı; polyMesher açılmayabilir")
    else:
        line("BILGI", "gmsh DLL denetimi yalnız Windows'ta")

    from . import pmlib
    pmlib.init(cfg)
    av = pmlib.available()
    line("OK" if av["mesher_cfg"] else "HATA", "workbench/engines/mesher_cfg.py yüklenebilir")
    line("OK" if av["pmgui"] else "HATA", "pmgui (Qt'siz modüller) içe aktarılabilir")
    for e in av["errors"]:
        line("BILGI", e)
    if av["numpy"]:
        line("OK", f"numpy {av['numpy']}")
    else:
        line("UYARI", "numpy kurulu değil; kalite denetimi (check_mesh_quality) çalışmaz")
    bad_qt = pmlib.qt_modules_loaded()
    if bad_qt:
        line("HATA", f"Qt/VTK modülleri yüklendi: {', '.join(bad_qt)}")

    try:
        from importlib.metadata import PackageNotFoundError, version
        try:
            v = version("mcp")
            major_minor = tuple(int(x) for x in v.split(".")[:2] if x.isdigit())
            if major_minor and (major_minor < (2, 3) or major_minor[0] >= 3):
                line("HATA", f"mcp {v} kurulu; mcp>=2.3,<3 gerekli")
            else:
                line("OK", f"mcp {v}")
        except PackageNotFoundError:
            line("HATA", "mcp paketi kurulu değil (pip install -r requirements.txt)")
    except Exception as exc:  # noqa: BLE001
        line("UYARI", f"mcp sürümü okunamadı: {exc}")

    for name, d in (("Çalışma klasörü", cfg.work_dir), ("Durum klasörü", cfg.state_dir)):
        try:
            d.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=d, prefix=".yazma_denemesi_", delete=True):
                pass
            line("OK", f"{name} yazılabilir: {d}")
        except OSError as exc:
            line("HATA", f"{name} yazılamıyor: {d} ({exc})")

    line("BILGI", f"Sınırlar: max_jobs={cfg.max_jobs} max_threads={cfg.max_threads} "
                  f"max_wait={cfg.max_wait_sec:g}s sync_budget={cfg.sync_budget_sec:g}s öncelik={cfg.job_priority}")
    for r in cfg.roots:
        line("BILGI", f"Kök [{r.name}] {'okuma-yazma' if r.writable else 'salt okunur'}: {r.path}")
    if fatal:
        print(f"SONUÇ: {fatal} hata var; sunucu düzgün çalışmayabilir.", flush=True)
        return 1
    print("SONUÇ: kurulum hazır.", flush=True)
    return 0


# --------------------------------------------------------------------------------------------- dispatch
def _utf8_stdio(*, stdout: bool) -> None:
    """Windows'ta `-I` ile PYTHONUTF8 yok sayılır; stdout/stderr bir dosyaya ya da boruya yönlendirilince
    yerel kod sayfası (ör. cp1252) kullanılır ve Türkçe karakterler UnicodeEncodeError verir. Bu yüzden
    runner / worker / selftest modlarında akışları UTF-8'e çeviririz (okuyan taraf textdecode önce UTF-8 dener).
    Sunucu modunda stdout MCP JSON-RPC kanalıdır: ona dokunulmaz, yalnız stderr çevrilir."""
    streams = [sys.stderr] + ([sys.stdout] if stdout else [])
    for s in streams:
        try:
            if s is not None and hasattr(s, "reconfigure"):
                s.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:  # noqa: BLE001 - kozmetik; başarısızlık işi durdurmamalı
            pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _utf8_stdio(stdout=any(x in argv for x in ("--runner", "--worker", "--selftest", "--canli")))
    if "--runner" in argv:
        i = argv.index("--runner")
        if i + 1 >= len(argv):
            sys.stderr.write("--runner için iş klasörü gerekli\n")
            return 2
        from .runner import main as runner_main
        return runner_main(argv[i + 1])
    if "--worker" in argv:
        i = argv.index("--worker")
        rest = argv[i + 1:]
        try:
            from .worker import main as worker_main
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"polymesher_mcp: worker modülü yüklenemedi: {exc}\n")
            return 2
        return int(worker_main(rest) or 0)
    if "--canli" in argv:  # arayüz canlı olay izleyici (python run_polymesher_mcp.py --canli --takip)
        from .canli import main as canli_main
        return canli_main([x for x in argv if x != "--canli"])
    if "--selftest" in argv:
        return _selftest([a for a in argv if a != "--selftest"])
    if "--version" in argv:
        sys.stderr.write(f"polymesher_mcp {__version__}\n")
        return 0
    return _serve(argv)


if __name__ == "__main__":  # python -m polymesher_mcp
    raise SystemExit(main())
