"""Periyodik MiMesh kapi vakalarinin STEP dosyalarini uretir (gmsh python, OCC cekirdegi).

    pip install gmsh==4.15.2 && python uret.py [vaka ...]      (bu dizinde; vaka verilmezse hepsi)

Her vaka MiMesh'in periyodik yuz kopyasinda ayri bir durumu sinar:
  pasta           30 derecelik dilim eksenden gecer: iki periyodik yuz eksen egrisini paylasir (T altinda sabit egri)
  delikli_kanal   periyodik yuzlerde delik: kapali egri (tek CAD noktali daire)
  cift_periyodik  x ve z yonlerinde periyodik kanal: kose egrisi bir kopyanin kopyasi, ayni ana egri iki ciftte
  parcali_sektor  periyodik yamalar ikiser yuzden: iki yuzun ortak egrisi iki kez eslesir
  basamakli_sektor (v33.9) 30 derecelik kademeli boru sektoru (r 10 -> 20, x = 20'de basamak): x = 20, r = 10'daki
                  yay periyodik duzlemden periyodik duzleme uzanan 270 derecelik refleks kenar; zincir uclari periyodik
                  yamalarda (POLY: zincir ucu kenar yukseltmesi periyodik dugumde yapilmaz, [PERIODIC] zincir_ucu_atlanan).
                  Yuz etiketleri (uretimden sonra okundu): giris 4, cikis 7, periyodik 5 / 3, duvar 1 2 6.
                  basamakli_sektor.cfg katmansiz, basamakli_sektor_bl.cfg katmanli (ayni STEP)
"""
import math
import sys

import gmsh


def kaydet(ad):
    gmsh.model.occ.synchronize()
    gmsh.write(ad + ".step")
    gmsh.clear()


VAKALAR = set(sys.argv[1:])


def istendi(ad):
    return not VAKALAR or ad in VAKALAR


gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)

if istendi("pasta"):
    gmsh.model.add("pasta")
    gmsh.model.occ.addCylinder(0, 0, 0, 40, 0, 0, 20, angle=math.radians(30))
    kaydet("pasta")

if istendi("delikli_kanal"):
    gmsh.model.add("delikli_kanal")
    b = gmsh.model.occ.addBox(0, 0, 0, 20, 20, 20)
    c = gmsh.model.occ.addCylinder(-1, 10, 10, 22, 0, 0, 4)
    gmsh.model.occ.cut([(3, b)], [(3, c)])
    kaydet("delikli_kanal")

if istendi("cift_periyodik"):
    gmsh.model.add("cift_periyodik")
    b = gmsh.model.occ.addBox(0, 0, 0, 20, 10, 20)
    c = gmsh.model.occ.addCylinder(10, -1, 10, 0, 12, 0, 3)
    gmsh.model.occ.cut([(3, b)], [(3, c)])
    kaydet("cift_periyodik")

if istendi("parcali_sektor"):
    gmsh.model.add("parcali_sektor")
    a = gmsh.model.occ.addCylinder(0, 0, 0, 40, 0, 0, 20, angle=math.radians(30))
    h = gmsh.model.occ.addCylinder(-1, 0, 0, 42, 0, 0, 10)
    v, _ = gmsh.model.occ.cut([(3, a)], [(3, h)])
    r1 = gmsh.model.occ.addRectangle(0, 10, 0, 20, 10)  # xy duzleminde; x ekseni etrafinda 90 derece: y=0 periyodik yuzu
    gmsh.model.occ.rotate([(2, r1)], 0, 0, 0, 1, 0, 0, math.pi / 2)
    r2 = gmsh.model.occ.copy([(2, r1)])
    gmsh.model.occ.rotate(r2, 0, 0, 0, 1, 0, 0, math.radians(30))  # karsi periyodik yuz
    gmsh.model.occ.synchronize()
    gmsh.model.occ.fragment(v, [(2, r1)] + r2)
    gmsh.model.occ.synchronize()
    sinir = set(abs(t) for _, t in gmsh.model.getBoundary(gmsh.model.getEntities(3), oriented=False))
    gmsh.model.occ.remove([(2, t) for _, t in gmsh.model.getEntities(2) if t not in sinir], recursive=True)
    kaydet("parcali_sektor")

if istendi("basamakli_sektor"):
    gmsh.model.add("basamakli_sektor")
    a = gmsh.model.occ.addCylinder(0, 0, 0, 20, 0, 0, 10, angle=math.radians(30))
    b = gmsh.model.occ.addCylinder(20, 0, 0, 30, 0, 0, 20, angle=math.radians(30))
    gmsh.model.occ.fuse([(3, a)], [(3, b)])
    kaydet("basamakli_sektor")

gmsh.finalize()
