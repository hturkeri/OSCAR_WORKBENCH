"""
OpenCASCADE (OCP / cadquery-ocp) ile parametrik radial-radial swirler katı modeli.

Kurgu
-----
  ZARF       : donanımın dış sınırı (meridyen profilin 360° döndürülmesi)
  İÇ AKIŞ    : venturi içi + sekonder kanal + flare içi (döndürülmüş profil)
               ∪ primer halka geçitleri ∪ sekonder halka geçitleri
  DONANIM    : ZARF − İÇ AKIŞ          (kanatlar otomatik olarak kalan malzemedir)
  CFD ALANI  : (PLENUM − ZARF_kapalı) ∪ (İÇ AKIŞ − NOZUL) ∪ YANMA ODASI

Böylece donanım ve akış hacmi geometrik olarak birebir tamamlayıcıdır
(V_donanım + V_iç_akış = V_zarf); bu, testlerde doğrulanır.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism,
                             BRepPrimAPI_MakeRevol)
from OCP.Bnd import Bnd_Box
from OCP.GC import GC_MakeArcOfCircle, GC_MakeArcOfEllipse
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.GProp import GProp_GProps
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Elips, gp_Pnt, gp_Trsf, gp_Vec

from .design import DEG, Seg, StageGeom, Stations, envelope_profile, fluid_profile, stage, stations
from .occ_compat import HArray1OfPnt, shape_list, static, to_face
from .params import Params

AXIS = gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0))
FUZZY = 1e-5


class GeometryError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------
# Temel yardımcılar
# --------------------------------------------------------------------------------------
def _p_xr(x: float, r: float) -> gp_Pnt:
    """Meridyen düzlemi = XY düzlemi (z=0), y = r."""
    return gp_Pnt(float(x), float(r), 0.0)


def _edge_from_seg(seg: Seg):
    p0, p1 = _p_xr(*seg.p0), _p_xr(*seg.p1)
    if seg.kind == "line":
        return BRepBuilderAPI_MakeEdge(p0, p1).Edge()
    if seg.kind == "arc":
        mid = seg.sample(3)[1]
        mk = GC_MakeArcOfCircle(p0, _p_xr(*mid), p1)
        if not mk.IsDone():
            raise GeometryError("Daire yayı oluşturulamadı (kap–flare yuvarlatması)")
        return BRepBuilderAPI_MakeEdge(mk.Value()).Edge()
    # çeyrek elips: merkez (cx, cr), x yarı-ekseni ax, r yarı-ekseni ar
    cx, cr = seg.center
    if seg.ax >= seg.ar:
        ax2 = gp_Ax2(_p_xr(cx, cr), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0))
        el = gp_Elips(ax2, seg.ax, seg.ar)
    else:
        ax2 = gp_Ax2(_p_xr(cx, cr), gp_Dir(0, 0, 1), gp_Dir(0, 1, 0))
        el = gp_Elips(ax2, seg.ar, seg.ax)
    mk = GC_MakeArcOfEllipse(el, p0, p1, True)
    if not mk.IsDone():
        raise GeometryError("Elips yayı oluşturulamadı")
    curve = mk.Value()
    # yönü doğrula: yay orta noktası beklenen çeyrekte olmalı
    mid = curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter()))
    phi = 1.25 * math.pi
    ex, er = cx + seg.ax * math.cos(phi), cr + seg.ar * math.sin(phi)
    if math.hypot(mid.X() - ex, mid.Y() - er) > 1e-3 * max(seg.ax, seg.ar, 1.0):
        mk = GC_MakeArcOfEllipse(el, p0, p1, False)
        curve = mk.Value()
    return BRepBuilderAPI_MakeEdge(curve).Edge()


def face_from_segments(segs: List[Seg]):
    mw = BRepBuilderAPI_MakeWire()
    for s in segs:
        mw.Add(_edge_from_seg(s))
    if not mw.IsDone():
        raise GeometryError("Meridyen profil teli kapanmıyor")
    mf = BRepBuilderAPI_MakeFace(mw.Wire(), True)
    if not mf.IsDone():
        raise GeometryError("Meridyen profil yüzeyi oluşturulamadı")
    return mf.Face()


def revolve(face):
    mk = BRepPrimAPI_MakeRevol(face, AXIS, 2 * math.pi)
    mk.Build()
    if not mk.IsDone():
        raise GeometryError("Döndürme (revolve) başarısız")
    return mk.Shape()


def _bop(algo_cls, args, tools, fuzzy: float = FUZZY):
    algo = algo_cls()
    algo.SetArguments(shape_list(args))
    algo.SetTools(shape_list(tools))
    algo.SetRunParallel(True)
    if fuzzy:
        algo.SetFuzzyValue(fuzzy)
    algo.Build()
    if not algo.IsDone():
        raise GeometryError(f"Boolean işlemi başarısız: {algo_cls.__name__}")
    return algo.Shape()


def fuse(args, tools=None):
    if tools is None:
        args, tools = args[:1], args[1:]
    if not tools:
        return args[0]
    return _bop(BRepAlgoAPI_Fuse, args, tools)


def cut(a, tools):
    tools = tools if isinstance(tools, (list, tuple)) else [tools]
    return _bop(BRepAlgoAPI_Cut, [a], list(tools))


def common(a, tools):
    tools = tools if isinstance(tools, (list, tuple)) else [tools]
    return _bop(BRepAlgoAPI_Common, [a], list(tools))


def unify(shape):
    try:
        u = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
        u.Build()
        return u.Shape()
    except Exception:
        return shape


def volume(shape) -> float:
    props = GProp_GProps()
    static(BRepGProp, "VolumeProperties")(shape, props)
    return props.Mass()


def is_valid(shape) -> bool:
    return BRepCheck_Analyzer(shape).IsValid()


def count_solids(shape) -> int:
    n = 0
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    while ex.More():
        n += 1
        ex.Next()
    return n


def faces(shape):
    out = []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        out.append(to_face(ex.Current()))
        ex.Next()
    return out


def bbox(shape, precise: bool = False) -> Tuple[float, float, float, float, float, float]:
    """Sınır kutusu. precise=True: üçgenlemeyi ve tolerans büyütmesini kullanmaz (sınıflandırma için;
    üçgenlenmiş eğri yüzlerde normal kutu üçgenleme sapması kadar büyür)."""
    b = Bnd_Box()
    if precise:
        static(BRepBndLib, "AddOptimal")(shape, b, False, False)
    else:
        static(BRepBndLib, "Add")(shape, b, True)
    lo, hi = b.CornerMin(), b.CornerMax()  # Bnd_Box.Get() OCP 8'de Python'a bağlı değil
    return lo.X(), lo.Y(), lo.Z(), hi.X(), hi.Y(), hi.Z()


def rotated(shape, angle: float):
    tr = gp_Trsf()
    tr.SetRotation(AXIS, angle)
    return BRepBuilderAPI_Transform(shape, tr, True).Shape()


def ring(r_in: float, r_out: float, x0: float, x1: float):
    segs = [Seg("line", (x0, r_in), (x1, r_in)), Seg("line", (x1, r_in), (x1, r_out)),
            Seg("line", (x1, r_out), (x0, r_out)), Seg("line", (x0, r_out), (x0, r_in))]
    return revolve(face_from_segments(segs))


def cylinder_x(r: float, x0: float, x1: float):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x0, 0, 0), gp_Dir(1, 0, 0)), r, x1 - x0).Shape()


def box_x(x0: float, x1: float, half: float):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, -half, -half), gp_Pnt(x1, half, half)).Shape()


def cylinder_axis(origin, direction, r: float, length: float):
    ax = gp_Ax2(gp_Pnt(*map(float, origin)), gp_Dir(*map(float, direction)))
    return BRepPrimAPI_MakeCylinder(ax, r, length).Shape()


def chamber_solid(p: Params, x0: float, x1: float, offset: float = 0.0):
    """Yanma odası kesiti (kare/dairesel) prizması; offset > 0 ise liner dış yüzeyi."""
    half = 0.5 * p.cfd_chamber_size + offset
    if p.cfd_chamber_shape == "square":
        return box_x(x0, x1, half)
    return cylinder_x(half, x0, x1)


# --------------------------------------------------------------------------------------
# Kanat / kanal katıları
# --------------------------------------------------------------------------------------
def _sec_pnt(x: float, yz) -> gp_Pnt:
    return gp_Pnt(float(x), float(yz[0]), float(yz[1]))


def _prism_from_polygon(x0: float, length: float, pts2d: np.ndarray):
    mw = BRepBuilderAPI_MakeWire()
    n = len(pts2d)
    for i in range(n):
        a, b = pts2d[i], pts2d[(i + 1) % n]
        mw.Add(BRepBuilderAPI_MakeEdge(_sec_pnt(x0, a), _sec_pnt(x0, b)).Edge())
    face = BRepBuilderAPI_MakeFace(mw.Wire(), True).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(length, 0, 0)).Shape()


def _bspline_edge(x0: float, pts2d: np.ndarray):
    arr = HArray1OfPnt(1, len(pts2d))
    for i, q in enumerate(pts2d, start=1):
        arr.SetValue(i, _sec_pnt(x0, q))
    it = GeomAPI_Interpolate(arr, False, 1e-7)
    it.Perform()
    if not it.IsDone():
        raise GeometryError("Kavisli kanat eğrisi interpolasyonu başarısız")
    return BRepBuilderAPI_MakeEdge(it.Curve()).Edge()


def _curved_vane_prism(sg: StageGeom, x0: float, length: float, ext_in: float, ext_out: float,
                       thickness: float):
    a, b = sg.section_outline(ext_in, ext_out, n=41, thickness=thickness)
    mw = BRepBuilderAPI_MakeWire()
    mw.Add(_bspline_edge(x0, a))                                                   # dış → iç
    mw.Add(BRepBuilderAPI_MakeEdge(_sec_pnt(x0, a[-1]), _sec_pnt(x0, b[-1])).Edge())  # iç uç
    mw.Add(_bspline_edge(x0, b[::-1]))                                             # iç → dış
    mw.Add(BRepBuilderAPI_MakeEdge(_sec_pnt(x0, b[0]), _sec_pnt(x0, a[0])).Edge())    # dış uç
    if not mw.IsDone():
        raise GeometryError("Kavisli kanat teli kapanmıyor")
    face = BRepBuilderAPI_MakeFace(mw.Wire(), True).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(length, 0, 0)).Shape()


def passage_element(sg: StageGeom):
    """Tek bir kanat (flat/curved) veya kanal (slot/hole) katısı, θ = 0 konumunda.

    Kanat tiplerinde dönen katı KANATTIR (halkadan çıkarılır);
    kanal tiplerinde dönen katı AKIŞ KANALIDIR (halka ile kesiştirilir).
    """
    ov = 0.5  # eksenel taşma (boolean sağlamlığı için)
    x0, length = sg.x0 - ov, (sg.x1 - sg.x0) + 2 * ov
    span = sg.r_out - sg.r_in
    ext_out = 0.25 * span + 1.0
    # İçe doğru uzatma: orta hat eksene en yakın noktaya (λ_c = R_i cos α) ulaşmamalı,
    # aksi halde kanal halkanın karşı tarafını da keser.
    lam_c = sg.r_in * math.cos(sg.alpha)
    if sg.vtype in ("slot", "hole"):
        h = 0.5 * (sg.w if sg.vtype == "slot" else sg.d)
        want = h * math.tan(sg.alpha) + 0.6
    else:
        want = min(0.6, 0.2 * sg.r_in)
    ext_in = max(0.0, min(want, 0.9 * lam_c))
    if sg.vtype == "curved":
        return _curved_vane_prism(sg, x0, length, ext_in, ext_out, sg.t)
    if sg.vtype in ("flat", "slot"):
        width = sg.t if sg.vtype == "flat" else sg.w
        c = sg.camber(2, ext_in=ext_in, ext_out=ext_out)
        d = c[-1] - c[0]
        d /= np.linalg.norm(d)
        nrm = np.array([-d[1], d[0]])
        h = 0.5 * width
        poly = np.array([c[0] + h * nrm, c[-1] + h * nrm, c[-1] - h * nrm, c[0] - h * nrm])
        return _prism_from_polygon(x0, length, poly)
    if sg.vtype == "hole":
        c = sg.camber(2, ext_in=ext_in, ext_out=ext_out)
        start, end = c[0], c[-1]
        d = end - start
        L = float(np.linalg.norm(d))
        d /= L
        xm = 0.5 * (sg.x0 + sg.x1)
        ax = gp_Ax2(gp_Pnt(xm, float(start[0]), float(start[1])), gp_Dir(0.0, float(d[0]), float(d[1])))
        return BRepPrimAPI_MakeCylinder(ax, 0.5 * sg.d, L).Shape()
    raise GeometryError(f"Bilinmeyen kanat tipi: {sg.vtype}")


def stage_fluid(sg: StageGeom):
    """Kademe halkasındaki akış geçitleri (R_i ≤ r ≤ R_o, x0 ≤ x ≤ x1)."""
    rg = ring(sg.r_in, sg.r_out, sg.x0, sg.x1)
    el = passage_element(sg)
    pattern = [el] + [rotated(el, 2 * math.pi * k / sg.n) for k in range(1, sg.n)]
    if sg.vtype in ("flat", "curved"):
        out = cut(rg, pattern)
    else:
        out = common(rg, [fuse(pattern)])
    if sg.r_inlet > sg.r_out + 1e-6:  # kanatsız radyal giriş boşluğu
        out = fuse([out], [ring(sg.r_out, sg.r_inlet, sg.x0, sg.x1)])
    return out


# --------------------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------------------
@dataclass
class Model:
    params: Params
    st: Stations
    hardware: object = None
    fluid_internal: object = None
    nozzle: object = None
    fluid_cfd: object = None
    envelope: object = None
    timings: Dict[str, float] = field(default_factory=dict)
    info: Dict[str, float] = field(default_factory=dict)
    patches: Dict[str, list] = field(default_factory=dict)
    liner: object = None
    jet_rows: list = field(default_factory=list)
    fillets: list = field(default_factory=list)
    env_mods: tuple = ((), ())
    fillet_margin: float = 0.0
    exit_margin: float = 0.0

    def bodies(self) -> Dict[str, object]:
        out = {}
        for k in ("hardware", "nozzle", "liner", "fluid_internal", "fluid_cfd"):
            s = getattr(self, k)
            if s is not None:
                out[k] = s
        return out


BODY_LABELS = {
    "hardware": "Swirler donanımı",
    "nozzle": "Yakıt nozulu ucu",
    "liner": "Yanma odası gömleği (liner)",
    "fluid_internal": "İç akış hacmi",
    "fluid_cfd": "CFD akış alanı",
}
# STEP ürün adları (ASCII; bazı CAD okuyucuları UTF-8 adları bozuyor)
STEP_NAMES = {
    "hardware": "swirler_hardware",
    "nozzle": "fuel_nozzle_tip",
    "liner": "combustor_liner",
    "fluid_internal": "fluid_internal",
    "fluid_cfd": "fluid_cfd",
}


def build_model(p: Params, with_cfd: bool = True,
                progress: Optional[Callable[[str, float], None]] = None) -> Model:
    def step(msg, frac):
        if progress:
            progress(msg, frac)

    st = stations(p)
    m = Model(params=p, st=st)
    t0 = time.perf_counter()

    step("Meridyen profiller döndürülüyor", 0.05)
    core = revolve(face_from_segments(fluid_profile(p, st)))
    env = revolve(face_from_segments(envelope_profile(p, st)))
    m.timings["revolve"] = time.perf_counter() - t0

    step("Primer kanatlar", 0.15)
    t = time.perf_counter()
    f_p = stage_fluid(stage(p, "primary", st))
    step("Sekonder kanatlar", 0.35)
    f_s = stage_fluid(stage(p, "secondary", st))
    m.timings["stages"] = time.perf_counter() - t

    # --- köşe yuvarlatmaları (kesitte analitik, eksen etrafında döndürülür) -------------
    # Döner gövdelere (az yüzeyli çekirdek akış ve zarf) kanat halkalarıyla birleştirmeden önce
    # uygulanır; A grubu yay dolguları halka yüzüne değer ve birleşimde bağlanır.
    from .design import corner_fillets

    fil = corner_fillets(p, st)
    m.fillets = fil
    if fil:
        step("Köşe yuvarlatmaları", 0.45)
        t = time.perf_counter()
        rev = {k: [revolve(face_from_segments(f.segments())) for f in fil if f.target == k]
               for k in ("fluid_add", "fluid_remove", "env_add", "env_remove")}
        if rev["fluid_remove"]:
            core = cut(core, rev["fluid_remove"])
        if rev["env_remove"]:
            env = cut(env, rev["env_remove"])
        if rev["env_add"]:
            env = fuse([env], rev["env_add"])
        env = unify(env)
        m.env_mods = (rev["env_remove"], rev["env_add"])
        m.fillet_margin = max([f.d for f in fil if f.group == "A" and f.target == "fluid_add"] + [0.0])
        m.exit_margin = max([f.d for f in fil if f.desc.startswith("flare çıkışı")] + [0.0])
        fluid_adds = rev["fluid_add"]
        m.timings["fillets"] = time.perf_counter() - t
    else:
        fluid_adds = []

    step("İç akış hacmi birleştiriliyor", 0.5)
    t = time.perf_counter()
    fluid = unify(fuse([core], [f_p, f_s] + fluid_adds))
    m.timings["fluid_fuse"] = time.perf_counter() - t

    step("Donanım = zarf − akış", 0.62)
    t = time.perf_counter()
    hw = unify(cut(env, [fluid]))
    m.timings["hardware_cut"] = time.perf_counter() - t

    nozzle = None
    fluid_nz = fluid
    from .design import injector

    if injector(p)[1]:
        nozzle = cylinder_x(p.noz_r, st.x_front, st.x_p0 + max(p.noz_l_tip, 0.0))
        if p.noz_l_tip > 1e-6:
            fluid_nz = unify(cut(fluid, [nozzle]))

    m.hardware, m.fluid_internal, m.nozzle, m.envelope = hw, fluid_nz, nozzle, env

    # --- yanma odası jet delikleri ve liner ---------------------------------------
    from .jets import hole_cylinder, jet_rows, jets_active

    jets = jets_active(p)
    annulus = jets and p.jet_feed == "annulus" and p.cfd_plenum
    env_closed = None
    if (with_cfd and p.cfd_plenum) or annulus:
        env_closed = revolve(face_from_segments(envelope_profile(p, st, closed_bore=True)))
        rem, add_ = m.env_mods
        if rem:
            env_closed = cut(env_closed, rem)
        if add_:
            env_closed = fuse([env_closed], add_)
    hole_solids = []
    liner_outer = None
    if jets:
        step("Liner ve jet delikleri", 0.7)
        t = time.perf_counter()
        m.jet_rows = jet_rows(p, st.x_fe)
        for row in m.jet_rows:
            for h in row.holes:
                O, u, L, _ = hole_cylinder(h, p)
                hole_solids.append(cylinder_axis(O, u, 0.5 * h.d, L))
        x_l0 = st.x_aft if annulus else st.x_fe
        liner_outer = chamber_solid(p, x_l0, st.x_out, offset=p.liner_t)
        tools = [chamber_solid(p, st.x_fe, st.x_out)] + hole_solids
        if annulus:
            tools.append(env_closed)
        m.liner = unify(cut(liner_outer, tools))
        m.timings["liner"] = time.perf_counter() - t

    if with_cfd and (p.cfd_plenum or p.cfd_chamber):
        step("CFD alanı (plenum + oda)", 0.78)
        t = time.perf_counter()
        parts = []
        if annulus:  # plenum, yanma odasını saran gövdeye (casing) uzatılır
            parts.append(cut(cylinder_x(p.cfd_plenum_r, st.x_in, st.x_out), [env_closed, liner_outer]))
        elif p.cfd_plenum:
            parts.append(cut(cylinder_x(p.cfd_plenum_r, st.x_in, st.x_aft), [env_closed]))
        if p.cfd_chamber:
            parts.append(chamber_solid(p, st.x_fe, st.x_out))
        parts += hole_solids
        m.fluid_cfd = unify(fuse([fluid_nz], parts))
        m.timings["cfd"] = time.perf_counter() - t
    else:
        m.fluid_cfd = None

    step("Doğrulama", 0.92)
    m.info["V_hardware"] = volume(hw)
    m.info["V_fluid"] = volume(fluid)
    m.info["V_envelope"] = volume(env)
    m.info["valid_hardware"] = float(is_valid(hw))
    m.info["valid_fluid"] = float(is_valid(fluid_nz))
    m.info["solids_hardware"] = count_solids(hw)
    m.info["solids_fluid"] = count_solids(fluid_nz)
    if m.liner is not None:
        m.info["V_liner"] = volume(m.liner)
        m.info["valid_liner"] = float(is_valid(m.liner))
        m.info["solids_liner"] = count_solids(m.liner)
    if m.fluid_cfd is not None:
        m.info["V_cfd"] = volume(m.fluid_cfd)
        m.info["valid_cfd"] = float(is_valid(m.fluid_cfd))
        m.info["solids_cfd"] = count_solids(m.fluid_cfd)
    m.timings["total"] = time.perf_counter() - t0
    step("Tamamlandı", 1.0)
    return m


def half_section(shape, keep_negative_z: bool = True):
    """Görselleştirme için z > 0 yarısını keser (meridyen kesit görünümü)."""
    xmin, ymin, zmin, xmax, ymax, zmax = bbox(shape)
    B = 2 * max(abs(ymin), abs(ymax), abs(zmin), abs(zmax)) + 10
    if keep_negative_z:
        bx = BRepPrimAPI_MakeBox(gp_Pnt(xmin - 5, -B, 0.0), gp_Pnt(xmax + 5, B, B)).Shape()
    else:
        bx = BRepPrimAPI_MakeBox(gp_Pnt(xmin - 5, -B, -B), gp_Pnt(xmax + 5, B, 0.0)).Shape()
    return cut(shape, [bx])


# --------------------------------------------------------------------------------------
# CFD yamaları (patch) sınıflandırması
# --------------------------------------------------------------------------------------
def classify_patches(m: Model, tol: float = 1e-3) -> Dict[str, list]:
    """CFD/iç akış hacminin yüzeylerini OpenFOAM yama gruplarına ayırır.

    Yamalar: inlet, outlet, inlet_primary/inlet_secondary (plenumsuz), inlet_jet1/inlet_jet2
    (borucuk modu), wall_swirler, wall_nozzle, wall_plenum (plenum/gövde), wall_chamber (oda içi),
    wall_liner (annulus tarafı liner ve kubbe), wall_jet (delik/borucuk çeperi).
    """
    from .jets import chamber_geom, hole_cylinder

    p, st = m.params, m.st
    shape = m.fluid_cfd if m.fluid_cfd is not None else m.fluid_internal
    plenum = m.fluid_cfd is not None and p.cfd_plenum
    chamber = m.fluid_cfd is not None and p.cfd_chamber
    jets = bool(m.jet_rows) and m.fluid_cfd is not None
    annulus = jets and p.jet_feed == "annulus" and plenum
    square, H, _, _ = chamber_geom(p)
    t_l = p.liner_t
    holes = [h for r in m.jet_rows for h in r.holes] if jets else []
    stub_ends = []
    if jets and p.jet_feed == "stub":
        stub_ends = [(h, hole_cylinder(h, p)[3]) for h in holes]
    groups: Dict[str, list] = {}

    for f in faces(shape):
        xmin, ymin, zmin, xmax, ymax, zmax = bbox(f, precise=True)
        rmax = max(abs(ymin), abs(ymax), abs(zmin), abs(zmax))
        ad = BRepAdaptor_Surface(f)
        typ = ad.GetType()
        is_plane = typ == GeomAbs_Plane
        is_cyl = typ == GeomAbs_Cylinder
        nrm = ad.Plane().Axis().Direction() if is_plane else None
        is_plane_x = is_plane and abs(nrm.X()) > 0.999
        cyl_ax = ad.Cylinder().Axis().Direction() if is_cyl else None
        cyl_r = ad.Cylinder().Radius() if is_cyl else 0.0
        name = "wall_swirler"
        if plenum and is_plane_x and abs(xmin - st.x_in) < tol and abs(xmax - st.x_in) < tol:
            name = "inlet"
        elif chamber and is_plane_x and abs(xmin - st.x_out) < tol and abs(xmax - st.x_out) < tol:
            name = "outlet" if rmax <= H + tol else "wall_plenum"
        elif not chamber and is_plane_x and abs(xmin - st.x_fe) < tol and rmax <= st.r_exit + m.exit_margin + tol:
            name = "outlet"
        elif stub_ends and is_plane:
            ctr = np.array([0.5 * (xmin + xmax), 0.5 * (ymin + ymax), 0.5 * (zmin + zmax)])
            for h, E in stub_ends:
                dot = abs(nrm.X() * h.u[0] + nrm.Y() * h.u[1] + nrm.Z() * h.u[2])
                if dot > 0.999 and np.linalg.norm(ctr - E) < max(0.05, 0.02 * h.d):
                    name = f"inlet_jet{h.row}"
                    break
        elif not plenum and is_cyl:
            ra = getattr(m, "fillet_margin", 0.0) + tol
            if abs(cyl_r - st.r_inlet_p) < tol and xmin >= st.x_p0 - ra and xmax <= st.x_p1 + ra:
                name = "inlet_primary"
            elif abs(cyl_r - st.r_inlet_s) < tol and xmin >= st.x_s0 - ra and xmax <= st.x_s1 + ra:
                name = "inlet_secondary"
        if name == "wall_swirler" and jets and is_cyl and xmin >= st.x_aft - tol:
            for h in holes:
                dot = abs(cyl_ax.X() * h.u[0] + cyl_ax.Y() * h.u[1] + cyl_ax.Z() * h.u[2])
                if abs(cyl_r - 0.5 * h.d) < tol and dot > 0.999:
                    name = "wall_jet"
                    break
        if name == "wall_swirler":
            axial_cyl = is_cyl and abs(cyl_ax.X()) > 0.999
            on_liner_outer = False
            if annulus:
                if square:
                    if is_plane and abs(nrm.X()) < 1e-6:
                        loc = ad.Plane().Location()
                        dist = abs(loc.X() * nrm.X() + loc.Y() * nrm.Y() + loc.Z() * nrm.Z())
                        on_liner_outer = abs(dist - (H + t_l)) < tol
                else:
                    on_liner_outer = axial_cyl and abs(cyl_r - (H + t_l)) < tol
            if annulus and axial_cyl and abs(cyl_r - p.cfd_plenum_r) < tol:
                name = "wall_plenum"
            elif plenum and xmax <= st.x_aft + tol and rmax >= p.cfd_plenum_r - 1e-2:
                name = "wall_plenum"
            elif annulus and (on_liner_outer or (is_plane_x and abs(xmin - st.x_aft) < tol
                                                 and abs(xmax - st.x_aft) < tol)):
                name = "wall_liner"
            elif chamber and xmin >= st.x_fe - tol:
                name = "wall_chamber"
            elif m.nozzle is not None and rmax <= p.noz_r + tol and \
                    xmin >= st.x_p0 - tol and xmax <= st.x_p0 + p.noz_l_tip + tol and p.noz_l_tip > 0:
                name = "wall_nozzle"
        groups.setdefault(name, []).append(f)
    m.patches = groups
    return groups


# --------------------------------------------------------------------------------------
# Üçgenleme (ekran ve STL için)
# --------------------------------------------------------------------------------------
def mesh_shape(shape, lin: float = 0.05, ang_deg: float = 15.0) -> None:
    BRepMesh_IncrementalMesh(shape, lin, False, ang_deg * DEG, True)


def face_triangles(face) -> Tuple[np.ndarray, np.ndarray]:
    loc = TopLoc_Location()
    tri = static(BRep_Tool, "Triangulation")(face, loc)
    if tri is None:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    trsf = loc.Transformation()
    nn = tri.NbNodes()
    pts = np.empty((nn, 3))
    for i in range(1, nn + 1):
        q = tri.Node(i).Transformed(trsf)
        pts[i - 1] = (q.X(), q.Y(), q.Z())
    nt = tri.NbTriangles()
    tris = np.empty((nt, 3), dtype=np.int64)
    rev = face.Orientation() == TopAbs_REVERSED
    for i in range(1, nt + 1):
        a, b, c = tri.Triangle(i).Get()
        tris[i - 1] = (a - 1, c - 1, b - 1) if rev else (a - 1, b - 1, c - 1)
    return pts, tris


def triangulate(shape, lin: float = 0.05, ang_deg: float = 15.0,
                face_list: Optional[list] = None) -> Tuple[np.ndarray, np.ndarray]:
    """Şekli üçgenler; birleşik (points, triangles) döndürür."""
    mesh_shape(shape, lin, ang_deg)
    all_p, all_t, off = [], [], 0
    for f in (face_list if face_list is not None else faces(shape)):
        pts, tris = face_triangles(f)
        if len(tris) == 0:
            continue
        all_p.append(pts)
        all_t.append(tris + off)
        off += len(pts)
    if not all_p:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(all_p), np.vstack(all_t)
