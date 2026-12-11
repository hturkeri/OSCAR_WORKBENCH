"""Giriş noktası (run_workbench_mcp.py çağırır).

Kipler:
  (varsayılan)            stdio MCP sunucusu  -> server.build_server(load_config(argv)).run("stdio")
  --job <iş klasörü>      güncelleme işçisi   -> worker.main
  --selftest              kurulum denetimi (stdout'a yazar; yalnız bu kipte)
  --version               sürüm (stderr)

Sunucu kipinde stdout'a ASLA yazılmaz (JSON-RPC akışı); günlük stderr'e ve state_dir/server.log'a gider.
"""
from __future__ import annotations

import logging
import sys
import tempfile
import threading

from . import __version__

log = logging.getLogger("workbench_mcp")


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
    from .errors import WbMcpError
    try:
        cfg = load_config(argv)
        cfg.ensure_dirs()
    except WbMcpError as exc:
        sys.stderr.write(f"workbench_mcp: yapılandırma hatası: {exc.message_tr}\n")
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

    threading.Thread(target=_prune, name="wb-mcp-prune", daemon=True).start()
    try:
        from .server import build_server
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("workbench_mcp: MCP sunucu modülü yüklenemedi ('mcp' paketi kurulu değil olabilir: "
                         f"pip install -r requirements.txt): {exc}\n")
        return 2
    try:
        build_server(cfg).run("stdio")
    except KeyboardInterrupt:
        return 0
    return 0


# --------------------------------------------------------------------------------------------- selftest
def _selftest(argv: list[str]) -> int:
    from .config import is_repo, load_config
    from .errors import WbMcpError

    fatal = 0

    def line(kind: str, msg: str) -> None:
        nonlocal fatal
        if kind == "HATA":
            fatal += 1
        print(f"[{kind:5}] {msg}", flush=True)

    print(f"MiHAD MCP sunucusu {__version__} - kurulum denetimi", flush=True)
    line("OK", f"Python {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info < (3, 11):
        line("HATA", "Python 3.11 ya da üstü gerekli")
    try:
        cfg = load_config(argv)
    except WbMcpError as exc:
        line("HATA", f"Yapılandırma: {exc.message_tr}")
        return 1
    for w in cfg.warnings_tr:
        line("UYARI", w)
    line("OK" if is_repo(cfg.repo_root) else "HATA", f"Depo kökü: {cfg.repo_root}")

    from . import wbcore
    wbcore.init(cfg)
    try:
        c = wbcore.core()
        line("OK", "workbench.core, remote_ops ve remote_channel içe aktarılabilir")
        api = getattr(c.remote_ops, "API_VERSION", None)
        if api == wbcore.EXPECTED_API_VERSION:
            line("OK", f"remote_ops.API_VERSION = {api}")
        else:
            line("HATA", f"remote_ops.API_VERSION = {api}; sunucu {wbcore.EXPECTED_API_VERSION} bekliyor")
    except WbMcpError as exc:
        line("HATA", exc.message_tr)
        c = None
    if c is not None:
        try:
            reg = wbcore.engines()
            line("OK", f"Motor kaydı kuruldu ({'sahte' if wbcore.fake_engines() else 'gerçek'} motorlar"
                       f"{', ' + str(len(reg)) + ' kayıt' if hasattr(reg, '__len__') else ''})")
        except Exception as exc:  # noqa: BLE001
            line("HATA", f"Motor kaydı kurulamadı: {getattr(exc, 'message_tr', exc)}")
    bad_qt = wbcore.qt_modules_loaded()
    if bad_qt:
        line("HATA", f"Qt modülleri yüklendi (sunucu Qt'siz olmalı): {', '.join(bad_qt[:5])}")
    else:
        line("OK", "Qt modülü yüklenmedi")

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

    if c is not None:
        try:
            n = len(c.remote_channel.list_sessions(cfg.state_dir))
            line("BILGI", f"Açık MiHAD penceresi (canlı oturum): {n}")
        except Exception as exc:  # noqa: BLE001
            line("UYARI", f"Canlı oturumlar okunamadı: {exc}")
    line("BILGI", f"Sınırlar: max_jobs={cfg.max_jobs} max_wait={cfg.max_wait_sec:g}s "
                  f"gui_timeout={cfg.gui_timeout_sec:g}s keep_days={cfg.keep_jobs_days}")
    for r in cfg.roots:
        line("BILGI", f"Kök [{r.name}] {'okuma-yazma' if r.writable else 'salt okunur'}: {r.path}")
    if fatal:
        print(f"SONUÇ: {fatal} hata var; sunucu düzgün çalışmayabilir.", flush=True)
        return 1
    print("SONUÇ: kurulum hazır.", flush=True)
    return 0


# --------------------------------------------------------------------------------------------- dispatch
def _utf8_stdio(*, stdout: bool) -> None:
    """Windows'ta `-I` ile PYTHONUTF8 yok sayılır; yönlendirilmiş akışlarda Türkçe karakter hatası olmasın.
    Sunucu kipinde stdout MCP JSON-RPC kanalıdır: ona dokunulmaz, yalnız stderr çevrilir."""
    streams = [sys.stderr] + ([sys.stdout] if stdout else [])
    for s in streams:
        try:
            if s is not None and hasattr(s, "reconfigure"):
                s.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _utf8_stdio(stdout=any(x in argv for x in ("--job", "--selftest")))
    if "--job" in argv:
        i = argv.index("--job")
        if i + 1 >= len(argv):
            sys.stderr.write("--job için iş klasörü gerekli\n")
            return 2
        rest = argv[:i] + argv[i + 2:]
        from .worker import main as worker_main
        return int(worker_main(argv[i + 1], rest) or 0)
    if "--selftest" in argv:
        return _selftest([a for a in argv if a != "--selftest"])
    if "--version" in argv:
        sys.stderr.write(f"workbench_mcp {__version__}\n")
        return 0
    return _serve(argv)


if __name__ == "__main__":  # python -m workbench_mcp
    raise SystemExit(main())
