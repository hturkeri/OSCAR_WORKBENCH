"""Markdown tasarım raporu."""
from __future__ import annotations


def _f(x, n=4):
    if x is None:
        return "-"
    if isinstance(x, bool):
        return "✓" if x else "✗"
    if isinstance(x, (int,)):
        return str(x)
    if isinstance(x, float):
        if abs(x) >= 1e5 or (abs(x) < 1e-3 and x != 0):
            return f"{x:.3e}"
        return f"{x:.{n}g}"
    return str(x)


def _table(head, rows):
    s = "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
    for row in rows:
        s += "| " + " | ".join(_f(c) for c in row) + " |\n"
    return s


def markdown(d: dict) -> str:
    op, geo, sp, hl, wall, mech, g = (d["tasarim_noktasi"], d["boyutlar"], d["hava_dagilimi"], d["delikler"],
                                      d["duvar"], d["mekanik"], d["geometri"])
    s = [f"# {d['proje']} — yanma odası ön tasarım raporu\n",
         "_1D korelasyon tabanlı ön tasarım (Lefebvre & Ballal yöntemi). Değerler CFD/FEA ve test ile doğrulanmalıdır. "
         "Malzeme verileri ve 'doğrulanmalı' işaretli korelasyon sabitleri yaklaşıktır._\n"]
    oz = d["ozet"]
    s.append("## Özet\n")
    s.append(f"- Kontroller: {oz['kontrol_sayisi']} adet, **{len(oz['basarisiz'])} başarısız**, {len(oz['uyarilar'])} uyarı\n")
    for n in oz["basarisiz"]:
        s.append(f"  - ✗ {n}\n")
    for n in oz["uyarilar"]:
        s.append(f"  - ⚠ {n}\n")
    s.append("\n## Tasarım noktası\n")
    s.append(_table(["ṁ hava kg/s", "P3 kPa", "T3 K", "T4 K", "FAR", "φ toplam", "ṁ yakıt kg/s"],
                    [[op["m_air"], op["P3"] / 1e3, op["T3"], op["T4"], op["FAR"], op["phi_overall"], op["m_fuel"]]]))
    s.append("\n## Hava dağılımı (toplam havanın kesri)\n")
    s.append(_table(["Kubbe/swirler", "Birincil jet", "İkincil", "Seyreltme", "Soğutma", "φ_pz", "φ_sz (küm.)"],
                    [[sp["f_dome_swirler"], sp["f_primary_jets"], sp["f_sz"], sp["f_dz"], sp["f_cool"], sp["phi_pz"],
                      sp["phi_sz_cum"]]]))
    s.append("\n## Ana boyutlar\n")
    s.append(_table(["Büyüklük", "Değer"], [
        ["A_ref (m²) / yöneten", f"{geo['A_ref']:.4f} / {geo['A_ref_yoneten']}"],
        ["A_ref aero / kimyasal (m²)", f"{geo['A_ref_aero']:.4f} / {geo['A_ref_chem']:.4f}"],
        ["r_ortalama (m)", geo["r_mean"]], ["D_ref (m)", geo["D_ref"]],
        ["Kasa r dış / iç (m)", f"{geo['r_casing_outer']:.4f} / {geo['r_casing_inner']:.4f}"],
        ["Liner r dış / iç (m)", f"{geo['r_liner_outer']:.4f} / {geo['r_liner_inner']:.4f}"],
        ["Liner yüksekliği H (m)", geo["H_liner"]], ["Liner uzunluğu L (m)", geo["L_liner"]],
        ["L_pz / L_sz / L_dz (m)", f"{geo['L_pz']:.4f} / {geo['L_sz']:.4f} / {geo['L_dz']:.4f}"],
        ["U_ref (m/s)", geo["U_ref"]], ["ΔP3-4/P3, ΔP_L/P3", f"{geo['dP34_P3']:.4f}, {geo['dPL_P3']:.4f}"],
        ["ΔP_L/q_ref, PLF", f"{geo['dPL_qref']:.2f}, {geo['PLF']:.1f}"],
        ["θ (min)", f"{geo['theta']:.3e} ({geo['theta_min']:.2e})"], ["Pattern factor", geo["pattern_factor"]],
        ["Toplam eksenel uzunluk (m)", g["toplam_eksenel_uzunluk"]], ["Enjektör sayısı", hl["n_enjektor"]],
    ]))
    s.append("\n![kesit](kesit.svg)\n")
    s.append("\n## Delik sıraları\n")
    rows = []
    for row in hl["sira"]:
        for side, w in row["duvarlar"].items():
            rows.append([row["ad"], side, row["x"] * 1e3, w["n"], w["d"] * 1e3, w["Cd"], row["J"], w["Y_max_over_halfH"],
                         w["m"]])
    s.append(_table(["Sıra", "Duvar", "x mm", "adet", "d mm", "Cd", "J", "Y/(H/2)", "ṁ kg/s"], rows))
    sw = hl["swirler"]
    s.append(f"\nSwirler: D_dış={sw['D_dis']*1e3:.1f} mm, D_göbek={sw['D_gobek']*1e3:.1f} mm, kanat açısı "
             f"{sw['kanat_acisi_deg']}°, swirl sayısı {sw['swirl_sayisi']:.2f}, ṁ/enjektör {sw['m_her_biri']:.3f} kg/s\n")
    ys = hl["yariklar"]["dis"]
    if d["ister"]["design_options"].get("cooling_type") == "effusion":
        s.append(f"\nSoğutma: efüzyon (tam kaplama), toplam hava oranı {sp['f_cool']:.3f}; liner boyunca düzgün dağılım "
                 f"(model: terleme benzetimi, kalibrasyon parametreleri effusion_Fb / effusion_eta_hole / effusion_h_aug)\n")
    else:
        s.append(f"\nFilm yarıkları: duvar başına {ys['n']} adet, aralık {hl['slot_pitch']*1e3:.1f} mm, yarık yüksekliği "
                 f"{ys['s']*1e3:.2f} mm, üfleme oranı aralığı {wall['blowing_aralik'][0]:.2f}-{wall['blowing_aralik'][1]:.2f}\n")
    s.append("\n## Duvar sıcaklıkları\n")
    s.append(_table(["Duvar", "T_w1 max K", "konum x mm", "ΔT duvar max K"],
                    [[k, wall[k]["T_w1_max"], wall[k]["x_T_max"] * 1e3, wall[k]["dT_duvar_max"]] for k in ("dis", "ic")]))
    s.append("\n## Mekanik\n")
    lo = mech["liner"]
    s.append(_table(["Duvar", "σ_çember MPa", "σ_ısıl MPa", "σ_y sıcak MPa", "Sürünme ömrü h", "LCF çevrim", "Burkulma SF"],
                    [[k, lo[k]["sigma_cember"] / 1e6, lo[k]["sigma_isil"] / 1e6, lo[k]["sigma_y_sicak"] / 1e6,
                      lo[k]["surunme"]["t_r_h"], lo[k]["lcf_N"], lo[k].get("burkulma_SF")] for k in ("dis", "ic")]))
    ka = mech["kasa"]
    s.append(f"\nDış kasa ({ka['malzeme']}): t={ka['dis_kasa']['t']*1e3:.2f} mm (gerekli {ka['dis_kasa']['t_gerekli']*1e3:.2f}), "
             f"patlama/P3={ka['dis_kasa']['patlama_orani']:.2f}. İç kasa burkulma SF={ka['ic_kasa']['SF']:.2f}.\n")
    ti = mech["titresim"]
    s.append(f"\nEn düşük kabuk modları (Hz): " + ", ".join(f"{m['duvar']} m{m['m']}n{m['n']}={m['f']:.0f}" for m in ti["kabuk_modlari"][:5]))
    s.append(f"\n\nAkustik modlar (Hz): " + ", ".join(f"{a['tip']}={a['f']:.0f}" for a in ti["akustik_modlar"]))
    s.append(f"\n\nKütle tahmini: {mech['kutle']['toplam_kg']:.1f} kg (liner {mech['kutle']['liner_kg']:.1f}, kasa {mech['kutle']['kasa_kg']:.1f})\n")
    s.append("\n## Çalışma noktaları (emisyon, verim, stabilite)\n")
    s.append(_table(["Nokta", "P3 kPa", "T3 K", "FAR", "φ_pz", "T_pz K", "EI_NOx (Lef.)", "EI_NOx (P3T3)", "EI_CO", "EI_UHC",
                     "η", "FAR_LBO", "LBO payı"],
                    [[p["ad"], p["P3"] / 1e3, p["T3"], p["FAR"], p["phi_pz"], p["T_pz"], p["EI_NOx_lefebvre"],
                      p["EI_NOx_P3T3"], p["EI_CO"], p["EI_UHC"], p["verim"], p["FAR_LBO"], p["LBO_payi"]] for p in d["performans"]]))
    if d.get("LTO"):
        s.append(f"\nICAO LTO NOx Dp: {d['LTO']['Dp_NOx_g_lefebvre']:.0f} g (Lefebvre), {d['LTO']['Dp_NOx_g_P3T3']:.0f} g (P3-T3)\n")
    s.append("\n## Tüm kontroller\n")
    s.append(_table(["Kategori", "Kontrol", "Değer", "Limit", "Birim", "Durum", "Not"],
                    [[c["kategori"], c["ad"], c["deger"], c["limit"], c["birim"], "✓" if c["gecti"] else ("✗" if c["onem"] == "hata" else "⚠"),
                      c["not"]] for c in d["kontroller"]]))
    s.append("\n## Günlük\n")
    for l in d["gunluk"]:
        s.append(f"- {l}\n")
    s.append("\n## Sonraki adımlar (araç zinciri)\n- `mitcad_plan.json` → MitCad'de akış sektörü ve donanım modeli\n"
             "- `polymesher_plan.json` → polyMesher ağ\n- `oscar_plan.json` → OSCAR/MiHAD CFD sektör çözümü\n"
             "- CFD sonucu `cfd_results.json` → `python -m combustor compare-cfd`\n")
    return "".join(s)
