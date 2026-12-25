"""Şerit (ribbon) simgelerini üretir: resources/icons/light ve dark altına 24x24 çizgi SVG.

MiHAD simge paketi v1 ile aynı dil: 24x24 koordinat, 1.7 kalınlıkta yuvarlak uçlu çizgi, ana renk + vurgu rengi.
Simgelerin kaynağı bu dosyadır; değişiklikten sonra çalıştırın:

    python workbench/ui/resources/icons/serit_simgeleri_uret.py

Her simge (ana, vurgu) çiftidir: "ana" koyu çizgiyle, "vurgu" mavi çizgiyle çizilen SVG path / shape öğeleri.
"""
from __future__ import annotations

import os

THEMES = {"light": ("#12283A", "#246BFD"), "dark": ("#EDF4FF", "#60A5FA")}

#: ad -> (ana çizgi öğeleri, vurgu çizgi öğeleri)
ICONS: dict[str, tuple[str, str]] = {
    # ---- Dosya
    "save_as": ('<path d="M12 21H3V3h14l3 3v5 M7 3v6h8V3"/>',
                '<path d="M19.5 13.5l2 2-5.5 5.5H14v-2z"/>'),
    "archive": ('<path d="M3 4h18v4H3z M5 8v12h14V8"/>',
                '<path d="M10 12h4"/>'),
    "archive_open": ('<path d="M5 13v7h14v-7 M3 13l2-4h3 M21 13l-2-4h-3"/>',
                     '<path d="M12 15V4 M8.5 7.5 12 4l3.5 3.5"/>'),
    "recent": ('<circle cx="12" cy="12" r="9"/>',
               '<path d="M12 7v5l3.5 2"/>'),
    "quit": ('<path d="M14 4H5v16h9"/>',
             '<path d="M10 12h11 M17.5 8.5 21 12l-3.5 3.5"/>'),
    # ---- Düzen
    "delete": ('<path d="M4 6h16 M9 6V3h6v3 M6 6l1 15h10l1-15"/>',
               '<path d="M10 10v7 M14 10v7"/>'),
    # ---- Güncelleme
    "update_project": ('<path d="M20.5 12a8.5 8.5 0 1 1-3-6.5"/><path d="M17.5 2v3.5H14"/>',
                       '<path d="m10 8.5 5.5 3.5-5.5 3.5z"/>'),
    "refresh_project": ('<path d="M4 11a8 8 0 0 1 14-4.5 M20 13a8 8 0 0 1-14 4.5"/>',
                        '<path d="M18.5 2.5v4h-4 M5.5 21.5v-4h4"/>'),
    "update_dps": ('<path d="M3 4h10v16H3z M3 9.3h10 M3 14.7h10 M7 4v16"/>',
                   '<path d="m16 8 5.5 4-5.5 4z"/>'),
    # ---- Şema / görünüm
    "layout": ('<path d="M3 4h6v5H3z M15 4h6v5h-6z M9 15h6v5H9z"/>',
               '<path d="M6 9v3h12V9 M12 12v3"/>'),
    "zoom_fit": ('<path d="M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5"/>',
                 '<path d="M8 8h8v8H8z"/>'),
    "zoom_in": ('<circle cx="10.5" cy="10.5" r="7"/><path d="m15.7 15.7 5.3 5.3"/>',
                '<path d="M7.5 10.5h6 M10.5 7.5v6"/>'),
    "zoom_out": ('<circle cx="10.5" cy="10.5" r="7"/><path d="m15.7 15.7 5.3 5.3"/>',
                 '<path d="M7.5 10.5h6"/>'),
    "zoom_100": ('<path d="M3 4h18v16H3z"/>',
                 '<path d="M6.5 9.5 8.5 8v8 M15.5 9.5l2-1.5v8"/><circle cx="12" cy="10" r=".5"/>'
                 '<circle cx="12" cy="14.5" r=".5"/>'),
    "zoom_running": ('<path d="M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5"/>',
                     '<path d="m9 7.5 7 4.5-7 4.5z"/>'),
    "params": ('<path d="M3 6h9 M17 6h4 M3 12h3 M11 12h10 M3 18h10 M18 18h3"/>',
               '<circle cx="14.5" cy="6" r="2.5"/><circle cx="8.5" cy="12" r="2.5"/>'
               '<circle cx="15.5" cy="18" r="2.5"/>'),
    # ---- Paneller
    "panel_toolbox": ('<path d="M3 4h18v16H3z"/>',
                      '<path d="M9 4v16 M5.3 8h1.4 M5.3 11.5h1.4 M5.3 15h1.4"/>'),
    "panel_props": ('<path d="M3 4h18v16H3z"/>',
                    '<path d="M14 4v16 M16.5 8.5h2 M16.5 12h2 M16.5 15.5h2"/>'),
    "panel_messages": ('<path d="M3 4h18v16H3z"/>',
                       '<path d="M3 14h18 M6 17h7"/>'),
    "panel_progress": ('<path d="M3 4h18v16H3z M3 13h18"/>',
                       '<path d="M6 16.5h12"/><path stroke-width="2.6" d="M6 16.5h6"/>'),
    "ribbon_collapse": ('<path d="M3 4h18v6H3z"/>',
                        '<path d="m8 19 4-4 4 4"/>'),
    "ribbon_expand": ('<path d="M3 4h18v6H3z"/>',
                      '<path d="m8 15 4 4 4-4"/>'),
    # ---- Araçlar
    "sync": ('<path d="m12 7 4.5 2.5v5L12 17l-4.5-2.5v-5z M7.5 9.5 12 12l4.5-2.5 M12 12v5"/>',
             '<path d="M3 11a9 9 0 0 1 15.5-5.5 M21 13a9 9 0 0 1-15.5 5.5 M18.8 2v3.7H15 M5.2 22v-3.7H9"/>'),
    "script": ('<path d="M3 4h18v16H3z"/>',
               '<path d="m7 9.5 3 2.5-3 2.5 M12.5 15H17"/>'),
    "journal": ('<path d="M6 3h13v18H6z M3.5 7.5h4 M3.5 12h4 M3.5 16.5h4"/>',
                '<path d="M11 8h5 M11 11.5h5"/><circle cx="13.5" cy="16" r="1.6"/>'),
    "save_msgs": ('<path d="M21 14V4H3v13h4v4l5-4h3"/>',
                  '<path d="M18.5 14v7 M15.5 18.2l3 3 3-3"/>'),
    "units": ('<path d="M2 8h20v8H2z"/>',
              '<path d="M6 8v3.5 M10 8v2.2 M14 8v3.5 M18 8v2.2"/>'),
    "show_units": ('<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z"/>',
                   '<circle cx="12" cy="12" r="3"/>'),
    # ---- Yardım
    "conn_help": ('<path d="M2.5 4.5h7v6h-7z M14.5 13.5h7v6h-7z"/>',
                  '<path d="M9.5 7.5H13a2 2 0 0 1 2 2v4"/><path d="m12.8 11.3 2.2 2.2 2.2-2.2"/>'),
    "about": ('<circle cx="12" cy="12" r="9"/>',
              '<path d="M12 11v6"/><circle cx="12" cy="7.6" r=".6"/>'),
    # ---- Sistemler (Araç Kutusu şablonları; paket v1'de karşılığı olmayanlar)
    "parameters": ('<path d="M4 4h16v16H4z"/>',
                   '<path d="M8 15.5c2-7 3-7 4-3.5s2 3.5 4-3.5"/>'),
    "doe": ('<path d="M4 3v17h17"/>',
            '<circle cx="8.5" cy="15" r="1.3"/><circle cx="12" cy="8" r="1.3"/><circle cx="15" cy="13" r="1.3"/>'
            '<circle cx="19" cy="6" r="1.3"/><circle cx="18.5" cy="16" r="1.3"/>'),
    "optimization": ('<path d="M4 3v17h17 M7 7c2 9 6 11 13 3"/>',
                     '<circle cx="13.2" cy="14.3" r="2.2"/>'),
    "swirler_design": ('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
                       '<path d="M12 9.5c0-3 2-5 5-5.5 M14.5 12c3 0 5 2 5.5 5 M12 14.5c0 3-2 5-5 5.5 '
                       'M9.5 12c-3 0-5-2-5.5-5"/>'),
    "requirements": ('<path d="M5 3h14v18H5z"/>',
                     '<path d="m8 8 1.3 1.3L11.5 7 M14 8.2h2.5 M8 13l1.3 1.3 2.2-2.3 M14 13.2h2.5 '
                     'M8.2 17.5h8"/>'),
}


def svg(main: str, accent: str, ink: str, hi: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<g fill="none" stroke="{ink}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            f'{main}<g stroke="{hi}">{accent}</g></g></svg>')


def main() -> int:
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
