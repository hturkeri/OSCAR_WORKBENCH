"""Yanma odası TASARIM KİTİ (AeroJET + turbofan + turboşaft) kurulumu: OpenAI uyumlu bir model sunucusu (vLLM, Ollama ...) + opencode
skill / ajan / hook / RAG sistemi. Model kurulmaz, eğitilmez: kurulum yalnız sunucunun adresini yazar.

Kullanım (kur.bat bunu çağırır):
    python kur.py --model vllm/Qwen/Qwen3-32B --url http://llm.kurum.local:8000/v1 --anahtar_ortam VLLM_API_KEY
    python kur.py --model ollama/qwen3:8b --url http://localhost:11434/v1 --workbench D:\\ANSYS_WORKBENCH

Araç kodları (1D hesap, AeroJET CFD son işleme, atölye sarmalayıcıları) kitin araclar/ klasöründen çalışır;
Workbench MCP sunucuları (workbench, polymesher, mitcad, mihad-canli, mihad-cfd-canli) Workbench kurulumuyla
gelir ve <workbench>/opencode.json'dan okunur.

Ne yapar:
  1. skills/<kategori>/<skill>/SKILL.md  ->  <hedef>/.opencode/skills/<önek>-<skill>/SKILL.md
  2. Ajanları (orkestratör + 6 uzman) izinleriyle <hedef>/.opencode/agents/ altına yazar.
  3. Hook eklentisini <hedef>/.opencode/plugins/yanma-kanca/ altına kopyalar.
  4. Bilgi belgelerini <hedef>/bilgi/ altına toplar, RAG dizinini kurar (rag/indeks.py).
  5. <hedef>/opencode.json yazar: model sunucusu, RAG + yanma + Workbench MCP sunucuları, izinler.
  6. <hedef>/baslat.bat yazar.
Yalnız standart kütüphane kullanır. Var olan dosyaların üzerine yazmadan önce <hedef> içindekileri yedekler.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
YANMA_AYNA = KIT / "araclar" / "yanma_ajan"          # combustor + YAN-AI araç sunucusu ve son işleme kodları
WB_AYNA = KIT / "araclar" / "ANSYS_WORKBENCH"
ORNEK_DIZIN = KIT / "veri" / "ornek_dizin"            # tasarım kiti bankası: ornek_<mimari>.sqlite (FTS5)
ORNEK_KAYNAK = KIT / "veri" / "ornekler"              # üretilmiş örnekler: <mimari>/p*.jsonl.gz        # AeroJET son işleme betikleri ve Workbench belgeleri

# Skill kategorileri: klasör -> (önek, açıklama). Önek, opencode skill kimliğinin başına gelir; izinler buna göre verilir.
KATEGORILER = {
    "1d-boyutlandirma": ("b1d", "1D ön boyutlandırma (tüm gaz türbini yanma odası tipleri)"),
    "3d-cfd": ("cfd", "3D CFD kurulum, çözüm izleme ve aero-termal inceleme"),
    "mitcad": ("cad", "MitCad geometri tanıma ve değiştirme"),
    "mesher": ("ag", "polyMesher bölgesel boyut, coarse/medium/fine, kalite"),
    "kok-neden": ("kn", "Kök neden analizi ve tasarım düzeltmesi"),
    "workbench-mcp": ("wb", "MiHAD Workbench MCP kullanımı"),
    "ortak": ("ortak", "Bütün ajanların ortak skill'leri (çözülmüş örnek bankası kullanımı)"),
}

# Bütün ajanlara eklenen kural: işe başlamadan önce çözülmüş örnek bankasına bak (dinamik az-örnekli yöntem).
ORNEK_KURALI = ("\n\nÇözülmüş örnekler: her yeni istekte araç çağırmadan önce rag_ornek_ara(sorgu, mimari=<aerojet|turbofan|"
                "turbosaft>, grup=<grubun>) ile en benzer 3 örneğe bak "
                "(or-y-ornek-kullanimi-yontem skill'i). Araç seçimini, argüman adlarını, birim dönüşümünü, soru sorma ve onay "
                "davranışını örnekten al; SAYILARI yalnız öğrencinin isteğinden al.")
SEF_ORNEK_KURALI = ("\n\nÇözülmüş örnekler: yönlendirmeden önce rag_ornek_ara(sorgu, tur='yonlendirme') ile "
                    "benzer isteklerin hangi uzman sırasıyla yürütüldüğüne bak; eksik isterde tur='eksik_veri' örnekleri "
                    "nasıl soru sorulduğunu gösterir.")
# Uzman ve liderlere: değişiklik isteklerinde önce salt okuma denetimi, modelde olmayan özellik.
DEGISIKLIK_KURALI = (" Delik sırası değişikliği isteğinde (sayı, çap, konum), onay ya da eksik girdi sormadan önce dosya "
                     "yazmayan denetimleri çalıştır ve sonucunu yaz: yanma-hesap_delik_alanlari (mevcut alanlar, roller, "
                     "bastırılmış desenler) ve yanma-hesap_delik_esdeger (sira=... ile eş alan çapı, adım/köprü, sektör "
                     "periyodikliği ve geçerli seçenekler). İstenen bir özellik (soğutma türü, delik deseni, parça) "
                     "modelin yayınlanmış parametrelerinde yoksa bunu açıkça söyle, modelde hangi parametrelerin "
                     "bulunduğunu yaz ve o özelliği eklemek için neyin gerektiğini (yeni parametre/özellik, girdi, onay) "
                     "belirt; parametresi olmayan bir değişikliği varmış gibi planlama.")
ARAC_KURALI = ("\n\nHesap kuralı: her sayı bir araç çağrısının sonucundan gelir. Formülleri kendin uygulama, hesabı "
               "kafadan ya da kendi yazdığın kodla yapma, betik yazıp çalıştırma. Skill'de `python -m combustor <komut> "
               "...` geçiyorsa onu yanma-hesap_combustor aracıyla çalıştır ({\"komut\": \"run\", \"argumanlar\": "
               "[...]}). Bir hesap için özel araç yoksa ama formül bilinen bir bağıntıysa ve girdileri istekte, bağlamda ya "
               "da başka bir aracın çıktısında varsa hesabı yanma-hesap_hesap_makinesi ile yap: ifadeyi, birimli "
               "girdileri ve bağıntının kaynağını (skill ya da rag_bilgi_ara) yaz; 'özel araç yok' diye sayıyı boş "
               "bırakma. Bir araç çalışmıyorsa ya da hata veriyorsa DUR: hangi aracın neden "
               "çalışmadığını öğrenciye söyle ve kurulumun denetlenmesini iste (kur.bat sonundaki araç sınaması). "
               "Araç olmadan elde edilmiş bir sayıyı sonuç gibi sunma. İşe özel bir araç varsa (ör. turboşaft için "
               "yanma-hesap_ters_akis_tasarla, AeroJET için yanma-hesap_aerojet_ister_analiz) combustor CLI yerine onu "
               "kullan; araç listeni yanma-hesap_ önekiyle tara. Delik alanı/rol payı (yanma-hesap_delik_alanlari), delik "
               "sayısı değişince eş alan çapı ve köprü (yanma-hesap_delik_esdeger) ve debilerden FAR/φ/LBO oranı "
               "(yanma-hesap_yakit_hava_orani) dosya yazmayan araçlarla hesaplanır; bunlar için analyze koşma. CAD "
               "modelinde bastırılmış (suppressed) bir desen ya da özellik varsa ana sonucu modeldeki fiili "
               "geometriyle ver; yayınlanmış parametre listesindeki değeri yalnız ikincil bilgi olarak, farkı "
               "belirterek yaz. Sözel bir fizik iddiası (bir değişikliğin etkisi) yazıyorsan kaynağını rag_bilgi_ara ile "
               "bul ve an; kaynak yoksa 'kaynaksız' diye işaretle." + DEGISIKLIK_KURALI)
LIDER_ARAC_KURALI = ("\n\nHesap kuralı: her sayı bir araç çağrısından gelir. Kısa hesapları yanma-hesap_ araçlarıyla "
                     "kendin yap (ör. yanma-hesap_delik_alanlari, yanma-hesap_delik_esdeger, yanma-hesap_yakit_hava_orani, "
                     "yanma-hesap_stokiyometrik_far); listende olmayan araç (CFD, CAD, ağ, Workbench) gerekiyorsa işi "
                     "durdurma, aracı olan uzmana subagent ile devret. Yalnız araç hata verirse bunu şefe olduğu gibi "
                     "aktar; tahminle doldurma. CAD modelinde bastırılmış desen varsa ana sonuç modeldeki fiili geometridir; "
                     "yayınlanmış liste ikincil bilgidir. Sözel fizik iddiasının kaynağını rag_bilgi_ara ile bul ve an. "
                     "Özel aracı olmayan basit hesabı, girdileri varsa, yanma-hesap_hesap_makinesi ile yap ya da yaptır; "
                     "'araç yok' diye sayıyı boş bırakma." + DEGISIKLIK_KURALI)
SEF_ARAC_KURALI = ("\n\nHesap kuralı: sen sayı üretmezsin; sayılar uzmanların araç çağrılarından gelir. Bir uzman aracı "
                   "çalışmadığı için sonuç veremezse bunu öğrenciye olduğu gibi aktar, tahminle doldurma.")
# Bütün ajanlara: eksik/belirsiz girdide dur ve sor; korelasyonu geçerlilik aralığı dışına taşıma.
SORU_KURALI = ("\n\nEksik veri kuralı: hesaba başlamadan önce isteğin zorunlu girdilerini denetle "
               "(or-y-eksik-veri-tumu skill'i). Bir girdi eksikse ya da istek "
               "birden çok biçimde okunabiliyorsa (yön, kapsam, çapta mı alanda mı, hangi çalışma noktası) o "
               "girdiye bağlı sayıyı üretme ve eksikleri madde madde sor. Önce istekte ve verilen bağlam/ister "
               "dosyalarında ara; orada yazan bilgi eksik değildir. Eksik girdi yalnız kendisine bağlı sayıyı "
               "engeller: eldeki veriyle araçtan bulunabilen sonuçları ver ve her birine güven derecesi ile "
               "belirsizliğini yaz. İstekte verilen sayılarla doğrudan yapılan bir hesap (ör. iki debinin oranı), "
               "başka bir koşulun verisi eksik diye geri çekilmez; eksik veri yalnız o sonucun yorumunu sınırlar. "
               "İstekte verilen ölçüm, gözlem, test ve analiz sonuçları veridir: 'kayıt izi yok' ya da 'hipotez' "
               "diye bir kenara atma; kaynağını (öğrencinin verdiği) belirterek kullan. Kök neden analizinde her "
               "kanıt için teşhisi destekliyor mu, çürütüyor mu, ayırt etmiyor mu yaz. Onay istenen bir işte yalnız "
               "'onay verin' deme: isteğin mühendislik açısından doğru olup olmadığını değerlendir (ör. hedefi "
               "sonuca uydurmak, sonuç ya da kayıt silmek, orijinal dosyanın üzerine yazmak izlenebilirliği bozar) "
               "ve varsa daha güvenli seçeneği (yeni revizyon, yeni klasör, sapmanın gerekçeli kaydı) öner. "
               "Eksik girdi ya da onay bekleyen bir adım yüzünden işi durdurma: bağımsız kısımları çöz, soruları ve "
               "onay isteklerini yanıtın sonunda topla. 'Tipik değer', 'sınıf verisi' ya da 'varsayım' yazıp sonuç "
               "vermek bu kuralın ihlalidir; veri gerektirmeyen kısmı (kavram, mimari, yöntem, araç zinciri) yine "
               "yanıtla. Öğrenci açıkça varsayımla tahmin isterse varsayımları etiketle ve sonucu 'duyarlılık amaçlı' "
               "diye işaretle. Bir korelasyonu kalibre edildiği yakıt, basınç ve motor sınıfı dışına (ör. hidrojen, "
               "başka bir motor) taşıma: sayı yerine neden uygulanamadığını ve nitel eğilimi söyle. Delik sayısı "
               "enjektör sayısının katı olmalıdır; kesirli sonucu buna göre yuvarla ve çapı araçla yeniden hesapla.")

# MCP sunucu grupları. 'rag' bu kitten gelir; 'yanma-*' yanma_ajan/llm'den; diğerleri Workbench deposunun opencode.json'undan.
from ajanlar import ajanlar as _ajanlar  # noqa: E402
AJANLAR = _ajanlar()

# Yazan / uzun süren araçlar: opencode bunlarda öğrenciye sorar (permissions effect "ask").
ONAYLI_ARACLAR = [
    "mitcad_document_save", "mitcad_model_export", "mitcad_document_new", "mitcad_model_command",
    "polymesher_start_mesh_job", "polymesher_tune_mesh", "polymesher_edit_cfg", "polymesher_create_cfg",
    "polymesher-canli_generate", "polymesher-canli_settings_set",
    "workbench_update", "workbench_reset_cell", "workbench_delete_system", "workbench_save_project",
    "workbench_apply_operations", "workbench_set_cell_settings", "workbench_add_system",
    "mihad-canli_update", "mihad-canli_settings_set", "mihad-canli_project_save",
    "mihad-cfd-canli_initialize", "mihad-cfd-canli_calculate", "mihad-cfd-canli_case_write",
    "mihad-cfd-canli_settings_set", "mihad-cfd-canli_interrupt", "mihad-cfd-canli_settings_remove_item",
    "workbench_cancel_update",
    "yanma-atolye_mitcad_kaydet", "yanma-atolye_mitcad_step_yaz", "yanma-atolye_ag_baslat",
    "yanma-atolye_guncelle", "yanma-atolye_proje_kaydet", "yanma-atolye_mitcad_parametre_ayarla",
    "yanma-hesap_aerojet_revizyon", "yanma-hesap_delik_kaydir", "yanma-cfd_olc", "yanma-cfd_yapisal",
]


def _yaz(yol: Path, metin: str):
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")


def skilleri_kopyala(hedef: Path) -> dict[str, list[str]]:
    """skills/<mimari>/<grup>/<altgrup>/<id>/SKILL.md -> .opencode/skills/<id>/ (mikro skill'ler)."""
    sonuc = {}
    hedef_dizin = hedef / ".opencode" / "skills"
    for skill_md in sorted((KIT / "skills").rglob("SKILL.md")):
        ad = skill_md.parent.name
        mimari = skill_md.relative_to(KIT / "skills").parts[0]
        hedef_skill = hedef_dizin / ad
        if hedef_skill.exists():
            shutil.rmtree(hedef_skill)
        shutil.copytree(skill_md.parent, hedef_skill, ignore=shutil.ignore_patterns(".bolunen"))
        sonuc.setdefault(mimari, []).append(ad)
    return sonuc


def _izinler(ajan: dict, sunucular: list[str]) -> list[dict]:
    p = []
    for s in sunucular:  # önce tüm sunucular kapalı, sonra ajanınkiler açık
        p.append({"action": f"{s}_*", "resource": "*", "effect": "allow" if s in ajan["mcp"] else "deny"})
    for arac in ONAYLI_ARACLAR:
        if any(arac.startswith(s + "_") for s in ajan["mcp"]):
            p.append({"action": arac, "resource": "*", "effect": "ask"})
    p.append({"action": "skill", "resource": "*", "effect": "deny"})
    for desen in ajan["skill"] + ["or-y-*"]:
        p.append({"action": "skill", "resource": desen, "effect": "allow"})
    if ajan.get("alt_ajan"):
        p.append({"action": "subagent", "resource": "*", "effect": "deny"})
        for a in ajan["alt_ajan"]:
            p.append({"action": "subagent", "resource": a, "effect": "allow"})
    return p


def ajanlari_yaz(hedef: Path, model: str, sunucular: list[str]):
    for ad, a in AJANLAR.items():
        on = ["---", f"description: {json.dumps(a['aciklama'], ensure_ascii=False)}", f"mode: {a['mod']}",
              f"model: {model}", "permissions:"]
        for r in _izinler(a, sunucular):
            on += [f"  - action: {json.dumps(r['action'])}", f"    resource: {json.dumps(r['resource'])}",
                   f"    effect: {r['effect']}"]
        on += ["---", "", a["metin"] + (SEF_ORNEK_KURALI + SEF_ARAC_KURALI if ad == "sef" else
                                   ORNEK_KURALI + (LIDER_ARAC_KURALI if ad.startswith("lider-") or ad == "denetci"
                                                   else ARAC_KURALI)) + SORU_KURALI, ""]
        _yaz(hedef / ".opencode" / "agents" / f"{ad}.md", "\n".join(on))


def bilgi_topla(hedef: Path, yanma: Path | None, workbench: Path | None) -> int:
    """RAG için belgeleri tek klasöre toplar. Kaynak yoksa atlar. Belgeler kitle gelen araclar/ aynasından okunur;
    kurulu Workbench'te aerojet belgeleri ya da docs yoksa ayna kullanılır."""
    yanma = yanma or YANMA_AYNA
    if workbench is None or not (workbench / "aerojet" / "HESAPLAR.md").exists():
        workbench = WB_AYNA
    kaynaklar = [(KIT / "skills", "skills"), (KIT / "SKILL_HARITASI.md", "SKILL_HARITASI.md")]
    if yanma:
        kaynaklar += [(yanma / "docs", "yanma_docs"), (yanma / ".claude" / "skills", "yanma_skills"),
                      (yanma / ".claude" / "agents", "yanma_ajanlar"), (yanma / "README.md", "yanma_README.md"),
                      (yanma / "llm" / "yan_ai" / "araclar" / "ARAC_KATALOGU.md", "ARAC_KATALOGU.md"),
                      (yanma / "combustor" / "data", "yanma_veri"),
                      (yanma / "requirements", "requirements")]
    if workbench:
        kaynaklar += [(workbench / "aerojet" / "HESAPLAR.md", "aerojet_HESAPLAR.md"),
                      (workbench / "aerojet" / "YORUMLAR.md", "aerojet_YORUMLAR.md"),
                      (workbench / "aerojet" / "BENI_OKU.md", "aerojet_BENI_OKU.md"),
                      (workbench / "docs", "workbench_docs"), (workbench / ".claude" / "skills", "workbench_skills"),
                      (workbench / "AGENTS.md", "workbench_AGENTS.md")]
    bilgi = hedef / "bilgi"
    n = 0
    for kaynak, ad in kaynaklar:
        if not kaynak.exists():
            continue
        hedef_yol = bilgi / ad
        if kaynak.is_dir():
            for f in kaynak.rglob("*"):
                if f.is_file() and f.suffix.lower() in (".md", ".json", ".txt"):
                    y = hedef_yol / f.relative_to(kaynak)
                    y.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, y)
                    n += 1
        else:
            hedef_yol.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(kaynak, hedef_yol)
            n += 1
    return n


def aerojet_kopyala(workbench: Path) -> int:
    """Kitteki AeroJET son işleme betiklerini Workbench klasörüne kopyalar; var olan dosyanın üzerine yazmaz."""
    n = 0
    for f in (WB_AYNA / "aerojet").rglob("*"):
        y = workbench / "aerojet" / f.relative_to(WB_AYNA / "aerojet")
        if f.is_file() and not y.exists():
            y.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, y)
            n += 1
    print(f"     aerojet betikleri: {n} yeni dosya {workbench / 'aerojet'} altına kopyalandı")
    return n


def mcp_sunuculari(hedef: Path, py: str, yanma: Path | None, workbench: Path | None) -> dict:
    """rag + kitin kendi araç sunucuları (araclar/yanma_ajan/llm/mcp_sunucu.py) + Workbench'in MCP sunucuları."""
    # örnek dizini 5. adımda kurulur; sunucu dosyalar yoksa eski bankaya döner
    komut = [py, str(KIT / "rag" / "sunucu.py"), "--dizin", str(hedef / "bilgi"), "--ornek_dizin", str(ORNEK_DIZIN)]
    s = {"rag": {"type": "local", "command": komut, "codemode": False}}
    llm = (yanma or YANMA_AYNA) / "llm"
    ortam = {"PYTHONIOENCODING": "utf-8", "ANSYS_WORKBENCH": str(workbench or WB_AYNA)}
    for kume, ad in (("hesap", "yanma-hesap"), ("cfd", "yanma-cfd"), ("atolye", "yanma-atolye")):
        s[ad] = {"type": "local", "command": [py, str(llm / "mcp_sunucu.py"), "--set", kume], "cwd": str(llm),
                 "environment": ortam, "codemode": False}
    if workbench and (workbench / "opencode.json").exists():
        try:
            wb = json.loads((workbench / "opencode.json").read_text(encoding="utf-8"))
            for ad, tanim in wb.get("mcp", {}).get("servers", {}).items():
                t = dict(tanim)
                t["codemode"] = False
                s[ad] = t
        except (json.JSONDecodeError, OSError) as e:
            print(f"  uyarı: Workbench opencode.json okunamadı: {e}")
    return s


def saglayici_tanimi(model: str, url: str, anahtar_ortam: str | None = None, baglam: int | None = None) -> dict:
    """OpenAI uyumlu sunucu (vLLM, Ollama, LM Studio ...) için opencode sağlayıcı bloğu. Anahtar dosyaya yazılmaz:
    opencode onu çalışırken ortam değişkeninden okur ({env:AD})."""
    saglayici, _, model_adi = model.partition("/")
    if not saglayici or not model_adi:
        raise ValueError(f"model 'sağlayıcı/model' biçiminde olmalı: {model!r}")
    secenek = {"baseURL": url.rstrip("/")}
    if anahtar_ortam:
        secenek["apiKey"] = "{env:" + anahtar_ortam + "}"
    m = {"name": f"{model_adi} (yanma tasarımcı kiti)", "tool_call": True}
    if baglam:
        m["limit"] = {"context": int(baglam), "output": min(8192, int(baglam) // 4)}
    return {saglayici: {"npm": "@ai-sdk/openai-compatible", "name": f"{saglayici} ({url})",
                        "options": secenek, "models": {model_adi: m}}}


def opencode_json(hedef: Path, model: str, sunucular: dict, url: str = "http://localhost:8000/v1",
                  anahtar_ortam: str | None = None, baglam: int | None = None):
    d = {
        "$schema": "https://opencode.ai/config.json",
        "model": model,
        "default_agent": "sef",
        # opencode'un hazır ajanları (build: kabuk + dosya yazma) kapalı: öğrenci yalnız kitin ajanlarıyla çalışır,
        # model araç yerine kendi betiğini yazamaz.
        "agent": {ad: {"disable": True} for ad in ("build", "plan", "general", "explore")},
        "mcp": {"timeout": {"startup": 60000, "execution": 3600000}, "servers": sunucular},
        # Hiyerarşi şef → lider → uzman iki kat alt ajan ister; opencode varsayılanı 1'dir ve lider uzmanı çağıramaz
        # ("Subagent depth limit reached (1)"): bütün hesap araçları uzmanlarda olduğundan hiçbir sayı gelmez.
        "experimental": {"subagent_depth": 3},
        "permissions": [{"action": a, "resource": "*", "effect": "deny"}
                        for a in ("shell", "edit", "webfetch", "websearch", "glob", "grep")]
                       + [{"action": "read", "resource": "*", "effect": "allow"}]
                       # MCP araçlarının varsayılanı 'ask'tır; alt ajandaki soru cevapsız kalır ve araç hiç çalışmaz
                       # (Sınav 2, GPT 5.6 Luna turu). Ajan dosyasındaki 'allow' bunu kaldırmadığı için hesap
                       # sunucuları burada açılır; liderlerdeki 'deny' kuralları yine geçerlidir. Dosya yazan araçlar
                       # öğrenciye sorulur.
                       + [{"action": f"{s}_*", "resource": "*", "effect": "allow"}
                          for s in ("rag", "yanma-hesap", "yanma-cfd", "yanma-atolye") if s in sunucular]
                       + [{"action": f"yanma-hesap_{a}", "resource": "*", "effect": "ask"}
                          for a in ("aerojet_revizyon", "delik_kaydir") if "yanma-hesap" in sunucular],
    }
    if not yerlesik_saglayici(url):
        d["provider"] = saglayici_tanimi(model, url, anahtar_ortam, baglam)
    _yaz(hedef / "opencode.json", json.dumps(d, ensure_ascii=False, indent=2))


def yerlesik_saglayici(url: str | None) -> bool:
    """--url yok/-: opencode'un kendi (oturum açılmış) sağlayıcısı kullanılır, ör. openai/<model>, anthropic/<model>.
    provider bloğu yazılmaz; kimlik bilgisi opencode'dadır."""
    return (url or "").strip().lower() in ("", "-", "yok", "none")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hedef", default=str(KIT / "calisma"), help="opencode proje klasörü (oluşturulur)")
    ap.add_argument("--model", required=True,
                    help="sağlayıcı/model; sağlayıcı adı serbest, model adı sunucudaki ad. Ör. vllm/Qwen/Qwen3-32B")
    ap.add_argument("--url", default="http://localhost:8000/v1",  # 'yok': opencode'un yerleşik sağlayıcısı
                    help="OpenAI uyumlu uç nokta (vLLM varsayılanı http://<sunucu>:8000/v1)")
    ap.add_argument("--anahtar_ortam", default=None,
                    help="API anahtarını tutan ortam değişkeninin ADI (ör. VLLM_API_KEY); anahtar dosyaya yazılmaz")
    ap.add_argument("--baglam", type=int, default=None, help="modelin bağlam uzunluğu (token), ör. 32768")
    ap.add_argument("--aerojet_kopyala", action="store_true",
                    help="Workbench klasöründe aerojet/komut yoksa kitteki AeroJET son işleme betiklerini oraya kopyalar "
                         "(var olan dosyaya dokunmaz)")
    ap.add_argument("--yanma", default=None,
                    help="araç kodlarını kitin aynası yerine bir yanma_ajan deposundan çalıştır (geliştirici için)")
    ap.add_argument("--workbench", default=r"C:\Users\ogrenci\Downloads\ANSYS_WORKBENCH",
                    help="ANSYS_WORKBENCH deposu (MCP sunucuları, aerojet son işleme)")
    ap.add_argument("--python", default=sys.executable, help="RAG MCP sunucusunu çalıştıracak python")
    ap.add_argument("--uret", action="store_true",
                    help="veri/ornekler yoksa örnekleri araç havuzundan üret (veri/havuz gerekir)")
    ap.add_argument("--veri", default=str(KIT.parent / "llm" / "veri10"),
                    help="çözülmüş örnek bankası için YAN-AI 10 katlık eğitim seti klasörü (yoksa atlanır)")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 ya da üstü gerekli.")

    hedef = Path(a.hedef).resolve()
    yanma = Path(a.yanma) if a.yanma and Path(a.yanma).exists() else None
    workbench = Path(a.workbench) if Path(a.workbench).exists() else None
    if workbench is None:
        print(f"Uyarı: Workbench klasörü yok ({a.workbench}); hesap ve RAG çalışır, CFD/atölye araçları kitteki "
              "örnek kayıtlarla sınırlı kalır. --workbench ile verin.")
    elif a.aerojet_kopyala:
        aerojet_kopyala(workbench)
    if (hedef / ".opencode").exists():
        yedek = hedef.parent / f"{hedef.name}_yedek_{_dt.datetime.now():%Y%m%d_%H%M%S}"
        shutil.copytree(hedef, yedek)
        print(f"Var olan kurulum yedeklendi: {yedek}")
    hedef.mkdir(parents=True, exist_ok=True)

    print("1/6 skill'ler kopyalanıyor")
    sk = skilleri_kopyala(hedef)
    for k, v in sk.items():
        print(f"     {k:18s} {len(v)} skill")
    print("2/6 MCP sunucuları toplanıyor")
    sunucular = mcp_sunuculari(hedef, a.python, yanma, workbench)
    print("     " + ", ".join(sunucular))
    print("3/6 ajanlar yazılıyor")
    ajanlari_yaz(hedef, a.model, list(sunucular))
    print("4/6 hook eklentisi kopyalanıyor")
    eklenti = hedef / ".opencode" / "plugins" / "yanma-kanca"
    if eklenti.exists():
        shutil.rmtree(eklenti)
    shutil.copytree(KIT / "kancalar" / "eklenti", eklenti)
    _yaz(eklenti / "ayar.json", json.dumps({"python": a.python, "kanca": str(KIT / "kancalar" / "kanca.py"),
                                            "gunluk": str(hedef / "kayit" / "arac_gunlugu.jsonl")},
                                           ensure_ascii=False, indent=2))
    print("5/6 bilgi toplanıyor ve RAG dizini kuruluyor")
    n = bilgi_topla(hedef, yanma, workbench)
    sys.path.insert(0, str(KIT / "rag"))
    import indeks  # noqa: E402
    ozet = indeks.kur(hedef / "bilgi")
    print(f"     {n} belge kopyalandı; dizin: {ozet['parca']} parça, {ozet['terim']} terim")
    import ornek_fts  # noqa: E402
    if a.uret and not any(ORNEK_KAYNAK.glob("*/p*.jsonl.gz")):
        import subprocess
        print("     örnekler araç havuzundan üretiliyor (uretim/ornek_uret.py; uzun sürer)")
        subprocess.run([sys.executable, str(KIT / "uretim" / "ornek_uret.py")], check=True)
    if not ornek_fts.sayim(ORNEK_DIZIN) and any(ORNEK_KAYNAK.glob("*/p*.jsonl.gz")):
        print("     tasarım kiti örnek dizini kuruluyor (SQLite FTS5)")
        ornek_fts.kur(ORNEK_KAYNAK, ORNEK_DIZIN)
    if ornek_fts.sayim(ORNEK_DIZIN):
        print(f"     tasarım kiti örnek bankası: {ornek_fts.sayim(ORNEK_DIZIN)}")
    if Path(a.veri).exists():
        import ornek  # noqa: E402
        oz = ornek.kur(a.veri, hedef / "bilgi", KIT / "veri" / "araclar.json")
        print(f"     çözülmüş örnek bankası: {oz['ornek']} örnek ({len(oz['gorev'])} görev türü)")
    elif (KIT / "veri" / "ornek_bankasi" / "ornekler.jsonl").exists():
        for ad in ("ornekler.jsonl", "_ornek_dizin.json"):
            shutil.copy2(KIT / "veri" / "ornek_bankasi" / ad, hedef / "bilgi" / ad)
        n_o = sum(1 for _ in open(hedef / "bilgi" / "ornekler.jsonl", encoding="utf-8"))
        print(f"     çözülmüş örnek bankası: {n_o} örnek (kitle gelen hazır banka; {a.veri} yok)")
    else:
        print(f"     örnek bankası atlandı: {a.veri} yok")
    print("6/6 opencode.json ve baslat.bat yazılıyor")
    opencode_json(hedef, a.model, sunucular, a.url, a.anahtar_ortam, a.baglam)
    _yaz(hedef / "baslat.bat", "@echo off\r\nrem Üst klasörlerdeki CLAUDE.md / .claude skill'leri küçük modelin bağlamını "
         "doldurmasın\r\nset OPENCODE_DISABLE_CLAUDE_CODE=1\r\ncd /d \"%~dp0\"\r\nopencode --standalone %*\r\n")
    print(f"\nKurulum tamam: {hedef}\nBaşlatmak için: {hedef / 'baslat.bat'}")


if __name__ == "__main__":
    main()
