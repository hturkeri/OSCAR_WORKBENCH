#!/usr/bin/env python3
"""OSCAR Private <-> OpenFOAM (simpleFoam) hız ve doğruluk karşılaştırması (Faz 0 taban çizgisi ölçümü).

OpenFOAM yalnız HARİCİ PROGRAM olarak çalıştırılır (simpleFoam, decomposePar, reconstructPar, mpirun); kaynağı
OSCAR Private'a karışmaz. Bu betik yalnız vaka sözlüklerini (metin girdi dosyaları) yazar ve günlükleri okur.

Kullanım:
    python3 -B tools/hiz_karsilastirma/hiz_karsilastir.py <oscar_private> [--cikti D] [--vaka V1,V2] [--np 1,4]
            [--cozucu oscar,openfoam] [--kip yakinsama|iter] [--iter N] [--isinma N] [--of-bashrc DOSYA]
            [--oscar-ek "--threads 4"] [--etiket ad]

  <oscar_private>  derlenmiş OSCAR Private ikilisi
  --cikti D        çalışma dizini (varsayılan $HOME/op_hiz); her koşu D/<vaka>/<cozucu>_np<N>/ altında
  --vaka           koşulacak vakalar (aşağıdaki VAKALAR; varsayılan: kavite50,basamak_kw,basamak_ke,kanal3b_kw,kanal3b_ke)
  --np             seri (1) ve/veya paralel çekirdek sayıları (varsayılan 1,4)
  --kip            yakinsama: aynı kalıntı eşiğine kadar koş (varsayılan); iter: sabit --iter iterasyon (iterasyon
                   başına süre ölçümü; ilk --isinma iterasyon ortalamaya girmez)
  --of-bashrc      OpenFOAM ortam dosyası (varsayılan /usr/share/openfoam/etc/bashrc, Debian/Ubuntu paketi)
  --of-simplec     yalnız OpenFOAM: SIMPLEC (consistent yes, p gevşetmesiz, U/k/ω/ε 0.9) — iterasyon sayısı
                   kaldıracını ölçmek için (OSCAR'da SIMPLEC yok; --etiket ile ayrı dizine yazın)
  --oscar-num JSON OSCAR numerics'e eklenecek anahtarlar, örn. '{"amg_smoother": "multicolor"}'
  --oscar-ek       OSCAR komut satırına eklenecek argümanlar (örn. iş parçacığı havuzu dalında "--threads 4")

Ölçülenler (her koşu için sonuc.json):
  * duvar saati: süreç başlangıcından bitişe (ağ okuma + kurulum + çözüm + yazma) ve ilk iterasyondan son
    iterasyona (yalnız çözüm döngüsü). İterasyon zaman damgaları bu betik tarafından stdout satırları geldikçe alınır
    (iki çözücüde aynı yöntem; OSCAR log_interval 1).
  * iterasyon sayısı ve yakınsama (tüm denklemlerin İLK kalıntısı eşik altında; iki çözücüde kalıntı tanımı aynı:
    |b - A x|_1 / (|A x - A x̄| + |b - A x̄|)_1). OSCAR'ın ek süreklilik ölçütü kapatılır (tolerance.continuity 1e3)
    çünkü simpleFoam'da karşılığı yok.
  * tepe bellek: süreç ağacının (mpirun + rank'lar) toplam RSS'i, 0.2 s aralıkla örneklenir.
  * sonuç farkı: aynı polyMesh, aynı hücre sırası -> alanlar hücre hücre karşılaştırılır (vakaya özgü ölçütler
    karsilastir.py içinde).

Adil eşleştirme (iki çözücü aynı ağ dosyasını okur, aynı ayrıklaştırma):
  OSCAR                                   simpleFoam
  SIMPLE, U gevşetme 0.7 (örtük)          relaxationFactors equations U 0.7
  p gevşetme 0.3 (açık)                   fields p 0.3
  k/ω/ε gevşetme 0.8                      equations k/omega/epsilon 0.8
  linearUpwind + LSQ gradyan + BJ sınırl. bounded Gauss linearUpwind grad(U); grad(U) cellLimited leastSquares 1
  k/ω/ε birinci mertebe upwind           bounded Gauss upwind
  ∇p Green-Gauss                          grad(p) Gauss linear
  p: AMG önkoşullu CG, rel 0.05, mutlak 1e-9   GAMG (GaussSeidel), relTol 0.05, tol 1e-9
  U, k, ω: PBiCGStab DILU rel 0.1 mutlak 1e-10 PBiCGStab DILU relTol 0.1 tol 1e-10 maxIter 200
  dik ağda non-orth düzeltici 0           nNonOrthogonalCorrectors 0
"""
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
BURASI = os.path.dirname(os.path.abspath(__file__))
OP = os.path.dirname(os.path.dirname(BURASI))
sys.path.insert(0, os.path.join(OP, "tests"))
sys.path.insert(0, BURASI)
import numpy as np   # noqa: E402

import ag_uret       # noqa: E402

CMU = 0.09


# ====================================================================== vaka tanımları
# Her vaka: ağ (kutu ya da üretici), akışkan, model, sınırlar (OSCAR anahtarlarıyla), giriş türbülansı (k, ω açık).
def _kutu(n, mn, mx, faces, types):
    return {"type": "box", "n": list(n), "min": list(mn), "max": list(mx), "faces": faces, "types": types}


def vaka_kavite(n):
    faces = {"xmin": "walls", "xmax": "walls", "ymin": "walls", "ymax": "lid", "zmin": "walls", "zmax": "walls"}
    return {
        "ad": "kavite%d" % n, "aciklama": "3B kapak sürümlü kavite, Re = 100, %d^3 = %d hücre" % (n, n ** 3),
        "mesh": _kutu((n, n, n), (0, 0, 0), (1, 1, 1), faces, {"walls": "wall", "lid": "wall"}),
        "rho": 1.0, "mu": 0.01, "model": "laminar",
        "boundaries": {"lid": {"type": "wall", "wall_velocity": [1, 0, 0]}, "walls": {"type": "wall"}},
        "U0": [0, 0, 0], "tol": {"U": 1e-5, "p": 1e-5}, "iterations": 5000,
    }


def vaka_kanal3b(model, nx, ny, nz):
    """3B kare kesitli türbülanslı kanal (kanal 0.1 m x 0.1 m, boy 3 m), hava, U = 10 m/s (Re_Dh = 68 500)."""
    faces = {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "walls", "zmax": "walls"}
    kin = 1.5 * (0.05 * 10.0) ** 2
    nu = 1.7894e-5 / 1.225
    win = kin / (nu * 10.0)
    kisa = {"k-omega-sst": "kw", "k-epsilon": "ke"}[model]
    return {
        "ad": "kanal3b_%s_%dk" % (kisa, round(nx * ny * nz / 1000)),
        "aciklama": "3B kare kanal %dx%dx%d = %d hücre, %s, duvar fonksiyonlu" % (nx, ny, nz, nx * ny * nz, model),
        "mesh": _kutu((nx, ny, nz), (0, 0, 0), (3.0, 0.1, 0.1), faces, {"walls": "wall"}),
        "rho": 1.225, "mu": 1.7894e-5, "model": model,
        "wall_treatment": "standard-wall-functions" if model == "k-epsilon" else None,
        "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 10.0, "k_value": kin,
                                 "omega_value": win},
                       "outlet": {"type": "pressure-outlet", "pressure": 0}, "walls": {"type": "wall"}},
        "inlet_U": {"inlet": [10.0, 0, 0]}, "kin": kin, "win": win,
        "U0": [10.0, 0, 0], "tol": {"U": 1e-5, "p": 1e-5, "turbulence": 1e-5}, "iterations": 5000, "bolme": "x",
    }


H_B, U_B = 0.0127, 44.2


def vaka_basamak(model, ince=1):
    """Driver & Seegmiller (1985) geri basamak, duvar fonksiyonu ağı (tests/dogrulama_ke.py B2 ile aynı ağ; ince > 1
    akış yönünde ve çekirdekte hücreleri çoğaltır, duvar hücresi boyu sabit)."""
    kin = 1.5 * (0.01 * U_B) ** 2
    nu = 1.8375e-5 / 1.225
    win = kin / (nu * 10.0)
    kisa = {"k-omega-sst": "kw", "k-epsilon": "ke"}[model]
    return {
        "ad": "basamak_%s%s" % (kisa, "" if ince == 1 else "_x%d" % ince),
        "aciklama": "2B geri basamak (Driver-Seegmiller, Re_H = 37 400), %s, duvar fonksiyonlu ağ" % model,
        "mesh": {"type": "uretici", "uretici": "basamak", "ince": ince},
        "rho": 1.225, "mu": 1.8375e-5, "model": model,
        "wall_treatment": "standard-wall-functions" if model == "k-epsilon" else None,
        "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": U_B, "k_value": kin, "omega_value": win},
                       "outlet": {"type": "pressure-outlet", "pressure": 0},
                       "lowerWall": {"type": "wall"}, "upperWall": {"type": "wall"}, "frontBack": {"type": "empty"}},
        "inlet_U": {"inlet": [U_B, 0, 0]}, "kin": kin, "win": win,
        "U0": [U_B, 0, 0], "tol": {"U": 1e-5, "p": 1e-5, "turbulence": 1e-5}, "iterations": 8000, "bolme": "x",
    }


VAKALAR = {
    "kavite50": lambda: vaka_kavite(50),
    "kavite100": lambda: vaka_kavite(100),
    "basamak_kw": lambda: vaka_basamak("k-omega-sst"),
    "basamak_ke": lambda: vaka_basamak("k-epsilon"),
    "basamak_kw_x4": lambda: vaka_basamak("k-omega-sst", 4),
    "basamak_ke_x4": lambda: vaka_basamak("k-epsilon", 4),
    "kanal3b_kw": lambda: vaka_kanal3b("k-omega-sst", 120, 32, 32),
    "kanal3b_ke": lambda: vaka_kanal3b("k-epsilon", 120, 32, 32),
    "kanal3b_kw_1m": lambda: vaka_kanal3b("k-omega-sst", 240, 64, 64),
    "kanal3b_ke_1m": lambda: vaka_kanal3b("k-epsilon", 240, 64, 64),
}
VARSAYILAN = ["kavite50", "basamak_kw", "basamak_ke", "kanal3b_kw", "kanal3b_ke"]


# ====================================================================== ağ
def _incelt(X, r, koru):
    """Her aralığı r eşit parçaya böler; koru'daki aralık indisleri (duvar komşusu) bölünmez -> duvar hücresi boyu
    (y*) değişmez."""
    out = [X[0]]
    for i in range(len(X) - 1):
        m = 1 if i in koru else r
        out.extend(X[i] + (X[i + 1] - X[i]) * np.arange(1, m + 1) / m)
    return np.array(out)


def basamak_agi(ince, dizin):
    import dogrulama_ke as dk
    H = H_B
    dw, nlo, nup, nxu, nxd = 6.5e-4, 14, 36, 40, 100
    Y = np.concatenate([dk.iki_uclu(0.0, H, nlo, dw, max(dw, 0.004 * H))[:-1], dk.iki_uclu(H, 9 * H, nup, dw, dw)])
    X = np.concatenate([-dk.geometrik(0.0, 80 * H, nxu, 0.05 * H)[::-1], dk.geometrik(0.0, 40 * H, nxd, 0.08 * H)[1:]])
    X[nxu] = 0.0
    if ince > 1:
        jH = int(np.argmin(np.abs(Y - H)))
        Y = _incelt(Y, ince, {0, jH, len(Y) - 2})        # alt taban, basamak üstü (y = H), üst duvar
        X = _incelt(X, ince, {nxu - 1, nxu})             # basamak yüzünün iki yanı
        X[np.argmin(np.abs(X))] = 0.0
        Y[np.argmin(np.abs(Y - H))] = H
    ag = dk.basamak_ag(H, X, Y, 0.1 * H)
    ag_uret.yaz(ag, dizin, "binary")


def ag_hazirla(cozucu, v, kok):
    """polyMesh'i kok/polyMesh altına (bir kez) yazar; iki çözücü de bu dosyaları okur."""
    pm = os.path.join(kok, "polyMesh")
    if os.path.isfile(os.path.join(pm, "owner")):
        return pm
    os.makedirs(kok, exist_ok=True)
    if v["mesh"]["type"] == "box":
        c = oscar_vakasi(v, None, "out_ag")
        c["mesh"] = v["mesh"]
        js = os.path.join(kok, "ag.json")
        json.dump(c, open(js, "w"), indent=1)
        r = subprocess.run([cozucu, "ag.json", "--check-mesh", "--write-mesh", "polyMesh"], cwd=kok,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if r.returncode != 0:
            raise RuntimeError("ağ yazılamadı:\n" + r.stdout[-2000:])
    else:
        basamak_agi(v["mesh"]["ince"], pm)
    return pm


# ====================================================================== OSCAR vakası
def oscar_vakasi(v, pm, out):
    turb = v["model"] != "laminar"
    c = {"schema": "oscar-private-case/1",
         "mesh": {"type": "polyMesh", "path": os.path.abspath(pm)} if pm else None,
         "physics": {"flow": True, "energy": False, "turbulence": v["model"]},
         "fluid": {"rho": v["rho"], "mu": v["mu"]},
         "boundaries": v["boundaries"],
         "initial": {"velocity": v["U0"]},
         "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3},
                      "non_orth_correctors": 0, "pressure_solver": "GAMG", "p_rel_tol": 0.05},
         "control": {"iterations": v["iterations"],
                     "tolerance": dict(v["tol"], continuity=1e3), "log_interval": 1},
         "output": {"dir": out}}
    c["numerics"].update(OSCAR_NUM)
    if turb:
        c["numerics"]["relax"]["turbulence"] = 0.8
        c["turbulence"] = {"intensity": 0.05}
        if v.get("wall_treatment"):
            c["turbulence"]["wall_treatment"] = v["wall_treatment"]
        c["initial"]["k"] = v["kin"]
        c["initial"]["omega"] = v["win"]
    else:
        del c["physics"]["turbulence"]
    return c


# ====================================================================== OpenFOAM vakası
def _bas(cls, obj, loc):
    return ('FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       %s;\n'
            '    location    "%s";\n    object      %s;\n}\n\n' % (cls, loc, obj))


def _vec(a):
    return "(%.17g %.17g %.17g)" % tuple(a)


def patch_tipleri(pm):
    return {ad: tip for ad, tip, _, _ in _sinir(pm)}


def _sinir(pm):
    txt = open(os.path.join(pm, "boundary")).read()
    import re
    out = []
    for m in re.finditer(r"(\w+)\s*\{\s*([^}]*)\}", txt[txt.index("(") + 1:]):
        body = m.group(2)
        tip = re.search(r"\btype\s+(\w+);", body).group(1)
        nf = int(re.search(r"nFaces\s+(\d+);", body).group(1))
        sf = int(re.search(r"startFace\s+(\d+);", body).group(1))
        out.append((m.group(1), tip, nf, sf))
    return out


OSCAR_NUM = {}       # --oscar-num JSON: OSCAR numerics'e eklenecek anahtarlar (örn. {"amg_smoother": "multicolor"})
OF_SIMPLEC = False   # --of-simplec: yalnız OpenFOAM tarafında SIMPLEC (consistent yes, p gevşetmesiz, U/k/ω 0.9)


def openfoam_vakasi(v, pm, d, np_, iters):
    """d altına simpleFoam vakası yazar (constant/polyMesh -> pm kopyası)."""
    turb = v["model"] != "laminar"
    for s in ("0", "constant", "system"):
        os.makedirs(os.path.join(d, s), exist_ok=True)
    hedef = os.path.join(d, "constant", "polyMesh")
    if os.path.exists(hedef):
        shutil.rmtree(hedef)
    shutil.copytree(pm, hedef)
    tipler = patch_tipleri(pm)
    nu = v["mu"] / v["rho"]
    W = lambda yol, s: open(os.path.join(d, yol), "w").write(s)   # noqa: E731

    # ---- constant
    W("constant/transportProperties", _bas("dictionary", "transportProperties", "constant") +
      "transportModel  Newtonian;\n\nnu              %.17g;\n" % nu)
    if turb:
        ras = {"k-omega-sst": "kOmegaSST", "k-epsilon": "kEpsilon"}[v["model"]]
        tp = "simulationType  RAS;\n\nRAS\n{\n    RASModel        %s;\n    turbulence      on;\n    printCoeffs     on;\n}\n" % ras
    else:
        tp = "simulationType  laminar;\n"
    W("constant/turbulenceProperties", _bas("dictionary", "turbulenceProperties", "constant") + tp)

    # ---- 0/ alanları
    alanlar = ["U", "p"] + (["k", "nut"] + (["omega"] if v["model"] == "k-omega-sst" else ["epsilon"]) if turb else [])
    kin = v.get("kin", 0.0)
    win = v.get("win", 0.0)
    ein = CMU * kin * win
    ic = {"U": "uniform " + _vec(v["U0"]), "p": "uniform 0", "k": "uniform %.17g" % kin,
          "omega": "uniform %.17g" % win, "epsilon": "uniform %.17g" % ein, "nut": "uniform 0"}
    boyut = {"U": "[0 1 -1 0 0 0 0]", "p": "[0 2 -2 0 0 0 0]", "k": "[0 2 -2 0 0 0 0]",
             "omega": "[0 0 -1 0 0 0 0]", "epsilon": "[0 2 -3 0 0 0 0]", "nut": "[0 2 -1 0 0 0 0]"}
    for a in alanlar:
        cls = "volVectorField" if a == "U" else "volScalarField"
        s = _bas(cls, a, "0") + "dimensions      %s;\n\ninternalField   %s;\n\nboundaryField\n{\n" % (boyut[a], ic[a])
        for ad, tip in tipler.items():
            b = v["boundaries"].get(ad, {"type": tip})
            s += "    %s\n    {\n%s    }\n" % (ad, _bc(a, b, tip, v, kin, win, ein))
        W("0/" + a, s + "}\n")

    # ---- system
    W("system/controlDict", _bas("dictionary", "controlDict", "system") +
      "application     simpleFoam;\nstartFrom       startTime;\nstartTime       0;\nstopAt          endTime;\n"
      "endTime         %d;\ndeltaT          1;\nwriteControl    timeStep;\nwriteInterval   %d;\npurgeWrite      0;\n"
      "writeFormat     ascii;\nwritePrecision  12;\nwriteCompression off;\ntimeFormat      general;\n"
      "timePrecision   8;\nrunTimeModifiable false;\n" % (iters, iters))
    div = "    div(phi,U)      bounded Gauss linearUpwind grad(U);\n"
    if turb:
        div += ("    div(phi,k)      bounded Gauss upwind;\n    div(phi,omega)  bounded Gauss upwind;\n"
                "    div(phi,epsilon) bounded Gauss upwind;\n")
    div += "    div((nuEff*dev2(T(grad(U))))) Gauss linear;\n"
    W("system/fvSchemes", _bas("dictionary", "fvSchemes", "system") +
      "ddtSchemes\n{\n    default         steadyState;\n}\n\n"
      "gradSchemes\n{\n    default         Gauss linear;\n    grad(U)         cellLimited leastSquares 1;\n}\n\n"
      "divSchemes\n{\n    default         none;\n" + div + "}\n\n"
      "laplacianSchemes\n{\n    default         Gauss linear corrected;\n}\n\n"
      "interpolationSchemes\n{\n    default         linear;\n}\n\n"
      "snGradSchemes\n{\n    default         corrected;\n}\n\n"
      "wallDist\n{\n    method          meshWave;\n}\n")
    rc = "        p               %g;\n        U               %g;\n" % (v["tol"]["p"], v["tol"]["U"])
    if turb:
        rc += '        "(k|omega|epsilon)" %g;\n' % v["tol"]["turbulence"]
    ref = "    pRefCell        0;\n    pRefValue       0;\n" if not any(
        b.get("type") == "pressure-outlet" for b in v["boundaries"].values()) else ""
    W("system/fvSolution", _bas("dictionary", "fvSolution", "system") +
      "solvers\n{\n    p\n    {\n        solver          GAMG;\n        smoother        GaussSeidel;\n"
      "        tolerance       1e-09;\n        relTol          0.05;\n        maxIter         2000;\n    }\n\n"
      '    "(U|k|omega|epsilon)"\n    {\n        solver          PBiCGStab;\n        preconditioner  DILU;\n'
      "        tolerance       1e-10;\n        relTol          0.1;\n        maxIter         200;\n    }\n}\n\n"
      "SIMPLE\n{\n    nNonOrthogonalCorrectors 0;\n    consistent      %s;\n" % ("yes" if OF_SIMPLEC else "no") + ref +
      "    residualControl\n    {\n" + rc + "    }\n}\n\n" +
      ("relaxationFactors\n{\n    equations\n    {\n        U               0.9;\n        \"(k|omega|epsilon)\" 0.9;\n    }\n}\n"
       if OF_SIMPLEC else
       "relaxationFactors\n{\n    fields\n    {\n        p               0.3;\n    }\n"
       '    equations\n    {\n        U               0.7;\n        "(k|omega|epsilon)" 0.8;\n    }\n}\n'))
    if np_ > 1:
        W("system/decomposeParDict", _bas("dictionary", "decomposeParDict", "system") +
          "numberOfSubdomains %d;\n\nmethod          hierarchical;\n\nhierarchicalCoeffs\n{\n"
          "    n               %s;\n    delta           0.001;\n    order           xyz;\n}\n" % (np_, _bolme(v, np_)))


def _bolme(v, np_):
    """Hiyerarşik bölme (scotch Debian paketinde yok). OSCAR --np varsayılanı (RCB) gibi en uzun yönden böler."""
    if v.get("bolme") == "x":
        return "(%d 1 1)" % np_
    a = int(round(math.sqrt(np_)))
    while np_ % a:
        a -= 1
    return "(%d %d 1)" % (np_ // a, a)


def _bc(a, b, tip, v, kin, win, ein):
    t = b.get("type", tip)
    if tip == "empty" or t == "empty":
        return "        type            empty;\n"
    if t == "symmetry":
        return "        type            symmetry;\n"
    if t == "wall":
        if a == "U":
            wv = b.get("wall_velocity")
            return ("        type            fixedValue;\n        value           uniform %s;\n" % _vec(wv) if wv
                    else "        type            noSlip;\n")
        if a == "p":
            return "        type            zeroGradient;\n"
        if a == "k":
            return "        type            kqRWallFunction;\n        value           uniform %.17g;\n" % kin
        if a == "omega":
            return "        type            omegaWallFunction;\n        value           uniform %.17g;\n" % win
        if a == "epsilon":
            return "        type            epsilonWallFunction;\n        value           uniform %.17g;\n" % ein
        if a == "nut":
            wf = "nutUSpaldingWallFunction" if v["model"] == "k-omega-sst" else "nutkWallFunction"
            return "        type            %s;\n        value           uniform 0;\n" % wf
    if t == "velocity-inlet":
        if a == "U":
            return "        type            fixedValue;\n        value           uniform %s;\n" % _vec(v["inlet_U"][next(
                k for k, x in v["boundaries"].items() if x is b)])
        if a == "p":
            return "        type            zeroGradient;\n"
        if a == "nut":
            return "        type            calculated;\n        value           uniform 0;\n"
        val = {"k": kin, "omega": win, "epsilon": ein}[a]
        return "        type            fixedValue;\n        value           uniform %.17g;\n" % val
    if t == "pressure-outlet":
        if a == "U":
            return "        type            inletOutlet;\n        inletValue      uniform (0 0 0);\n        value           uniform (0 0 0);\n"
        if a == "p":
            return "        type            fixedValue;\n        value           uniform %.17g;\n" % (b.get("pressure", 0) / v["rho"])
        if a == "nut":
            return "        type            calculated;\n        value           uniform 0;\n"
        val = {"k": kin, "omega": win, "epsilon": ein}[a]
        return ("        type            inletOutlet;\n        inletValue      uniform %.17g;\n"
                "        value           uniform %.17g;\n" % (val, val))
    raise ValueError("eşlenmemiş sınır: %s %s" % (t, a))


# ====================================================================== koşturma + ölçüm
def _agac_rss(pid):
    """pid ve tüm alt süreçlerinin RSS toplamı (bayt)."""
    cocuk = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % p) as f:
                s = f.read()
            pp = int(s[s.rindex(")") + 2:].split()[1])
            cocuk.setdefault(pp, []).append(int(p))
        except (OSError, ValueError):
            pass
    top, yigin = 0, [pid]
    while yigin:
        q = yigin.pop()
        try:
            with open("/proc/%d/statm" % q) as f:
                top += int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except OSError:
            pass
        yigin.extend(cocuk.get(q, []))
    return top


def kos(cmd, cwd, log, desen, env=None):
    """cmd'yi koşturur; stdout satırlarını log'a yazar, desen(satır) -> iterasyon no ya da None.
    Döner: dict(toplam_s, iter_zaman=[(iter, t)], tepe_rss, rc)."""
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                         bufsize=1, errors="replace")
    tepe = [0]
    bitti = threading.Event()

    def ornekle():
        while not bitti.is_set():
            tepe[0] = max(tepe[0], _agac_rss(p.pid))
            bitti.wait(0.2)
    th = threading.Thread(target=ornekle, daemon=True)
    th.start()
    zaman = []
    with open(log, "w") as f:
        for satir in p.stdout:
            t = time.monotonic() - t0
            f.write(satir)
            it = desen(satir)
            if it is not None:
                zaman.append((it, t))
    rc = p.wait()
    t1 = time.monotonic() - t0
    bitti.set()
    th.join()
    return {"toplam_s": t1, "iter_zaman": zaman, "tepe_rss_mb": tepe[0] / 2 ** 20, "rc": rc}


def _oscar_desen(s):
    if s.startswith("Iter"):
        try:
            return int(s.split()[1])
        except (IndexError, ValueError):
            return None
    return None


def _of_desen(s):
    # simpleFoam her iterasyon sonunda "ExecutionTime = ... ClockTime = ..." yazar; iterasyon sonu damgası
    if s.startswith("ExecutionTime"):
        return -1
    return None


def ozet(r, isinma):
    z = r["iter_zaman"]
    if z and z[0][0] == -1:   # OpenFOAM: sıra numarası ver
        z = [(i + 1, t) for i, (_, t) in enumerate(z)]
    r["iter_zaman"] = z
    n = len(z)
    o = {"rc": r["rc"], "toplam_s": round(r["toplam_s"], 3), "iterasyon": z[-1][0] if z else 0,
         "tepe_rss_mb": round(r["tepe_rss_mb"], 1)}
    if n >= 2:
        o["dongu_s"] = round(z[-1][1] - z[0][1], 3)
        o["kurulum_s"] = round(z[0][1], 3)
        a = min(isinma, n - 2)
        o["s_per_iter"] = (z[-1][1] - z[a][1]) / (z[-1][0] - z[a][0])
    return o


def oscar_kos(cozucu, v, pm, d, np_, iters, ek):
    os.makedirs(d, exist_ok=True)
    c = oscar_vakasi(v, pm, "out")
    c["control"]["iterations"] = iters
    json.dump(c, open(os.path.join(d, "vaka.json"), "w"), indent=1)
    cmd = [cozucu, "vaka.json"] + (["--np", str(np_)] if np_ > 1 else []) + ek
    return kos(cmd, d, os.path.join(d, "log.oscar"), _oscar_desen)


def of_kos(bashrc, v, pm, d, np_, iters):
    if os.path.exists(d):
        shutil.rmtree(d)
    openfoam_vakasi(v, pm, d, np_, iters)
    pre = "source %s >/dev/null 2>&1; " % bashrc
    on = {}
    if np_ > 1:
        t0 = time.monotonic()
        r = subprocess.run(["bash", "-c", pre + "decomposePar -force > log.decomposePar 2>&1"], cwd=d)
        on["decompose_s"] = round(time.monotonic() - t0, 3)
        if r.returncode:
            raise RuntimeError("decomposePar başarısız: " + d)
        cmd = ["bash", "-c", pre + "exec mpirun --allow-run-as-root --oversubscribe -np %d --bind-to core "
               "simpleFoam -parallel" % np_]
    else:
        cmd = ["bash", "-c", pre + "exec simpleFoam"]
    r = kos(cmd, d, os.path.join(d, "log.simpleFoam"), _of_desen)
    r.update(on)
    if np_ > 1 and r["rc"] == 0:
        t0 = time.monotonic()
        subprocess.run(["bash", "-c", pre + "reconstructPar -latestTime > log.reconstructPar 2>&1"], cwd=d)
        r["reconstruct_s"] = round(time.monotonic() - t0, 3)
    return r


def yakinsadi_mi(cozucu_ad, d):
    if cozucu_ad == "oscar":
        s = open(os.path.join(d, "log.oscar"), errors="replace").read()
        return "YAKINSADI" in s
    s = open(os.path.join(d, "log.simpleFoam"), errors="replace").read()
    return "solution converged" in s


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    cozucu = os.path.abspath(argv[1])
    cikti = os.path.expanduser("~/op_hiz")
    vakalar, nps, cozuculer, kip, n_iter, isinma = VARSAYILAN, [1, 4], ["oscar", "openfoam"], "yakinsama", 100, 10
    bashrc, ek, etiket = "/usr/share/openfoam/etc/bashrc", [], ""
    i = 2
    while i < len(argv):
        a, b = argv[i], (argv[i + 1] if i + 1 < len(argv) else "")
        if a == "--cikti":
            cikti = os.path.abspath(b)
        elif a == "--vaka":
            vakalar = b.split(",")
        elif a == "--np":
            nps = [int(x) for x in b.split(",")]
        elif a == "--cozucu":
            cozuculer = b.split(",")
        elif a == "--kip":
            kip = b
        elif a == "--iter":
            n_iter = int(b)
        elif a == "--isinma":
            isinma = int(b)
        elif a == "--of-bashrc":
            bashrc = b
        elif a == "--oscar-ek":
            ek = b.split()
        elif a == "--oscar-num":
            OSCAR_NUM.update(json.loads(b))
        elif a == "--of-simplec":
            global OF_SIMPLEC
            OF_SIMPLEC = True
            i += 1
            continue
        elif a == "--etiket":
            etiket = "_" + b
        else:
            print("bilinmeyen argüman: " + a)
            return 2
        i += 2
    os.makedirs(cikti, exist_ok=True)
    for vk in vakalar:
        v = VAKALAR[vk]()
        kok = os.path.join(cikti, v["ad"])
        pm = ag_hazirla(cozucu, v, kok)
        iters = v["iterations"] if kip == "yakinsama" else n_iter
        for np_ in nps:
            for cz in cozuculer:
                d = os.path.join(kok, "%s_np%d_%s%s" % (cz, np_, kip, etiket))
                print("[%s] %s %s np=%d ..." % (time.strftime("%H:%M:%S"), v["ad"], cz, np_), flush=True)
                if cz == "oscar":
                    r = oscar_kos(cozucu, v, pm, d, np_, iters, ek)
                else:
                    r = of_kos(bashrc, v, pm, d, np_, iters)
                o = ozet(r, isinma)
                o.update({k: r[k] for k in ("decompose_s", "reconstruct_s") if k in r})
                o.update({"vaka": v["ad"], "aciklama": v["aciklama"], "cozucu": cz, "np": np_, "kip": kip,
                          "yakinsadi": yakinsadi_mi(cz, d), "dizin": d})
                json.dump(dict(o, iter_zaman=r["iter_zaman"]), open(os.path.join(d, "sonuc.json"), "w"))
                print("    %s" % json.dumps(o, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
