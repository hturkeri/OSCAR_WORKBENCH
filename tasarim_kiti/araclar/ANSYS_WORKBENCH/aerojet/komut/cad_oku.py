"""cad_oku.py: STEP okuma ve kesit yardımcıları (OCP = cadquery-ocp 7.9; 8 sürümünde çalışmaz). py -3.11 ile kullanılır."""
import math
import numpy as np
try:
    from OCP.STEPControl import STEPControl_Reader
except ImportError as e:
    raise SystemExit('DURDU: OCP yok ya da sürümü uymuyor (%s). "py -3.11" ile çalıştırın; gerekirse: py -3.11 -m pip install "cadquery-ocp<8"' % e)
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.Bnd import Bnd_Box
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Torus
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Dir, gp_Lin, gp_Pln, gp_Pnt, gp_Vec
from OCP.Message import Message, Message_Gravity
for _y in Message.DefaultMessenger_s().Printers(): _y.SetTraceLevel(Message_Gravity.Message_Alarm)      # STEP yazarken/okurken ayrıntı dökme
YS = 48.0                                   # swirler ekseni y [mm]; motor ekseni x


def step_oku(yol):
    """(biçim, {yüz adı: [1'den başlayan yüz numaraları]}). Numara, polyMesher cfg'sindeki yüz numarasıdır."""
    r = STEPControl_Reader()
    if int(r.ReadFile(str(yol))) != 1: raise SystemExit('DURDU: STEP okunamadı: %s' % yol)
    r.TransferRoots(); S = r.OneShape(); t = r.WS().TransferReader(); G = {}
    for i, F in enumerate(gez(S, TopAbs_FACE), 1):
        x = t.EntityFromShapeResult(F, 1); G.setdefault((x.Name().ToCString() if x and x.Name() else '') or 'walls', []).append(i)
    return S, G

def gez(S, tip):
    e = TopExp_Explorer(S, tip); L = []
    while e.More(): L.append(e.Current()); e.Next()
    return L

def yuzler(S): return [TopoDS.Face_s(f) for f in gez(S, TopAbs_FACE)]
def kenarlar(S): return [TopoDS.Edge_s(k) for k in gez(S, TopAbs_EDGE)]

def _olc(f, s):
    g = GProp_GProps(); f(s, g); return g.Mass()
def alan(s): return _olc(BRepGProp.SurfaceProperties_s, s)
def boy(s): return _olc(BRepGProp.LinearProperties_s, s)
def hacim(s): return _olc(BRepGProp.VolumeProperties_s, s)
def kutu(s):
    b = Bnd_Box(); BRepBndLib.AddOptimal_s(s, b, False, False); return b.Get()

def swirler_eksenli(F):
    a = BRepAdaptor_Surface(F); t = a.GetType()
    c = a.Cylinder() if t == GeomAbs_Cylinder else a.Cone() if t == GeomAbs_Cone else a.Torus() if t == GeomAbs_Torus else None
    if c is None: return False
    l = c.Axis().Location(); return abs(l.Y() - YS) < 1e-6 and abs(l.Z()) < 1e-6 and abs(abs(c.Axis().Direction().X()) - 1) < 1e-9

class Isin:
    """Akış katısını ışınla yoklar. Dönen kesişme: (uzaklık, nokta, yüz, u, v)."""
    def __init__(s, S): s.I = IntCurvesFace_ShapeIntersector(); s.I.Load(S, 1e-7)
    def __call__(s, p, d, tmax=200.):
        I = s.I; I.Perform(gp_Lin(gp_Pnt(*map(float, p)), gp_Dir(*map(float, d))), 1e-4, tmax)
        return sorted(((I.WParameter(i), I.Pnt(i), I.Face(i), I.UParameter(i), I.VParameter(i)) for i in range(1, I.NbPnt() + 1)), key=lambda q: q[0])

def normal(F, u, v):
    a = BRepAdaptor_Surface(F); P, U, V = gp_Pnt(), gp_Vec(), gp_Vec(); a.D1(u, v, P, U, V); n = U.Crossed(V)
    if n.Magnitude() < 1e-12: return None
    n.Normalize(); return np.array([n.X(), n.Y(), n.Z()])

def cikiyor(q, d):
    """Işın bu yüzde akıştan metale mi geçiyor?"""
    n = normal(*q[2:])
    return n is not None and float((-n if q[2].Orientation() == TopAbs_REVERSED else n) @ np.array(d)) > 1e-9

def delikler(S):
    """Liner delikleri: {(taraf, x, çap): [açı (derece), ...]}; eksenleri motor eksenine dik, yarıçapı < 4 mm silindirler."""
    H = {}
    for F in yuzler(S):
        a = BRepAdaptor_Surface(F)
        if a.GetType() != GeomAbs_Cylinder: continue
        c = a.Cylinder(); d = c.Axis().Direction(); p = c.Axis().Location(); k = kutu(F)
        if abs(d.X()) > 1e-6 or c.Radius() >= 4: continue
        r = math.hypot((k[1] + k[4]) / 2, (k[2] + k[5]) / 2); w = math.degrees(math.atan2(d.Z(), d.Y())); w = (w + 90) % 180 - 90
        L = H.setdefault(('dış' if r > 40 else 'iç', round(p.X(), 4), round(2 * c.Radius(), 4)), [])
        if not any(abs(w - z) < .01 for z in L): L.append(round(w, 4))
    return dict(sorted(H.items()))

def kesit_yolu(S, x0=-60., x1=130., y0=-10., y1=100.):
    """z = 0 düzlemi ile kesit: matplotlib Path."""
    from matplotlib.path import Path
    q = BRepAlgoAPI_Common(S, BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), x0, x1, y0, y1).Face()).Shape(); v, c = [], []
    for w in gez(q, TopAbs_WIRE):
        x = BRepTools_WireExplorer(TopoDS.Wire_s(w)); P = []
        while x.More():
            a = BRepAdaptor_Curve(x.Current()); t = np.linspace(a.FirstParameter(), a.LastParameter(), 2 if a.GetType() == GeomAbs_Line else 60)
            if x.Current().Orientation() == TopAbs_REVERSED: t = t[::-1]
            P += [(a.Value(float(k)).X(), a.Value(float(k)).Y()) for k in t]; x.Next()
        if P: v += P + [P[0]]; c += [Path.MOVETO] + [Path.LINETO] * (len(P) - 1) + [Path.CLOSEPOLY]
    return Path(v, c)
