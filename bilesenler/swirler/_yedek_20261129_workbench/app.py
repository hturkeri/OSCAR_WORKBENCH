"""
Radial-Radial Swirler CAD — masaüstü uygulaması.

Çalıştırma:
    python app.py                 # GUI
    python app.py --preset 1      # belirli ön ayarla başlat (0..3)
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def main() -> int:
    ap = argparse.ArgumentParser(description="Radial-radial swirler CAD")
    ap.add_argument("--preset", type=int, default=None, help="Başlangıç ön ayarı indeksi")
    ap.add_argument("--params", type=str, default=None, help="Başlangıç parametre dosyası (.json)")
    args, qt_args = ap.parse_known_args()

    import matplotlib

    matplotlib.use("Qt5Agg")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName("Radial-Radial Swirler CAD")
    app.setStyle("Fusion")

    from swirler.occ_compat import quiet_occ

    quiet_occ()
    from gui.main_window import MainWindow

    win = MainWindow()
    if args.params:
        from swirler.params import load_json

        win.params_panel.set_params(load_json(args.params))
    elif args.preset is not None:
        win.preset_box.setCurrentIndex(args.preset)
        win.apply_preset()
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
