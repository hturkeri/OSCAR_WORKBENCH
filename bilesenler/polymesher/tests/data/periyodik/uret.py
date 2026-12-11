"""Periyodik MiMesh kapi vakalarinin STEP dosyalarini uretir (gmsh python, OCC cekirdegi).

    pip install gmsh==4.15.2 && python uret.py      (bu dizinde)

Her vaka MiMesh'in periyodik yuz kopyasinda ayri bir durumu sinar:
  pasta           30 derecelik dilim eksenden gecer: iki periyodik yuz eksen egrisini paylasir (T altinda sabit egri)
  delikli_kanal   periyodik yuzlerde delik: kapali egri (tek CAD noktali daire)
  cift_periyodik  x ve z yonlerinde periyodik kanal: kose egrisi bir kopyanin kopyasi, ayni ana egri iki ciftte
  parcali_sektor  periyodik yamalar ikiser yuzden: iki yuzun ortak egrisi iki kez eslesir
"""
import math

import gmsh


def kaydet(ad):
    gmsh.model.occ.synchronize()
    gmsh.write(ad + ".step")
    gmsh.clear()


gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)

gmsh.model.add("pasta")
gmsh.model.occ.addCylinder(0, 0, 0, 40, 0, 0, 20, angle=math.radians(30))
kaydet("pasta")

gmsh.model.add("delikli_kanal")
b = gmsh.model.occ.addBox(0, 0, 0, 20, 20, 20)
c = gmsh.model.occ.addCylinder(-1, 10, 10, 22, 0, 0, 4)
gmsh.model.occ.cut([(3, b)], [(3, c)])
kaydet("delikli_kanal")

gmsh.model.add("cift_periyodik")
b = gmsh.model.occ.addBox(0, 0, 0, 20, 10, 20)
c = gmsh.model.occ.addCylinder(10, -1, 10, 0, 12, 0, 3)
gmsh.model.occ.cut([(3, b)], [(3, c)])
kaydet("cift_periyodik")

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

gmsh.finalize()
