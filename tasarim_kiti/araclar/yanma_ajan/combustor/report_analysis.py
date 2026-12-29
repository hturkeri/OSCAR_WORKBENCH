"""Mevcut geometri analiz raporu (markdown) ve kesit çizimi (SVG)."""
from __future__ import annotations

from .report import _f, _table


def markdown(d: dict) -> str:
    op, geo, sp, wall, mech = d["tasarim_noktasi"], d["boyutlar"], d["hava_dagilimi"], d["duvar"], d["mekanik"]
    s = [f"# {d['proje']} — mevcut yanma odası analizi\n",
         f"_Kaynak model: `{d['mitcad']}`. 1D korelasyon tabanlı değerlendirme; CFD/FEA/test ile doğrulanmalı._\n"]
    if d.get("varsayimlar"):
        s.append("\n**Varsayımlar (kullanıcı onayı bekliyor):**\n")
        for v in d["varsayimlar"]:
            s.append(f"- {v}\n")
    oz = d["ozet"]
    s.append(f"\n## Özet\n- Kontroller: {oz['kontrol_sayisi']}, **{len(oz['basarisiz'])} başarısız**, {len(oz['uyarilar'])} uyarı\n")
    for n in oz["basarisiz"]:
        s.append(f"  - ✗ {n}\n")
    for n in oz["uyarilar"]:
        s.append(f"  - ⚠ {n}\n")
    for n in d["notlar"]:
        s.append(f"- Not: {n}\n")
    s.append("\n## Çalışma noktası\n")
    s.append(_table(["ṁ kg/s", "P3 kPa", "T3 K", "T4 K", "FAR", "ṁ yakıt g/s"],
                    [[op["m_air"], op["P3"] / 1e3, op["T3"], op["T4"], op["FAR"], op["m_fuel"] * 1e3]]))
    s.append("\n## Geometri (MitCad'den)\n")
    s.append(_table(["Büyüklük", "Değer"], [
        ["Sektör / enjektör sayısı", f"{geo['sector_deg']:.1f}° / {geo['n_inj']}"],
        ["Liner r dış / iç (mm)", f"{geo['r_liner_outer']*1e3:.1f} / {geo['r_liner_inner']*1e3:.1f}"],
        ["Kasa r dış / iç (mm)", f"{geo['r_casing_outer']*1e3:.1f} / {geo['r_casing_inner']*1e3:.1f}"],
        ["Liner yüksekliği H / uzunluk L (mm)", f"{geo['H_liner']*1e3:.1f} / {geo['L_liner']*1e3:.1f}"],
        ["Liner kalınlığı (mm)", geo["liner_t"] * 1e3], ["A_ref / A_L (m²), k", f"{geo['A_ref']:.5f} / {geo['A_liner']:.5f}, {geo['k']:.3f}"],
        ["Toplam etkin alan CdA (mm²)", geo["CdA_toplam"] * 1e6], ["Swirler etkin alanı (mm²)", geo["A_sw_etkin"] * 1e6],
    ]))
    s.append("\n![kesit](kesit.svg)\n\n## Basınç kaybı ve hava dağılımı\n")
    s.append(_table(["ΔP_L/P3", "ΔP3-4/P3", "U_ref m/s", "ΔP_L/q_ref", "PF (Lefebvre)", "θ"],
                    [[geo["dPL_P3"], geo["dP34_P3"], geo["U_ref"], geo["dPL_qref"], geo["pattern_factor"], geo["theta"]]]))
    s.append("\n")
    s.append(_table(["Swirler", "Birincil jet", "İkincil", "Seyreltme", "Soğutma", "φ_pz", "φ_sz (küm.)"],
                    [[sp["f_dome_swirler"], sp["f_primary_jets"], sp["f_sz"], sp["f_dz"], sp["f_cool"], sp["phi_pz"], sp["phi_sz_cum"]]]))
    s.append("\n## Delik sıraları\n")
    s.append(_table(["Sıra", "Rol", "x mm", "d mm", "N", "Cd", "ṁ pay %", "J", "Y/(H/2)", "C (Holdeman)", "T_çapraz K"],
                    [[q["ad"], q["rol"], q["x_mm"], q["d_mm"], q["N_hesap"], q["Cd"], 100 * q["m"] / op["m_air"], q.get("J"),
                      q.get("Y_max_over_halfH"), q.get("C_holdeman"), q.get("T_capraz")] for q in d["siralar"]]))
    s.append(f"\nSwirler: hava payı %{100*sp['f_dome_swirler']:.1f}, swirl sayısı {d['swirler']['swirl_sayisi']:.2f}\n")
    s.append("\n## Liner duvar sıcaklığı\n")
    s.append(_table(["Duvar", "T_w max K", "x mm", "ΔT duvar K"],
                    [[k, wall[k]["T_w1_max"], wall[k]["x_T_max"] * 1e3, wall[k]["dT_duvar_max"]] for k in ("dis", "ic")]))
    lo = mech["liner"]
    s.append(f"\nMalzeme: {lo['malzeme']}\n\n")
    s.append(_table(["Duvar", "σ_çember MPa", "σ_ısıl MPa", "σ_y sıcak MPa", "Sürünme h", "LCF çevrim", "Burkulma SF"],
                    [[k, lo[k]["sigma_cember"] / 1e6, lo[k]["sigma_isil"] / 1e6, lo[k]["sigma_y_sicak"] / 1e6,
                      lo[k]["surunme"]["t_r_h"], lo[k]["lcf_N"], lo[k].get("burkulma_SF")] for k in ("dis", "ic")]))
    ti = mech["titresim"]
    s.append("\nEn düşük kabuk modları (Hz): " + ", ".join(f"{m['duvar']} m{m['m']}n{m['n']}={m['f']:.0f}" for m in ti["kabuk_modlari"][:4]))
    s.append("\n\nAkustik (Hz): " + ", ".join(f"{a['tip']}={a['f']:.0f}" for a in ti["akustik_modlar"][:6]) + "\n")
    s.append("\n## Çalışma noktaları\n")
    s.append(_table(["Nokta", "ṁ kg/s", "P3 kPa", "T3 K", "FAR", "φ_pz", "T_pz K", "EI_NOx P3T3", "EI_CO", "η", "LBO payı"],
                    [[p["ad"], p["m_air"], p["P3"] / 1e3, p["T3"], p["FAR"], p["phi_pz"], p["T_pz"], p["EI_NOx_P3T3"], p["EI_CO"],
                      p["verim"], p["LBO_payi"]] for p in d["performans"]]))
    if d.get("cad"):
        c = d["cad"]
        iu = c["isil_uzama"]
        s.append("\n## CAD / imalat kuralları\n")
        s.append(f"Büküm noktaları (x mm): dış {', '.join(f'{x:.1f}' for x in c['bukum_noktalari']['dis'])}; "
                 f"iç {', '.join(f'{x:.1f}' for x in c['bukum_noktalari']['ic']) or '-'}\n\n")
        s.append(f"Isıl uzama: liner ort. {iu['T_liner_ort_K']:.0f} K, kasa {iu['T_kasa_K']:.0f} K → eksenel fark "
                 f"{iu['dL_liner_kasa_mm']:.2f} mm, dış radyal büyüme farkı {iu['dr_dis_mm']:.2f} mm\n\n")
        cad = [k for k in d["kontroller"] if k["kategori"] == "cad"]
        bad = [k for k in cad if not k["gecti"]]
        s.append(f"{len(cad)} CAD kontrolünden {len(bad)} tanesi sağlanmadı:\n\n")
        if bad:
            s.append(_table(["Kontrol", "Değer", "Limit", "Önem", "Gerekçe"],
                            [[k["ad"], k["deger"], k["limit"], k["onem"], k["not"]] for k in bad]))
        s.append("\nManuel kontrol listesi:\n")
        for m_ in c["manuel"]:
            s.append(f"- [ ] {m_}\n")
    s.append("\n## Tüm kontroller\n")
    s.append(_table(["Kategori", "Kontrol", "Değer", "Limit", "Durum", "Not"],
                    [[c["kategori"], c["ad"], c["deger"], c["limit"], "✓" if c["gecti"] else ("✗" if c["onem"] == "hata" else "⚠"),
                      c["not"]] for c in d["kontroller"]]))
    return "".join(s)


def svg(d: dict) -> str:
    p = d["profil"]
    xs = p["x"]
    W, sc = 900, 7.0
    xmin, rmax = -5, 80

    def P(x, rr):
        return f"{(x - xmin) * sc:.1f},{(rmax - rr) * sc + 20:.1f}"
    el = []
    for key, col in (("OL_soguk", "#c0392b"), ("OL_sicak", "#c0392b"), ("IL_soguk", "#c0392b"), ("IL_sicak", "#c0392b"),
                     ("kasa_dis", "#555"), ("kasa_ic", "#555")):
        pts = " ".join(P(x, rr) for x, rr in zip(xs, p[key]) if rr)
        el.append(f'<polyline fill="none" stroke="{col}" stroke-width="1.5" points="{pts}"/>')
    def rat(key, x):
        for i in range(len(xs) - 1):
            if xs[i] <= x <= xs[i + 1]:
                return p[key][i]
        return p[key][-1]
    colors = {"birincil": "#e67e22", "ikincil": "#8e44ad", "seyreltme": "#2471a3", "sogutma": "#27ae60"}
    for q in d["siralar"]:
        rr = rat("OL_soguk" if q["duvar"] == "dis" else "IL_soguk", q["x_mm"])
        x1, y = P(q["x_mm"] - q["d_mm"] / 2, rr).split(",")
        x2, _ = P(q["x_mm"] + q["d_mm"] / 2, rr).split(",")
        el.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{colors[q["rol"]]}" stroke-width="7"/>')
        el.append(f'<text x="{x1}" y="{float(y) + (-10 if q["duvar"] == "dis" else 18)}" font-size="10" font-family="sans-serif">{q["ad"]}</text>')
    el.append('<text x="10" y="14" font-size="12" font-family="sans-serif">Meridyen kesit (mm) — turuncu: birincil, mor: ikincil, '
              'mavi: seyreltme, yeşil: soğutma</text>')
    H = (rmax - 5) * sc + 40
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H:.0f}"><rect width="100%" height="100%" fill="white"/>{"".join(el)}</svg>'
