"""
Teknik resim testleri (GUI gerektirmez).  Çalıştırma:  python -m pytest -q tests/test_drawing.py
"""
from __future__ import annotations

import math
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from swirler.design import compute, stage  # noqa: E402
from swirler.drawing import (DrawingOptions, export_dxf_all, export_pdf, fit, fmt, general_lin,  # noqa: E402
                             make_drawing, radial_section, tolerance_plan)
from swirler.geometry import build_model  # noqa: E402
from swirler.occ_compat import quiet_occ  # noqa: E402
from swirler.params import coerce, default_params  # noqa: E402
from swirler.presets import get_preset, preset_names  # noqa: E402

quiet_occ()


def test_formatting_and_iso_tables():
    assert fmt(23.0) == "23" and fmt(3.5) == "3,5" and fmt(14.4512) == "14,45"
    assert fit(7.0, "H", 8) == ("H8", 0.022, 0.0)          # ISO 286: 6–10 mm IT8 = 22 µm
    assert fit(26.0, "h", 7)[2] == -0.021                    # 18–30 mm IT7 = 21 µm
    assert general_lin(23.0, "m") == 0.2 and general_lin(2.0, "f") == 0.05


def test_radial_section_matches_vane_geometry():
    """B–B kesitindeki kanat kesitleri tasarımdaki kanat çizgisiyle aynı yerde (ayna yok)."""
    p = default_params()
    m = build_model(p, with_cfd=False)
    st = m.st
    xB = 0.5 * (st.x_p0 + st.x_p1)
    v = radial_section(m, xB)
    sg = stage(p, "primary", st)
    q = sg.line_point(0.5 * sg.lam_out())                    # 0 numaralı kanadın orta noktası (y, z)
    hit = False
    for T in v.tris:
        for tri in T:
            a, b, c = tri
            d = lambda u, w: (w[0] - u[0]) * (q[1] - u[1]) - (w[1] - u[1]) * (q[0] - u[0])  # noqa: E731
            s1, s2, s3 = d(a, b), d(b, c), d(c, a)
            if (s1 >= -1e-9 and s2 >= -1e-9 and s3 >= -1e-9) or (s1 <= 1e-9 and s2 <= 1e-9 and s3 <= 1e-9):
                hit = True
    assert hit
    dmin = 1e9                                               # görünür kenarlar da aynı yerde
    for pl in v.visible:
        for a, b in zip(pl[:-1], pl[1:]):
            ab = b - a
            t = np.clip(np.dot(q - a, ab) / (np.dot(ab, ab) + 1e-18), 0, 1)
            dmin = min(dmin, float(np.linalg.norm(a + t * ab - q)))
    assert dmin < 0.5 * sg.t + 0.05


def _check(p, opt=None):
    rep = compute(p)
    assert not rep.has_errors
    m = build_model(p, with_cfd=False)
    sheets = make_drawing(m, opt or DrawingOptions(), rep)
    assert len(sheets) == 3
    for sh in sheets:
        assert len(sh.lines) > 100 and sh.texts
        allp = np.vstack([l for l, _ in sh.lines] + [t for t in sh.fills])
        assert allp[:, 0].min() >= 4.9 and allp[:, 0].max() <= sh.width - 4.9
        assert allp[:, 1].min() >= 4.9 and allp[:, 1].max() <= sh.height - 4.9   # her şey kağıt içinde
    T = tolerance_plan(p, rep, opt or DrawingOptions())
    return m, sheets, T


def test_all_presets_and_vane_types():
    for name in preset_names():
        _check(get_preset(name))
    base = dict(default_params())
    for pt, stt in (("curved", "curved"), ("slot", "slot"), ("hole", "slot")):
        q = dict(base)
        q.update(prim_type=pt, sec_type=stt)
        _check(coerce(q))
    _check(default_params(), DrawingOptions(method="am", general_class="f", material="Inconel 625"))


def test_tolerance_plan_and_exports():
    p = default_params()
    m, sheets, T = _check(p)
    feats = " ".join(i.feature for i in T["items"])
    for key in ("kanal boğazı w", "kanat açısı", "Venturi boğaz çapı", "Ferrule", "Kap dış çapı"):
        assert key in feats
    texts = " ".join(t.s for sh in sheets for t in sh.texts)
    assert "±0,03" in texts and "H8" in texts and "h7" in texts and "◎" in texts
    with tempfile.TemporaryDirectory() as d:
        export_pdf(os.path.join(d, "r.pdf"), sheets)
        assert os.path.getsize(os.path.join(d, "r.pdf")) > 20000
        files = export_dxf_all(os.path.join(d, "r.dxf"), sheets)
        assert len(files) == 3
        txt = open(files[0], encoding="ascii").read()
        assert txt.startswith("0\nSECTION") and txt.rstrip().endswith("EOF") and "KENAR" in txt


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            print("ok", k)
    _ = math
