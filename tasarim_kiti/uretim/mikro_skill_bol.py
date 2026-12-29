"""Mevcut kit skill'lerini (yanma_tasarimci_kiti/skills) bölüm başlıklarından mikro skill'lere böler.

Her mikro skill tek bir bölümdür (ör. 'Kanıt tablosu', 'Aday tasarım değişiklikleri'); küçük ajanlar yalnız işine
yarayan birkaç yüz kelimeyi okur. Çıktı: tasarim_kiti/skills/<mimari>/<grup>/<altgrup>/<id>/SKILL.md ve
tasarim_kiti/taksonomi_bolunen.json. Genel (mimariden bağımsız) 1D içerik 'ortak' mimariye gider.

    python mikro_skill_bol.py
"""
import json
import re
import shutil
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
KAYNAK = KOK.parent / "yanma_tasarimci_kiti" / "skills"
HEDEF = KOK / "skills"
EN_AZ_KELIME = 45
ARAC_NOTU = ("> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından "
             "`yanma-hesap_combustor` aracıyla çalıştırılır: `{\"komut\": \"run\", \"argumanlar\": "
             "[\"requirements/<ad>.json\", \"-o\", \"runs/<ad>\"]}`. Araç yoksa ya da hata verirse formülü koda dökme; "
             "dur ve bildir.")

# eski kategori/skill -> (mimari, grup, altgrup)
def yerlestir(kat: str, skill: str):
    if kat == "1d-boyutlandirma":
        return "ortak", "tasarim", {"isterler-ve-calisma-noktalari": "isterler", "termodinamik-far-alev": "termo",
                                    "referans-boyutlandirma": "boyut", "hava-dagilimi-ve-bolgeler": "hava",
                                    "delik-ve-jet-tasarimi": "delik", "swirler-ve-yakit-enjeksiyonu": "swirler",
                                    "liner-sogutma-ve-duvar-sicakligi": "sogutma", "performans-ve-emisyon": "performans",
                                    "mimariye-gore-farklar": "mimari"}[skill]
    if kat == "3d-cfd":
        return "aerojet", "analiz", "cfd"
    if kat == "mesher":
        return "aerojet", "analiz", "ag"
    if kat == "workbench-mcp":
        return "aerojet", "analiz", "workbench"
    if kat == "mitcad":
        if skill in ("delik-sirasi-degisikligi", "swirler-ve-kubbe-degisikligi", "revizyon-kaydetme-step-disa-aktarma"):
            return "aerojet", "degisiklik", "cad-degisiklik"
        return "aerojet", "cad", "mitcad"
    if kat == "kok-neden":
        return "aerojet", "kok-neden", "yontem" if skill in ("kok-neden-yontemi", "sayisal-guvenilirlik") else "belirti"
    if kat == "ortak":
        return "ortak", "yontem", "kural"
    raise KeyError(kat)


ONEK = {"ortak": "or", "aerojet": "aj", "turbofan": "tf", "turbosaft": "ts"}
KISA = {"tasarim": "t", "analiz": "a", "cad": "c", "degisiklik": "d", "kok-neden": "k", "yontem": "y"}
TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def slug(s: str, n: int = 22) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.translate(TR).lower()).strip("-")
    return s[:n].rstrip("-") or "bolum"


def frontmatter(md: str):
    m = re.match(r"---\n(.*?)\n---\n", md, re.S)
    meta = dict(re.findall(r"^(\w+):\s*(.*)$", m.group(1), re.M)) if m else {}
    return meta, md[m.end():] if m else md


def bol(govde: str):
    baslik = re.search(r"^# (.+)$", govde, re.M)
    parcalar = re.split(r"^## ", govde, flags=re.M)
    giris = parcalar[0]
    bolumler = []
    for p in parcalar[1:]:
        ad, _, metin = p.partition("\n")
        bolumler.append([ad.strip(), metin.strip()])
    # kısa bölümleri öncekine kat
    birlesik = []
    for ad, metin in bolumler:
        if birlesik and len(metin.split()) < EN_AZ_KELIME:
            birlesik[-1][1] += f"\n\n### {ad}\n{metin}"
        else:
            birlesik.append([ad, metin])
    giris_metin = re.sub(r"^# .+$", "", giris, flags=re.M).strip()
    return (baslik.group(1).strip() if baslik else ""), giris_metin, birlesik


def main():
    if HEDEF.exists():
        for d in HEDEF.rglob("SKILL.md"):
            if (d.parent / ".bolunen").exists():
                shutil.rmtree(d.parent)
    kayit = []
    for skill_md in sorted(KAYNAK.glob("*/*/SKILL.md")):
        kat, ad = skill_md.parent.parent.name, skill_md.parent.name
        mimari, grup, alt = yerlestir(kat, ad)
        meta, govde = frontmatter(skill_md.read_text(encoding="utf-8"))
        baslik, giris, bolumler = bol(govde)
        if not bolumler:
            bolumler = [["Tümü", giris]]
            giris = ""
        aile = []
        for i, (bad, metin) in enumerate(bolumler):
            sid = f"{ONEK[mimari]}-{KISA[grup]}-{slug(ad, 18)}-{slug(bad, 18)}"[:64].rstrip("-")
            if sid in {k["id"] for k in kayit}:
                sid = f"{sid[:60]}-{i}"
            aile.append((sid, bad, metin))
        for sid, bad, metin in aile:
            kardes = ", ".join(f"`{k}`" for k, _, _ in aile if k != sid)
            aciklama = f"{baslik}: {bad}. {meta.get('description', '')}"[:300].replace('"', "'")
            ic = [f"---\nname: {sid}\ndescription: \"{aciklama}\"\n---\n", f"# {baslik} — {bad}\n",
                  f"Mimari: {mimari} · Grup: {grup} / {alt}. Aynı konunun diğer parçaları: {kardes}.\n"]
            if giris and bad == aile[0][1]:
                ic.append(giris + "\n")
            ic.append(metin + "\n")
            if "python -m combustor" in metin and "yanma-hesap_combustor" not in metin:
                ic.append(ARAC_NOTU + "\n")
            d = HEDEF / mimari / grup / alt / sid
            d.mkdir(parents=True, exist_ok=True)
            (d / "SKILL.md").write_text("\n".join(ic), encoding="utf-8")
            (d / ".bolunen").write_text(f"{kat}/{ad}", encoding="utf-8")
            kayit.append({"id": sid, "mimari": mimari, "grup": grup, "altgrup": alt, "baslik": f"{baslik} — {bad}",
                          "kaynak": f"{kat}/{ad}", "kelime": len(metin.split())})
    (KOK / "taksonomi_bolunen.json").write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(kayit), "mikro skill;", sum(k["kelime"] for k in kayit), "kelime")




def mimari_skilleri_yaz():
    """mimari_skill_kaynak.py içeriğini mikro skill olarak yazar; taksonomiye ekler."""
    import mimari_skill_kaynak as M
    kayit = json.loads((KOK / "taksonomi_bolunen.json").read_text(encoding="utf-8"))
    for mimari, grup, alt, sl, baslik, aciklama, govde in M.K:
        sid = f"{ONEK[mimari]}-{KISA[grup]}-{sl}"[:64]
        d = HEDEF / mimari / grup / alt / sid
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"---\nname: {sid}\ndescription: \"{aciklama}\"\n---\n\n# {baslik}\n\n"
                                    f"Mimari: {mimari} · Grup: {grup} / {alt}.\n\n{govde}", encoding="utf-8")
        (d / ".bolunen").write_text("mimari_skill_kaynak", encoding="utf-8")
        kayit.append({"id": sid, "mimari": mimari, "grup": grup, "altgrup": alt, "baslik": baslik,
                      "kaynak": "mimari_skill_kaynak", "kelime": len(govde.split())})
    (KOK / "taksonomi.json").write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(kayit), "mikro skill toplam")


if __name__ == "__main__":
    # Dağıtılan kitte eski kit (yanma_tasarimci_kiti/skills) yoktur: bölünmüş skill'ler ve
    # taksonomi_bolunen.json olduğu gibi korunur, yalnız mimari_skill_kaynak.py yeniden yazılır.
    if KAYNAK.is_dir() and any(KAYNAK.glob("*/*/SKILL.md")):
        main()
    else:
        print("eski kit kaynağı yok:", KAYNAK, "- bölünmüş skill'ler korunuyor")
    mimari_skilleri_yaz()
