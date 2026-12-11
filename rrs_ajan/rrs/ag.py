"""polyMesher ile tek sektör hacim ağı: cfg üretimi (adlı STEP yüzleri → yama `label`), çalıştırma, günlük denetimi.

Bütün boyutlar kurallardan (AG-*) ve ön tasarım çıktılarından hesaplanır; deftere kaynağıyla yazılır.
"""
from __future__ import annotations

import importlib.util
import json
import math
import subprocess
from pathlib import Path

from . import kurallar as kr
from .kaynak import Defter
from .yollar import DEPO, polymesher, swirler_ice_aktar

DUVARLAR = ("wall_swirler", "wall_nozzle", "wall_plenum", "wall_chamber")
TUR = {"inlet": "inlet", "outlet": "outlet", "periodic_1": "patch", "periodic_2": "patch"}


def _mesher_cfg():
    """workbench/engines/mesher_cfg.py (Qt'siz) dosya yolundan yüklenir (workbench paket __init__'i atlanır)."""
    yol = DEPO / "workbench" / "engines" / "mesher_cfg.py"
    spec = importlib.util.spec_from_file_location("_rrs_mesher_cfg", yol)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ilk_katman_yuksekligi(U: float, L: float, rho: float, mu: float, yplus: float) -> dict:
    """Düz levha türbülanslı sınır tabaka: Cf = 0.026 Re_x^(−1/7) (White, Fluid Mechanics), u_τ = U √(Cf/2),
    y = y+ ν / u_τ. U [m/s], L [m] → y [m]."""
    Re = rho * U * L / mu
    Cf = 0.026 * Re ** (-1.0 / 7.0)
    u_tau = U * math.sqrt(0.5 * Cf)
    return {"Re_x": Re, "Cf": Cf, "u_tau": u_tau, "y1_m": yplus * (mu / rho) / u_tau}


def cfg_olustur(p: dict, step_adi: str, yamalar: dict, sektor: dict, defter: Defter, cikti: str = "openfoam_vaka",
                cekirdek: str = "gmsh", is_parcacigi: int = 0) -> list[str]:
    design, params, _ = swirler_ice_aktar()
    pp = params.coerce(p)
    rep = design.compute(pp)
    v = rep.values

    def ayar(o):
        return kr.ayar(o, defter)

    gap = float(v["gap_min"])
    min_size = gap / ayar("gecit_hucre_sayisi")
    max_size = float(pp.cfd_chamber_size) / ayar("oda_hucre_sayisi")
    defter.ekle("ag.minSize", min_size, "mm", "hesap:rrs.ag (gap_min / AG-01)", girdiler=["cikti.gap_min"])
    defter.ekle("ag.maxSize", max_size, "mm", "hesap:rrs.ag (D_liner / AG-02)")
    sg = design.stage(pp, "secondary")
    L = (sg.r_out - sg.r_in) * 1e-3
    ik = ilk_katman_yuksekligi(float(v["Uj"]), L, float(v["rho"]), design.sutherland_mu(pp.op_t3), ayar("yplus_hedef"))
    h1 = ik["y1_m"] * 1e3
    defter.ekle("ag.ilk_katman", h1, "mm", "hesap:rrs.ag.ilk_katman_yuksekligi (White Cf=0.026Re^-1/7)",
                f"U=Uj, L=sekonder kanat boyu, Re_x={ik['Re_x']:.4g}", ["cikti.Uj", "cikti.rho"])
    n_kat = int(ayar("katman_sayisi"))
    g_kat = float(ayar("katman_buyume"))
    satir = [f"geometry {step_adi}", "scale 0.001", f"minSize {min_size:.6g}", f"maxSize {max_size:.6g}",
             f"growthRate {ayar('buyume_orani'):g}"]
    for ad in yamalar:
        satir.append(f"patch {ad} type {TUR.get(ad, 'wall')} label {ad}")
    if "periodic_1" in yamalar and "periodic_2" in yamalar:
        satir.append(f"periodic periodic_1 periodic_2 rotational 0 0 0 1 0 0 {sektor['sektor_derece']:.12g}")
    duvar = [d for d in DUVARLAR if d in yamalar]
    if duvar and n_kat > 0:
        satir.append(f"layers n {n_kat} growth {g_kat:g} firstHeight {h1:.6g} patches {' '.join(duvar)}")
    if cekirdek != "gmsh":
        satir.append(f"mesher {cekirdek}")
    if is_parcacigi:
        satir.append(f"threads {int(is_parcacigi)}")
    satir.append(f"output openfoam {cikti}")
    return satir


def ag_olustur(p: dict, cad_dizini, cikti_dizini, cekirdek: str = "gmsh", calistir: bool = True) -> dict:
    cad = Path(cad_dizini)
    cd = Path(cikti_dizini)
    cd.mkdir(parents=True, exist_ok=True)
    df = Defter("ag")
    step = cad / "cfd_akis.step"
    yamalar = json.loads((cad / "yamalar.json").read_text(encoding="utf-8")) if (cad / "yamalar.json").is_file() else {}
    meta = json.loads((cad / "mitcad_meta.json").read_text(encoding="utf-8"))
    if not yamalar:
        return {"durum": "yama_yok", "mesaj": "önce `rrs ciz` adlı STEP üretmeli (cad/yamalar.json yok)"}
    satir = cfg_olustur(p, str(step.resolve()), yamalar, meta["sektor"], df,
                        cekirdek=cekirdek)
    cfg = cd / "ag.cfg"
    cfg.write_text("\n".join(satir) + "\n", encoding="utf-8")
    df.kaydet(cd / "defter.json")
    sonuc = {"durum": "cfg_yazildi", "cfg": str(cfg)}
    pm = polymesher()
    if not calistir:
        return sonuc
    if not pm:
        sonuc.update(durum="polymesher_yok", mesaj="polyMesher bulunamadı (RRS_POLYMESHER ortam değişkeni)")
        return sonuc
    r = subprocess.run([pm, str(cfg)], cwd=str(cd), capture_output=True, text=True)
    (cd / "polyMesher.log").write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
    return gunluk_degerlendir(cd / "polyMesher.log", df, cd, r.returncode)


def gunluk_degerlendir(gunluk, defter: Defter, cd: Path, kod: int = 0) -> dict:
    mc = _mesher_cfg()
    g = mc.parse_mesher_log(Path(gunluk).read_text(encoding="utf-8", errors="replace").splitlines())
    s = g["summary"]
    for k in ("cells", "nonOrthoMax", "skewnessMax"):
        if k in s:
            defter.ekle(f"ag.{k}", s[k], "° " if k == "nonOrthoMax" else "", f"ag:{Path(gunluk).name}")
    kural = kr.denetle({}, {}, None, kategoriler=("ag",), ek_olculer={"non_orthogonality_max": s.get("nonOrthoMax")})
    kr.deftere_yaz(defter, kural)
    defter.kaydet(cd / "defter.json")
    vaka = cd / "openfoam_vaka"
    durum = "tamam" if g["verdict"] in ("valid", "valid_limits_exceeded") and kod == 0 else "ag_hatasi"
    return {"durum": durum, "karar": g["verdict"], "sonuc_satiri": g["result"], "ozet": s,
            "kurallar": kr.ozet(kural), "vaka": str(vaka) if (vaka / "constant" / "polyMesh").is_dir() else None,
            "hatalar": g["errors"]}
