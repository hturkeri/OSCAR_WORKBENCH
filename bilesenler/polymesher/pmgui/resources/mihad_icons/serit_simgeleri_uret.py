"""polyMesher şerit (ribbon) simgelerini üretir: mihad_icons/light ve mihad_icons/dark altına 24x24 çizgi SVG.

MiHAD simge paketi v1 ve Workbench şerit simgeleriyle (workbench/ui/resources/icons/serit_simgeleri_uret.py) aynı
dil: 24x24 koordinat, 1.7 kalınlıkta yuvarlak uçlu çizgi, ana renk + vurgu rengi. Simgelerin kaynağı bu dosyadır;
değişiklikten sonra çalıştırın:

    python pmgui/resources/mihad_icons/serit_simgeleri_uret.py

Dosya adı simge anahtarıdır: pmgui.icons.icon("<ad>") önce bu klasördeki <ad>.svg dosyasını çizer.
Her simge (ana, vurgu) çiftidir: "ana" koyu çizgiyle, "vurgu" mavi çizgiyle çizilen SVG path / shape öğeleri.
"""
import os

THEMES = {"light": ("#12283A", "#246BFD"), "dark": ("#EDF4FF", "#60A5FA")}

_EYE = "M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z"
_FRAME = "M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5"
_DOC = "M5 3h10l4 4v14H5z M15 3v4h4"
_FACE = "M3 18 8 8h13l-5 10z"


def _hex(cx, cy, a=4.4, h=3.8):
    """Düz tepeli altıgen (çokyüzlü hücre kesiti)."""
    pts = [(cx - a, cy), (cx - a / 2, cy - h), (cx + a / 2, cy - h), (cx + a, cy), (cx + a / 2, cy + h),
           (cx - a / 2, cy + h)]
    return "M" + " ".join(f"{x:g} {y:g}" for x, y in pts) + "z"


#: ad -> (ana çizgi öğeleri, vurgu çizgi öğeleri)
ICONS = {
    # ---- Proje
    "save_as": ('<path d="M12 21H3V3h14l3 3v5 M7 3v6h8V3"/>',
                '<path d="M19.5 13.5l2 2-5.5 5.5H14v-2z"/>'),
    "quit": ('<path d="M14 4H5v16h9"/>',
             '<path d="M10 12h11 M17.5 8.5 21 12l-3.5 3.5"/>'),
    "geo_file": ('<path d="M3 5h6l2 2.5h10V20H3z"/>',
                 '<path d="m12 10.5 3.5 1.7v3.6L12 17.5l-3.5-1.7v-3.6z M8.5 12.2 12 14l3.5-1.8 M12 14v3.5"/>'),
    "convert": ('<path d="M3 3h7.5v8.5H3z M13.5 12.5H21V21h-7.5z"/>',
                '<path d="M13.5 5H16a1.5 1.5 0 0 1 1.5 1.5V9.5 M15 7.5l2.5 2.5L20 7.5 '
                'M10.5 19H8a1.5 1.5 0 0 1-1.5-1.5v-3 M4 16.5 6.5 14 9 16.5"/>'),
    "backend": ('<path d="M3 4h18v16H3z M3 8h18"/>',
                '<path d="m7 11.5 2.5 2.5L7 16.5 M12 16.5h4.5"/>'),
    "camera": ('<path d="M3 7h4l1.5-2.5h7L17 7h4v12H3z"/>',
               '<circle cx="12" cy="13" r="3.5"/>'),
    "report_mesh": (f'<path d="{_DOC}"/>',
                    '<path d="m12 10.5 4 7H8z M10 14h4"/>'),
    "report_quality": (f'<path d="{_DOC}"/>',
                       '<path d="M9 17.5v-3 M12 17.5v-6.5 M15 17.5v-4.5"/>'),
    "save_console": ('<path d="M21 11V4H3v14h9 M3 8h18"/>',
                     '<path d="M18 13.5v7.5 M14.8 18l3.2 3 3.2-3"/>'),
    # ---- Ağ: görevler
    "task_zones": ('<path d="M3 3h7.5v7.5H3z M13.5 13.5H21V21h-7.5z"/>',
                   '<path d="M13.5 3H21v7.5h-7.5z M3 13.5h7.5V21H3z"/>'),
    "task_periodic": ('<path d="M12 21 4.5 7 M12 21l7.5-14"/>',
                      '<path d="M6.5 4.6a11.5 11.5 0 0 1 11 0 M14.3 2.2l3.2 2.4-3.4 1.6 M9.7 2.2 6.5 4.6l3.4 1.6"/>'),
    "task_layers": ('<path d="M3 20.5c5-3.2 13-3.2 18 0"/>',
                    '<path d="M3 17.5c5-3.2 13-3.2 18 0 M3 13.5c5-3.2 13-3.2 18 0 M3 8c5-3.2 13-3.2 18 0"/>'),
    "task_volume": (f'<path d="{_hex(8.7, 8)} {_hex(8.7, 15.6)}"/>',
                    f'<path d="{_hex(15.3, 11.8)}"/>'),
    # ---- Ağ: denetim
    "check": ('<circle cx="12" cy="12" r="9"/>',
              '<path d="m7.8 12.5 3 3 5.4-6.5"/>'),
    "quality": ('<path d="M4.2 17.5a9 9 0 1 1 15.6 0 M12 4v2 M5 10.5l1.8.8 M19 10.5l-1.8.8"/>',
                '<path d="M12 15.5 16 9"/><circle cx="12" cy="15.5" r="1.6"/>'),
    "history": ('<path d="M3.6 13a8.5 8.5 0 1 0 2.2-6.5 M3.5 3v4.5H8"/>',
                '<path d="M12 7.5V12l3.2 2"/>'),
    "bounds": ('<path d="M3 4v16 M21 4v16"/>',
               '<path d="M6.5 12h11 M9.5 9l-3 3 3 3 M14.5 9l3 3-3 3"/>'),
    "fault": ('<path d="M12 3 22 20H2z"/>',
              '<path d="M12 10v4.5"/><circle cx="12" cy="17.2" r=".5"/>'),
    # ---- Seçim / fare
    "boxzoom": ('<path stroke-dasharray="2.6 2.6" d="M3 3h13v10.5H3z"/>',
                '<circle cx="15" cy="15" r="4"/><path d="m18 18 3.5 3.5"/>'),
    "clear_sel": ('<path stroke-dasharray="2.6 2.6" d="M3 3h13v13H3z"/>',
                  '<path d="m14.5 14.5 6.5 6.5 M21 14.5 14.5 21"/>'),
    # ---- Görünüm: kamera
    "fit": ('<path d="M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5"/>',
            '<path d="M8 8h8v8H8z"/>'),
    "back": ('<path d="M20 12H6"/>',
             '<path d="M10.5 6.5 5 12l5.5 5.5"/>'),
    "forward": ('<path d="M4 12h14"/>',
                '<path d="M13.5 6.5 19 12l-5.5 5.5"/>'),
    "perspective": ('<path d="M8 5h8l5 15H3z"/>',
                    '<path d="M12 5v15 M5.6 12.2h12.8"/>'),
    "axes": ('<path d="M12 13V3.5 M12 13l8.2 4.8 M12 13l-8.2 4.8"/>',
             '<path d="M9.5 6 12 3.5 14.5 6 M16.8 18.6l3.4-.8-.9-3.4 M7.2 18.6l-3.4-.8.9-3.4"/>'),
    # ---- Görünüm: gösterim
    "edges": ('<path d="M4 4h16v16H4z"/>',
              '<path d="M4 12h16 M12 4v16 M4 20 20 4"/>'),
    "wire": ('<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9z"/>',
             '<path d="M4 7.5 12 12l8-4.5 M12 12v9"/><path stroke-dasharray="2 2.4" d="M12 3v9 M4 16.5l8-4.5 8 4.5"/>'),
    "transparent": ('<path d="M3 3h12v12H3z"/>',
                    '<path d="M9 9h12v12H9z"/>'),
    "planar": ('<path d="M6.5 4h11l4.5 9-10 8-10-8z"/>',
               '<path stroke-dasharray="2.2 2.4" d="M6.5 4 12 21 M17.5 4 12 21"/>'),
    # ---- Görünüm: görünürlük (bölge = göz, yüz = paralelkenar)
    "show": (f'<path d="{_EYE}"/>',
             '<circle cx="12" cy="12" r="3"/>'),
    "hide": (f'<path d="{_EYE}"/><circle cx="12" cy="12" r="3"/>',
             '<path d="M4.5 3.5 19.5 20.5"/>'),
    "isolate": (f'<path d="{_FRAME}"/>',
                '<path d="M6 12s2.2-3.6 6-3.6 6 3.6 6 3.6-2.2 3.6-6 3.6S6 12 6 12z"/><circle cx="12" cy="12" r="1.2"/>'),
    "show_faces": ('<path d="M2.5 19.5 6.5 12h12l-4 7.5z"/>',
                   '<path d="M9.3 9 11.5 4.5h10L18.5 10"/>'),
    "hide_face": (f'<path d="{_FACE}"/>',
                  '<path d="M6 4 18 21"/>'),
    "isolate_face": (f'<path d="{_FRAME}"/>',
                     '<path d="M7 15.5 9.5 8.5h7.5l-2.5 7z"/>'),
    # ---- Yardım
    "shortcuts": ('<path d="M2 6h20v12H2z"/>',
                  '<path d="M6 10h.4 M10 10h.4 M14 10h.4 M18 10h.4 M7.5 14h9"/>'),
    "mouse": ('<path d="M12 3a5.5 5.5 0 0 1 5.5 5.5v7a5.5 5.5 0 0 1-11 0v-7A5.5 5.5 0 0 1 12 3z"/>',
              '<path d="M12 7v3.5"/>'),
    "about": ('<circle cx="12" cy="12" r="9"/>',
              '<path d="M12 11v6"/><circle cx="12" cy="7.6" r=".6"/>'),
    # ---- Görev eylemleri (görev ağacı sağ tık menüsü, eylem satırı)
    "update": ('<path d="M20 12a8 8 0 1 1-2.6-5.9 M20.5 3v4.5H16"/>',
               '<path d="M12.8 7.5 9.5 12.6h4l-1.4 4.4"/>'),
    "update_to": ('<path d="M4 4h16 M4 20h16"/>',
                  '<path d="M12 7v10 M8 13l4 4 4-4"/>'),
    "revert": ('<path d="M8 6H15a5 5 0 0 1 0 10H6 M11 3 8 6l3 3"/>',
               '<path d="m4 21 1-3.5 7-7 2.5 2.5-7 7z"/>'),
    "more": ('<path d="M3 5h18v14H3z"/>',
             '<path d="M8 12h.2 M12 12h.2 M16 12h.2"/>'),
    "rename": ('<path d="M3 7h12v10H3z M6.5 14.5v-5 M5 9.5h3"/>',
               '<path d="M19 4v16 M17 4h4 M17 20h4"/>'),
    "delete": ('<path d="M4 7h16 M9 7V4h6v3 M6.5 7l1 13h9l1-13"/>',
               '<path d="M10 11v5.5 M14 11v5.5"/>'),
    # ---- Pencere düzeni
    "panel_left": ('<path d="M3 4h18v16H3z"/>',
                   '<path d="M9 4v16 M5 8h2 M5 11.5h2 M5 15h2"/>'),
    "panel_console": ('<path d="M3 4h18v16H3z"/>',
                      '<path d="M3 14h18 M6 17h4"/>'),
    "reset_layout": ('<path d="M3 4h18v16H3z M9 4v16"/>',
                     '<path d="M19 12.5a3.5 3.5 0 1 1-1.2-2.6 M18.3 8.5v2h-2"/>'),
    # ---- Şerit
    "ribbon_collapse": ('<path d="M3 4h18v6H3z"/>',
                        '<path d="m8 19 4-4 4 4"/>'),
    "ribbon_expand": ('<path d="M3 4h18v6H3z"/>',
                      '<path d="m8 15 4 4 4-4"/>'),
}


def svg(main, accent, ink, hi):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<g fill="none" stroke="{ink}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            f'{main}<g stroke="{hi}">{accent}</g></g></svg>')


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    for theme, (ink, hi) in THEMES.items():
        d = os.path.join(here, theme)
        os.makedirs(d, exist_ok=True)
        for name, (a, b) in ICONS.items():
            with open(os.path.join(d, f"{name}.svg"), "w", encoding="utf-8", newline="\n") as f:
                f.write(svg(a, b, ink, hi))
    print(f"{len(ICONS)} simge x {len(THEMES)} tema yazıldı: {here}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
