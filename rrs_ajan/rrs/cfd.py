"""Tek sektör can yanma odası CFD vakası (OSCAR / FoamStudio çekirdeği): önce reaksiyonsuz, sonra reaktif FGM.

Vaka `foamstudio.core.model.CaseModel` ile kurulur ve `casewriter.CaseWriter` ile yazılır (Workbench OSCAR Kurulum
hücresiyle aynı yol). Sınır koşullarının bütün sayıları isterlerden, ön tasarım çıktısından ve kurallardan gelir.

Sınır koşulları (yama adları rrs.mitcad.YAMALAR):
  inlet        mass-flow-inlet: ṁ_sektör = ṁ_swirler · θ/360, T = T3, türbülans CFD-01/02
  outlet       pressure-outlet: gösterge basıncı 0 (çalışma basıncı = P3)
  periodic_*   cyclic (polyMesher `periodic` satırı)
  wall_*       kaymaz, adyabatik duvar
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import kurallar as kr
from .kaynak import Defter
from .yollar import BILESENLER, foamstudio_ice_aktar, swirler_ice_aktar

# IUPAC standart atom kütleleri [g/mol]
ATOM = {"C": 12.011, "H": 1.008, "O": 15.999, "N": 14.007}
VARSAYILAN_OKSITLEYICI = "O2:1,N2:3.76"   # FoamStudio FGMModel.oxidizer varsayılanı (kuru hava)


def _bilesim(metin: str) -> dict[str, float]:
    out = {}
    for parca in metin.split(","):
        if parca.strip():
            ad, x = parca.split(":")
            out[ad.strip()] = float(x)
    top = sum(out.values())
    return {k: v / top for k, v in out.items()}


def _atomlar(formul: str) -> dict[str, int]:
    """Kimyasal formül (CH4, C12H26, C2H5OH ...). Cantera tür adı kimyasal formül değilse (NC12H26 gibi) hata."""
    sayim: dict[str, int] = {}
    for el, n in re.findall(r"([A-Z][a-z]?)(\d*)", formul):
        if el not in ATOM:
            raise ValueError(f"{formul}: '{el}' desteklenmiyor; yakıt türünü kimyasal formülle verin (C, H, O, N)")
        sayim[el] = sayim.get(el, 0) + (int(n) if n else 1)
    if not sayim:
        raise ValueError(f"{formul}: formül okunamadı")
    return sayim


def _mol_kutlesi(at: dict) -> float:
    return sum(ATOM[e] * n for e, n in at.items())


def stokiyometri(yakit: str, oksitleyici: str = VARSAYILAN_OKSITLEYICI) -> dict:
    """Stokiyometrik yakıt/oksitleyici kütle oranı f_st (mol karışımları için)."""
    yk = _bilesim(yakit)
    ok = _bilesim(oksitleyici)
    MW_y = sum(x * _mol_kutlesi(_atomlar(s)) for s, x in yk.items())
    O2_gerek = 0.0  # mol O2 / mol yakıt
    for s, x in yk.items():
        a = _atomlar(s)
        O2_gerek += x * (a.get("C", 0) + a.get("H", 0) / 4.0 - a.get("O", 0) / 2.0)
    xO2 = ok.get("O2")
    if not xO2:
        raise ValueError("oksitleyicide O2 yok")
    MW_o = sum(x * _mol_kutlesi(_atomlar(s)) for s, x in ok.items())
    mol_ok = O2_gerek / xO2
    f_st = MW_y / (mol_ok * MW_o)
    return {"f_st": f_st, "MW_yakit": MW_y, "MW_oksitleyici": MW_o, "O2_gerek": O2_gerek}


def karisim_orani(phi: float, f_st: float) -> float:
    """Ön karışımlı girişte FGM karışım oranı Z = φ f_st / (1 + φ f_st) (yakıt akışının kütle kesri)."""
    return phi * f_st / (1.0 + phi * f_st)


# ----------------------------------------------------------------------------------------- vaka modeli
def vaka_modeli(p: dict, ist: dict, yamalar: dict, sektor_derece: float, mod: str, defter: Defter,
                mesh_turleri: dict | None = None):
    """CaseModel kurar. yamalar: {ad: tür ipucu} (mesh varsa mesh_turleri: {ad: OpenFOAM tipi})."""
    fm, _cw = foamstudio_ice_aktar()
    design, params, _ = swirler_ice_aktar()
    pp = params.coerce(p)
    v = design.compute(pp).values

    def ayar(o):
        return kr.ayar(o, defter)

    m = fm.CaseModel(title=f"rrs_{mod}")
    P3 = float(ist["P3_kPa"]) * 1e3
    T3 = float(ist["T3_K"])
    rho = float(v["rho"])
    mu = design.sutherland_mu(T3)
    m.general.operating_pressure = P3
    defter.ekle("cfd.P_isletme", P3, "Pa", "ister:P3_kPa", "kPa → Pa")
    mdot_sek = float(ist["mdot_gs"]) * 1e-3 * sektor_derece / 360.0
    defter.ekle("cfd.mdot_sektor", mdot_sek, "kg/s", "hesap:rrs.cfd (ister mdot_gs · θ/360)",
                girdiler=["ister.mdot_gs"])
    m.models.viscous.model = "k-omega"
    m.models.viscous.kw_variant = "sst"
    mat = fm.Material(name="air", density=rho, mu=mu)
    defter.ekle("cfd.rho", rho, "kg/m³", "hesap:swirler.design.compute (P3/(R T3))")
    defter.ekle("cfd.mu", mu, "Pa s", "hesap:swirler.design.sutherland_mu(T3)")
    if mod == "reaktif":
        mat.density_method = "ideal-gas"
        mat.viscosity_method = "sutherland"
        m.models.energy = True
        m.models.species = "fgm"
        f = m.models.fgm
        f.fuel = ist["yakit_formul"]
        f.fuel_temperature = T3
        f.oxidizer_temperature = T3
        if ist.get("mekanizma"):
            f.mechanism = ist["mekanizma"]
        sto = stokiyometri(f.fuel, f.oxidizer)
        Z = karisim_orani(float(ist["phi"]), sto["f_st"])
        defter.ekle("cfd.f_st", sto["f_st"], "", "hesap:rrs.cfd.stokiyometri", f"{f.fuel} / {f.oxidizer}")
        defter.ekle("cfd.Z_giris", Z, "", "hesap:rrs.cfd.karisim_orani", "Z = φ f_st/(1+φ f_st)",
                    ["ister.phi", "cfd.f_st"])
        if ist.get("yakit_tur") == "sivi":
            raise NotImplementedError("sıvı sprey (DPM) tek sektörde eksende enjeksiyon ister; bu sürümde "
                                      "yalnız 'onkarisik' FGM destekleniyor (ROADMAP: tam 360° ya da eksen dışı enjektör)")
        m.general.fgm_solver = "auto"
        m.init.mixture_fraction = Z
        m.init.temperature = T3
        m.run.iterations = int(ayar("iterasyon_reaktif"))
    else:
        m.run.iterations = int(ayar("iterasyon_soguk"))
    m.materials = [mat]
    m.cell_zones = [fm.CellZone("fluid", "air")]
    m.residuals.average_iterations = int(ayar("ortalama_iterasyon"))
    Ti = float(ayar("turbulans_siddeti"))
    vr = float(ayar("viskozite_orani"))
    for ad in yamalar:
        tip = (mesh_turleri or {}).get(ad, "")
        if tip in ("cyclic", "cyclicAMI") or ad.startswith("periodic"):
            b = fm.BoundaryCondition(ad, "cyclic", tip or "cyclic")
        elif ad == "inlet":
            b = fm.BoundaryCondition(ad, "mass-flow-inlet", tip or "patch", mass_flow=mdot_sek, temperature=T3,
                                     turb_intensity=Ti, turb_viscosity_ratio=vr)
            if mod == "reaktif":
                b.mixture_fraction = m.init.mixture_fraction
        elif ad == "outlet":
            b = fm.BoundaryCondition(ad, "pressure-outlet", tip or "patch", gauge_pressure=0.0, temperature=T3,
                                     turb_intensity=Ti, turb_viscosity_ratio=vr)
        else:
            b = fm.BoundaryCondition(ad, "wall", tip or "wall")
        m.boundaries.append(b)
    # rapor tanımları (postProcessing/<ad>/…/surfaceFieldValue.dat)
    R = fm.ReportDefinition
    m.reports = [R("rrs_mdot", operation="mass-flow-rate", quantity="phi", surfaces=["inlet", "outlet"]),
                 R("rrs_p", operation="area-weighted-average", quantity="p", surfaces=["inlet", "outlet"])]
    if mod == "reaktif":
        m.reports += [R("rrs_T_ort", operation="mass-weighted-average", quantity="T", surfaces=["outlet"]),
                      R("rrs_T_max", operation="max", quantity="T", surfaces=["outlet"])]
    return m


def ornekleme_sozlugu(p: dict, sektor: dict, defter: Defter) -> str:
    """postProcess -dict system/rrsOrnekleme: kesit düzlemleri (VTK) ve eksen yakını çizgi (raw)."""
    design, params, _ = swirler_ice_aktar()
    pp = params.coerce(p)
    st = design.stations(pp)
    D = float(pp.cfd_chamber_size)
    xs = [st.x_fe + k * D for k in (0.0, 0.5, 1.0)]
    for i, x in enumerate(xs):
        defter.ekle(f"cfd.kesit_x{i}", x, "mm", "hesap:rrs.cfd (x_fe + k·D_liner, k = 0, 0.5, 1)")
    phi = math.radians(sektor["phi0_derece"] + 0.5 * sektor["sektor_derece"])
    r = 0.1 * pp.ven_r_throat
    defter.ekle("cfd.eksen_cizgisi_r", r, "mm", "hesap:rrs.cfd (0.1·R_t, sektör ortasında)")
    y, z = r * math.cos(phi) * 1e-3, r * math.sin(phi) * 1e-3
    x0, x1 = st.x_front * 1e-3, st.x_out * 1e-3
    duz = "\n".join(
        f"""        kesit{i} {{ type cuttingPlane; planeType pointAndNormal;
            pointAndNormalDict {{ point ({x * 1e-3:.9g} 0 0); normal (1 0 0); }} interpolate false; }}"""
        for i, x in enumerate(xs))
    return f"""FoamFile {{ version 2.0; format ascii; class dictionary; object rrsOrnekleme; }}
functions
{{
    rrsKesit
    {{
        type surfaces; libs (sampling); writeControl writeTime;
        surfaceFormat vtk; formatOptions {{ vtk {{ legacy true; format ascii; }} }};
        fields (U p);
        surfaces
        {{
{duz}
        }}
    }}
    rrsEksen
    {{
        type sets; libs (sampling); writeControl writeTime; setFormat raw; interpolationScheme cellPoint;
        fields (U);
        sets {{ eksen {{ type uniform; axis x; start ({x0:.9g} {y:.9g} {z:.9g}); end ({x1:.9g} {y:.9g} {z:.9g}); nPoints 400; }} }}
    }}
}}
"""


def vaka_kur(p: dict, ist: dict, ag_vakasi, cikti_dizini, sektor: dict, mod: str = "soguk",
             fgm_tablosu=None) -> dict:
    """Ağ vakasını (polyMesh) kopyalar, modeli kurar, vakayı yazar.

    fgm_tablosu: reaktif modda FoamStudio'nun ürettiği tablo klasörü (içinde ``table.npz`` ve
    ``tableMetadata.json`` vb.) ya da doğrudan ``table.npz`` dosyası; dosyalar vaka/constant'a kopyalanır.
    """
    from . import isterler as ist_mod

    d = ist_mod.dogrula(ist, "reaktif" if mod == "reaktif" else "cfd")
    if not d["gecerli"]:
        return {"durum": "eksik_ister", **d}
    fm, cw = foamstudio_ice_aktar()
    from foamstudio.core import polymesh
    vaka = Path(cikti_dizini)
    if vaka.exists():
        shutil.rmtree(vaka)
    vaka.mkdir(parents=True)
    df = Defter(f"cfd_{mod}")
    yamalar: dict = {}
    mesh_turleri: dict = {}
    info = None
    if ag_vakasi and polymesh.has_mesh(Path(ag_vakasi)):
        shutil.copytree(polymesh.polymesh_dir(Path(ag_vakasi)), polymesh.polymesh_dir(vaka))
        info = polymesh.read_mesh_info(vaka)
        for pa in info.patches:
            yamalar[pa.name] = pa.type
            mesh_turleri[pa.name] = pa.type
    else:
        return {"durum": "ag_yok", "mesaj": f"polyMesh bulunamadı: {ag_vakasi}"}
    if fgm_tablosu:
        kaynak = Path(fgm_tablosu)
        dosyalar = [kaynak] if kaynak.is_file() else [f for f in kaynak.iterdir() if f.is_file()]
        if not any(f.name == "table.npz" for f in dosyalar):
            return {"durum": "fgm_tablosu_yok", "mesaj": f"table.npz bulunamadı: {kaynak}"}
        for f in dosyalar:
            shutil.copy2(f, vaka / "constant" / f.name)
    m = vaka_modeli(p, ist, yamalar, sektor["sektor_derece"], mod, df, mesh_turleri)
    w = cw.CaseWriter(m, vaka, mesh=info, version=os.environ.get("RRS_FOAM_VERSION", "v2106"),
                      windows=(os.name == "nt"))
    mesajlar = w.check()
    hatalar = [t for lv, t in mesajlar if lv == "error"]
    if hatalar:
        return {"durum": "vaka_hatasi", "hatalar": hatalar}
    w.initialize_properties_from_inlet()
    try:
        w.write_all(write_fields=True)
    except Exception as e:  # foamstudio TableError: constant/ altında FGM tablosu yok
        if type(e).__name__ == "TableError":
            return {"durum": "fgm_tablosu_yok", "vaka": str(vaka), "mesaj": str(e),
                    "yapilacak": "FGM tablosunu FoamStudio (Species > Flamelet Generated Manifold > "
                                 "Calculate FGM / PDF) ile üretip vaka/constant altına koyun, sonra cfd-kur'u "
                                 "--fgm-tablosu ile yeniden çalıştırın."}
        raise
    m.last_solver = w.solver
    m.save(vaka)
    (vaka / "system" / "rrsOrnekleme").write_text(ornekleme_sozlugu(p, sektor, df), encoding="utf-8")
    (vaka / "rrs_vaka.json").write_text(json.dumps({"mod": mod, "sektor": sektor, "cozucu": w.solver,
                                                    "sikistirilamaz": w.incompressible}, indent=1), encoding="utf-8")
    df.kaydet(vaka / "defter.json")
    return {"durum": "tamam", "vaka": str(vaka), "cozucu": w.solver,
            "uyarilar": [t for lv, t in mesajlar if lv != "error"]}


# ----------------------------------------------------------------------------------------- çalıştırma
def _kurulum():
    fm, _cw = foamstudio_ice_aktar()
    from foamstudio.core import foamenv
    kokler = [os.environ.get(k, "") for k in ("RRS_FOAM_ROOT", "MTAGWB_FOAM_ROOT", "FOAMSTUDIO_FOAM_ROOT")]
    kokler += [str(BILESENLER / "oscar" / "openfoam"), str(BILESENLER / "oscar" / "runtime" / "windows")]
    for k in kokler:
        if not k:
            continue
        try:
            return foamenv.FoamInstallation.detect(k)
        except (FileNotFoundError, OSError):
            continue
    return None


def calistir(vaka, cekirdek: int = 1) -> dict:
    """Çözücüyü (ve sonunda örnekleme postProcess'ini) çalıştırır. OpenFOAM yoksa ne gerektiğini söyler."""
    vaka = Path(vaka)
    bilgi = json.loads((vaka / "rrs_vaka.json").read_text(encoding="utf-8"))
    cozucu = bilgi["cozucu"]
    adimlar = [(cozucu, []), ("postProcess", ["-dict", "system/rrsOrnekleme", "-latestTime"])]
    inst = _kurulum()
    komutlar = []
    for app, args in adimlar:
        if inst is not None:
            prog, pargs = inst.command(app, args + ["-case", str(vaka)])
            komutlar.append(([prog, *pargs], inst.environment() if hasattr(inst, "environment") else None, app))
        elif shutil.which(app):
            komutlar.append(([app, *args, "-case", str(vaka)], None, app))
        else:
            return {"durum": "openfoam_yok", "mesaj": f"{app} bulunamadı. OSCAR çalışma zamanını RRS_FOAM_ROOT ile "
                                                     "verin ya da OpenFOAM ortamını (etc/bashrc) yükleyin.",
                    "komutlar": [[a] + b for a, b in adimlar]}
    for cmd, env, app in komutlar:
        with open(vaka / f"log.{app}", "w", encoding="utf-8") as fh:
            r = subprocess.run(cmd, cwd=str(vaka), stdout=fh, stderr=subprocess.STDOUT, env=env)
        if r.returncode != 0:
            return {"durum": "cozucu_hatasi", "adim": app, "kod": r.returncode, "gunluk": str(vaka / f"log.{app}")}
    return {"durum": "tamam", "vaka": str(vaka)}
