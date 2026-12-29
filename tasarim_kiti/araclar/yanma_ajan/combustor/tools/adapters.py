"""Analiz aracı adaptörleri: MitCad (CAD), polyMesher (ağ), OSCAR / MiHAD CFD (çözüm).

Bu araçlar kullanıcının bilgisayarında MCP sunucuları olarak çalışır (mitcad, polymesher, workbench).
Python tarafı araçları doğrudan çağırmaz; araçların MCP çağrılarına doğrudan verilebilecek
"plan" JSON dosyaları üretir. Ajanlar (.claude/agents) bu planları ilgili skill'lerle uygular.

Neden böyle: araçlar GUI/MCP tabanlı ve kendi doğrulamalarını yapıyor; 1D kod araçtan bağımsız
test edilebilir kalıyor. İleride bir aracın Python/CLI API'si olursa bu modüle `run_*` eklenir.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

MM = 1000.0


def fluid_sector_profile(g: dict) -> list:
    """Liner içi akış alanının meridyen profili (kapalı çokgen, mm). Sektör CFD modeli için:
    kubbe yüzünden (x=0) liner çıkışına kadar, dış ve iç liner arası."""
    outer = [p for p in g["liner_dis"] if p[0] >= 0]
    inner = [p for p in g["liner_ic"] if p[0] >= 0]
    r_o0 = outer[0][1] if outer[0][0] == 0 else g["liner_dis"][0][1]
    r_i0 = inner[0][1] if inner[0][0] == 0 else g["liner_ic"][0][1]
    poly = [(0.0, r_i0), (0.0, r_o0)] + [p for p in outer if p[0] > 0] + list(reversed([p for p in inner if p[0] > 0]))
    return [[round(x * MM, 4), round(r * MM, 4)] for x, r in poly]


def mitcad_plan(g: dict, design_name: str) -> dict:
    """MitCad'de kurulacak parametrik model planı (feature sırası + adlandırılmış yüzler).

    Eksen: MitCad X = motor ekseni (x), Y = yarıçap (r). Uzunluk mm.
    """
    sector = g["sektor_acisi_deg"]
    holes = []
    for h in g["delikler"]:
        holes.append({"ad": f"{h['sira']}_{h['duvar']}", "x_mm": round(h["x"] * MM, 3), "r_mm": round(h["r"] * MM, 3),
                      "d_mm": round(h["d"] * MM, 3), "adet_360": h["n"],
                      "sektordeki_adet": max(1, round(h["n"] * sector / 360.0)),
                      "faz_deg": h["faz_deg"]})
    params = {
        "r_ortalama_mm": g["r_ortalama"] * MM, "H_liner_mm": g["H_liner"] * MM, "L_liner_mm": g["L_liner"] * MM,
        "liner_t_mm": g["liner_kalinligi"] * MM, "sektor_deg": sector,
        "swirler_D_mm": g["enjektorler"]["swirler_D_dis"] * MM,
        "swirler_Dh_mm": g["enjektorler"]["swirler_D_gobek"] * MM,
    }
    return {
        "arac": "MitCad (MCP: mitcad)",
        "tasarim": design_name,
        "parametreler": params,
        "modeller": {
            "donanim": {
                "aciklama": "Liner kabukları + kubbe + kasa (tam 360°, yapısal/mekanik inceleme ve çizim için)",
                "adimlar": [
                    {"feature": "sketch", "duzlem": "XY", "cizim": "liner_dis ve liner_ic çoklu çizgileri (mm), kalınlık liner_t_mm içe doğru ofset",
                     "veri": {"liner_dis": [[x * MM, r * MM] for x, r in g["liner_dis"]],
                              "liner_ic": [[x * MM, r * MM] for x, r in g["liner_ic"]],
                              "kubbe": [[x * MM, r * MM] for x, r in g["kubbe"]],
                              "kasa_dis": [[x * MM, r * MM] for x, r in g["kasa_dis"]],
                              "kasa_ic": [[x * MM, r * MM] for x, r in g["kasa_ic"]]}},
                    {"feature": "revolve", "eksen": "x (X ekseni)", "extent": {"type": "full"}, "operation": "new_body"},
                    {"feature": "delikler", "aciklama": "Her sıra için radyal silindir kesimi + dairesel desen (adet_360)",
                     "veri": holes},
                ],
            },
            "akis_alani_sektor": {
                "aciklama": "CFD için tek enjektör sektörü: liner içi akış hacmi; delikler giriş yüzü olarak",
                "adimlar": [
                    {"feature": "sketch", "duzlem": "XY", "profil_mm": fluid_sector_profile(g)},
                    {"feature": "revolve", "eksen": "x", "extent": {"type": "symmetric", "angle_rad": math.radians(sector / 2)},
                     "operation": "new_body"},
                    {"feature": "delik girişleri", "aciklama": "Her delik için kısa silindir (boy ≈ 1 d) akış hacmine birleştir (join); dış uç yüzü giriş yaması",
                     "veri": holes},
                    {"feature": "swirler girişi", "aciklama": "Kubbe yüzünde swirler halkası (D_dis/D_gobek) ayrı yüz olarak böl (split face)"},
                ],
                "adlandirilmis_yuzler": named_faces(g),
            },
        },
        "disa_aktarim": {"format": "step", "dosya": f"{design_name}_akis_sektor.step",
                         "not": "STEP yüz adları polyMesher/OSCAR yama adlarına eşlenir (alt dize çakışmasın)."},
    }


def named_faces(g: dict) -> list:
    names = ["inlet_swirler", "outlet"]
    seen = set()
    for h in g["delikler"]:
        n = f"inlet_{h['sira']}_{h['duvar']}"
        if n not in seen:
            names.append(n)
            seen.add(n)
    names += ["inlet_film_dis", "inlet_film_ic", "wall_liner_dis", "wall_liner_ic", "wall_kubbe",
              "periodic_a", "periodic_b"]
    return names


def polymesher_plan(g: dict, holes: dict, design_name: str) -> dict:
    """polyMesher create_cfg argümanları (MCP: polymesher.create_cfg)."""
    d_min = min(h["d"] for h in g["delikler"])
    s_min = min(s["s"] for s in g["yariklar"])
    H = g["H_liner"]
    minSize = min(d_min / 8, s_min / 2) * MM
    maxSize = H / 18 * MM
    patches = []
    for n in named_faces(g):
        typ = "inlet" if n.startswith("inlet") else "outlet" if n == "outlet" else \
              "cyclic" if n.startswith("periodic") else "wall"
        patches.append({"name": n, "labels": [n], "type": typ})
    return {
        "arac": "polyMesher (MCP: polymesher)",
        "create_cfg": {
            "path": f"{design_name}/{design_name}.cfg",
            "geometry": f"{design_name}_akis_sektor.step",
            "patches": patches,
            "params": {"minSize": round(minSize, 3), "maxSize": round(maxSize, 3), "layers_n": 5, "layers_growth": 1.2},
            "layer_patches": ["wall_liner_dis", "wall_liner_ic", "wall_kubbe"],
            "output_openfoam": "foamCase",
        },
        "is_akisi": ["inspect_geometry (yüz adlarını doğrula)", "create_cfg", "validate_cfg",
                     "start_mesh_job mode=surface (hızlı ön kontrol)", "start_mesh_job mode=volume",
                     "wait_job döngüsü", "get_mesh_result + check_mesh_quality"],
        "not": "Birimler mm (STEP mm ise). Delik ve yarık bölgelerinde faceSize/boi ile incelt.",
    }


def oscar_plan(req: dict, op: dict, geo: dict, holes: dict, split: dict, g: dict, design_name: str) -> dict:
    """MiHAD CFD / OSCAR kurulum sınır koşulları (sektör modeli, kütle debisi girişleri)."""
    n = holes["n_enjektor"]
    bcs = {"inlet_swirler": {"tip": "kutle_debisi", "m_kg_s": op["m_air"] * split["f_dome_swirler"] / n,
                             "T_K": op["T3"], "swirl_sayisi": holes["swirler"]["swirl_sayisi"]}}
    for row in holes["sira"]:
        for s in ("dis", "ic"):
            w = row["duvarlar"][s]
            bcs[f"inlet_{row['ad']}_{s}"] = {"tip": "kutle_debisi", "m_kg_s": w["m"] / n, "T_K": op["T3"],
                                            "delik_adedi_sektor": w["n"] / n}
    for s in ("dis", "ic"):
        sl = holes["yariklar"][s]
        bcs[f"inlet_film_{s}"] = {"tip": "kutle_debisi", "m_kg_s": sl["m_yarik"] * sl["n"] / n, "T_K": op["T3"]}
    P4 = op["P3"] * (1 - geo["dP34_P3"])
    bcs["outlet"] = {"tip": "statik_basinc", "p_Pa": P4}
    bcs["periodic_a/periodic_b"] = {"tip": "dönel periyodik", "aci_deg": 360.0 / n}
    bcs["wall_*"] = {"tip": "duvar", "isil": "1D duvar sıcaklığı profili ya da adyabatik (ilk koşu)"}
    return {
        "arac": "OSCAR / MiHAD CFD (MCP: workbench; şablon fluid_flow veya fluid_flow_private)",
        "calisma_noktasi": {"P3_Pa": op["P3"], "T3_K": op["T3"], "m_air_kg_s": op["m_air"], "FAR": op["FAR"]},
        "yakit": {"m_kg_s_sektor": op["m_fuel"] / n, "enjeksiyon": "swirler merkezi; sprey/FGM tablosu (bilesenler/oscar/fgm)",
                  "SMD_m": req["design_options"]["fuel_SMD_m"]},
        "sinir_kosullari": bcs,
        "modeller": {"turbulans": "k-omega SST (öneri)", "yanma": "FGM (OSCAR fgm tablosu) ya da EDC",
                     "isinim": "P1/DO (duvar ısı yükü için)"},
        "beklenen_1D": {"T4_K": op["T4"], "pattern_factor": geo["pattern_factor"], "dP34_P3": geo["dP34_P3"]},
        "sonuc_dosyasi": "cfd_results.json (bkz. compare_cfd)",
    }


def compare_cfd(design: dict, cfd_path: str) -> dict:
    """CFD sonuçlarını 1D tahminleriyle karşılaştırır. cfd_results.json şeması:
    {"T4_mean_K":..., "T_exit_max_K":..., "dP34_P3":..., "T_wall_max_K": {"dis":..,"ic":..}, "EI_NOx":..}
    OSCAR çıktısından bu dosyayı üreten betik kullanıcıya özgü olabilir (genişletme noktası)."""
    c = json.loads(Path(cfd_path).read_text(encoding="utf-8"))
    op = design["tasarim_noktasi"]
    geo = design["boyutlar"]
    out = {}
    if "T_exit_max_K" in c and "T4_mean_K" in c:
        pf = (c["T_exit_max_K"] - c["T4_mean_K"]) / (c["T4_mean_K"] - op["T3"])
        out["pattern_factor"] = {"cfd": pf, "1D": geo["pattern_factor"]}
    if "dP34_P3" in c:
        out["dP34_P3"] = {"cfd": c["dP34_P3"], "1D": geo["dP34_P3"]}
    if "T_wall_max_K" in c:
        out["T_wall_max_K"] = {"cfd": c["T_wall_max_K"], "1D": {s: design["duvar"][s]["T_w1_max"] for s in ("dis", "ic")}}
    if "EI_NOx" in c:
        out["EI_NOx"] = {"cfd": c["EI_NOx"], "1D": design["performans"][0]["EI_NOx_lefebvre"]}
    return out
