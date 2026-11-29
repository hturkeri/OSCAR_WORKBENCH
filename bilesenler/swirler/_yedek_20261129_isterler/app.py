"""
Radial-Radial Swirler CAD — masaüstü uygulaması.

Çalıştırma:
    python app.py                 # GUI
    python app.py --preset 1      # belirli ön ayarla başlat (0..4)
    python app.py --params swirler.json --wb-save swirler.json   # MTAG Workbench düzenleme kipi
                                  # (veya ortam değişkeni SWIRLER_WB_SAVE; hücre adı --wb-cell / SWIRLER_WB_CELL)
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def build_window(argv=None):
    """QApplication ve ana pencereyi kurar (gösterilmeden): (app, win). main() ve testler kullanır."""
    ap = argparse.ArgumentParser(description="Radial-radial swirler CAD")
    ap.add_argument("--preset", type=int, default=None, help="Başlangıç ön ayarı indeksi")
    ap.add_argument("--params", type=str, default=None, help="Başlangıç parametre dosyası (.json)")
    ap.add_argument("--wb-save", type=str, default=None,
                    help="MTAG Workbench kipi: 'Workbench'e Kaydet' (Ctrl+S) bu dosyaya atomik yazar")
    ap.add_argument("--wb-cell", type=str, default=None, help="Workbench hücre adı (pencere başlığı)")
    args, qt_args = ap.parse_known_args(sys.argv[1:] if argv is None else argv)
    wb_save = (args.wb_save or os.environ.get("SWIRLER_WB_SAVE", "")).strip() or None

    import matplotlib

    matplotlib.use("Qt5Agg")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication.instance() or QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName("Radial-Radial Swirler CAD")
    app.setStyle("Fusion")

    from swirler.occ_compat import quiet_occ

    quiet_occ()
    from gui.main_window import MainWindow

    win = MainWindow(wb_save=wb_save, wb_cell=args.wb_cell)
    # Workbench kipinde --params verilmezse kayıt dosyası (varsa) açılır
    params_path = args.params or (wb_save if wb_save and os.path.isfile(wb_save) else None)
    if params_path:
        from swirler.params import load_json

        win.params_panel.set_params(load_json(params_path))
    elif args.preset is not None:
        win.preset_box.setCurrentIndex(args.preset)
        win.apply_preset()
    if wb_save:
        win.wb_mark_saved()
    return app, win


def main() -> int:
    app, win = build_window()
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
