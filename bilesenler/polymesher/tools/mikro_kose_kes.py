#!/usr/bin/env python3
"""gen5_full geometrisinden küçük bir kesit (mikro köşe kabul vakası ``mikro_kose``) çıkarır.

Kesit: gen5 STEP'ini (mm) bir kutuyla keser; yalnız mikro CAD eğrisi (< 1e-2 mm) içeren hacim parçası tutulur ve
STEP olarak yazılır.  Varsayılan kutu gen5'in kapak yerlerinden birini (745.08, 95.40, 3.06) içerir: iki B-spline
yüzün teğet-sürekli dikişi keskin bir kenara (chine, ~50° normal sıçraması) 1e-3 mm'lik mikro eğriyle ulaşır.
Üretilen ``run/accept/mikro_kose.step`` depoda hazır durur; bu betik yalnız nasıl üretildiğini belgeler / yeniden
üretmeyi sağlar (kaynak: gen5 ``geometry.step``).

Kullanım:
    python3 tools/mikro_kose_kes.py /home/claude/gen5/girdi/geometry.step run/accept/mikro_kose.step
    python3 tools/mikro_kose_kes.py kaynak.step cikti.step --kutu 738 752 86 100 -3 20

STEP, kesimden sonra yazılıp yeniden içe aktarılır: Gmsh yüzey ağı bellek içi OCC şekliyle STEP'ten okunan şekilde
farklı olabilir (polyMesher STEP'ten okur).
"""
from __future__ import annotations

import argparse
import sys

KUTU = (738.0, 752.0, 86.0, 100.0, -3.0, 20.0)   # x0 x1 y0 y1 z0 z1 [mm]


def kes(kaynak, cikti, kutu=KUTU, mikro=1e-2):
    import gmsh
    gmsh.initialize(["-noenv"])
    gmsh.option.setNumber("General.Terminal", 0)
    try:
        occ = gmsh.model.occ
        occ.importShapes(kaynak)
        occ.synchronize()
        vols = gmsh.model.getEntities(3)
        x0, x1, y0, y1, z0, z1 = kutu
        b = occ.addBox(x0, y0, z0, x1 - x0, y1 - y0, z1 - z0)
        occ.intersect(vols, [(3, b)])
        occ.synchronize()
        tut = None
        for _, v in gmsh.model.getEntities(3):
            for _, f in gmsh.model.getBoundary([(3, v)], oriented=False):
                for _, c in gmsh.model.getBoundary([(2, f)], oriented=False):
                    if occ.getMass(1, c) < mikro:
                        tut = v
        if tut is None:
            raise RuntimeError("kutuda mikro eğri içeren hacim yok")
        for _, v in gmsh.model.getEntities(3):
            if v != tut:
                occ.remove([(3, v)], recursive=True)
        occ.synchronize()
        gmsh.write(cikti)
        n_mikro = sum(1 for _, c in gmsh.model.getEntities(1) if occ.getMass(1, c) < mikro)
        return {"yuz": len(gmsh.model.getEntities(2)), "mikro_egri": n_mikro,
                "hacim": occ.getMass(3, tut)}
    finally:
        gmsh.finalize()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kaynak")
    ap.add_argument("cikti")
    ap.add_argument("--kutu", nargs=6, type=float, default=list(KUTU), metavar=("X0", "X1", "Y0", "Y1", "Z0", "Z1"))
    a = ap.parse_args(argv)
    r = kes(a.kaynak, a.cikti, tuple(a.kutu))
    print(f"{a.cikti}: {r['yuz']} yüz, {r['mikro_egri']} mikro eğri, hacim {r['hacim']:.4f} mm^3")
    return 0


if __name__ == "__main__":
    sys.exit(main())
