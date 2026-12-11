"""Giriş noktası (run_oscar_mcp.py çağırır).

  (varsayılan)   stdio MCP sunucusu
  --selftest     kurulum denetimi (yalnız bu kipte stdout'a yazar)
"""
from __future__ import annotations

import logging
import sys

from . import __version__

log = logging.getLogger("oscar_mcp")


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
    from .errors import OscarMcpError
    try:
        cfg = load_config(argv)
        cfg.ensure_dirs()
    except OscarMcpError as exc:
        sys.stderr.write(f"oscar_mcp: yapılandırma hatası: {exc.message_tr}\n")
        return 2
    _setup_logging(cfg)
    for w in cfg.warnings_tr:
        log.warning(w)
    try:
        from .server import build_server
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"oscar_mcp: MCP modülü yüklenemedi (pip install -r requirements.txt): {exc}\n")
        return 2
    try:
        build_server(cfg).run("stdio")
    except KeyboardInterrupt:
        return 0
    return 0


def _selftest(argv: list[str]) -> int:
    from .config import load_config
    from .errors import OscarMcpError
    bad = 0
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    def line(kind: str, msg: str) -> None:
        nonlocal bad
        if kind == "HATA":
            bad += 1
        print(f"[{kind:5}] {msg}", flush=True)

    print(f"OSCAR (MiHAD çözücü) MCP sunucusu {__version__} - kurulum denetimi", flush=True)
    line("OK" if sys.version_info >= (3, 10) else "HATA", f"Python {sys.version.split()[0]} ({sys.executable})")
    try:
        cfg = load_config(argv)
        cfg.ensure_dirs()
    except OscarMcpError as exc:
        line("HATA", f"Yapılandırma: {exc.message_tr}")
        return 1
    for w in cfg.warnings_tr:
        line("UYARI", w)
    line("OK", f"Depo: {cfg.repo_root}")
    line("OK", f"foamstudio: {cfg.gui_dir}")
    from . import foam
    for mod in ("model", "casewriter", "detjob", "logparse", "debugmode", "debugreport", "fgmlink"):
        try:
            foam.core(cfg, mod)
            line("OK", f"foamstudio.core.{mod}")
        except Exception as exc:  # noqa: BLE001
            line("HATA", f"foamstudio.core.{mod}: {exc}")
    qt = [m for m in sys.modules if m.startswith(("PySide6", "vtk", "pyvista"))]
    line("HATA" if qt else "OK", "Qt/VTK yüklenmedi" if not qt else f"Qt/VTK yüklendi: {qt[:5]}")
    inst = foam.installation(cfg, required=False)
    if inst is None:
        line("UYARI", "OSCAR/OpenFOAM çalışma zamanı bulunamadı (hesaplama çalışmaz): --foam-root")
    else:
        d = foam.describe_installation(inst)
        line("OK", f"Çalışma zamanı {d['version']} {d['root']} ({d['app_count']} uygulama, MPI {d['mpi']}, "
                   f"FGM: {', '.join(d['fgm_solvers']) or 'yok'})")
    try:
        import mcp  # noqa: F401
        from importlib.metadata import version
        line("OK", f"mcp {version('mcp')}")
    except Exception as exc:  # noqa: BLE001
        line("HATA", f"mcp paketi: {exc}")
    try:
        from .server import build_server
        build_server(cfg)
        line("OK", "MCP sunucusu kuruldu")
    except Exception as exc:  # noqa: BLE001
        line("HATA", f"MCP sunucusu kurulamadı: {exc}")
    for d in (cfg.work_dir, cfg.state_dir):
        try:
            t = d / ".yazma_denemesi"
            t.write_text("x", encoding="utf-8")
            t.unlink()
            line("OK", f"Yazılabilir: {d}")
        except OSError as exc:
            line("HATA", f"Yazılamıyor: {d} ({exc})")
    print("SONUÇ: " + ("BAŞARILI" if not bad else f"{bad} HATA"), flush=True)
    return 0 if not bad else 3


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest([a for a in argv if a != "--selftest"])
    return _serve(argv)


if __name__ == "__main__":
    raise SystemExit(main())
