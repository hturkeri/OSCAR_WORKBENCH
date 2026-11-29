"""Meridyen kesit ve kanat kaskadı 2B çizimleri (matplotlib, Qt5Agg)."""
from __future__ import annotations

import math

import numpy as np
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.patches import PathPatch, Polygon, Rectangle
from matplotlib.path import Path
from PyQt5.QtWidgets import QCheckBox, QHBoxLayout, QVBoxLayout, QWidget

from swirler.design import (DEG, corner_fillets, envelope_profile, fillet_segment, fluid_profile, injector,
                            polyline, stage, stations)

C_METAL = "#9aa3b2"
C_METAL_EDGE = "#3b4250"
C_FLUID = "#cfe3ff"
C_PRI = "#2b6cd4"
C_SEC = "#d4572b"
C_NOZ = "#d98a2e"


class _Canvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.fig = Figure(figsize=(7, 5), dpi=100, tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.canvas)

    def save(self, path: str) -> None:
        self.fig.savefig(path, dpi=200)


def draw_section_details(ax, p, st, signs=((1, 1.0),), bg="white", z=2.5) -> None:
    """Kanatsız giriş boşluklarını ve köşe yuvarlatmalarını kesit çizimine işler."""
    for which in ("primary", "secondary"):
        sg = stage(p, which, st)
        if sg.r_inlet > sg.r_out + 1e-9:
            for sgn, alpha in signs:
                y0 = sg.r_out if sgn > 0 else -sg.r_inlet
                ax.add_patch(Rectangle((sg.x0, y0), sg.x1 - sg.x0, sg.r_inlet - sg.r_out, fc=C_FLUID,
                                       ec="none", alpha=alpha, zorder=z))
    colors = {"fluid_add": C_FLUID, "env_remove": bg, "fluid_remove": C_METAL, "env_add": C_METAL}
    for f in corner_fillets(p, st):
        poly = f.polygon(18)
        arc = poly[1:]
        for sgn, alpha in signs:
            q, a = poly.copy(), arc.copy()
            q[:, 1] *= sgn
            a[:, 1] *= sgn
            fc = colors[f.target]
            ax.add_patch(Polygon(q, closed=True, fc=fc, ec=fc, lw=1.3, alpha=1.0 if fc == bg else alpha,
                                 zorder=z + 0.1))
            ax.plot(a[:, 0], a[:, 1], color=C_METAL_EDGE, lw=0.9, alpha=alpha, zorder=z + 0.2)


def draw_meridional(ax, p, mirror: bool = True) -> None:
    st = stations(p)
    env = polyline(envelope_profile(p, st))
    flu = polyline(fluid_profile(p, st), n=32)
    for sgn, alpha in ((1, 1.0), (-1, 0.45)) if mirror else ((1, 1.0),):
        e = env.copy()
        e[:, 1] *= sgn
        f = flu.copy()
        f[:, 1] *= sgn
        ax.add_patch(Polygon(e, closed=True, fc=C_METAL, ec=C_METAL_EDGE, lw=1.0, alpha=alpha, zorder=1))
        ax.add_patch(Polygon(f, closed=True, fc=C_FLUID, ec=C_METAL_EDGE, lw=0.8, alpha=alpha, zorder=2))
        for which, col in (("primary", C_PRI), ("secondary", C_SEC)):
            sg = stage(p, which, st)
            y0 = sg.r_in if sgn > 0 else -sg.r_out
            ax.add_patch(Rectangle((sg.x0, y0), sg.x1 - sg.x0, sg.r_out - sg.r_in, fc=col, ec=col,
                                   alpha=0.22 * alpha, hatch="///", lw=0.8, zorder=3))
        if injector(p)[1]:
            x1 = st.x_p0 + max(p.noz_l_tip, 0.0)
            y0 = 0 if sgn > 0 else -p.noz_r
            ax.add_patch(Rectangle((st.x_front, y0), x1 - st.x_front, p.noz_r, fc=C_NOZ, ec="#7a4a12",
                                   alpha=0.85 * alpha, zorder=4))
    draw_section_details(ax, p, st, ((1, 1.0), (-1, 0.45)) if mirror else ((1, 1.0),))
    ax.axhline(0, color="#555", lw=0.8, ls=(0, (8, 3, 2, 3)), zorder=5)

    # ölçü notları
    def dim(x, r, text, dx=0.0, dy=0.0, ha="left"):
        ax.annotate(text, xy=(x, r), xytext=(x + dx, r + dy), fontsize=8, ha=ha, color="#1d2433",
                    arrowprops=dict(arrowstyle="-", color="#555", lw=0.6), zorder=6)
    span = st.r_env_max
    dim(st.x_t0 + 0.5 * p.ven_l_throat, p.ven_r_throat, f"D_t = {2*p.ven_r_throat:.2f}", 0, -0.35 * span)
    dim(st.x_ve, st.r_ve, f"venturi çıkış Ø{2*st.r_ve:.2f}\nθ_d = {p.ven_div_angle:.1f}°", 2, -0.12 * span)
    if p.flare_l > 0:
        dim(st.x_f0 + 0.5 * (st.x_fe - st.x_f0), 0.5 * (p.cup_r + st.r_fe),
            f"flare θ_f = {p.flare_angle:.1f}°\nØ{2*st.r_fe:.2f}", 3, 0.15 * span)
    if st.fil_r > 0:
        fil = fillet_segment(st).sample(9)[4]
        dim(fil[0], fil[1], f"R_f = {st.fil_r:.2f}", 3.5, -0.22 * span)
    dim(st.x_s1 + 0.5 * (st.x_f0 - st.x_s1), p.cup_r, f"D_c = {2*p.cup_r:.2f}", 0, 0.05 * span)
    sp, ss = stage(p, "primary", st), stage(p, "secondary", st)
    ax.text(0.02, 0.98, f"Primer: N={sp.n}, α={sp.alpha/DEG:.0f}°, {sp.vtype}", transform=ax.transAxes,
            ha="left", va="top", fontsize=8, color=C_PRI, zorder=6)
    ax.text(0.02, 0.945, f"Sekonder: N={ss.n}, α={ss.alpha/DEG:.0f}°, {ss.vtype}", transform=ax.transAxes,
            ha="left", va="top", fontsize=8, color=C_SEC, zorder=6)
    ax.set_aspect("equal")
    pad = 0.12 * (st.x_fe - st.x_front)
    ax.set_xlim(st.x_front - pad, st.x_fe + pad)
    ax.set_ylim(-(span * 1.25) if mirror else -0.05 * span, span * 1.35)
    ax.set_xlabel("x [mm] (akış →)")
    ax.set_ylabel("r [mm]")
    ax.grid(True, ls=":", lw=0.5, alpha=0.6)
    ax.set_title("Meridyen kesit (gri: donanım, mavi: akış, taralı: kanat halkası)", fontsize=9)


def _stage_outlines(sg):
    """Kaskad çizimi için her kanadın/kanalın (y, z) poligonu."""
    polys = []
    if sg.vtype in ("flat", "curved"):
        a, b = sg.section_outline(0.0, 0.0, n=41)
        base = np.vstack([a, b[::-1]])
        kind = "vane"
    else:
        width = sg.w if sg.vtype == "slot" else sg.d
        c = sg.camber(2)
        d = c[-1] - c[0]
        d /= np.linalg.norm(d)
        nrm = np.array([-d[1], d[0]])
        h = 0.5 * width
        base = np.array([c[0] + h * nrm, c[-1] + h * nrm, c[-1] - h * nrm, c[0] - h * nrm])
        kind = "channel"
    for k in range(sg.n):
        a = 2 * math.pi * k / sg.n
        R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        polys.append(base @ R.T)
    return polys, kind


def draw_cascade(ax, p) -> None:
    st = stations(p)
    th = np.linspace(0, 2 * math.pi, 361)
    for which, col in (("secondary", C_SEC), ("primary", C_PRI)):
        sg = stage(p, which, st)
        ax.fill(np.r_[sg.r_out * np.cos(th), sg.r_in * np.cos(th[::-1])],
                np.r_[sg.r_out * np.sin(th), sg.r_in * np.sin(th[::-1])],
                color=col, alpha=0.06 if sg.vtype in ("flat", "curved") else 0.35, lw=0)
        for r in (sg.r_in, sg.r_out):
            ax.plot(r * np.cos(th), r * np.sin(th), color=col, lw=0.8, ls="--")
        if sg.r_inlet > sg.r_out + 1e-9:  # kanatsız giriş boşluğu
            ax.plot(sg.r_inlet * np.cos(th), sg.r_inlet * np.sin(th), color=col, lw=1.0, ls=":")
        polys, kind = _stage_outlines(sg)
        outer = np.column_stack([sg.r_out * np.cos(th), sg.r_out * np.sin(th)])
        inner = np.column_stack([sg.r_in * np.cos(th[::-1]), sg.r_in * np.sin(th[::-1])])
        verts = np.vstack([outer, inner])
        codes = ([Path.MOVETO] + [Path.LINETO] * (len(outer) - 1)) + \
                ([Path.MOVETO] + [Path.LINETO] * (len(inner) - 1))
        clip = PathPatch(Path(verts, codes), transform=ax.transData, fc="none", ec="none")
        ax.add_patch(clip)
        for poly in polys:
            if kind == "vane":
                pp = Polygon(poly, closed=True, fc=C_METAL, ec=C_METAL_EDGE, lw=0.7, zorder=3)
            else:
                pp = Polygon(poly, closed=True, fc="white", ec=col, lw=0.8, zorder=3)
            ax.add_patch(pp)
            pp.set_clip_path(clip)
        # akış yönü oku (θ=0 kanalı çıkışı)
        d = sg.flow_dir()
        L = max(0.9 * (sg.r_out - sg.r_in), 3.0)
        for k in range(0, sg.n, max(1, sg.n // 4)):
            a = 2 * math.pi * (k + 0.5) / sg.n
            R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
            q = R @ (np.array([sg.r_in, 0.0]) + 0.85 * (sg.r_out - sg.r_in) * (-d))
            ax.annotate("", xy=q + L * (R @ d), xytext=q,
                        arrowprops=dict(arrowstyle="-|>", color=col, lw=1.4), zorder=5)
        rot = "CCW" if sg.sign > 0 else "CW"
        ax.text(0.02, 0.98 if which == "primary" else 0.945,
                f"{'Primer' if which == 'primary' else 'Sekonder'}: {sg.n} × {sg.vtype}, "
                f"α={sg.alpha/DEG:.0f}°, {rot}", transform=ax.transAxes, ha="left", va="top", fontsize=8,
                color=col)
    ax.add_patch(Polygon(np.column_stack([p.ven_r_throat * np.cos(th), p.ven_r_throat * np.sin(th)]),
                         closed=True, fill=False, ec="#444", lw=0.6, ls=":"))
    lim = st.r_env_max * 1.12
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim * 1.18)
    ax.set_aspect("equal")
    ax.set_xlabel("y [mm]")
    ax.set_ylabel("z [mm]")
    ax.grid(True, ls=":", lw=0.5, alpha=0.5)
    ax.set_title("Kanat kaskadı — aşağı akımdan (yanma odasından) bakış", fontsize=9)


class MeridionalPlot(_Canvas):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._p = None
        self.chk_mirror = QCheckBox("Tam kesit (eksene göre aynala)")
        self.chk_mirror.toggled.connect(lambda _: self._p is not None and self.update_params(self._p))
        row = QHBoxLayout()
        row.setContentsMargins(6, 0, 6, 0)
        row.addWidget(self.chk_mirror)
        row.addStretch(1)
        self.layout().insertLayout(1, row)

    def update_params(self, p) -> None:
        self._p = p
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        try:
            draw_meridional(ax, p, mirror=self.chk_mirror.isChecked())
        except Exception as exc:  # geçersiz geometri: mesajı göster
            ax.text(0.5, 0.5, f"Çizilemedi:\n{exc}", ha="center", va="center", transform=ax.transAxes)
        self.canvas.draw_idle()


class CascadePlot(_Canvas):
    def update_params(self, p) -> None:
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        try:
            draw_cascade(ax, p)
        except Exception as exc:
            ax.text(0.5, 0.5, f"Çizilemedi:\n{exc}", ha="center", va="center", transform=ax.transAxes)
        self.canvas.draw_idle()


# --------------------------------------------------------------------------------------
# Yanma odası ve jet delikleri
# --------------------------------------------------------------------------------------
C_ROW = {1: "#2b6cd4", 2: "#d4572b"}
C_LINER = "#c9a77c"


def draw_chamber(ax_s, ax_f, p, rep=None) -> None:
    from swirler.jets import chamber_geom, jet_rows, jets_active, liner_outer_extent

    st = stations(p)
    vals = rep.values if rep is not None else {}
    if not p.cfd_chamber:
        for ax in (ax_s, ax_f):
            ax.text(0.5, 0.5, "Yanma odası kapalı\n(CFD alanı / çıktı → Yanma odası ekle)", ha="center",
                    va="center", transform=ax.transAxes)
            ax.set_axis_off()
        return
    square, H, A_L, D_L = chamber_geom(p)
    t = p.liner_t
    jets = jets_active(p)
    annulus = jets and p.jet_feed == "annulus" and p.cfd_plenum
    rows = jet_rows(p, st.x_fe) if jets else []

    # ---- yan kesit (x–y) --------------------------------------------------------
    env = polyline(envelope_profile(p, st))
    flu = polyline(fluid_profile(p, st), n=24)
    for sgn in (1, -1):
        e, f = env.copy(), flu.copy()
        e[:, 1] *= sgn
        f[:, 1] *= sgn
        ax_s.add_patch(Polygon(e, closed=True, fc=C_METAL, ec=C_METAL_EDGE, lw=0.7, zorder=2))
        ax_s.add_patch(Polygon(f, closed=True, fc=C_FLUID, ec=C_METAL_EDGE, lw=0.5, zorder=3))
    draw_section_details(ax_s, p, st, ((1, 1.0), (-1, 1.0)), z=3.5)
    ax_s.add_patch(Rectangle((st.x_fe, -H), st.x_out - st.x_fe, 2 * H, fc=C_FLUID, ec="none", zorder=1))
    if jets or annulus:
        x_l0 = st.x_aft if annulus else st.x_fe
        for sgn in (1, -1):
            y0 = H if sgn > 0 else -H - t
            ax_s.add_patch(Rectangle((x_l0 if annulus else st.x_fe, y0), st.x_out - (x_l0 if annulus else st.x_fe),
                                     t, fc=C_LINER, ec="#7a5a32", lw=0.7, zorder=4))
        if annulus:  # kubbe bloğu
            for sgn in (1, -1):
                y0 = 0 if sgn > 0 else -(H + t)
                ax_s.add_patch(Rectangle((st.x_aft, y0), st.x_fe - st.x_aft, H + t, fc=C_LINER, ec="none",
                                         alpha=0.55, zorder=1.5))
    else:
        ax_s.plot([st.x_fe, st.x_out], [H, H], color=C_METAL_EDGE, lw=1.2)
        ax_s.plot([st.x_fe, st.x_out], [-H, -H], color=C_METAL_EDGE, lw=1.2)
    if p.cfd_plenum:
        x1 = st.x_out if annulus else st.x_aft
        R = p.cfd_plenum_r
        ax_s.plot([st.x_in, x1, x1], [R, R, (H + t) if annulus else st.r_env_max], color="#555", lw=0.8,
                  ls="--")
        ax_s.plot([st.x_in, x1, x1], [-R, -R, -((H + t) if annulus else st.r_env_max)], color="#555", lw=0.8,
                  ls="--")
        ax_s.text(st.x_in + 1, R * 1.02, "gövde (annulus)" if annulus else "plenum", fontsize=7, color="#555",
                  va="bottom")
    # bölge işaretleri (tipik): primer ≈ 0.75 D_L, ara ≈ +0.5 D_L
    for xr, lbl in ((0.75, "≈ primer bölge sonu\n(0.75·D_L)"), (1.25, "≈ ara bölge sonu\n(+0.5·D_L)")):
        xx = st.x_fe + xr * D_L
        if xx < st.x_out:
            ax_s.axvline(xx, color="#888", lw=0.7, ls=":", zorder=5)
            ax_s.text(xx + 1, -H * 0.95, lbl, fontsize=6.5, color="#666", va="bottom")
    ax_s.axhline(0, color="#555", lw=0.6, ls=(0, (8, 3, 2, 3)))
    for row in rows:
        col = C_ROW[row.k]
        Y = vals.get(f"jet{row.k}_Y", float("nan"))
        sd, cd = math.sin(row.delta), math.cos(row.delta)
        for sgn in (1, -1):
            # delik (liner içinden geçen eksen) ve jet yönü
            yw = sgn * H
            ax_s.plot([row.x_abs - cd * t / sd, row.x_abs], [yw + sgn * t, yw], color=col, lw=max(1.5, row.d * 0.9),
                      solid_capstyle="butt", zorder=6, alpha=0.85)
            if math.isfinite(Y):
                depth = min(Y, 2 * H)
                L = depth / max(sd, 1e-6)
                ax_s.annotate("", xy=(row.x_abs + L * cd, yw - sgn * depth), xytext=(row.x_abs, yw),
                              arrowprops=dict(arrowstyle="-|>", color=col, lw=1.2, ls="--"), zorder=7)
        txt = f"{row.k}. sıra: {row.n}×Ø{row.d:g}, x={row.x_rel:g} mm"
        if math.isfinite(Y):
            txt += f"\nJ={vals.get(f'jet{row.k}_J', float('nan')):.0f}, Y_max={Y:.1f} mm, " \
                   f"C={vals.get(f'jet{row.k}_C', float('nan')):.2f}"
        if row.k == 1:
            ax_s.text(row.x_abs, H + t + 0.05 * H, txt, fontsize=7, color=col, ha="center", va="bottom",
                      zorder=8)
        else:
            ax_s.text(row.x_abs, -H - t - 0.05 * H, txt, fontsize=7, color=col, ha="center", va="top",
                      zorder=8)
    Rmax = max(p.cfd_plenum_r if p.cfd_plenum else 0, H + t) * 1.35
    ax_s.set_xlim(min(st.x_in if p.cfd_plenum else st.x_front, st.x_front) - 3, st.x_out + 3)
    ax_s.set_ylim(-Rmax, Rmax)
    ax_s.set_aspect("equal")
    ax_s.set_xlabel("x [mm] (akış →)")
    ax_s.set_ylabel("y [mm]")
    ax_s.grid(True, ls=":", lw=0.4, alpha=0.5)
    ax_s.set_title("Yan kesit (şematik; delikler üst/alt duvarda gösterilir, kesikli ok: Y_max)", fontsize=8.5)
    if not jets:
        ax_s.text(0.5, 0.92, "Jet delikleri kapalı — 'Yanma odası jetleri' grubundan açın.",
                  transform=ax_s.transAxes, ha="center", fontsize=8, color="#b06000")

    # ---- delik kesiti (y–z, aşağı akımdan bakış) ---------------------------------
    th = np.linspace(0, 2 * math.pi, 241)
    if square:
        for hh, fc in ((H + t, C_LINER), (H, C_FLUID)):
            ax_f.add_patch(Rectangle((-hh, -hh), 2 * hh, 2 * hh, fc=fc if (jets or hh == H) else "none",
                                     ec="#7a5a32" if hh > H else C_METAL_EDGE, lw=0.8))
    else:
        for rr, fc in ((H + t, C_LINER), (H, C_FLUID)):
            ax_f.add_patch(Polygon(np.column_stack([rr * np.cos(th), rr * np.sin(th)]), closed=True,
                                   fc=fc if (jets or rr == H) else "none",
                                   ec="#7a5a32" if rr > H else C_METAL_EDGE, lw=0.8))
    for rr, ls, lbl in ((p.cup_r, "-", "D_c"), (st.r_exit, "--", "flare çıkışı")):
        ax_f.plot(rr * np.cos(th), rr * np.sin(th), color="#777", lw=0.6, ls=ls)
    if p.cfd_plenum:
        R = p.cfd_plenum_r
        ax_f.plot(R * np.cos(th), R * np.sin(th), color="#555", lw=0.8, ls="--")
    for row in rows:
        col = C_ROW[row.k]
        Y = vals.get(f"jet{row.k}_Y", float("nan"))
        for h in row.holes:
            cy, cz = h.c[1], h.c[2]
            ny, nz = h.n[1], h.n[2]
            ax_f.plot([cy, cy + h.tn * ny], [cz, cz + h.tn * nz], color=col, lw=max(1.5, h.d * 0.9),
                      solid_capstyle="butt", alpha=0.85)
            if math.isfinite(Y):
                depth = min(Y, 2 * h.h0)
                ax_f.annotate("", xy=(cy - depth * ny, cz - depth * nz), xytext=(cy, cz),
                              arrowprops=dict(arrowstyle="-|>", color=col, lw=1.0, ls="--"))
    lim = max(p.cfd_plenum_r if p.cfd_plenum else 0, liner_outer_extent(p)) * 1.12
    ax_f.set_xlim(-lim, lim)
    ax_f.set_ylim(-lim, lim)
    ax_f.set_aspect("equal")
    ax_f.set_xlabel("y [mm]")
    ax_f.set_ylabel("z [mm]")
    ax_f.grid(True, ls=":", lw=0.4, alpha=0.5)
    ax_f.set_title("Delik kesiti (aşağı akımdan, tüm sıralar)", fontsize=8.5)


class ChamberPlot(_Canvas):
    def update_params(self, p, rep=None) -> None:
        self.fig.clear()
        gs = self.fig.add_gridspec(1, 2, width_ratios=[2.3, 1])
        ax_s = self.fig.add_subplot(gs[0, 0])
        ax_f = self.fig.add_subplot(gs[0, 1])
        try:
            draw_chamber(ax_s, ax_f, p, rep)
        except Exception as exc:
            ax_s.text(0.5, 0.5, f"Çizilemedi:\n{exc}", ha="center", va="center", transform=ax_s.transAxes)
        self.canvas.draw_idle()
