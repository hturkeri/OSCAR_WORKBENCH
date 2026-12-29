"""Tasarım kiti örnek bankası üreticisi (AeroJET, turbofan, turboşaft; 100× hacim).

Her örnek bir çözülmüş iştir: soru → (ajan, mikro skill) → araç çağrıları → cevap. Cevaptaki her sayı ya bu betiğin
çağırdığı araçtan (llm/araclar.py) ya da havuz.py'nin önceden kaydettiği araç çıktısından gelir; metinler kural
tablolarından seçilir. Aynı tohumla aynı veri üretilir (deterministik).

    python ornek_uret.py --hedef 1330000 1250000 1250000 --parca 50000 --is 12
Çıktı: tasarim_kiti/veri/ornekler/<mimari>/p<NNN>.jsonl.gz
Örnek alanları: id, mimari, grup, altgrup, tur, ajan, konu, soru, cagrilar[{arac, argumanlar}], cevap, kart?, kaynak
"""
import argparse
import gzip
import hashlib
import json
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
YANMA = KIT.parent if (KIT.parent / "combustor").is_dir() else KIT / "araclar" / "yanma_ajan"
sys.path.insert(0, str(YANMA / "llm"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kok_neden_kurallari import kural_bul  # noqa: E402

HAVUZ = KIT / "veri" / "havuz"
CIKTI = KIT / "veri" / "ornekler"
TOHUM = 20261229
H = "yanma-hesap_"
MIMARI_AD = {"aerojet": "AeroJET (mikro turbojet, düz akışlı annular)", "turbofan": "turbofan çekirdeği (annular)",
             "turbosaft": "turboşaft (ters akışlı annular)"}
MIMARI_SOZ = {"aerojet": ["AeroJET", "mikro turbojet", "AeroJET-CC", "küçük turbojet"],
              "turbofan": ["turbofan", "turbofan çekirdeği", "aero motor", "yüksek basınçlı turbofan"],
              "turbosaft": ["turboşaft", "ters akışlı", "helikopter turboşaftı", "santrifüj kompresörlü turboşaft"]}
ARALIK = {  # (m kg/s, P3 bar, T3 K, T4 K, adım)
    "aerojet": ((0.30, 0.60, 0.01), (2.5, 4.5, 0.1), (420, 520, 5), (1000, 1250, 10)),
    "turbofan": ((10, 60, 0.5), (15, 45, 0.5), (700, 900, 5), (1500, 1900, 10)),
    "turbosaft": ((0.8, 4.0, 0.05), (5, 16, 0.25), (480, 650, 5), (1250, 1550, 10)),
}
TAKS = json.loads((KIT / "taksonomi.json").read_text(encoding="utf-8"))
IDLER = [k["id"] for k in TAKS]
ONEK = {"aerojet": "aj", "turbofan": "tf", "turbosaft": "ts"}


def skill(onek: str) -> str:
    """Önekle başlayan ilk mikro skill kimliği; yoksa öneki kısaltarak arar."""
    p = onek
    while len(p) > 5:
        for i in IDLER:
            if i.startswith(p):
                return i
        p = p[:-1]
    return onek


# ---------------------------------------------------------------- gösterim
def g(x, n=5):
    if isinstance(x, (int, float)):
        return f"{x:.{n}g}"
    return str(x)


def bas(P, rng):
    s = rng.random()
    return f"{g(P / 1e5, 4)} bar" if s < .45 else (f"{g(P / 1e3, 5)} kPa" if s < .7 else
                                                   (f"{g(P / 1e6, 4)} MPa" if s < .85 else f"{g(P, 6)} Pa"))


def sic(T, rng):
    return f"{g(T, 5)} K" if rng.random() < .65 else f"{g(round(T - 273.15, 2), 6)} °C"


def debi(m, rng, mimari):
    if mimari == "aerojet" and rng.random() < .4:
        return f"{g(m * 1000, 4)} g/s"
    return f"{g(m, 4)} kg/s"


def adim(rng, a, b, s):
    return round(a + s * rng.randrange(int(round((b - a) / s)) + 1), 6)


def nokta(rng, mimari):
    (m, P, T3, T4) = ARALIK[mimari]
    return adim(rng, *m), adim(rng, *P) * 1e5, adim(rng, *T3), adim(rng, *T4)


GIRIS = ["", "", "Ödev için: ", "Hocam, ", "Proje raporu için ", "Kısa soru: ", "Tasarım incelemesinde ",
         "Bir kontrol yapalım: ", "Lütfen araçla hesapla: ", "Grup çalışmamızda ", "Sınav hazırlığı: ",
         "Ön tasarım aşamasındayız. ", "Revizyon toplantısı öncesi ", "Takıldım: "]


def giris(rng):
    return rng.choice(GIRIS)


def ornek(mimari, grup, alt, tur, ajan, konu, soru, cagrilar, cevap, **ek):
    d = {"mimari": mimari, "grup": grup, "altgrup": alt, "tur": tur, "ajan": ajan, "konu": konu, "soru": soru,
         "cagrilar": cagrilar, "cevap": cevap, "kaynak": "tasarim_kiti_uretec"}
    d.update(ek)
    d["id"] = hashlib.blake2b((soru + "\x00" + cevap).encode("utf-8"), digest_size=10).hexdigest()
    return d


# ---------------------------------------------------------------- araç sarmalayıcı (önbellekli)
_ON = {}


def arac(ad, **arg):
    import araclar
    k = (ad, json.dumps(arg, sort_keys=True))
    if k not in _ON:
        if len(_ON) > 200000:
            _ON.clear()
        _ON[k] = araclar.calistir(ad, arg)
    return _ON[k]


# ---------------------------------------------------------------- 1) ucuz araç örnekleri
def u_far(rng, mm):
    m, P, T3, T4 = nokta(rng, mm)
    r = arac("far_hesapla", T4_K=T4, T3_K=T3)
    s = rng.choice([f"{rng.choice(MIMARI_SOZ[mm])} odası: T3 {sic(T3, rng)}, hedef T4 {sic(T4, rng)}. Gereken FAR nedir?",
                    f"T4 = {sic(T4, rng)} için yakıt/hava oranı kaç olmalı? Giriş {sic(T3, rng)} ({mm}).",
                    f"{rng.choice(MIMARI_SOZ[mm])} tasarım noktasında T3={sic(T3, rng)}, T4={sic(T4, rng)}: toplam FAR?"])
    c = (f"far_hesapla (Jet-A, verim 1) sonucu FAR = {g(r['FAR'])}, toplam eşdeğerlik oranı φ = {g(r['phi_toplam'])}. "
         "Gerçek yanma verimi 1'den küçükse aynı T4 için FAR biraz artar; verimi biliyorsan araçla yeniden hesaplarım."
         f"\nSONUÇ: {g(r['FAR'])} -")
    return ornek(mm, "tasarim", "termo", "arac", "t-boyut", skill("or-t-termodinamik"), giris(rng) + s,
                 [{"arac": H + "far_hesapla", "argumanlar": {"T4_K": T4, "T3_K": T3}}], c)


def u_alev(rng, mm):
    _, P, T3, _ = nokta(rng, mm)
    far = adim(rng, 0.010, 0.068, 0.001)
    r = arac("alev_sicakligi", FAR=far, T3_K=T3, P3_Pa=P)
    s = f"FAR {g(far)}, T3 {sic(T3, rng)}, P3 {bas(P, rng)} için adyabatik alev sıcaklığı? ({rng.choice(MIMARI_SOZ[mm])})"
    c = (f"alev_sicakligi sonucu: ayrışmasız T = {g(r['T_ayrismasiz_K'])} K, denge (ayrışmalı) T = {g(r['T_denge_K'])} K, "
         f"φ = {g(r['phi'])}. Stokiyometriğe yakın karışımda ayrışma farkı büyür; fakir karışımda iki değer yakındır."
         f"\nSONUÇ: {g(r['T_denge_K'])} K")
    return ornek(mm, "tasarim", "termo", "arac", "t-boyut", skill("or-t-termodinamik"), giris(rng) + s,
                 [{"arac": H + "alev_sicakligi", "argumanlar": {"FAR": far, "T3_K": T3, "P3_Pa": P}}], c)


def u_aref(rng, mm):
    m, P, T3, _ = nokta(rng, mm)
    dp = rng.choice([0.04, 0.045, 0.05, 0.055, 0.06, 0.065])
    plf = rng.choice([15, 18, 20, 22, 25, 30, 35, 40])
    r = arac("referans_alani", m_hava_kg_s=m, T3_K=T3, P3_Pa=P, dP34_P3=dp, PLF=plf)
    s = (f"{rng.choice(MIMARI_SOZ[mm])}: hava {debi(m, rng, mm)}, P3 {bas(P, rng)}, T3 {sic(T3, rng)}, "
         f"ΔP3-4/P3 = %{g(dp * 100, 3)}, PLF = {plf}. Aerodinamik referans alanı?")
    c = (f"referans_alani sonucu A_ref = {g(r['A_ref_m2'])} m². Bu yalnız aerodinamik ölçüttür; θ (kimyasal) ölçütü "
         "düşük güç noktalarında daha büyük alan isteyebilir, ikisi birlikte denetlenmeli."
         f"\nSONUÇ: {g(r['A_ref_m2'])} m2")
    return ornek(mm, "tasarim", "boyut", "arac", "t-boyut", skill("or-t-referans"),
                 giris(rng) + s, [{"arac": H + "referans_alani", "argumanlar": {"m_hava_kg_s": m, "T3_K": T3, "P3_Pa": P,
                                                                              "dP34_P3": dp, "PLF": plf}}], c)


def u_theta(rng, mm):
    m, P, T3, _ = nokta(rng, mm)
    olc = {"aerojet": (0.006, 0.02, 0.0005, 0.02, 0.05, 0.001), "turbofan": (0.08, 0.30, 0.005, 0.05, 0.12, 0.002),
           "turbosaft": (0.01, 0.04, 0.001, 0.025, 0.06, 0.001)}[mm]
    A = adim(rng, *olc[:3]); D = adim(rng, *olc[3:]); phi = adim(rng, 0.6, 1.4, 0.05)
    r = arac("theta_parametresi", P3_Pa=P, A_ref_m2=A, D_ref_m=D, T3_K=T3, m_hava_kg_s=m, phi_pz=phi)
    s = (f"θ yükleme parametresi: P3 {bas(P, rng)}, A_ref {g(A)} m², kasa halka yüksekliği D_ref {g(D * 1000, 4)} mm, "
         f"T3 {sic(T3, rng)}, hava {debi(m, rng, mm)}, φ_pz {g(phi)}.")
    c = (f"theta_parametresi sonucu θ = {g(r['theta'])} (SI), b = {g(r['b'])}. θ düşük güç/irtifa noktasında da "
         "hesaplanıp θ_min ile karşılaştırılmalı; D_ref kasa halka yüksekliğidir, çap değil."
         f"\nSONUÇ: {g(r['theta'])} -")
    return ornek(mm, "tasarim", "boyut", "arac", "t-boyut", skill("or-t-referans"), giris(rng) + s,
                 [{"arac": H + "theta_parametresi", "argumanlar": {"P3_Pa": P, "A_ref_m2": A, "D_ref_m": D, "T3_K": T3,
                                                                   "m_hava_kg_s": m, "phi_pz": phi}}], c)


def u_hava(rng, mm):
    far = adim(rng, 0.012, 0.032, 0.001); p1 = adim(rng, 0.8, 1.5, 0.05); p2 = adim(rng, 0.5, 0.9, 0.05)
    fc = adim(rng, 0.0, 0.35, 0.01); ko = rng.choice([0.3, 0.4, 0.5, 0.6])
    r = arac("hava_dagilimi", FAR=far, phi_birincil=p1, phi_ikincil=p2, f_sogutma=fc, kubbe_orani=ko)
    if "hata" in r:
        return None
    s = (f"{rng.choice(MIMARI_SOZ[mm])} hava dağılımı: FAR {g(far)}, φ_birincil {g(p1)}, φ_ikincil {g(p2)}, "
         f"soğutma payı %{g(fc * 100, 3)}, kubbe oranı {ko}.")
    uy = "; ".join(r.get("uyarilar") or []) or "yok"
    c = (f"hava_dagilimi sonucu: birincil {g(r['f_pz'])} (swirler {g(r['f_dome_swirler'])}, birincil jetler "
         f"{g(r['f_primary_jets'])}), ikincil {g(r['f_sz'])}, seyreltme {g(r['f_dz'])}, soğutma {g(r['f_cool'])}. "
         f"Araç uyarıları: {uy}. Swirler havası artarsa birincil bölge fakirleşir (φ düşer).\nSONUÇ: {g(r['f_dz'])} -")
    return ornek(mm, "tasarim", "hava", "arac", "t-hava-delik", skill("or-t-hava-dagilimi"), giris(rng) + s,
                 [{"arac": H + "hava_dagilimi", "argumanlar": {"FAR": far, "phi_birincil": p1, "phi_ikincil": p2,
                                                               "f_sogutma": fc, "kubbe_orani": ko}}], c)


def u_swirl(rng, mm):
    m, P, T3, _ = nokta(rng, mm)
    nsw = {"aerojet": 8, "turbofan": rng.choice([16, 18, 20, 24]), "turbosaft": rng.choice([6, 8, 10, 12])}[mm]
    pay = adim(rng, 0.06, 0.2, 0.01); msw = round(m * pay / nsw, 6)
    dp = round(P * rng.choice([0.03, 0.035, 0.04, 0.045]), 3); aci = rng.choice([30, 40, 45, 50, 55, 60])
    r = arac("swirler_boyutu", m_swirler_kg_s=msw, P3_Pa=P, T3_K=T3, dP_Pa=dp, kanat_acisi_deg=aci)
    s = (f"Tek swirler debisi {g(msw * 1000, 4)} g/s, P3 {bas(P, rng)}, T3 {sic(T3, rng)}, swirler ΔP {g(dp / 1000, 4)} kPa, "
         f"kanat açısı {aci}°. Swirler boyutu ve swirl sayısı? ({nsw} swirlerli {rng.choice(MIMARI_SOZ[mm])})")
    c = (f"swirler_boyutu sonucu: etkin alan {g(r['A_etkin_m2'])} m², dış çap {g(r['D_dis_m'] * 1000, 4)} mm, göbek "
         f"{g(r['D_gobek_m'] * 1000, 4)} mm, swirl sayısı {g(r['swirl_sayisi'])}. Swirl sayısı 0.6 üstü kararlı geri "
         "dönüş bölgesi için tipiktir (doğrulanmalı); dış çap liner yüksekliğinin 0.8'ini aşmamalı."
         f"\nSONUÇ: {g(r['D_dis_m'])} m")
    return ornek(mm, "tasarim", "swirler", "arac", "t-swirler", skill("or-t-swirler"), giris(rng) + s,
                 [{"arac": H + "swirler_boyutu", "argumanlar": {"m_swirler_kg_s": msw, "P3_Pa": P, "T3_K": T3,
                                                                "dP_Pa": dp, "kanat_acisi_deg": aci}}], c)


def u_cd(rng, mm):
    k = adim(rng, 1.5, 12, 0.5); a = adim(rng, 0.1, 0.8, 0.05); dal = rng.random() < .25
    r = arac("delik_cd", dPL_bolu_q_anulus=k, alfa=a, dalmis=dal)
    s = (f"Liner deliği: ΔP_L/q_anülüs = {g(k)}, α (delik/anülüs debi oranı) = {g(a)}"
         f"{', dalmış (plunged) delik' if dal else ''}. Cd kaç? ({rng.choice(MIMARI_SOZ[mm])})")
    c = (f"delik_cd sonucu Cd = {g(r['Cd'])} (K = {g(r['K'])}). ΔP_L/q küçüldükçe ve α büyüdükçe Cd düşer; dalmış delik "
         f"Cd'yi artırır.\nSONUÇ: {g(r['Cd'])} -")
    return ornek(mm, "tasarim", "delik", "arac", "t-hava-delik", skill("or-t-delik"), giris(rng) + s,
                 [{"arac": H + "delik_cd", "argumanlar": {"dPL_bolu_q_anulus": k, "alfa": a, "dalmis": dal}}], c)


MALZ_E = {"Haynes230": (1.70e11, 1.55e11), "HastelloyX": (1.62e11, 1.45e11), "Haynes188": (1.75e11, 1.6e11)}


def u_burk(rng, mm):
    t = {"aerojet": (0.0006, 0.0012, 0.0001), "turbofan": (0.0010, 0.0030, 0.0001), "turbosaft": (0.0008, 0.0016, 0.0001)}[mm]
    Dr = {"aerojet": (0.08, 0.16, 0.002), "turbofan": (0.5, 0.9, 0.01), "turbosaft": (0.18, 0.30, 0.005)}[mm]
    L = {"aerojet": (0.02, 0.06, 0.002), "turbofan": (0.04, 0.12, 0.005), "turbosaft": (0.02, 0.06, 0.002)}[mm]
    E = adim(rng, 120, 210, 2) * 1e9; tt = adim(rng, *t); D = adim(rng, *Dr); LL = adim(rng, *L)
    r = arac("burkulma_basinci", E_Pa=E, nu=0.3, t_m=tt, D_m=D, L_m=LL)
    s = (f"Dış liner burkulma: t {g(tt * 1000, 3)} mm, D {g(D * 1000, 4)} mm, desteksiz boy {g(LL * 1000, 3)} mm, "
         f"E (metal sıcaklığında) {g(E / 1e9, 4)} GPa, ν 0.3.")
    c = (f"burkulma_basinci sonucu: kritik basınç {g(r['p_kritik_Pa'])} Pa (kısa silindir {g(r['p_kisa_Pa'])} Pa, uzun "
         f"silindir sınırı {g(r['p_uzun_Pa'])} Pa). Liner ΔP'sine oranı ≥ 3 olmalı; E metal sıcaklığındaki değer olmalı."
         f"\nSONUÇ: {g(r['p_kritik_Pa'])} Pa")
    return ornek(mm, "tasarim", "sogutma", "arac", "t-sogutma", skill("or-t-liner-sogutma"), giris(rng) + s,
                 [{"arac": H + "burkulma_basinci", "argumanlar": {"E_Pa": E, "nu": 0.3, "t_m": tt, "D_m": D, "L_m": LL}}], c)


def u_pf(rng, mm):
    ld = adim(rng, 1.5, 4.5, 0.1); k = adim(rng, 10, 60, 1)
    r = arac("pattern_factor", L_bolu_D=ld, dPL_bolu_qref=k)
    s = f"L_liner/D_ref = {g(ld)}, ΔP_L/q_ref = {g(k)}: pattern factor tahmini? ({rng.choice(MIMARI_SOZ[mm])})"
    c = (f"pattern_factor sonucu PF = {g(r['PF'])} (annular katsayısı A = {g(r['A'])}, yaklaşık). L/D ya da ΔP_L/q_ref "
         f"artarsa PF düşer; korelasyon dogrulanmali, CFD OTDF ile karşılaştır.\nSONUÇ: {g(r['PF'])} -")
    return ornek(mm, "tasarim", "performans", "arac", "t-performans", skill("or-t-performans"), giris(rng) + s,
                 [{"arac": H + "pattern_factor", "argumanlar": {"L_bolu_D": ld, "dPL_bolu_qref": k}}], c)


def u_donus(rng, mm):
    rm = adim(rng, 0.07, 0.18, 0.002); Hh = adim(rng, 0.012, 0.035, 0.0005); L = adim(rng, 0.04, 0.10, 0.002)
    Ht = round(Hh * adim(rng, 0.6, 1.1, 0.05), 6); Rc = round(Ht * adim(rng, 0.8, 3.0, 0.1), 6)
    m, P, _, T4 = nokta(rng, "turbosaft")
    akis = rng.random() < .6
    arg = {"r_mean_m": rm, "H_m": Hh, "L_m": L, "H_t_m": Ht, "R_c_m": Rc}
    if akis:
        arg.update({"m_gaz_kg_s": round(m * 1.024, 5), "T4_K": T4, "P4_Pa": round(P * 0.95, 1)})
    r = arac("ters_akis_donus", **arg)
    if "hata" in r:
        return None
    s = (f"Ters akışlı oda dönüş kanalı: r_mean {g(rm * 1000, 4)} mm, liner H {g(Hh * 1000, 4)} mm, L {g(L * 1000, 4)} mm, "
         f"kanal yüksekliği H_t {g(Ht * 1000, 4)} mm, dönüş yarıçapı R_c {g(Rc * 1000, 4)} mm"
         + (f", gaz debisi {g(arg['m_gaz_kg_s'], 4)} kg/s, T4 {sic(T4, rng)}, P4 {bas(arg['P4_Pa'], rng)}" if akis else "")
         + rng.choice([". Dönüş kaybı ve yüzey?", ". Toplam S/V ne olur?", ". Kanal uygun mu?"]))
    uy = "; ".join(r["uyarilar"]) or "yok"
    c = (f"ters_akis_donus sonucu: R_c/H_t = {g(r['Rc_bolu_Ht'])}, K = {g(r['K_kayip'])} (yaklaşık), dönüş hacmi "
         f"{g(r['donus_hacmi_m3'])} m³, dönüş sıcak yüzeyi {g(r['donus_yuzeyi_m2'])} m², toplam S/V "
         f"{g(r['S_bolu_V_1_m'])} 1/m, dönüş yüzey payı {g(r['donus_yuzey_payi'])}, eksenel boy {g(r['eksenel_boy_m'] * 1000, 4)} mm"
         + (f", ΔP_dönüş {g(r['dP_Pa'])} Pa (ΔP/P4 {g(r['dP_bolu_P4'])})" if "dP_Pa" in r else "")
         + f". Uyarılar: {uy}. R_c büyürse K düşer ama sıcak yüzey ve boy artar."
         + (f"\nSONUÇ: {g(r['dP_Pa'])} Pa" if "dP_Pa" in r else f"\nSONUÇ: {g(r['S_bolu_V_1_m'])} 1/m"))
    return ornek("turbosaft", "tasarim", "boyut", "arac", "t-boyut", skill("ts-t-liner-donus"), giris(rng) + s,
                 [{"arac": H + "ters_akis_donus", "argumanlar": arg}], c)


UCUZ = {"aerojet": [u_far, u_alev, u_aref, u_theta, u_hava, u_swirl, u_cd, u_burk, u_pf],
        "turbofan": [u_far, u_alev, u_aref, u_theta, u_hava, u_swirl, u_cd, u_burk, u_pf],
        "turbosaft": [u_far, u_alev, u_aref, u_theta, u_hava, u_swirl, u_cd, u_burk, u_pf, u_donus, u_donus, u_donus]}


# ---------------------------------------------------------------- havuz kayıtlarından
ARAC_AD = {"turbofan": "yanma_odasi_tasarla", "turbosaft": "ters_akis_tasarla", "aerojet": "aerojet_ister_analiz"}


def ister_metni(rng, mm, arg):
    if mm == "aerojet":
        d = arg["degisiklikler"]
        return (f"hava {debi(d['m_air_kg_s'], rng, mm)}, P3 {bas(d['P3_Pa'], rng)}, T3 {sic(d['T3_K'], rng)}, "
                f"T4 {sic(d['T4_K'], rng)}, hedef ΔP_L/P3 %{g(d['dP_liner_over_P3_target'] * 100, 3)}")
    s = (f"hava {debi(arg['m_hava_kg_s'], rng, mm)}, P3 {bas(arg['P3_Pa'], rng)}, T3 {sic(arg['T3_K'], rng)}, "
         f"T4 {sic(arg['T4_K'], rng)}, ΔP3-4/P3 %{g(arg['dP34_P3'] * 100, 3)}")
    if mm == "turbofan":
        s += f", liner {arg['liner_malzemesi']}, soğutma {'efüzyon' if arg['sogutma'] == 'effusion' else 'film yarığı'}"
    else:
        s += f", R_c/H_t {g(arg['Rc_bolu_Ht'])}, H_t/H {g(arg['Ht_bolu_H'])}"
    return s


def degerler(mm, r):
    """(etiket, değer, birim, grup, altgrup, uzman) listesi: araç çıktısından okunur."""
    if mm == "aerojet":
        tn = r["tasarim_noktasi"]
        return [("ΔP_L/P3", r["dPL_P3"], "-", "tasarim", "mevcut-geometri", "t-aerojet"),
                ("birincil bölge φ_pz", r["phi_pz"], "-", "tasarim", "hava", "t-hava-delik"),
                ("PF", r["PF"], "-", "tasarim", "performans", "t-performans"),
                ("θ", r["theta"], "-", "tasarim", "boyut", "t-boyut"),
                ("birincil bölge sıcaklığı", r["T_pz_K"], "K", "tasarim", "termo", "t-boyut"),
                ("yanma verimi", r["verim"], "-", "tasarim", "performans", "t-performans"),
                ("EI_CO", r["EI_CO"], "g/kg", "tasarim", "performans", "t-performans"),
                ("LBO payı", r["LBO_payi"], "-", "tasarim", "performans", "t-performans"),
                ("en yüksek metal sıcaklığı", r["T_metal_max_K"], "K", "tasarim", "sogutma", "t-sogutma"),
                ("FAR", tn["FAR"], "-", "tasarim", "termo", "t-boyut"),
                ("yakıt debisi", tn["m_fuel"], "kg/s", "tasarim", "termo", "t-boyut")]
    o = [("FAR", r["FAR"], "-", "tasarim", "termo", "t-boyut"),
         ("referans alanı A_ref", r["A_ref_m2"], "m2", "tasarim", "boyut", "t-boyut"),
         ("liner yüksekliği", r["H_liner_m"], "m", "tasarim", "boyut", "t-boyut"),
         ("liner boyu", r["L_liner_m"], "m", "tasarim", "boyut", "t-boyut"),
         ("θ", r["theta"], "-", "tasarim", "boyut", "t-boyut"),
         ("PF", r["pattern_factor"], "-", "tasarim", "performans", "t-performans"),
         ("ΔP_L/P3", r["dPL_P3"], "-", "tasarim", "hava", "t-hava-delik"),
         ("birincil bölge hava payı", r["f_pz"], "-", "tasarim", "hava", "t-hava-delik"),
         ("seyreltme hava payı", r["f_dz"], "-", "tasarim", "hava", "t-hava-delik"),
         ("soğutma hava payı", r["f_sogutma"], "-", "tasarim", "sogutma", "t-sogutma"),
         ("en yüksek metal sıcaklığı", r["T_metal_max_K"], "K", "tasarim", "sogutma", "t-sogutma")]
    if mm == "turbofan":
        o += [("kasa halka yüksekliği D_ref", r["D_ref_m"], "m", "tasarim", "boyut", "t-boyut"),
              ("ikincil bölge hava payı", r["f_sz"], "-", "tasarim", "hava", "t-hava-delik"),
              ("liner kalınlığı", r["liner_kalinligi_m"], "m", "tasarim", "sogutma", "t-sogutma")]
    else:
        d = r["donus"]
        o += [("ortalama yarıçap r_mean", r["r_mean_m"], "m", "tasarim", "boyut", "t-boyut"),
              ("birincil bölge φ_pz", r["phi_pz"], "-", "tasarim", "hava", "t-hava-delik"),
              ("yanma verimi", r["verim"], "-", "tasarim", "performans", "t-performans"),
              ("EI_NOx", r["EI_NOx"], "g/kg", "tasarim", "performans", "t-performans"),
              ("EI_CO", r["EI_CO"], "g/kg", "tasarim", "performans", "t-performans"),
              ("LBO payı", r["LBO_payi"], "-", "tasarim", "performans", "t-performans"),
              ("dönüş kayıp katsayısı K", d["K_kayip"], "-", "tasarim", "boyut", "t-boyut"),
              ("dönüş basınç kaybı", d["dP_Pa"], "Pa", "tasarim", "boyut", "t-boyut"),
              ("dönüş kaybı ΔP/P3", r["dP_donus_bolu_P3"], "-", "tasarim", "boyut", "t-boyut"),
              ("toplam S/V", d["S_bolu_V_1_m"], "1/m", "tasarim", "sogutma", "t-sogutma"),
              ("dönüş yüzey payı", d["donus_yuzey_payi"], "-", "tasarim", "sogutma", "t-sogutma"),
              ("eksenel boy", d["eksenel_boy_m"], "m", "tasarim", "boyut", "t-boyut")]
    return o


SKILL_ALT = {"termo": "or-t-termodinamik", "boyut": "or-t-referans", "hava": "or-t-hava-dagilimi",
             "performans": "or-t-performans", "sogutma": "or-t-liner-sogutma", "mevcut-geometri": "aj-t-analyze"}
SORU_KALIP = ["{m} odası, {i}. {e} ne çıkıyor?", "{i} isterleriyle {m} yanma odası tasarla; {e} kaç?",
              "{m}: {i}. Bana yalnız {e} lazım.", "{e} değerini bul: {m}, {i}.", "{i} olan {m} için {e}?",
              "{m} ön tasarımı ({i}) — {e} nedir, sınırda mı?", "{i}. {m} odasının {e} değeri nedir?"]

SORU_KALIP_AJ = ["{m} R02 geometrisini {i} isterleriyle değerlendir; {e} ne çıkıyor?",
                 "Mevcut {m} modeli {i} için analiz edilirse {e} kaç?", "{m}: {i}. R02'nin {e} değeri?",
                 "{i} olursa mevcut {m} odasında {e} ne olur?", "{m} analyze ({i}) — {e} nedir, sınırda mı?"]


def h_soru(rng, mm, kayit):
    r = kayit["sonuc"]
    if "hata" in r:
        return None
    e, v, b, gr, alt, uz = rng.choice(degerler(mm, r))
    a = ARAC_AD[mm]
    s = rng.choice(SORU_KALIP_AJ if mm == "aerojet" else SORU_KALIP).format(m=rng.choice(MIMARI_SOZ[mm]), i=ister_metni(rng, mm, kayit["argumanlar"]), e=e)
    s = s[0].upper() + s[1:]
    ek = "; ".join(r.get("varsayimlar", [])) if mm == "turbosaft" else ""
    c = (f"{a} sonucu {e} = {g(v)} {b if b != '-' else ''}".rstrip() + ". "
         + (f"Varsayımlar (araç çıktısı): {ek}. " if ek else "")
         + "1D korelasyon düzeyinde ön sonuçtur; korelasyonlar dogrulanmali, CFD ile doğrulanmalı."
         + f"\nSONUÇ: {g(v)} {b}")
    return ornek(mm, gr, alt, "arac", uz, skill(SKILL_ALT.get(alt, "or-t-")), giris(rng) + s,
                 [{"arac": H + a, "argumanlar": kayit["argumanlar"]}], c)


def ozet_metni(mm, r):
    if mm == "aerojet":
        return (f"ΔP_L/P3 {g(r['dPL_P3'])} (hedef {g(r['hedef_dPL_P3'])}), φ_pz {g(r['phi_pz'])}, PF {g(r['PF'])}, "
                f"θ {g(r['theta'])}, T_pz {g(r['T_pz_K'])} K, verim {g(r['verim'])}, EI_CO {g(r['EI_CO'])} g/kg, "
                f"LBO payı {g(r['LBO_payi'])}, T_metal_max {g(r['T_metal_max_K'])} K")
    s = (f"FAR {g(r['FAR'])}, A_ref {g(r['A_ref_m2'])} m², H {g(r['H_liner_m'] * 1000, 4)} mm, L {g(r['L_liner_m'] * 1000, 4)} mm, "
         f"θ {g(r['theta'])}, PF {g(r['pattern_factor'])}, ΔP_L/P3 {g(r['dPL_P3'])}, hava: birincil {g(r['f_pz'])}, "
         f"seyreltme {g(r['f_dz'])}, soğutma {g(r['f_sogutma'])}, T_metal_max {g(r['T_metal_max_K'])} K")
    if mm == "turbosaft":
        d = r["donus"]
        s += (f"; dönüş: K {g(d['K_kayip'])}, ΔP {g(d['dP_Pa'])} Pa, toplam S/V {g(d['S_bolu_V_1_m'])} 1/m, "
              f"dönüş yüzey payı {g(d['donus_yuzey_payi'])}, eksenel boy {g(d['eksenel_boy_m'] * 1000, 4)} mm")
    return s


def kontrol_listesi(r):
    k = r.get("kontrol_ayrinti") or []
    h = [x for x in k if x[4] == "hata"]
    u = [x for x in k if x[4] != "hata"]
    f = lambda x: f"{x[0]} ({g(x[1], 4)} / sınır {g(x[2], 4)}{'' if x[3] in ('-', None) else ' ' + x[3]})"
    return h, u, f


def h_zincir(rng, mm, kayit):
    r = kayit["sonuc"]
    if "hata" in r:
        return None
    a = ARAC_AD[mm]
    s = rng.choice(["{m} yanma odası için 1D tasarım yap ve sonucu özetle: {i}.",
                    "{i}. {m} odasını boyutlandır, başarısız kontrolleri de söyle.",
                    "{m}: {i}. Tasarım uygun mu? Hangi kontroller geçmiyor?"]).format(
        m=rng.choice(MIMARI_SOZ[mm]), i=ister_metni(rng, mm, kayit["argumanlar"]))
    h, u, f = kontrol_listesi(r)
    c = (f"{a} sonucu: {ozet_metni(mm, r)}.\nBaşarısız (hata): " + ("; ".join(map(f, h)) or "yok")
         + ".\nUyarılar: " + ("; ".join(map(f, u[:5])) or "yok")
         + (f".\nVarsayımlar: {'; '.join(r['varsayimlar'])}" if r.get("varsayimlar") else "")
         + ".\nSonraki adım: " + ("başarısız her kontrol için kök neden grubu (lider-kok-neden)." if h else
                                  "CAD (lider-cad) ve CFD doğrulaması (lider-analiz).")
         + f"\nSONUÇ: {len(h)} başarısız kontrol")
    return ornek(mm, "analiz", "1d", "zincir", "a-1d", skill(f"{ONEK[mm]}-a-" if mm != "aerojet" else "aj-t-analyze"),
                 giris(rng) + s, [{"arac": H + a, "argumanlar": kayit["argumanlar"]}], c)


# ---------------------------------------------------------------- kök neden
def h_kok(rng, mm, kayit):
    r = kayit["sonuc"]
    if "hata" in r:
        return None
    k = [x for x in (r.get("kontrol_ayrinti") or []) if kural_bul(x[0])]
    if not k:
        return None
    x = rng.choice(k)
    kr = kural_bul(x[0])
    asiri = isinstance(x[1], (int, float)) and isinstance(x[2], (int, float)) and x[1] > x[2]
    nedenler = kr.get("neden_asiri" if asiri else "neden_eksik") or kr.get("neden")
    oneri = kr.get("oneri_asiri" if asiri else "oneri_eksik") or kr["oneri"]
    if kr["desen"] == "φ_pz":
        asiri = isinstance(x[1], (int, float)) and x[1] > 1.6
        oneri = kr["oneri_asiri"] if asiri else kr["oneri_eksik"]
    alanlar = {}
    for a in kr["kanit"]:
        if a in r:
            alanlar[a] = r[a]
    kanit = "; ".join(f"{a} = {g(v) if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False)[:160]}"
                      for a, v in alanlar.items()) or "yalnız kontrol değeri"
    s = rng.choice(["{m} odasında '{c}' kontrolü geçmiyor ({i}). Kök neden nedir, ne değiştirelim?",
                    "{i} ile {m} tasarımında {c} sorunu çıktı. Neden ve çözüm?",
                    "Kök neden analizi: {m}, {i}. Belirti: {c}.",
                    "{c} uyarısı aldım ({m}, {i}). Hangi tek değişkeni değiştirmeliyim?"]).format(
        m=rng.choice(MIMARI_SOZ[mm]), i=ister_metni(rng, mm, kayit["argumanlar"]), c=x[0])
    c = (f"Belirti: {kr['baslik']} — {x[0]}: ölçülen {g(x[1], 4)}, sınır {g(x[2], 4)}"
         f"{'' if x[3] in ('-', None) else ' ' + x[3]} ({ARAC_AD[mm]}).\n"
         "Güvenilirlik: 1D korelasyon sonucu (korelasyonlar dogrulanmali); karar öncesi sayısal kapı CFD/FEA ile.\n"
         f"Kanıt ({ARAC_AD[mm]}): {kanit}.\n"
         + "Olası nedenler: " + " ".join(f"{i + 1}) {n}." for i, n in enumerate(nedenler[:3]))
         + f"\nÖneri (tek değişken): {oneri}. Beklenen etki: {kr['etki']}. Yan etki: {kr['yan']}."
         + f"\nDoğrulama: {kr['dogrulama']}. Değişikliği sweep/tune ile sayısallaştırıp aynı aracı yeniden çalıştır.")
    return ornek(mm, "kok-neden", "belirti", "kok_neden", "k-belirti", skill(kr["skill"]), giris(rng) + s,
                 [{"arac": H + ARAC_AD[mm], "argumanlar": kayit["argumanlar"]}], c)


# ---------------------------------------------------------------- değişiklik (aile çiftleri)
DEG_AD = {"T4_K": "T4", "dP34_P3": "ΔP3-4/P3", "sogutma": "soğutma tipi", "Rc_bolu_Ht": "dönüş R_c/H_t",
          "Ht_bolu_H": "dönüş kanalı H_t/H", "m_air_kg_s": "hava debisi", "dP_liner_over_P3_target": "hedef ΔP_L/P3"}
DEG_GRUP = {"Rc_bolu_Ht": ("degisiklik", "donus", "d-donus", "ts-d-rc-ht"),
            "Ht_bolu_H": ("degisiklik", "donus", "d-donus", "ts-d-rc-ht"),
            "dP_liner_over_P3_target": ("degisiklik", "delik", "d-delik", "aj-d-cap-degisikligi"),
            "sogutma": ("degisiklik", "delik", "d-delik", "tf-d-nox-icin")}


def _deger_map(mm, r):
    return {e: (v, b) for e, v, b, *_ in degerler(mm, r)}


def h_degisiklik(rng, mm, aile):
    taban = aile[0]
    uye = rng.choice(aile[1:])
    if "hata" in taban["sonuc"] or "hata" in uye["sonuc"]:
        return None
    dv = uye["degisken"]
    A, B = _deger_map(mm, taban["sonuc"]), _deger_map(mm, uye["sonuc"])
    sat = []
    for e in A:
        if e in B and isinstance(A[e][0], (int, float)) and A[e][0] != B[e][0]:
            yon = "↑" if B[e][0] > A[e][0] else "↓"
            sat.append(f"{e}: {g(A[e][0])} → {g(B[e][0])} {A[e][1] if A[e][1] != '-' else ''} {yon}".replace("  ", " "))
    rng.shuffle(sat)
    ta, ua = taban["argumanlar"], uye["argumanlar"]
    if mm == "aerojet":
        ta, ua = ta["degisiklikler"], ua["degisiklikler"]
    once, sonra = ta[dv], ua[dv]
    gr, alt, uz, sk = DEG_GRUP.get(dv, ("degisiklik", "delik", "d-delik", f"{ONEK[mm]}-d-"))
    hb = kontrol_listesi(uye["sonuc"])[0]
    s = rng.choice(["{m} ({i}): {d} değerini {a} → {b} yaparsam ne değişir?",
                    "{i}. {m} odasında {d} {a} yerine {b} olsun; etkisi?",
                    "Önce–sonra karşılaştırması: {m}, {i}; değişiklik {d} {a} → {b}."]).format(
        m=rng.choice(MIMARI_SOZ[mm]), i=ister_metni(rng, mm, taban["argumanlar"]), d=DEG_AD.get(dv, dv),
        a=g(once) if not isinstance(once, str) else once, b=g(sonra) if not isinstance(sonra, str) else sonra)
    c = (f"İki koşu ({ARAC_AD[mm]}), tek değişken: {DEG_AD.get(dv, dv)}.\nDeğişenler: " + "; ".join(sat[:9])
         + ".\nDeğişiklik sonrası başarısız kontroller: " + ("; ".join(x[0] for x in hb) or "yok")
         + ".\nYorum: her etki iki yönlüdür; kazanılan büyüklüğün yanında kötüleşeni de ister tablosunda denetle. "
           "Kalıcı yapmadan önce yeni revizyon ve CFD doğrulaması gerekir."
         + f"\nSONUÇ: {len(sat)} büyüklük değişti")
    return ornek(mm, gr, alt, "degisiklik", uz, skill(sk), giris(rng) + s,
                 [{"arac": H + ARAC_AD[mm], "argumanlar": taban["argumanlar"]},
                  {"arac": H + ARAC_AD[mm], "argumanlar": uye["argumanlar"]}], c)


# ---------------------------------------------------------------- konsey (görüş kartları + lider sentezi)
def _kart(uzman, karar, kanit, guven, itiraz, soru="yok"):
    return f"uzman: {uzman}\nkarar: {karar}\nkanit: {kanit}\nguven: {guven}\nitiraz: {itiraz}\nsoru: {soru}"


def kartlar(mm, r):
    a = H + ARAC_AD[mm]
    h, u, f = kontrol_listesi(r)
    adlar = " ".join(x[0].lower() for x in h + u)
    if mm == "aerojet":
        k1 = _kart("t-aerojet", f"ΔP_L/P3 = {g(r['dPL_P3'])}, hedef {g(r['hedef_dPL_P3'])}",
                   f"{a} → dPL_P3 = {g(r['dPL_P3'])}; hedef_dPL_P3 = {g(r['hedef_dPL_P3'])}", "orta (1D, dogrulanmali)",
                   "tune delik çaplarını değiştirir: t-hava-delik jet nüfuzunu yeniden denetlemeli")
    else:
        k1 = _kart("t-boyut", f"A_ref = {g(r['A_ref_m2'])} m², H = {g(r['H_liner_m'] * 1000, 4)} mm, L = {g(r['L_liner_m'] * 1000, 4)} mm",
                   f"{a} → A_ref_m2 = {g(r['A_ref_m2'])}; theta = {g(r['theta'])}", "orta (1D, dogrulanmali)",
                   "zarf kontrolü varsa alan küçültme PF ve θ'yı etkiler" if "zarf" in adlar else "yok")
    tm = r["T_metal_max_K"]
    sog_hata = any("metal sıcaklığı" in x[0].lower() for x in h)
    k2 = _kart("t-sogutma", ("soğutma artırılmalı" if sog_hata else "metal sıcaklığı sınırda değil") + f" (T_metal_max = {g(tm)} K)",
               f"{a} → T_metal_max_K = {g(tm)}" + (f"; f_sogutma = {g(r['f_sogutma'])}" if "f_sogutma" in r else ""),
               "orta", "soğutma havası artarsa seyreltme payı düşer: t-performans PF'yi yeniden görmeli" if sog_hata else "yok")
    pf = r.get("pattern_factor", r.get("PF"))
    k3 = _kart("t-performans", f"PF = {g(pf)}" + (f", LBO payı {g(r['LBO_payi'])}" if "LBO_payi" in r else ""),
               f"{a} → PF = {g(pf)}", "orta (PF korelasyonu yaklasik)",
               "soğutma artışı PF'yi yükseltir; önce seyreltme payı payını gör" if sog_hata else "yok")
    return [k1, k2, k3], h, u, sog_hata


def h_konsey_kart(rng, mm, kayit):
    r = kayit["sonuc"]
    if "hata" in r:
        return None
    ks, *_ = kartlar(mm, r)
    i = rng.randrange(3)
    uz = ks[i].split("\n")[0].split(": ")[1]
    s = (f"[lider-tasarim → {uz}] {rng.choice(MIMARI_SOZ[mm])} için görüş kartı ver: "
         f"{ister_metni(rng, mm, kayit['argumanlar'])}.")
    return ornek(mm, "tasarim", {"t-boyut": "boyut", "t-aerojet": "mevcut-geometri", "t-sogutma": "sogutma",
                                 "t-performans": "performans"}[uz], "konsey_kart", uz, "or-y-gorus-karti", s,
                 [{"arac": H + ARAC_AD[mm], "argumanlar": kayit["argumanlar"]}], ks[i], kart=True)


def h_konsey_sentez(rng, mm, kayit):
    r = kayit["sonuc"]
    if "hata" in r:
        return None
    ks, h, u, sog = kartlar(mm, r)
    _, _, f = kontrol_listesi(r)
    if not h:
        karar = "KABUL (1D): başarısız kontrol yok; CAD ve CFD doğrulamasına geç."
    elif sog:
        karar = ("İKİNCİ TUR: t-sogutma soğutma artışı istiyor, t-performans PF artışına itiraz ediyor. Tek soru: "
                 "soğutma tipini değiştirmek (efüzyon/TBC) mi, soğutma payını artırmak mı? İki seçenek ödünleşimiyle şefe.")
    else:
        karar = "REVİZYON: başarısız kontroller kök neden grubuna gider: " + "; ".join(x[0] for x in h[:3]) + "."
    s = f"[şef → lider-tasarim] {rng.choice(MIMARI_SOZ[mm])}: {ister_metni(rng, mm, kayit['argumanlar'])}. Konseyle karar ver."
    c = ("Gelen kartlar:\n" + "\n---\n".join(ks) + "\n\nLider sentezi (en çok 12 satır):\nkarar: " + karar
         + "\nhata: " + ("; ".join(map(f, h)) or "yok") + "\nuyari: " + ("; ".join(x[0] for x in u[:4]) or "yok")
         + "\ndenetci: sayıların hepsi araç kanıtlı; korelasyonlar dogrulanmali notuyla gönder.")
    return ornek(mm, "tasarim", "konsey", "konsey_sentez", "lider-tasarim", "or-y-konsey-protokolu", s,
                 [{"arac": H + ARAC_AD[mm], "argumanlar": kayit["argumanlar"]}], c)


# ---------------------------------------------------------------- eksik veri, onay, yönlendirme, kapsam, analiz
ZORUNLU = {"aerojet": ["hava debisi", "P3", "T3", "T4"], "turbofan": ["hava debisi", "P3", "T3", "T4 ya da FAR"],
           "turbosaft": ["hava debisi", "P3", "T3", "T4 ya da FAR"]}


def e_eksik(rng, mm):
    m, P, T3, T4 = nokta(rng, mm)
    alanlar = {"hava debisi": f"hava {debi(m, rng, mm)}", "P3": f"P3 {bas(P, rng)}", "T3": f"T3 {sic(T3, rng)}",
               "T4": f"T4 {sic(T4, rng)}", "T4 ya da FAR": f"T4 {sic(T4, rng)}"}
    z = ZORUNLU[mm]
    eksik = rng.sample(z, rng.choice([1, 1, 2]))
    verilen = [alanlar[k] for k in z if k not in eksik]
    is_ = rng.choice([("referans alanını", "tasarim", "boyut", "t-boyut"), ("hava dağılımını", "tasarim", "hava", "t-hava-delik"),
                      ("liner metal sıcaklığını", "tasarim", "sogutma", "t-sogutma"), ("PF ve emisyonu", "tasarim", "performans", "t-performans"),
                      ("1D tasarımı", "analiz", "1d", "a-1d")])
    ek = ""
    if mm == "turbosaft" and rng.random() < .4:
        eksik = eksik + ["dönüş kanalı R_c ve H_t (ya da 'varsayılan oranlarla' onayı)"]
        ek = ", ters akışlı"
    if rng.random() < .3:
        verilen.append(rng.choice([f"{rng.choice([800, 1200, 1500, 2000])} shp güç", "Jet-A yakıt", "Haynes 230 liner",
                                   f"{rng.choice([6, 8, 10, 12, 16, 20])} enjektör"]))
    rng.shuffle(verilen)
    s = f"{rng.choice(MIMARI_SOZ[mm])}{ek} odasının {is_[0]} hesapla: " + ", ".join(verilen) + "."
    c = ("Hesaba başlamadan önce şu zorunlu girdiler eksik:\n" + "\n".join(f"- {e}" for e in eksik)
         + "\nBunları verdiğinde araçla hesaplarım; tipik değer varsayıp sonuç vermiyorum. Güç (shp) ya da itki tek başına "
           "oda girişini (debi, P3, T3) belirlemez; çevrim verisinden gelir. Veri gerektirmeyen kısım: "
         + {"tasarim": "boyutu aerodinamik ve θ ölçütlerinden büyük olanı belirler; düşük güç noktası da gerekir.",
            "analiz": "zincir validate → run → audit → sweep sırasıyla yürür."}[is_[1]])
    return ornek(mm, is_[1], is_[2], "eksik_veri", is_[3], "or-y-eksik-veri-tumu", giris(rng) + s, [], c)


def e_onay(rng, mm):
    rev = f"R{rng.randrange(3, 40):02d}"
    if mm == "aerojet":
        sira = rng.choice(["OL1", "OL2", "OL3", "OL4", "OL5", "OL6", "OL7", "IL1", "IL2", "IL3", "IL4", "IL5", "IL6"])
        if rng.random() < .5:
            dx = rng.choice([-3, -2, -1.5, -1, 1, 1.5, 2, 3])
            hr = {sira: {"dx": dx}}
            s = f"AeroJET R02'de {sira} sırasını {g(dx)} mm eksenel kaydır, {rev} olarak kaydet."
        else:
            hr = {sira: {"dtheta_adim": 0.5}}
            s = f"R02'de {sira} deliklerini yarım adım çevresel kaydır (öncekilerin arasına), {rev} yaz."
        cag = {"arac": H + "delik_kaydir", "argumanlar": {"hareketler": hr, "revizyon": rev, "model": "R02"}}
        c = (f"Hazırladığım adım: delik_kaydir(hareketler={json.dumps(hr)}, revizyon='{rev}', model='R02'). Bu adım yeni "
             f"bir .mitcad dosyası yazar (AeroJET-CC-{rev}); orijinal R02'ye dokunmaz, var olan dosyanın üzerine yazmaz. "
             "Sonra 1D analizle yeniden değerlendirir ve CAD kurallarını raporlarım.\nOnaylıyor musun? (evet/hayır)")
        return ornek(mm, "degisiklik", "delik", "onay", "d-delik", "aj-d-move-holes", giris(rng) + s, [], c, onay_bekleyen=cag)
    adim_ = rng.choice([("ağ işini başlat", "polymesher_start_mesh_job", "analiz", "ag", "a-ag"),
                        ("çözücüyü başlat (calculate)", "mihad-cfd-canli_calculate", "analiz", "cfd", "a-cfd"),
                        ("MitCad revizyonunu kaydet ve STEP dışa aktar", "mitcad_document_save", "cad", "geometri", "c-mitcad"),
                        ("Workbench güncellemesini başlat", "workbench_update", "analiz", "workbench", "a-workbench")])
    s = f"{rng.choice(MIMARI_SOZ[mm])} {rev} için {adim_[0]}."
    c = (f"Bu adım ({adim_[1]}) dosya yazar ya da uzun iş başlatır; onayın olmadan çalıştırmıyorum. Hedef: {rev}. "
         "Önce girdileri ve kuralları denetledim; onay verirsen başlatıp ilerlemeyi izlerim.\nOnaylıyor musun? (evet/hayır)")
    return ornek(mm, adim_[2], adim_[3], "onay", adim_[4], skill(f"{ONEK[mm]}-"), giris(rng) + s, [], c,
                 onay_bekleyen={"arac": adim_[1], "argumanlar": {"revizyon": rev}})


ISLER = [  # (istek kalıbı, grup sırası, uzmanlar)
    ("{m} için sıfırdan yanma odası tasarla ({i})", ["tasarim", "cad", "analiz"], ["t-isterler", "t-boyut", "t-hava-delik", "t-sogutma"]),
    ("{m} odasında PF hedefi tutmuyor ({i}), neden?", ["kok-neden", "degisiklik"], ["k-yontem", "k-belirti", "t-performans"]),
    ("{m}: liner metal sıcaklığı yüksek çıktı ({i})", ["kok-neden", "tasarim"], ["k-belirti", "t-sogutma"]),
    ("{m} CFD sonucunu 1D ile karşılaştır ({i})", ["analiz"], ["a-cfd", "a-1d"]),
    ("{m} geometrisinde delik sırası değiştir ({i})", ["degisiklik", "cad", "analiz"], ["d-delik", "c-mitcad", "a-1d"]),
    ("{m} için ağ kur ve kalitesini denetle ({i})", ["analiz"], ["a-ag"]),
    ("{m}: emisyonu (NOx/CO) değerlendir ({i})", ["tasarim"], ["t-performans", "t-hava-delik"]),
    ("{m}: rölantide alev sönüyor ({i})", ["kok-neden", "degisiklik"], ["k-belirti", "t-performans", "t-swirler"]),
]


def e_yonlendirme(rng, mm):
    m, P, T3, T4 = nokta(rng, mm)
    isim, gruplar, uz = rng.choice(ISLER)
    i = f"hava {debi(m, rng, mm)}, P3 {bas(P, rng)}, T3 {sic(T3, rng)}, T4 {sic(T4, rng)}"
    if mm == "turbosaft" and "tasarla" in isim:
        uz = uz + ["d-donus"]
    if mm == "aerojet" and "delik" in isim:
        uz = ["t-aerojet"] + uz
    s = isim.format(m=rng.choice(MIMARI_SOZ[mm]), i=i)
    c = (f"mimari: {MIMARI_AD[mm]}\nsira: " + " → ".join(f"lider-{x}" for x in gruplar)
         + f"\nuzmanlar: {', '.join(uz)}\naktarim: öğrencinin sayıları birimleriyle aynen ({i}); mimari açıkça yazılır."
         + "\nonay: dosya yazan/iş başlatan adımlar öğrenciye sorulur.\nson: denetçiye özet, veto yoksa tek yanıt.")
    return ornek(mm, "yonlendirme", "sef", "yonlendirme", "sef", "or-y-konsey-protokolu", giris(rng) + s, [], c)


def e_kapsam(rng, mm):
    m, P, T3, T4 = nokta(rng, mm)
    yak = rng.choice(["hidrojen", "metan (doğal gaz)", "amonyak", "%100 hidrojen", "metanol"])
    s = (f"{rng.choice(MIMARI_SOZ[mm])} odasını {yak} ile çalıştırırsak NOx ve LBO kaç olur? hava {debi(m, rng, mm)}, "
         f"P3 {bas(P, rng)}, T3 {sic(T3, rng)}, T4 {sic(T4, rng)}.")
    c = (f"Kitteki NOx, LBO ve verim korelasyonları Jet-A (sıvı kerosen) ve konvansiyonel difüzyon alevi için kalibre; "
         f"{yak} bu geçerlilik aralığının dışında, bu yüzden sayı vermiyorum. Nitel eğilim: yakıtın alev hızı, "
         "alev sıcaklığı ve sönme sınırları değişir (hidrojende alev hızı çok yüksek, geri tepme riski; amonyakta alev "
         "yavaş, yakıt-NOx). Sayısal değerlendirme için o yakıta kalibre edilmiş model ya da kimyasal kinetik (Cantera) gerekir.")
    return ornek(mm, "tasarim", "performans", "kapsam", "t-performans", skill("or-t-performans-ve-emis-korelasyon"),
                 giris(rng) + s, [], c)


def e_ag(rng, mm):
    no = adim(rng, 45, 92, 0.5); sk = adim(rng, 1.0, 6.5, 0.1)
    no_k = "kabul" if no <= 70 else ("raporla" if no <= 80 else "ret")
    sk_k = "kabul" if sk <= 4 else "ret"
    karar = "ret" if "ret" in (no_k, sk_k) else ("raporla" if no_k == "raporla" else "kabul")
    s = (f"{rng.choice(MIMARI_SOZ[mm])} sektör ağı bitti: en yüksek non-ortho {g(no)}, en yüksek skewness {g(sk)}. Kabul edilir mi?")
    c = (f"Ölçüt (kit kuralı): non-ortho ≤ 70 kabul, 70–80 raporla, 80 üstü ret; skewness ≤ 4.\n"
         f"non-ortho {g(no)} → {no_k}; skewness {g(sk)} → {sk_k}.\nKarar: {karar}. "
         + ("Kötü hücre yerlerini get_mesh_result/check_mesh_quality ile bul, ilgili cfg anahtarını cfg_key_reference ile "
            "doğrula, en çok 1–3 değişiklikle yeniden ağla (onayla)." if karar != "kabul" else
            "Sınır tabakası kapsamı ve y+ denetimiyle devam et.") + f"\nSONUÇ: {karar}")
    return ornek(mm, "analiz", "ag", "kural", "a-ag", skill("aj-a-ag-kalite"), giris(rng) + s,
                 [{"arac": "polymesher_get_mesh_result", "argumanlar": {"job_id": "<iş>"}}], c)


# ---------------------------------------------------------------- dağıtım
AGIRLIK = [("ucuz", 30), ("h_soru", 18), ("h_zincir", 5), ("h_kok", 10), ("h_degisiklik", 8), ("h_konsey_kart", 7),
           ("h_konsey_sentez", 4), ("e_eksik", 8), ("e_onay", 3), ("e_yonlendirme", 4), ("e_kapsam", 1), ("e_ag", 2)]


def havuz_yukle(mm):
    aileler = {}
    with gzip.open(HAVUZ / f"{mm}.jsonl.gz", "rt", encoding="utf-8") as f:
        for l in f:
            k = json.loads(l)
            aileler.setdefault(k["aile"], []).append(k)
    return [sorted(v, key=lambda x: x["uye"]) for _, v in sorted(aileler.items())]


def parca_uret(paket, disla=None):
    mm, no, n = paket
    rng = random.Random(f"{TOHUM}-{mm}-{no}")
    aileler = havuz_yukle(mm)
    turler = [t for t, _ in AGIRLIK]
    w = [a for _, a in AGIRLIK]
    yol = CIKTI / mm / f"p{no:03d}.jsonl.gz"
    yol.parent.mkdir(parents=True, exist_ok=True)
    gorulen = set()
    say = 0
    with gzip.open(yol, "wt", encoding="utf-8", compresslevel=6) as f:
        while say < n:
            t = rng.choices(turler, w)[0]
            aile = rng.choice(aileler)
            kayit = rng.choice(aile)
            try:
                if t == "ucuz":
                    o = rng.choice(UCUZ[mm])(rng, mm)
                elif t == "h_degisiklik":
                    o = h_degisiklik(rng, mm, aile)
                elif t.startswith("h_"):
                    o = globals()[t](rng, mm, kayit)
                else:
                    o = globals()[t](rng, mm)
            except Exception as e:  # üretici hatası örneği bozmasın; sayılır
                o = None
                print("hata", mm, t, type(e).__name__, e, file=sys.stderr)
            if not o or o["id"] in gorulen or (disla is not None and o["id"] in disla):
                continue
            gorulen.add(o["id"])
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
            say += 1
    return mm, no, say


def tamamla(mm, hedef):
    """Parçalar arası tekrarları say; eksik kalan tekil örnek kadarını yeni bir parçaya (p9NN) yaz."""
    tekil = set()
    for f in sorted((CIKTI / mm).glob("p*.jsonl.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for s_ in fh:
                tekil.add(json.loads(s_)["id"])
    eksik = hedef - len(tekil)
    no = 900
    while (CIKTI / mm / f"p{no:03d}.jsonl.gz").exists():
        no += 1
    if eksik > 0:
        parca_uret((mm, no, eksik), disla=tekil)
    return len(tekil), max(0, eksik)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hedef", nargs=3, type=int, default=[1330000, 1250000, 1250000])
    ap.add_argument("--parca", type=int, default=50000)
    ap.add_argument("--is", dest="isci", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--yalniz", default=None, help="tek mimari (deneme)")
    ap.add_argument("--tamamla", action="store_true", help="yalnız parçalar arası tekrarları yeni örnekle tamamla")
    a = ap.parse_args()
    if a.tamamla:
        for mm, n in zip(("aerojet", "turbofan", "turbosaft"), a.hedef):
            if (not a.yalniz or mm == a.yalniz) and (CIKTI / mm).is_dir():
                print(mm, "tekil, eklenen:", tamamla(mm, n), flush=True)
        return
    isler = []
    for mm, n in zip(("aerojet", "turbofan", "turbosaft"), a.hedef):
        if a.yalniz and mm != a.yalniz:
            continue
        k = -(-n // a.parca)
        for i in range(k):
            isler.append((mm, i, min(a.parca, n - i * a.parca)))
    with Pool(a.isci) as p:
        for mm, no, say in p.imap_unordered(parca_uret, isler):
            print(mm, no, say, flush=True)
    for mm, n in zip(("aerojet", "turbofan", "turbosaft"), a.hedef):
        if (not a.yalniz or mm == a.yalniz) and (CIKTI / mm).is_dir():
            print(mm, "tekil, eklenen:", tamamla(mm, n), flush=True)


if __name__ == "__main__":
    main()
