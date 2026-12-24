#!/usr/bin/env python3
"""Cok bolgeli (CHT) agin cozucuyle dogrulanmasi: iki katmanli plaka ve boru.

polyMesher agi uretir, vaka dosyalarini bu betik yazar, OpenFOAM'in
chtMultiRegionSimpleFoam cozucusu kosar ve sonuc analitik cozumle karsilastirilir.

  plaka : durgun gaz + kati; ara yuzey sicakligi ve isi akisi (seri isil direnc)
  boru  : laminer akis + metal boru, dis yuzeyde sabit isi akisi;
          Nu = 48/11 ve et kalinligindaki ln(r) dagilimi

Kullanim (OpenFOAM ortami yuklu ya da /usr/bin altinda):
  python3 tools/cht_dogrulama.py --exe polyMesher --cikti KLASOR [plaka] [boru]
Dikkat: GCC 11+ ile derlenmis OpenFOAM paketleri (or. Ubuntu 24.04 openfoam 1912) fvc::reconstruct'i yanlis derler,
akisli vaka iraksar; cozucu -D__restrict__= ile yeniden derlenip --cozucu ile verilir.
Geometri icin `gmsh` Python paketi, sonuc icin `numpy` gerekir.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmyerel.denetim import hucre_geometrisi, yuz_geometrisi  # noqa: E402
from pmyerel.polymesh import oku as mesh_read  # noqa: E402

SOLVER = "chtMultiRegionSimpleFoam"
MM = 1e-3
# plaka: gaz kalinligi, kati kalinligi [mm], iletkenlikler, sinir sicakliklari
PLATE = dict(hg=10.0, hs=3.0, kg=0.1, ks=0.05, t_hot=400.0, t_cold=300.0)
# boru: ic/dis yaricap ve boy [mm], ortalama hiz, ozellikler, dis yuzey isi akisi
PIPE = dict(ri=5.0, ro=7.0, length=80.0, u=1.0, rho=1.0, mu=2e-4, cp=1000.0,
            pr=0.7, ks=1.0, q_out=1500.0, t_in=300.0, z0=45.0, z1=55.0)


def foam(path, body, cls="dictionary"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("FoamFile { version 2.0; format ascii; class %s; object %s; }\n%s\n"
                    % (cls, path.name, body), encoding="utf-8", newline="\n")


def field(path, dims, value, patches, vector=False):
    rows = "\n".join("    %s { %s }" % item for item in patches.items())
    foam(path, "dimensions %s;\ninternalField uniform %s;\nboundaryField\n{\n%s\n}"
         % (dims, value, rows), "volVectorField" if vector else "volScalarField")


def geometry(name, path):
    """STEP dosyasini yazar; {yuz adi: yuz numaralari} dondurur (gaz kati 1, metal kati 2)."""
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        occ = gmsh.model.occ
        if name == "plaka":
            occ.addBox(0, 0, 0, 20, 12, PLATE["hg"])
            occ.addBox(0, 0, PLATE["hg"], 20, 12, PLATE["hs"])
        else:
            length = PIPE["length"]
            occ.addCylinder(0, 0, 0, 0, 0, length, PIPE["ri"])
            outer = occ.addCylinder(0, 0, 0, 0, 0, length, PIPE["ro"])
            hole = occ.addCylinder(0, 0, 0, 0, 0, length, PIPE["ri"])
            occ.cut([(3, outer)], [(3, hole)])
        occ.synchronize()
        gmsh.write(str(path))
        gmsh.clear()
        gmsh.model.occ.importShapes(str(path))
        gmsh.model.occ.synchronize()
        faces = {}
        for _, volume in gmsh.model.getEntities(3):
            fluid = volume == 1
            for _, tag in gmsh.model.getBoundary([(3, volume)], oriented=False):
                box = gmsh.model.getBoundingBox(2, tag)
                z = 0.5 * (box[2] + box[5])
                flat = box[5] - box[2] < 1e-3
                if name == "plaka":
                    if flat and abs(z) < 1e-6:
                        faces.setdefault("sicak", []).append(tag)
                    elif flat and abs(z - PLATE["hg"] - PLATE["hs"]) < 1e-6:
                        faces.setdefault("soguk", []).append(tag)
                elif flat:
                    side = "giris" if z < 1e-6 else "cikis"
                    faces.setdefault(side if fluid else "uclar", []).append(tag)
                elif not fluid and box[3] > PIPE["ro"] - 1e-3:
                    faces.setdefault("dis", []).append(tag)
        return faces
    finally:
        gmsh.finalize()


def mesh(name, folder, exe):
    faces = geometry(name, folder / "geo.step")
    kinds = {"giris": "patch", "cikis": "patch"}
    rows = ["patch %s type %s faces %s" % (n, kinds.get(n, "wall"), " ".join(map(str, t)))
            for n, t in sorted(faces.items())]
    size = "minSize 0.5\nmaxSize 1.5" if name == "plaka" else "minSize 0.5\nmaxSize 1.0"
    (folder / "case.cfg").write_text(
        "geometry geo.step\nscale 0.001\nmesher mimesh\noutput openfoam vaka\n%s\n"
        "region gaz fluid volumes 1\nregion metal solid volumes 2 thicknessCells 3\n"
        "layers n 4 growth 1.2 transition 0.272 patches gaz_to_metal\n%s\n"
        % (size, "\n".join(rows)), encoding="utf-8")
    with open(folder / "ag.log", "w") as log:
        code = subprocess.call([exe, "case.cfg"], cwd=folder, stdout=log, stderr=subprocess.STDOUT)
    if code:
        raise SystemExit("%s: polyMesher basarisiz, bkz. %s" % (name, folder / "ag.log"))
    return folder / "vaka"


def patch_names(case, region):
    text = (case / "constant" / region / "polyMesh/boundary").read_text(errors="replace")
    return re.findall(r"^\s*(\w+)\s*\n\s*\{", text.split("(", 1)[1], re.M)


def setup(name, case, iterations):
    pipe = name == "boru"
    cp = PIPE["cp"]
    rho, mu = PIPE["rho"], PIPE["mu"]
    kg = mu * cp / PIPE["pr"] if pipe else PLATE["kg"]
    ks = PIPE["ks"] if pipe else PLATE["ks"]
    frozen = "no" if pipe else "yes"  # plakada gaz durgun: yalniz iletim
    foam(case / "system/controlDict", """application %s; startFrom startTime; startTime 0;
stopAt endTime; endTime %d; deltaT 1; writeControl timeStep; writeInterval %d; purgeWrite 1;
writeFormat ascii; writePrecision 12; runTimeModifiable false;""" % (SOLVER, iterations, iterations))
    foam(case / "system/fvSolution", "SIMPLE { }")
    foam(case / "system/fvSchemes", "ddtSchemes { } gradSchemes { } divSchemes { } laplacianSchemes { }")
    foam(case / "constant/g", "dimensions [0 1 -2 0 0 0 0]; value (0 0 0);",
         "uniformDimensionedVectorField")
    for region in ("gaz", "metal"):
        foam(case / "system" / region / "fvSchemes", """ddtSchemes { default steadyState; }
gradSchemes { default cellLimited leastSquares 1; }
divSchemes { default none; div(phi,U) bounded Gauss linearUpwind default;
 div(phi,h) bounded Gauss linearUpwind default; div(phi,K) bounded Gauss linear;
 div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }""")
        foam(case / "system" / region / "fvSolution", """solvers {
 p_rgh { solver GAMG; smoother symGaussSeidel; tolerance 1e-8; relTol 0.01; }
 U { solver PBiCGStab; preconditioner DILU; tolerance 1e-12; relTol 0.01; }
 h { solver %s; tolerance 1e-13; relTol 0.001; }
}
SIMPLE { momentumPredictor yes; frozenFlow %s; nNonOrthogonalCorrectors %d; pRefCell 0; pRefValue 1e5; }
relaxationFactors { fields { p_rgh 0.3; rho 1; } equations { U 0.7; h %s; } }"""
             % (("PBiCGStab; preconditioner DILU", frozen, 1, "0.97") if region == "gaz"
                else ("PCG; preconditioner DIC", frozen, 1, "1")))
    foam(case / "constant/gaz/thermophysicalProperties", """thermoType { type heRhoThermo;
 mixture pureMixture; transport const; thermo hConst; equationOfState rhoConst;
 specie specie; energy sensibleEnthalpy; }
mixture { specie { molWeight 28; } equationOfState { rho %g; }
 thermodynamics { Cp %g; Hf 0; } transport { mu %g; Pr %.12g; } }"""
         % (rho, cp, mu, mu * cp / kg))
    foam(case / "constant/gaz/turbulenceProperties", "simulationType laminar;")
    foam(case / "constant/metal/thermophysicalProperties", """thermoType { type heSolidThermo;
 mixture pureMixture; transport constIso; thermo hConst; equationOfState rhoConst;
 specie specie; energy sensibleEnthalpy; }
mixture { specie { molWeight 56; } equationOfState { rho 8000; }
 thermodynamics { Cp 500; Hf 0; } transport { kappa %g; } }""" % ks)
    for region in ("gaz", "metal"):
        foam(case / "constant" / region / "radiationProperties", "radiationModel none;")

    zero = "type zeroGradient;"
    gas, metal = patch_names(case, "gaz"), patch_names(case, "metal")

    def coupled(kind):
        return ("type compressible::turbulentTemperatureCoupledBaffleMixed; Tnbr T; "
                "kappaMethod %s; value uniform 300;" % kind)
    bc = {n: zero for n in gas}
    bc.update({n: coupled("fluidThermo") for n in gas if "_to_" in n})
    if pipe:
        bc["giris"] = "type fixedValue; value uniform %g;" % PIPE["t_in"]
    else:
        bc["sicak"] = "type fixedValue; value uniform %g;" % PLATE["t_hot"]
    field(case / "0/gaz/T", "[0 0 0 1 0 0 0]", 300, bc)
    bc = {n: zero for n in metal}
    bc.update({n: coupled("solidThermo") for n in metal if "_to_" in n})
    if pipe:
        bc["dis"] = "type fixedGradient; gradient uniform %.12g;" % (PIPE["q_out"] / ks)
    else:
        bc["soguk"] = "type fixedValue; value uniform %g;" % PLATE["t_cold"]
    field(case / "0/metal/T", "[0 0 0 1 0 0 0]", 300, bc)
    field(case / "0/metal/p", "[1 -1 -2 0 0 0 0]", 100000,
          {n: "type calculated; value uniform 100000;" for n in metal})
    field(case / "0/gaz/p", "[1 -1 -2 0 0 0 0]", 100000,
          {n: "type calculated; value uniform 100000;" for n in gas})
    walls = {n: "type fixedFluxPressure; value uniform 100000;" for n in gas}
    speed = {n: "type noSlip;" for n in gas}
    if pipe:
        walls["cikis"] = "type fixedValue; value uniform 100000;"
        speed["giris"] = "type fixedValue; value uniform (0 0 %g);" % PIPE["u"]
        speed["cikis"] = zero
    field(case / "0/gaz/p_rgh", "[1 -1 -2 0 0 0 0]", 100000, walls)
    field(case / "0/gaz/U", "[0 1 -1 0 0 0 0]", "(0 0 %g)" % (PIPE["u"] if pipe else 0),
          speed, True)
    return kg, ks


def numbers(text, width):
    """'N ( ... )' listesi; uniform deger tek satir olarak doner."""
    match = re.match(r"\s*uniform\s+(.*?);", text)
    if match:
        return np.array([[float(x) for x in match.group(1).strip("() ").split()]])
    body = text[text.index("(") + 1:]
    body = body[:body.index("\n)")].replace("(", " ").replace(")", " ")
    return np.array(body.split(), dtype=float).reshape(-1, width)


def read_field(case, time, region, name, width=1):
    text = (case / time / region / name).read_text()
    inner = numbers(text.split("internalField", 1)[1], width)
    patches = {}
    for match in re.finditer(r"\n    (\w+)\s*\n    \{(.*?)\n    \}", text.split("boundaryField", 1)[1], re.S):
        value = re.search(r"\n\s*value\s+(.*)", match.group(2), re.S)
        if value:
            patches[match.group(1)] = numbers(value.group(1) + "\n)", width)
    return inner, patches


def run(command, case, log):
    env = dict(os.environ)
    if "WM_PROJECT_DIR" not in env and Path("/usr/share/openfoam/etc").is_dir():
        env["WM_PROJECT_DIR"] = "/usr/share/openfoam"  # Debian / Ubuntu paketi
    with open(case / log, "w") as stream:
        code = subprocess.call(command, cwd=case, env=env, stdout=stream, stderr=subprocess.STDOUT)
    if code:
        raise SystemExit("%s basarisiz (kod %d), bkz. %s" % (command[0], code, case / log))


class Region:
    """Bir bolgenin agi (hucre / yuz merkezleri, alanlar) ve cozucunun T alani."""

    def __init__(self, case, region, time, conductivity):
        self.mesh = mesh_read(case / "constant" / region / "polyMesh")
        self.area, self.face, _ = yuz_geometrisi(self.mesh)
        self.volume, self.cell = hucre_geometrisi(self.mesh, self.area, self.face)
        self.k = conductivity
        values, self.wall_t = read_field(case, time, region, "T")
        self.t = values[:, 0]

    def patch(self, name):
        patch = self.mesh.yama(name)
        part = slice(patch.bas, patch.bas + patch.n)
        if name not in self.wall_t:  # fixedGradient: dosyada deger yok, cozucunun kullandigi baginti
            return part, self.t[self.mesh.sahip[part]] + PIPE["q_out"] / self.k * self.distance(part)
        values = self.wall_t[name][:, 0]
        return part, values if len(values) > 1 else np.full(patch.n, values[0])

    def distance(self, part):
        area = self.area[part]
        offset = self.face[part] - self.cell[self.mesh.sahip[part]]
        return (offset * area).sum(1) / np.linalg.norm(area, axis=1)

    def heat(self, name):
        """Duvardan bolgeye giren isi [W], cozucunun yuz gradyaniyla."""
        part, wall = self.patch(name)
        owner = self.mesh.sahip[part]
        size = np.linalg.norm(self.area[part], axis=1)
        return float((self.k * (wall - self.t[owner]) / self.distance(part) * size).sum())


def evaluate(name, case, kg, ks):
    time = max((d.name for d in case.iterdir() if d.name.isdigit() and d.name != "0"), key=int)
    gas, metal = Region(case, "gaz", time, kg), Region(case, "metal", time, ks)
    part_g, wall_g = gas.patch("gaz_to_metal")
    _, wall_s = metal.patch("metal_to_gaz")
    q_gas, q_metal = gas.heat("gaz_to_metal"), metal.heat("metal_to_gaz")
    result = {"hucre": [gas.mesh.n_hucre, metal.mesh.n_hucre], "isi_gaz_W": q_gas, "isi_metal_W": q_metal,
              "akis_farki_yuzde": 100 * abs(q_gas + q_metal) / abs(q_gas),
              "duvar_T_farki_K": float(np.abs(wall_g - wall_s).max())}
    if name == "plaka":
        rg, rs = PLATE["hg"] * MM / kg, PLATE["hs"] * MM / ks
        flux = (PLATE["t_hot"] - PLATE["t_cold"]) / (rg + rs)
        interface = PLATE["t_hot"] - flux * rg
        exact_g = PLATE["t_hot"] - flux * gas.cell[:, 2] / kg
        exact_s = interface - flux * (metal.cell[:, 2] - PLATE["hg"] * MM) / ks
        area = 20 * 12 * MM * MM
        result.update(ara_T_analitik=interface, ara_T=float(wall_g.mean()),
                      akis_analitik=flux, akis=abs(q_gas) / area,
                      en_buyuk_T_hatasi_K=float(max(abs(gas.t - exact_g).max(), abs(metal.t - exact_s).max())))
        result["hata_yuzde"] = 100 * max(
            result["en_buyuk_T_hatasi_K"] / (PLATE["t_hot"] - PLATE["t_cold"]),
            abs(result["akis"] / flux - 1))
        return result
    u, _ = read_field(case, time, "gaz", "U", 3)
    ri, ro = PIPE["ri"] * MM, PIPE["ro"] * MM
    z0, z1 = PIPE["z0"] * MM, PIPE["z1"] * MM
    # q_out dis alandan ic alana: gelismis bolgede eksenel iletim sabit, tum isi gaza gecer
    q_in = PIPE["q_out"] * ro / ri
    capacity = PIPE["rho"] * PIPE["u"] * math.pi * ri * ri * PIPE["cp"]
    slope = q_in * 2 * math.pi * ri / capacity
    # eksenel egimi cikarip ayni kesitteymis gibi karsilastir
    zone = (gas.cell[:, 2] > z0) & (gas.cell[:, 2] < z1)
    weight = u[zone, 2] * gas.volume[zone]
    bulk = float((weight * (gas.t[zone] - slope * gas.cell[zone, 2])).sum() / weight.sum())
    centres = gas.face[part_g]
    pick = (centres[:, 2] > z0) & (centres[:, 2] < z1)
    wall = float((wall_g[pick] - slope * centres[pick, 2]).mean())
    part, outer_t = metal.patch("dis")
    centres = metal.face[part]
    pick = (centres[:, 2] > z0) & (centres[:, 2] < z1)
    outer = float((outer_t[pick] - slope * centres[pick, 2]).mean())
    nusselt = q_in * 2 * ri / (kg * (wall - bulk))
    # metal: k (rT')'/r = -k * d2T/dz2 = 0 -> ln dagilimi
    drop = q_in * ri * math.log(ro / ri) / ks
    # gercek toplam isi: dis yuzey alani x q
    total = PIPE["q_out"] * 2 * math.pi * ro * PIPE["length"] * MM
    result.update(Nu_analitik=48 / 11, Nu=nusselt, et_dT_analitik=drop, et_dT=outer - wall,
                  isi_analitik_W=total)
    result["hata_yuzde"] = 100 * max(abs(nusselt * 11 / 48 - 1), abs((outer - wall) / drop - 1),
                                     abs(abs(q_gas) / total - 1))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("vaka", nargs="*", default=[], help="plaka, boru (bos: ikisi)")
    parser.add_argument("--exe", required=True)
    parser.add_argument("--cikti", type=Path, required=True)
    parser.add_argument("--cozucu", default=SOLVER, help="cozucu dosyasi (varsayilan: PATH'teki %s)" % SOLVER)
    parser.add_argument("--iterasyon", type=int, default=1500)
    parser.add_argument("--sinir", type=float, default=3.0, help="izin verilen en buyuk hata [%%]")
    args = parser.parse_args()
    names = args.vaka or ["plaka", "boru"]
    if set(names) - {"plaka", "boru"}:
        parser.error("vaka: plaka, boru")
    results, good = {}, True
    for name in names:
        folder = args.cikti.resolve() / name
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / "vaka").exists():
            parser.error("%s zaten var; bos bir klasor verin" % (folder / "vaka"))
        case = mesh(name, folder, os.path.abspath(args.exe))
        kg, ks = setup(name, case, args.iterasyon)
        run([args.cozucu], case, "log.cozucu")
        results[name] = evaluate(name, case, kg, ks)
        good &= results[name]["hata_yuzde"] < args.sinir and results[name]["akis_farki_yuzde"] < 0.5
    print(json.dumps(results, indent=1))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
