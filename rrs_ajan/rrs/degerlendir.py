"""CFD sonuçlarının değerlendirilmesi: basınç düşümü, etkin alan / C_d, swirl sayısı, CRZ, çıkış sıcaklığı.

Girdiler OpenFOAM çıktılarıdır (postProcessing/...): rapor işlevleri (surfaceFieldValue.dat), kesit düzlemleri
(legacy ASCII VTK) ve eksen yakını çizgi (raw). Her metrik deftere `cfd:<dosya>` kaynağıyla yazılır.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import kurallar as kr
from .kaynak import Defter
from .yollar import swirler_ice_aktar


def _zaman_dizinleri(d: Path) -> list[Path]:
    out = []
    for c in d.iterdir() if d.is_dir() else []:
        try:
            out.append((float(c.name), c))
        except ValueError:
            pass
    return [c for _, c in sorted(out)]


def dat_oku(yol: Path) -> np.ndarray:
    satirlar = []
    for l in yol.read_text(encoding="utf-8", errors="replace").splitlines():
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        try:
            satirlar.append([float(t) for t in l.replace("(", " ").replace(")", " ").split()])
        except ValueError:
            continue
    n = min((len(s) for s in satirlar), default=0)
    return np.array([s[:n] for s in satirlar]) if satirlar else np.zeros((0, 0))


def rapor_degeri(vaka: Path, ad: str, son_n: int) -> tuple[float, str]:
    """postProcessing/<ad>/<t>/surfaceFieldValue.dat — son `son_n` satırın ortalaması (son sütun)."""
    kok = vaka / "postProcessing" / ad
    dosyalar = []
    for t in _zaman_dizinleri(kok):
        dosyalar += sorted(t.glob("*.dat"))
    if not dosyalar:
        raise FileNotFoundError(f"{kok} altında .dat yok")
    a = np.vstack([dat_oku(f) for f in dosyalar if dat_oku(f).size])
    sec = a[-max(1, son_n):, -1]
    return float(sec.mean()), str(dosyalar[-1].relative_to(vaka))


def vtk_oku(yol: Path) -> dict:
    """Legacy ASCII VTK POLYDATA: noktalar, çokgenler, POINT_DATA/CELL_DATA alanları."""
    tok = yol.read_text(encoding="utf-8", errors="replace").split()
    i = 0
    pts = None
    polys: list[list[int]] = []
    alanlar: dict = {}
    konum = None
    n_konum = 0
    while i < len(tok):
        t = tok[i].upper()
        if t == "POINTS":
            n = int(tok[i + 1])
            pts = np.array(tok[i + 3:i + 3 + 3 * n], dtype=float).reshape(n, 3)
            i += 3 + 3 * n
        elif t == "POLYGONS":
            n, toplam = int(tok[i + 1]), int(tok[i + 2])
            j = i + 3
            for _ in range(n):
                k = int(tok[j])
                polys.append([int(x) for x in tok[j + 1:j + 1 + k]])
                j += 1 + k
            i = j
        elif t in ("POINT_DATA", "CELL_DATA"):
            konum, n_konum = t, int(tok[i + 1])
            i += 2
        elif t == "FIELD":
            nf = int(tok[i + 2])
            i += 3
            for _ in range(nf):
                ad, nc, nt = tok[i], int(tok[i + 1]), int(tok[i + 2])
                alanlar[(konum, ad)] = np.array(tok[i + 4:i + 4 + nc * nt], dtype=float).reshape(nt, nc)
                i += 4 + nc * nt
        elif t in ("SCALARS", "VECTORS"):
            ad = tok[i + 1]
            nc = 3 if t == "VECTORS" else 1
            j = i + 3
            if t == "SCALARS" and j < len(tok) and tok[j].isdigit():
                nc = int(tok[j])
                j += 1
            if tok[j].upper() == "LOOKUP_TABLE":
                j += 2
            alanlar[(konum, ad)] = np.array(tok[j:j + nc * n_konum], dtype=float).reshape(n_konum, nc)
            i = j + nc * n_konum
        else:
            i += 1
    return {"noktalar": pts, "cokgenler": polys, "alanlar": alanlar}


def _yuz_alanlari(pts, polys):
    alan, merkez = [], []
    for pl in polys:
        q = pts[pl]
        c = q.mean(axis=0)
        a = 0.0
        for k in range(len(pl)):
            a += 0.5 * np.linalg.norm(np.cross(q[k] - c, q[(k + 1) % len(pl)] - c))
        alan.append(a)
        merkez.append(c)
    return np.array(alan), np.array(merkez)


def swirl_sayisi(vtk: dict, R: float) -> dict:
    """S = ∫ u_x u_θ r dA / (R ∫ u_x² dA) (yoğunluk düzlemde sabit kabul), yüz değerleri ile."""
    pts, polys = vtk["noktalar"], vtk["cokgenler"]
    A, C = _yuz_alanlari(pts, polys)
    U = vtk["alanlar"].get(("CELL_DATA", "U"))
    if U is None:
        Up = vtk["alanlar"][("POINT_DATA", "U")]
        U = np.array([Up[pl].mean(axis=0) for pl in polys])
    y, z = C[:, 1], C[:, 2]
    r = np.hypot(y, z)
    ut = np.where(r > 0, (-z * U[:, 1] + y * U[:, 2]) / np.maximum(r, 1e-30), 0.0)
    ux = U[:, 0]
    Gt = float(np.sum(ux * ut * r * A))
    Gx = float(np.sum(ux * ux * A))
    return {"S": Gt / (R * Gx) if Gx > 0 else float("nan"), "alan": float(A.sum()),
            "ux_ort": float(np.sum(ux * A) / A.sum()), "geri_akis_alan_orani": float(A[ux < 0].sum() / A.sum())}


def crz(raw: Path, x_baslangic: float) -> dict:
    """Eksen yakını çizgide u_x < 0 bölgesi (x_baslangic'ten sonra): başlangıç, bitiş, uzunluk [m]."""
    a = dat_oku(raw)
    x, ux = a[:, 0], a[:, 1]
    m = (ux < 0) & (x >= x_baslangic)
    if not m.any():
        return {"var": 0, "x_bas": float("nan"), "x_son": float("nan"), "uzunluk": 0.0}
    xs = x[m]
    return {"var": 1, "x_bas": float(xs.min()), "x_son": float(xs.max()), "uzunluk": float(xs.max() - xs.min())}


def degerlendir(vaka, p: dict, ist: dict, cikti=None) -> dict:
    vaka = Path(vaka)
    bilgi = json.loads((vaka / "rrs_vaka.json").read_text(encoding="utf-8"))
    sektor = bilgi["sektor"]
    df = Defter(f"degerlendirme_{bilgi['mod']}")
    design, params, _ = swirler_ice_aktar()
    pp = params.coerce(p)
    v = design.compute(pp).values
    st = design.stations(pp)
    son_n = int(kr.ayar("ortalama_iterasyon", df))
    rho = float(v["rho"])
    olc = {}
    k = 360.0 / sektor["sektor_derece"]
    m_in, f1 = rapor_degeri(vaka, "rrs_mdot__inlet", son_n)
    m_out, _ = rapor_degeri(vaka, "rrs_mdot__outlet", son_n)
    p_in, f2 = rapor_degeri(vaka, "rrs_p__inlet", son_n)
    p_out, _ = rapor_degeri(vaka, "rrs_p__outlet", son_n)
    if bilgi.get("sikistirilamaz"):
        if bilgi["mod"] != "reaktif":
            m_in, m_out = m_in * rho, m_out * rho      # phi [m³/s] → kg/s
        p_in, p_out = p_in * rho, p_out * rho          # kinematik → Pa
    mdot = abs(m_in) * k
    dP = p_in - p_out
    P3 = float(ist["P3_kPa"]) * 1e3
    olc["cfd_mdot_gs"] = (mdot * 1e3, "g/s", f1)
    olc["cfd_kutle_dengesizligi"] = (100.0 * abs(m_in + m_out) / max(abs(m_in), 1e-30), "%", f1)
    olc["cfd_dP_Pa"] = (dP, "Pa", f2)
    olc["cfd_dP_P3_yuzde"] = (100.0 * dP / P3, "%", f2)
    A = float(v["A_p"]) + float(v["A_s"])
    if dP > 0:
        olc["cfd_Cd_etkin"] = (mdot / (A * 1e-6 * math.sqrt(2.0 * rho * dP)), "", f2)
    for ad, nm in (("rrs_T_ort", "cfd_T_cikis_ort"), ("rrs_T_max", "cfd_T_cikis_max")):
        try:
            val, f = rapor_degeri(vaka, ad, son_n)
            olc[nm] = (val, "K", f)
        except FileNotFoundError:
            pass
    if "cfd_T_cikis_ort" in olc and "cfd_T_cikis_max" in olc:
        T3 = float(ist["T3_K"])
        Tm, Tx = olc["cfd_T_cikis_ort"][0], olc["cfd_T_cikis_max"][0]
        olc["cfd_desen_faktoru"] = ((Tx - Tm) / (Tm - T3) if Tm > T3 else float("nan"), "", "türetilmiş")
    # kesitler ve eksen
    kok = vaka / "postProcessing" / "rrsKesit"
    zt = _zaman_dizinleri(kok)
    if zt:
        for i in range(3):
            f = sorted(zt[-1].glob(f"*kesit{i}*.vtk"))
            if f:
                s = swirl_sayisi(vtk_oku(f[0]), float(pp.cup_r) * 1e-3)
                rel = str(f[0].relative_to(vaka))
                olc[f"cfd_S_kesit{i}"] = (s["S"], "", rel)
                olc[f"cfd_geri_akis_orani_kesit{i}"] = (s["geri_akis_alan_orani"], "", rel)
    ek = vaka / "postProcessing" / "rrsEksen"
    ze = _zaman_dizinleri(ek)
    if ze:
        f = sorted(ze[-1].glob("eksen*"))
        if f:
            c = crz(f[0], st.x_fe * 1e-3)
            rel = str(f[0].relative_to(vaka))
            olc["cfd_crz_var"] = (c["var"], "", rel)
            olc["cfd_crz_uzunluk_mm"] = (c["uzunluk"] * 1e3, "mm", rel)
            olc["cfd_crz_uzunluk_D"] = (c["uzunluk"] * 1e3 / float(pp.cfd_chamber_size), "", rel)
    for ad, (val, birim, dosya) in olc.items():
        df.ekle(ad, val, birim, f"cfd:{vaka.name}/{dosya}")
    # isterler ve kabul kuralları
    kont = []
    dpmax = float(ist["dP_P3_max_yuzde"])
    kont.append({"ad": "dP/P3 ≤ ister", "deger": olc["cfd_dP_P3_yuzde"][0], "sinir": dpmax,
                 "ok": olc["cfd_dP_P3_yuzde"][0] <= dpmax})
    if "S_min" in ist and "cfd_S_kesit0" in olc:
        s0 = olc["cfd_S_kesit0"][0]
        kont.append({"ad": "S (swirl cup çıkışı) aralıkta", "deger": s0, "sinir": [ist["S_min"], ist["S_max"]],
                     "ok": ist["S_min"] <= abs(s0) <= ist["S_max"]})
    kural = kr.denetle({}, {}, None, kategoriler=("cfd",),
                       ek_olculer={"kutle_dengesizligi": olc["cfd_kutle_dengesizligi"][0]})
    kr.deftere_yaz(df, kural)
    sonuc = {"durum": "tamam", "mod": bilgi["mod"], "metrikler": {k: v[0] for k, v in olc.items()},
             "isterler": kont, "kurallar": kr.ozet(kural)}
    hedef = Path(cikti) if cikti else vaka / "degerlendirme"
    hedef.mkdir(parents=True, exist_ok=True)
    df.kaydet(hedef / "defter.json")
    (hedef / "sonuc.json").write_text(json.dumps(sonuc, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    sonuc["dosyalar"] = {"defter": str(hedef / "defter.json"), "sonuc": str(hedef / "sonuc.json")}
    return sonuc


def kalibre(p: dict, cfd_sonuc: dict, kaynak_vaka: str) -> tuple[dict, dict]:
    """CFD etkin C_d'sini iki kademeye uygular (aynı oran varsayımı). Döner (yeni parametreler, kayıt)."""
    cd = cfd_sonuc["metrikler"].get("cfd_Cd_etkin")
    if cd is None or not math.isfinite(cd):
        raise ValueError("CFD sonucunda cfd_Cd_etkin yok")
    q = dict(p)
    eski = (q.get("prim_cd"), q.get("sec_cd"))
    q["prim_cd"] = q["sec_cd"] = round(float(cd), 4)
    return q, {"prim_cd": [eski[0], q["prim_cd"]], "sec_cd": [eski[1], q["sec_cd"]],
               "kaynak": f"kalibrasyon:{kaynak_vaka}",
               "varsayim": "iki kademenin C_d'si eşit ölçeklenir (kademe debileri ayrı ölçülmedi)"}
