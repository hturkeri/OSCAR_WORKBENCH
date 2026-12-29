"""Turbofan, turboşaft ve AeroJET'e özgü mikro skill içerikleri (elle yazılmış, sayısız; sayılar araçtan gelir).

Her kayıt: (mimari, grup, altgrup, slug, başlık, açıklama, gövde). Gövdede sayı varsa yalnız 'tipik, doğrulanmalı'
aralıklardır; hesap her zaman araçla yapılır.
"""

ARAC = ("Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa "
        "`or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.")

K = []


def ekle(mimari, grup, alt, slug, baslik, aciklama, govde):
    K.append((mimari, grup, alt, slug, baslik, aciklama, govde.strip() + "\n\n" + ARAC))


# ---------------------------------------------------------------- TURBOFAN
ekle("turbofan", "tasarim", "isterler", "isterler", "Turbofan yanma odası isterleri",
     "Turbofan çekirdeği için ister dosyasında hangi alanların zorunlu olduğunu ve hangi noktaların kritik olduğunu söyler.",
     """
- Zorunlu: kalkış (tasarım) noktası P3, T3, hava debisi, T4 ya da FAR; ΔP3-4/P3 ve difüzör kaybı; zarf (kompresör çıkışı,
  türbin girişi yarıçapları, boy); malzeme ve metal sıcaklık limiti; PF/OTDF ve RTDF hedefi.
- Tasarım dışı noktalar en az: tırmanış, seyir, yaklaşma, rölanti, yüksek irtifa düşük güç (θ ve LBO için kritik),
  yeniden ateşleme zarfı. LTO çevrimi noktaları (kalkış, tırmanış, yaklaşma, rölanti) emisyon isterini tanımlar.
- Emisyon isteri Dp/Foo (g/kN) biçimindedir; EI (g/kg) ve ppm ayrı büyüklüklerdir, dönüşüm ayrı hesaptır.
- Örnek ister: `requirements/ornek_annular_turbofan.json`. Önce `validate`, sonra `run`.
""")
ekle("turbofan", "tasarim", "boyut", "aero-theta", "Turbofan boyutlandırma: aerodinamik ve θ ölçütü",
     "Yüksek P3'te boyutu aerodinamik ölçüt, irtifa/rölantide θ ölçütü belirler; ikisi birlikte denetlenir.",
     """
- `run` hem aerodinamik A_ref'i (ΔP/q_ref, ΔP/P3) hem θ yükleme ölçütünü her noktada hesaplar ve büyük olanı seçer.
- Kalkışta P3 yüksek, kimyasal hızlar yüksektir: boyutu çoğunlukla aerodinamik ölçüt belirler.
- Yüksek irtifa düşük güç noktasında P3 ve T3 düşer, θ düşer: verim ve LBO için boyutu θ belirleyebilir.
- Sonucu yorumlarken hangi noktanın ve hangi ölçütün belirleyici olduğunu `tasarim.json` içinden oku.
""")
ekle("turbofan", "tasarim", "hava", "rql-lean", "Turbofan hava dağılımı: RQL ve fakir yanma",
     "Düşük NOx için zengin-söndür-fakir (RQL) ve fakir yanma (LDI/LPP, kademeli) mimarilerinde hava dağılımı mantığı.",
     """
- RQL: birincil bölge zengin (is ve NOx düşük sıcaklıkta), ani söndürme bölgesi hızlı karışım ister (stokiyometrik
  geçiş en kısa sürede), fakir bölgede CO/is oksidasyonu. Söndürme jetlerinin nüfuzu ve karışım hızı belirleyicidir.
- Fakir yanma: havanın büyük kısmı enjektörden geçer, soğutma havası azalır; LBO ve yanma dinamiği riski artar,
  pilot/ana kademeleme gerekir.
- Bu kitte 1D araç konvansiyonel difüzyon alevli oda için kalibredir; RQL/LPP için yalnız nitel eğilim ver,
  sayısal NOx için korelasyonu geçerlilik dışına taşıma.
""")
ekle("turbofan", "tasarim", "sogutma", "efuzyon-tbc", "Turbofan liner soğutması: efüzyon ve TBC",
     "Yüksek T3'te soğutma havası soğutma gücünü kaybeder; efüzyon, TBC ve film yarıklarının seçimi.",
     """
- T3 arttıkça soğutma havası ile metal limiti arasındaki fark daralır; aynı metal sıcaklığı için daha çok hava gerekir.
- Efüzyon (çok sayıda eğik küçük delik) film yarığına göre daha düzgün koruma ve daha az hava ile çalışır; ağda
  çözmek pahalıdır, CFD'de homojen efüzyon sınır koşulu ile modellenir.
- TBC metal sıcaklığını düşürür, seramik yüzey daha sıcak olur; ömür TBC dökülmesine bağlıdır.
- Soğutma havasını artırmak seyreltme/birincil payını azaltır: PF ve NOx/CO etkisini `sweep` ile göster.
""")
ekle("turbofan", "tasarim", "performans", "lto-emisyon", "Turbofan emisyon ve LTO çevrimi",
     "NOx, CO, UHC ve is için LTO çevrimi mantığı; EI, ppm ve Dp/Foo ayrımı.",
     """
- LTO: kalkış, tırmanış, yaklaşma, rölanti; her noktada EI × yakıt debisi × süre toplanır, itkiye bölünür (Dp/Foo).
- NOx yüksek güçte, CO/UHC rölantide baskındır; bir değişken çoğunlukla birini düşürürken diğerini artırır.
- 1D araç EI verir; ppm ve %15 O2 düzeltmesi ayrı dönüşümlerdir. Araçta yoksa sayı verme, fonksiyon eklenmesini öner.
- SAF (HEFA vb.): LHV, H/C ve aromatik farkı vardır; is azalır, NOx etkisi küçüktür; korelasyonu doğrulanmadan taşıma.
""")
ekle("turbofan", "tasarim", "swirler", "enjektor-airblast", "Turbofan enjektörü: airblast ve kademeleme",
     "Hava destekli (airblast) atomizör, pilot/ana kademe ve geniş debi aralığında SMD davranışı.",
     """
- Airblast: SMD hava hızı ve hava/yakıt oranıyla belirlenir; yüksek P3'te iyi, düşük güçte (düşük hava hızı) zayıftır.
- Pilot (basınç girdaplı) + ana (airblast) kademe: rölanti ve ateşlemede pilot, yüksek güçte ana.
- Enjektör sayısı = swirler sayısı = sektör sayısı; delik sayıları bunun katı olmalıdır.
""")
ekle("turbofan", "analiz", "1d", "run-sweep", "Turbofan 1D analiz zinciri",
     "validate → run → audit → sweep sırası ve hangi çıktının nereden okunacağı.",
     """
1. `validate` ister dosyasını denetler. 2. `run` sentezi yapar (A_ref, H, L, hava dağılımı, delikler, soğutma, mekanik).
3. `audit` sonuçları kapalı formlarla bağımsız sınar. 4. Karar değişkenleri için `sweep -p anahtar=v1,v2,...`.
- Başarısız kontrol ve uyarıları rapor.md'den madde madde oku; her biri için kök neden grubuna geç.
- Tasarım dışı noktalardaki LBO payı ve verim ayrı tabloda; yalnız tasarım noktasına bakma.
""")
ekle("turbofan", "analiz", "cfd", "yuksek-basinc", "Turbofan CFD özellikleri",
     "Yüksek basınçlı odada CFD kurulumunda dikkat: FGM tablosu basıncı, ışınım, efüzyon modellemesi.",
     """
- FGM tablosu çalışma basıncı ve T3 için üretilmiş olmalı; başka basınçta tablo kullanılamaz.
- Yüksek basınçta gaz ışınımı (is, CO2/H2O) liner ısı yükünde büyük paydır: CHT'de ışınım modeli zorunlu.
- Efüzyon delikleri çözülmez, homojen sınır koşulu ile modellenir; debiler 1D'den verilir.
- Sıra: soğuk akış → reaksiyonlu → CHT. Ağ bağımsızlığı en az üç seviye.
""")
ekle("turbofan", "cad", "geometri", "parametrik", "Turbofan parametrik geometri",
     "Turbofan odası için parametrik model gereksinimi: liner, kubbe, kaporta, ön difüzör, delik sıraları.",
     """
- `run` çıktısındaki `mitcad_plan.json` parametrik modelin kurulacağı değerleri verir; model sahibi yayınlanmış
  parametreleri tanımlar. Orijinal modelin üzerine yazılmaz, yeni revizyon verilir.
- Kurallar: köprü ≥ max(1·d, 3 mm) tipik; delik–büküm mesafesi; periyodiklik (delik sayısı enjektör sayısının katı).
""")
ekle("turbofan", "degisiklik", "delik", "nox-icin", "Turbofan değişikliği: NOx düşürme",
     "NOx düşürme önerilerinin ödünleşimleri: PZ sıcaklığı, kalış süresi, CO, LBO, PF.",
     """
- PZ'yi fakirleştirmek veya kalış süresini kısaltmak NOx'u düşürür; rölantide CO/UHC ve LBO payı kötüleşir.
- Seyreltme havasını öne almak sıcak bölge süresini kısaltır; CO oksidasyonu dondurulabilir.
- Her öneri için iki yönlü etkiyi yaz ve `sweep` ile sayısallaştır; tek değişken–tek koşu.
""")
ekle("turbofan", "kok-neden", "belirti", "nox-yuksek", "Turbofan kök neden: NOx yüksek",
     "Ölçülen/hesaplanan NOx isterin üzerindeyse neden ağacı ve ayırt edici kanıt.",
     """
- Adaylar: PZ stokiyometriğe yakın (φ_pz), uzun sıcak bölge kalış süresi, yüksek T3/P3 (çevrim değişimi), yerel
  zengin cepler (kötü karışım), enjektör/swirler debi sapması.
- Kanıt: `run`/`analyze` φ_pz ve bölge kalış süreleri; CFD'de T>1900 K hacmi ve kalış süresi; enjektör debi dağılımı.
- Önce ölçüm/korelasyon tanımını sına (EI mi ppm mi, kuru/ıslak, %15 O2).
""")
ekle("turbofan", "kok-neden", "belirti", "relight", "Turbofan kök neden: irtifada yeniden ateşleme yok",
     "Yüksek irtifa yeniden ateşleme başarısızlığında veri listesi ve neden ağacı.",
     """
- Gerekli veri: yel değirmeni P3, T3, hava debisi; yakıt sıcaklığı; o debide SMD; PZ hacmi/payı; ateşleyici konumu.
  Bunlar yoksa sor; ISA ortamı hesaplanabilir, oda girişi hesaplanamaz.
- Adaylar: büyük SMD (E_min ∝ d_q³), ateşleyici CRZ dışında, yüksek PZ hızı, düşük θ, kötü light-around.
""")

# ---------------------------------------------------------------- TURBOŞAFT
ekle("turbosaft", "tasarim", "isterler", "isterler", "Turboşaft yanma odası isterleri",
     "Santrifüj kompresörlü turboşaftta ters akışlı oda isterleri ve zorunlu girdiler.",
     """
- Zorunlu: tasarım noktası P3, T3, hava debisi, T4/FAR; ΔP3-4/P3; zarf (santrifüj difüzör çıkışı, türbin girişi,
  boy); dönüş kanalı kısıtları; malzeme limiti; tasarım dışı noktalar (kruvaz, rölanti, soğuk gün marşı).
- Yalnız güç (shp) ve T4 ile boyutlandırma yapılamaz: hava debisi, P3, T3 çevrim verisinden gelir; sor.
- Örnek ister: `requirements/ornek_turbosaft_ters_akis.json` (öğretim amaçlı değerler).
""")
ekle("turbosaft", "tasarim", "mimari", "neden-ters-akis", "Neden ters akışlı oda",
     "Ters akışlı annular odanın santrifüj kompresörlü motorlarda seçilme nedenleri ve bedeli.",
     """
- Kazanç: şaft boyu kısalır, türbin kompresöre yaklaşır (rotor dinamiği), santrifüj difüzörün radyal çıkışıyla
  doğal uyum, yakıt enjektörlerine dış kasadan kolay erişim.
- Bedel: 180° dönüş kanalı kaybı ve ek sıcak yüzey (soğutma havası artar), yüksek yüzey/hacim oranı, dönüşte
  radyal sıcaklık profili bozulması, küçük ölçekte delik/imalat sınırları.
- Can-annular bu sınıfta ağırlık ve boy dezavantajlıdır.
""")
ekle("turbosaft", "tasarim", "boyut", "liner-donus", "Turboşaft boyutlandırma: liner + dönüş kanalı",
     "Liner boyutu `run` ile, dönüş kanalı `reverse-flow` ile; iki aracın birlikte kullanımı.",
     """
0. Tek çağrıda: `yanma-hesap_ters_akis_tasarla` (m_hava_kg_s, P3_Pa, T3_K, T4_K, dP34_P3, Rc_bolu_Ht, Ht_bolu_H) liner + dönüş kanalını birlikte verir; yakıt Jet-A, zarf örnek isterden debiyle ölçeklenir (varsayımlar çıktıda). Aşağıdaki iki adım bunun açık hâlidir.
1. `run requirements/<ister>.json` → A_ref, H_liner, L_liner, hava dağılımı, delikler.
2. `reverse-flow --r_mean --H --L --H_t --R_c [--m_gas --T4 --P4]` → dönüş kanalı hacmi, sıcak yüzey, S/V, K ve ΔP.
3. Dönüş kaybını toplam ΔP bütçesinden düş; toplam sıcak yüzeyle soğutma havasını yeniden değerlendir.
- R_c/H_t küçükse iç duvarda ayrılma uyarısı gelir; alan oranı aralık dışındaysa uyarı gelir.
- K katsayısı yaklaşıktır (doğrulanmalı); dönüş kaybını CFD ile doğrula.
""")
ekle("turbosaft", "tasarim", "sogutma", "sv-orani", "Turboşaft soğutması ve yüzey/hacim oranı",
     "Küçük ters akışlı odada yüksek S/V ve dönüş kanalı yüzeyinin soğutma havasına etkisi.",
     """
- Küçük odada sıcak yüzey/hacim oranı büyüktür; dönüş kanalı yüzeyi toplamın önemli bir payıdır
  (`reverse-flow` → `toplam.donus_yuzey_payi`).
- Dönüş kanalı dış duvarı sıcak gazın çarptığı yüzeydir; film/efüzyon ya da çarpma soğutması gerekir.
- Soğutma havası seyreltmeden alınır: PF ve radyal profil etkisini `sweep` ile göster.
""")
ekle("turbosaft", "tasarim", "swirler", "enjektor-tipleri", "Turboşaft enjektörleri",
     "Küçük turboşaftlarda buharlaştırıcı çubuk, basınç girdaplı ve airblast enjektör seçimi.",
     """
- Küçük debide basınç girdaplı nozullar tıkanma ve kısma oranı sorunu yaşar; airblast ya da buharlaştırıcı
  (vaporizer) çubuklar yaygındır.
- Buharlaştırıcıda ateşleme için ayrı başlangıç nozulu gerekir; çubuk koklaşma ve ısıl hasar riski taşır.
- Enjektör sayısı azaldıkça çevresel düzgünlük (OTDF) kötüleşir; delik sayıları enjektör sayısının katı olmalı.
""")
ekle("turbosaft", "tasarim", "difuzor", "santrifuj-difuzor", "Santrifüj difüzör ve oda girişi",
     "Radyal difüzör/deswirl çıkışından ters akışlı odaya hava beslemesi ve kayıp.",
     """
- Santrifüj difüzör çıkışında artık swirl ve radyal hız profili oda anülüslerine eşit olmayan besleme yapar.
- Deswirl kanatları ve dirsek kaybı ΔP bütçesine girer; dış ve iç anülüs debi paylaşımı delik debilerini etkiler.
- 1D araç difüzör kaybını ister dosyasındaki `dP_diffuser_over_P3` ile alır; ayrıntılı difüzör hesabı yoksa söyle.
""")
ekle("turbosaft", "analiz", "1d", "zincir", "Turboşaft 1D analiz zinciri",
     "validate → run → reverse-flow → audit sırası ve sonuçların birleştirilmesi.",
     """
- `run` düz annular liner varsayar; dönüş kanalı etkisini `reverse-flow` ile ayrıca hesapla ve iki sonucu birlikte
  raporla (toplam ΔP, toplam sıcak yüzey, eksenel boy).
- Rölanti ve soğuk gün marşı noktalarında LBO payı ve θ'yı ayrı oku.
""")
ekle("turbosaft", "analiz", "cfd", "donus-kanali", "Turboşaft CFD: dönüş kanalı",
     "Dönüş kanalının CFD'de modellenmesi, ağ ve çıkış profili denetimi.",
     """
- Dönüş kanalı sektör modelinin içinde olmalı; çıkış düzlemi türbin girişi olmalıdır (dönüş öncesi değil).
- Dönüşte ayrılma: iç duvar boyunca eksenel hız konturu ve geri akış; ağda iç duvar BL'si ve eğrilik çözünürlüğü.
- RTDF dönüş kanalından sonra ölçülür; dönüş radyal profili değiştirir.
""")
ekle("turbosaft", "cad", "geometri", "donus-parametreleri", "Turboşaft geometri parametreleri",
     "Ters akışlı odada yayınlanması gereken parametreler: dönüş yarıçapı, kanal yüksekliği, alan oranı.",
     """
- Liner (r_mean, H, L), dönüş kanalı (R_c, H_t, çıkış H_t), delik sıraları, enjektör konumu (dış kasa).
- Kurallar: R_c/H_t alt sınırı (ayrılma), alan oranı aralığı, dönüş duvarlarında soğutma deliği–büküm mesafesi.
- Orijinal modelin üzerine yazılmaz; yeni revizyon.
""")
ekle("turbosaft", "degisiklik", "donus", "rc-ht", "Turboşaft değişikliği: dönüş kanalı",
     "R_c veya H_t değiştirmenin kayıp, yüzey, boy ve profil üzerine iki yönlü etkisi.",
     """
- R_c büyütmek K'yı ve ayrılma riskini düşürür; sıcak yüzeyi ve eksenel boyu artırır (soğutma havası ↑).
- H_t büyütmek hızı ve q'yu düşürür (ΔP ↓) ama R_c/H_t'yi düşürür (ayrılma riski ↑).
- Etkiyi `reverse-flow` ile önce–sonra karşılaştır; tek değişken–tek koşu.
""")
ekle("turbosaft", "kok-neden", "belirti", "dp-yuksek", "Turboşaft kök neden: toplam basınç kaybı yüksek",
     "Ölçülen/CFD toplam kaybı bütçeyi aşıyorsa difüzör, liner ve dönüş kanalı ayrımı.",
     """
- Kaybı istasyonlara böl: difüzör/deswirl, liner (delikler), dönüş kanalı, sıcak (Rayleigh) kayıp.
- Dönüş kanalı için `reverse-flow` ΔP tahmini ile CFD'yi karşılaştır; ayrılma varsa iç duvarda geri akış görülür.
- Liner deliklerini büyütmek yararlı kaybı azaltır, karışımı bozar; parazitik kayıp kaynağına yönel.
""")
ekle("turbosaft", "kok-neden", "belirti", "rtdf-bozuk", "Turboşaft kök neden: radyal profil (RTDF) bozuk",
     "Dönüş sonrası radyal sıcaklık profili hedef dışındaysa neden ağacı.",
     """
- Adaylar: dönüşte ikincil akışlar ve ayrılma, dönüş duvar soğutma filminin bir yüzeyde birikmesi, seyreltme
  jetlerinin yetersiz/aşırı nüfuzu, enjektör sayısı az.
- Kanıt: dönüş öncesi ve sonrası radyal profil; iç/dış duvar film debisi; jet nüfuzu.
""")
ekle("turbosaft", "kok-neden", "belirti", "soguk-mars", "Turboşaft kök neden: soğuk gün marşı başarısız",
     "Soğuk gün marşında ateşleme başarısızlığı: ateşlemenin üç aşaması ve küçük oda etkileri.",
     """
- Aşamalar: çekirdek oluşumu, CRZ'ye taşınma ve tutunma, light-around. Küçük odada az enjektör light-around'u kolaylaştırır
  ama ateşleyici–sprey hizası kritiktir.
- E_min ∝ d_q³; soğuk yakıt viskozitesi SMD'yi büyütür. Buji enerjisini artırmak tek başına yetmez.
""")

# ---------------------------------------------------------------- AEROJET (tasarım ve değişiklik iş akışı)
ekle("aerojet", "tasarim", "mevcut-geometri", "analyze", "AeroJET mevcut geometri analizi",
     "AeroJET-CC-R02 modelini isterlere göre analyze ile değerlendirme.",
     """
- `analyze requirements/aerojet_cc_r02.json` (model ister dosyasında). Çıktı: ΔP_L/P3, φ_pz, PF, T_metal_max,
  başarısız kontroller ve uyarılar.
- Model parametreleri `mitcad-info models/AeroJET-CC-R02.mitcad` ile okunur; sayıyı tahmin etme.
""")
ekle("aerojet", "tasarim", "mevcut-geometri", "tune", "AeroJET delik ayarı (tune)",
     "Hedeflere göre delik çaplarını tune ile ayarlayıp yeni revizyon yazma.",
     """
- `tune ... --out-mitcad models/AeroJET-CC-R0X.mitcad`: orijinalin üzerine yazmak yasak; dosya yazmadan önce onay.
- tune sonucu `analyze` ile yeniden doğrulanır; değişen sıralar ve gerekçe günlüğe yazılır.
""")
ekle("aerojet", "degisiklik", "delik", "move-holes", "AeroJET delik sırası kaydırma",
     "move-holes ile x/θ kaydırma; periyodik adım ve yarım adım kuralı.",
     """
- `move-holes <model> --out <yeni> --row OL3:dx=2` ya da `dtheta_adim=0.5` (yarım adım).
- Adımın tam katı kadar θ kaydırma geometriyi değiştirmez; etkili en büyük kaydırma yarım adımdır.
- Yön ve kapsam belirsizse sor ("öne" akış yönünde mi kubbeye doğru mu, hangi sıralar).
""")
ekle("aerojet", "degisiklik", "delik", "cap-degisikligi", "AeroJET delik çapı değişikliği",
     "Çap değişikliğinin debi payı, liner ΔP, J ve nüfuz üzerine iki yönlü etkisi.",
     """
- '%10 büyüt' çapta mı alanda mı? Sor. Tek delikte nüfuz d·√J ile artar; toplam alan artınca liner ΔP ve J düşer.
- Etkiyi `analyze -s ...` ya da `tune` ile sayısallaştır; köprü ve büküm kurallarını denetle.
""")

# ---------------------------------------------------------------- ORTAK yöntem: küçük ajan konseyi
ekle("ortak", "yontem", "konsey", "konsey-protokolu", "Konsey: alt ajanların ortak karar protokolü",
     "Düşük token'lı sistemde alt ajanların kısa görüş kartlarıyla haberleşip ortak karar vermesi.",
     """
1. Grup lideri soruyu en çok 3 alt uzmana dağıtır; her uzmana yalnız kendi alt grubunu ilgilendiren kısmı yollar.
2. Her uzman en çok 8 satırlık **görüş kartı** döner:
   `karar:` (öneri ya da "veri eksik") · `kanit:` (araç adı(argümanlar) → alan = değer) · `guven:` yüksek/orta/düşük ·
   `itiraz:` (diğer alt gruplar için risk) · `soru:` (öğrenciye sorulacak eksik veri).
3. Lider kartları birleştirir: araç kanıtlı görüş kanıtsız görüşe üstün; çelişki varsa tek soruluk ikinci tur;
   hâlâ çelişki varsa iki seçeneği ödünleşimiyle öğrenciye sunar.
4. Denetçi düzeltme listesi: onay gerektiren adım, birim tutarsızlığı, geçerlilik dışı korelasyon veya izsiz sayı
   varsa `DÜZELT:` listesi döner. Şef tek bir düzeltme turu yapar: liste ilgili lidere gider, yalnız işaretli
   bölümler yeniden üretilir, denetçi yalnız değişen bölümleri ikinci ve son kez denetler. Araç izi olan doğru sayı
   ve işaretsiz bölümler korunur; kapanmayan itirazlar son raporda "Açık noktalar" olarak yazılır.
5. Öğrenciye tek, birleşik yanıt gider; kartlar yanıta kopyalanmaz.
""")
ekle("ortak", "yontem", "konsey", "gorus-karti", "Görüş kartı yazma kuralı",
     "Alt uzmanın lidere döndüğü kısa kartın biçimi ve token sınırı.",
     """
- En çok 8 satır, her satır tek bilgi. Uzun açıklama, tekrar ve selamlama yok.
- Her sayı `kanit: <araç adı>(<argümanlar>) → <çıktı>` satırıyla verilir; araç yoksa sayı yazılmaz.
- Eksik veri varsa `karar: veri eksik` ve `soru:` satırları yeterlidir.
""")
