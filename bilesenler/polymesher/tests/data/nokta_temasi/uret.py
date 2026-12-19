"""Nokta temasi (CAD sikisma noktasi) test geometrisi (gmsh python, OCC cekirdegi; v33.9).

    pip install gmsh==4.15.2 && python uret.py      (bu dizinde)

iki_kutu  iki ayri 10 x 10 x 10 kutu, (10, 10, 10) koselerinde tek noktada degiyor (birlestirilmeden yazilir): yuzey
          aginda bir kenarla bagli olmayan iki cakisik dugum, her birinin ucgen yelpazesi kapali.  REGIONS bunu
          '[SURF] cakisik_dugum ... tur=nokta_temasi' olarak adlandirir; katmanli kosuda 'layerPinchPoint end'
          (varsayilan) bu iki dugumde sutun kurmaz, 'layerPinchPoint error' aciklayici mesajla durur.
"""
import gmsh

gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)
gmsh.model.add("iki_kutu")
gmsh.model.occ.addBox(0, 0, 0, 10, 10, 10)
gmsh.model.occ.addBox(10, 10, 10, 10, 10, 10)
gmsh.model.occ.synchronize()
gmsh.write("iki_kutu.step")
gmsh.finalize()
