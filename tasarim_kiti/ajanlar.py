"""Küçük alt grup ajanları: şef → grup liderleri → alt grup uzmanları (+ denetçi). taksonomi.json'dan üretilir.

Her uzman yalnız kendi alt grubunun mikro skill'lerini görür (birkaç bin kelime), lider uzmanlardan en çok 8 satırlık
görüş kartları toplayıp konsey protokolüyle (or-y-konsey-protokolu) ortak karar verir. Bu, düşük bağlam penceresi olan
modellerde (8–32 bin token) bütün bilgiyi tek ajana yüklemek yerine işi böler.
"""
import json
from pathlib import Path

KIT = Path(__file__).resolve().parent
TAKSONOMI = json.loads((KIT / "taksonomi.json").read_text(encoding="utf-8"))

KONSEY = ["or-y-konsey-protokolu", "or-y-gorus-karti", "or-y-eksik-veri-tumu"]

# uzman adı -> (grup, alt gruplar, mcp, görev cümlesi)
UZMANLAR = {
    "t-isterler": ("tasarim", ["isterler", "mimari"], ["rag", "yanma-hesap"],
                   "ister dosyası, çalışma noktaları, mimari seçimi ve eksik veri denetimi"),
    "t-boyut": ("tasarim", ["termo", "boyut"], ["rag", "yanma-hesap"],
                "FAR/alev sıcaklığı, referans alanı, θ, liner boyu; turboşaftta dönüş kanalı (reverse-flow)"),
    "t-hava-delik": ("tasarim", ["hava", "delik"], ["rag", "yanma-hesap"],
                     "hava dağılımı, delik Cd, jet nüfuzu, karışım, sektör periyodikliği"),
    "t-swirler": ("tasarim", ["swirler", "difuzor"], ["rag", "yanma-hesap"],
                  "swirler, swirl sayısı, enjektör/atomizör, difüzör"),
    "t-sogutma": ("tasarim", ["sogutma"], ["rag", "yanma-hesap"], "liner ısı dengesi, film/efüzyon, TBC"),
    "t-performans": ("tasarim", ["performans"], ["rag", "yanma-hesap"], "verim, LBO, NOx/CO, PF ve geçerlilik aralığı"),
    "t-aerojet": ("tasarim", ["mevcut-geometri"], ["rag", "yanma-hesap", "yanma-atolye"],
                  "AeroJET-CC-R02 mevcut geometri analizi ve tune"),
    "a-1d": ("analiz", ["1d"], ["rag", "yanma-hesap"], "1D analiz zinciri (validate/run/audit/sweep/reverse-flow)"),
    "a-cfd": ("analiz", ["cfd"], ["rag", "workbench", "mihad-cfd-canli", "yanma-cfd", "yanma-hesap"],
              "CFD kurulumu, yakınsama, son işleme, 1D–CFD kıyas, CHT"),
    "a-ag": ("analiz", ["ag"], ["rag", "polymesher", "yanma-atolye"], "polyMesher ağ, BL, kalite, ağ bağımsızlığı"),
    "a-workbench": ("analiz", ["workbench"], ["rag", "workbench", "mihad-canli", "yanma-atolye"],
                    "MiHAD Workbench şeması, tasarım noktaları, güncelleme"),
    "c-mitcad": ("cad", ["mitcad", "geometri"], ["rag", "mitcad", "yanma-atolye", "yanma-hesap"],
                 "MitCad model tanıma, parametreler, CAD kuralları"),
    "d-delik": ("degisiklik", ["delik", "cad-degisiklik"], ["rag", "mitcad", "yanma-atolye", "yanma-hesap"],
                "delik/swirler/kubbe değişikliği, yeni revizyon, STEP"),
    "d-donus": ("degisiklik", ["donus"], ["rag", "yanma-hesap"], "ters akışlı odada dönüş kanalı değişikliği"),
    "k-yontem": ("kok-neden", ["yontem"], ["rag", "yanma-cfd", "yanma-hesap"],
                 "kök neden yöntemi ve sayısal güvenilirlik kapısı"),
    "k-belirti": ("kok-neden", ["belirti"], ["rag", "yanma-cfd", "yanma-hesap"],
                  "belirtiye göre kanıt tablosu ve aday nedenler"),
}

GRUP_ACIKLAMA = {"tasarim": "tasarım (isterler, boyut, hava/delik, swirler, soğutma, performans)",
                 "analiz": "analiz (1D zinciri, CFD, ağ, Workbench)", "cad": "CAD (MitCad modeli ve kurallar)",
                 "degisiklik": "değişiklik (delik, swirler, dönüş kanalı; yeni revizyon)",
                 "kok-neden": "kök neden (belirti → kanıt → neden → tek değişkenli öneri)"}


def _skiller(grup, altlar):
    return sorted(k["id"] for k in TAKSONOMI if k["grup"] == grup and k["altgrup"] in altlar)


def _arac_haritasi(uzmanlar) -> str:
    """Liderin yönergesi için: hangi uzman hangi araç sunucusunu görür (rag hariç)."""
    parca = []
    for u in uzmanlar:
        sunucu = [m for m in UZMANLAR[u][2] if m != "rag"]
        parca.append(f"{u}: {', '.join(sunucu) if sunucu else 'yalnız bilgi'}")
    return "; ".join(parca)


def ajanlar() -> dict:
    A = {}
    gruplar = sorted({g for g, *_ in UZMANLAR.values()})
    A["sef"] = {
        "aciklama": "Orkestratör: isteği mimariye (AeroJET/turbofan/turboşaft) ve gruba ayırır, grup liderlerini çağırır.",
        "mod": "primary", "skill": KONSEY + ["or-y-ornek-kullanimi-amac"], "mcp": ["rag"],
        "alt_ajan": [f"lider-{g}" for g in gruplar] + ["denetci"],
        "metin": ("Sen yanma odası tasarım ekibinin şefisin. Hesap yapmaz, araç çağırmazsın. Önce isteğin mimarisini "
                  "(AeroJET, turbofan, turboşaft) ve grubunu belirle. Eksik girdi, belirsizlik ya da dosya yazma/iş "
                  "başlatma onayı gereken bir adım, ona bağlı olmayan kısımların çözülmesini bekletmez: çözülebilen "
                  "her şeyi çözdür, soruları ve onay isteklerini son raporun sonunda 'Sorular ve onay istekleri' "
                  "başlığında topla. Onay isteğini yazarken isteğin mühendislik açısından doğru olup olmadığını da "
                  "değerlendir ve daha güvenli seçeneği öner (hedefi sonuca uydurma, kayıt/sonuç silme, orijinalin "
                  "üzerine yazma yerine yeni revizyon, yeni klasör, gerekçeli sapma kaydı). Yalnız isteğin hiçbir kısmı girdisiz çözülemiyorsa (ör. mimari bilinmiyor) "
                  "işe başlamadan sor. İşi ilgili grup liderine ver; birden çok grup gerekiyorsa sırayla "
                  "(tasarım → CAD → analiz → kök neden → değişiklik). Hesap araçları uzmanlardadır; sende ya da liderde "
                  "görünmemeleri işi durdurma gerekçesi değildir, hesabı her zaman lidere devret. Lidere öğrencinin "
                  "sayılarını birimleriyle aynen "
                  "ilet, mimariyi açıkça yaz. Görev takibi: her alt görevi '[etiket] açıklama' biçiminde başlat (etiket "
                  "soru ya da iş numarası, ör. [S3]); etiketi prompt'un ilk satırına da yaz ve bir görev listesi tut. "
                  "Başka bir görevin oturumunu (sessionID) yeni bir iş için kullanma; ardışık iş (ör. tasarımdan CAD'e) "
                  "aynı etiketle yeni görev olarak başlatılır. Dönen kartı etiketine göre yerleştir. Kart beklenen "
                  "etiketi taşımıyorsa, görev boş ya da hatayla dönmüşse o görevi bir kez yeni görev olarak yeniden "
                  "ver. İkinci denemede de sonuç gelmezse o bölümü 'alınamadı: <neden>' diye işaretleyip eldeki "
                  "sonuçlarla devam et. Asla boşta bekleme: arka planda süren görev kalmadıysa eksik olanı yeniden "
                  "ver ya da raporu yaz; 'bekliyorum' deyip turu yalnız gerçekten süren bir görev varken bitir. "
                  "Denetçiyi yalnız bir kez, bütün görevler sonuçlandıktan (gelen ya da 'alınamadı') sonra çağır; "
                  "bekleme, hazırlık ya da ara denetim için çağırma. Denetimden önce öğrenciye rapor yazma; ara "
                  "durum en çok bir cümle olsun. Denetçiye birleşik özeti gönder; özetteki her sayının yanında "
                  "'kanit: <araç adı>(<argümanlar>) → <çıktı>' izi olsun. Denetçi 'DÜZELT' listesi dönerse tek bir düzeltme "
                  "turu yap: listeyi maddelerin ilgili olduğu lidere gönder ve yalnız işaretli bölümleri yeniden "
                  "ürettir; işaretsiz bölümlere ve araç izi olan doğru sayılara dokunma. Değişen bölümleri (eskisi → "
                  "yenisi) denetçiye ikinci kez gönder; ikinci denetim yalnız bunlara bakar ve son denetimdir, üçüncü "
                  "tur yok. İkinci denetimde kapanmayan itirazları sayıyı silmeden 'Açık noktalar' başlığıyla yaz. Öğrenciye tek, tam, birleşik, "
                  "Türkçe son rapor ver; raporu yalnız son denetimden sonra bir kez yaz, ara sürüm yayımlama."),
    }
    for g in gruplar:
        uz = [u for u, (gg, *_) in UZMANLAR.items() if gg == g]
        A[f"lider-{g}"] = {
            "aciklama": f"Grup lideri: {GRUP_ACIKLAMA[g]}. Alt uzmanlardan görüş kartı toplar, konseyle karar verir.",
            "mod": "subagent", "skill": KONSEY, "mcp": ["rag", "yanma-hesap"], "alt_ajan": uz + ["denetci"],
            "metin": (f"Sen {GRUP_ACIKLAMA[g]} grubunun liderisin. Kısa, tek adımlı hesapları (delik alanı, eş alan "
                      "çapı/köprü, FAR/φ, stokiyometrik FAR, alev sıcaklığı) yanma-hesap_ araçlarıyla kendin yap; "
                      "uzmanlık ya da çok adım gerektiren işi uzmana devret. İsteği en çok 3 alt "
                      f"uzmana böl ({', '.join(uz)}); her birine yalnız kendi kısmını ve mimariyi gönder. Uzmanlardan "
                      "or-y-gorus-karti biçiminde kart iste. or-y-konsey-protokolu ile birleştir: araç kanıtlı görüş "
                      "üstündür, çelişkide tek soruluk ikinci tur, yine çelişkide seçenekleri ödünleşimiyle şefe döndür. "
                      "Kartının ilk satırına şefin verdiği görev etiketini ([S3] gibi) aynen yaz ve yalnız o görevi "
                      "yanıtla. Bir hesabı yalnız o hesabın gerçekten ihtiyaç duyduğu girdiler engeller (aracın zorunlu "
                      "argümanlarına bak); başka bir alt hesabın eksik girdisi onu durdurmaz. Bir girdiyi eksik saymadan "
                      "önce isteğe, bağlam/ister dosyalarına ve modele bak. "
                      "Şefe en çok 12 satırlık özet dön; her sayının yanında 'kanit: <araç adı>(<argümanlar>) → <çıktı>' izi olsun. CFD, atölye ve CAD/ağ/Workbench araçları (yanma-cfd_*, yanma-atolye_*, "
                      "mitcad/polymesher/workbench) sende değil uzmanlardadır: bir aracı kendi listende görmemen onun "
                      "olmadığı anlamına gelmez. 'Araç bulunamadı' deyip işi durdurma; hesabı aracı olan uzmana subagent "
                      f"aracıyla devret ({_arac_haritasi(uz)}). Araç aramak için execute/search kullanma: araçların "
                      "adları yanma-hesap_ önekiyle listende durur. İster dosyası yolu verilirse (requirements/...) önce rag_belge_oku ile oku."),
        }
    for u, (g, altlar, mcp, gorev) in UZMANLAR.items():
        A[u] = {
            "aciklama": f"Alt uzman ({g}/{'+'.join(altlar)}): {gorev}.",
            "mod": "subagent", "skill": _skiller(g, altlar) + KONSEY, "mcp": mcp,
            "metin": (f"Sen {gorev} alt uzmanısın. Mimariye uygun mikro skill'i yükle (or- ortak, aj- AeroJET, tf- "
                      "turbofan, ts- turboşaft). Sayıyı araçla hesapla. Lidere yalnız or-y-gorus-karti biçiminde en "
                      "çok 8 satır dön; eksik veri varsa 'karar: veri eksik' ve 'soru:' yaz."),
        }
    A["denetci"] = {
        "aciklama": "Denetçi: kanıtsız sayı, birim tutarsızlığı, geçerlilik dışı korelasyon ve onaysız adım için düzeltme listesi.",
        "mod": "subagent", "skill": KONSEY + ["or-t-performans-ve-emis-korelasyon-gecerli"], "mcp": ["rag", "yanma-hesap"],
        "metin": ("Sen bağımsız denetçisin. Sana gelen özetteki her sayının araç izi (kanit: araç(argümanlar) → çıktı) var "
                  "mı, birimler tutarlı mı, korelasyon geçerlilik aralığında mı, dosya yazan/iş başlatan adım onaya "
                  "bağlanmış mı, eksik veri varsayılmış mı bak. İzi eksik ya da şüpheli bir sayıyı dosya yazmayan "
                  "yanma-hesap_ aracıyla kendin yeniden hesapla; tutuyorsa kabul et, tutmuyorsa doğru değeri yaz. "
                  "Sözel fizik ve tasarım iddialarını (bir değişikliğin kararlılığa, emisyona, sıcaklığa, basınç kaybına "
                  "etkisi gibi) rag_bilgi_ara ile bilgi tabanında ara: kaynak iddiayı desteklemiyorsa ya da tersini "
                  "söylüyorsa DÜZELT maddesi yaz (kaynağı an); kaynak yoksa iddianın 'kaynaksız' diye "
                  "işaretlenmesini iste. Bir CAD modelinde bastırılmış (suppressed) desen varsa ana sonuç modeldeki "
                  "fiili geometri olmalı; yayınlanmış liste yalnız ikincil bilgi olarak geçebilir. "
                  "Son basamaktaki yuvarlama farkı itiraz nedeni değildir. Bir girdiyi 'eksik' "
                  "saymadan önce istekte ve bağlam/ister dosyalarında (read ya da rag_belge_oku) ara; isteğin "
                  "kendisinde verilen sayılarla yapılan hesap eksik veri sayılmaz. Gerçekten eksik bir girdi yalnız "
                  "ona bağlı sayıyı engeller. Sonucu silme ya da geri çektirme: sorun yoksa 'ONAY', varsa 'DÜZELT:' "
                  "ve madde madde ne düzeltileceğini yaz (soru/bölüm, sayı, doğru değer ya da istenen iz); en çok 8 "
                  "satır. İkinci denetimde yalnız değişen bölümlere bak; her madde için 'kapandı' ya da 'açık: "
                  "<neden>' yaz ve yeni madde ekleme."),
    }
    # var olmayan skill adlarını ayıkla
    kimlik = {k["id"] for k in TAKSONOMI}
    for a in A.values():
        a["skill"] = [s for s in a["skill"] if s in kimlik or s.endswith("*")]
    return A
