"""Giriş noktası: python -m workbench [proje.wbpj] [-B] [-R betik.py] [--fake]."""
from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="run_workbench.py", description="MTAG Workbench")
    p.add_argument("project", nargs="?", help="açılacak .wbpj (ya da .wbpz arşivi GUI'de)")
    p.add_argument("-B", "--batch", action="store_true", help="GUI'siz (batch) çalış")
    p.add_argument("-R", "--run", metavar="BETIK", help="Python günlük/betik dosyasını çalıştır")
    p.add_argument("--fake", action="store_true", help="sahte motorlar (gerçek araç gerektirmez)")
    return p


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    args, _unknown = build_parser().parse_known_args(args_list)
    if args.fake:
        import os
        os.environ["MTAGWB_FAKE_ENGINES"] = "1"
    if args.batch:
        if not args.run:
            print("Hata: -B (batch) kipi -R betik.py gerektirir", file=sys.stderr)
            return 2
        from workbench.core.journal import run_batch
        return run_batch(args.run, args.project, fake=True if args.fake else None)
    try:
        from workbench.ui.mainwindow import main as gui_main
    except ImportError as exc:
        print("MTAG Workbench arayüzü yüklenemedi: "
              f"{exc}\nPySide6 kurulu mu? (pip install PySide6)  GUI'siz çalışmak için: -B -R betik.py",
              file=sys.stderr)
        return 2
    return int(gui_main([sys.argv[0]] + args_list) or 0)


if __name__ == "__main__":
    sys.exit(main())
