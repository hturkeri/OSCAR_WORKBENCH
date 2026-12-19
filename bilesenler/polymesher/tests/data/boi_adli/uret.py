"""Adli etki govdesi (BOI) test geometrisi (gmsh python, OCC cekirdegi; v33.9).

    pip install gmsh==4.15.2 && python uret.py      (bu dizinde)

akis_boi  10 x 4 x 4 akis kutusu 'Akis' + icinde ortusen (parcalanmamis) 3 x 2 x 2 kutu 'BOI_Kutu'.  Gmsh STEP'e katı
          adlarini yazmaz: MANIFOLD_SOLID_BREP adlari yazildiktan sonra metinde doldurulur (gercek CAD'deki gibi
          katı adi).  'BOI_Kutu' adlandirma kuralina gore etki gövdesidir: GUI ve Workbench onu otomatik olarak
          'boiBody volume 2 <boyut>' yapar, akis hacmi olarak aglanmaz.
"""
import re

import gmsh

gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)
gmsh.model.add("akis_boi")
gmsh.model.occ.addBox(0, 0, 0, 10, 4, 4)
gmsh.model.occ.addBox(2, 1, 1, 3, 2, 2)
gmsh.model.occ.synchronize()
gmsh.write("akis_boi.step")
gmsh.finalize()

names = iter(["Akis", "BOI_Kutu"])
with open("akis_boi.step", encoding="ascii") as f:
    text = f.read()
text = re.sub(r"MANIFOLD_SOLID_BREP\('',", lambda m: f"MANIFOLD_SOLID_BREP('{next(names)}',", text)
with open("akis_boi.step", "w", encoding="ascii", newline="\n") as f:
    f.write(text)
