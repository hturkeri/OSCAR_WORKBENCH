# C kırpma ve kaynak sınırlaması kaldırıldı

**Güncelleme (kaynak artık örtük yazılıyor):** `src/FGMCombustion/FGMProgressSource.H`
kimyasal kaynağı `k (C_b - C)`, `k = omega_C / (C_b - C)` olarak matrise koyar
(negatif kaynakta C_u'ya göre). Açık yazımda tek iterasyon C'yi C_b'nin çok
üstüne taşıyabiliyordu: orada tablo kaynağı sıfırdır ve C geri inmez (NIST
metanol spreyinde ortanca C/C_b = 1,70). Aşağıda anlatılan eski Su-Sp
sınırlamasından farkı: tablodan okunan hız değiştirilmez, C alanı kırpılmaz,
tablo sorgusu ve uç şartı aynıdır; yakınsamış çözümde terim `omega_C`'ye
eşittir. "Su-Sp geri getirilmedi" ve "kimyasal sağ taraf doğrudan
`reaction.omegaC()`'dir" cümleleri bu nedenle artık tarihsel kayıttır.
Damlacık kaynağı (`parcels.CSource`) ve taşınımın kendisi hâlâ C'yi C_b'den
farklı yapabilir (C_b, Z ile değişir); bunlara dokunulmadı.

**Son kullanıcı talebiyle uç şartı güncellendi:** her Z/g/eta için c=0 ve
c=1'de çözücünün kullandığı S_C artık sıfırdır (normalizasyon yuvarlaması için
1e-12 tolerans). Ara c değerlerinde ham kaynak aynen kullanılır; komşu
aralıklara doğrusal azaltma uygulanmaz. C alanı kırpılmaz, Su-Sp geri
getirilmedi ve tablo dışı C kontrolü korunur. Ham `fgm_omega_C_kg_m3_s`
teşhis alanı/tablo dosyaları değişmez; kullanılan kaynak `FGM_omegaCUsed`'dır.
Aşağıdaki ham uç kaynaklarını koruma açıklaması bu son talepten önceki
değişikliğin tarihsel kaydıdır.

Kullanıcı talebiyle C için önceki sınır kapanışı kaldırılmıştır.

- Taşınan C alanına alt/üst sınır uygulanmaz; projeksiyon metodu kaldırıldı.
- `omega_C_kg_m3_s` uçlarda da aynen kullanılır. Pozitif/negatif uç kaynakları
  sıfırlanmaz ve son/ilk c aralığında değiştirilmez.
- C'yi C_u veya C_b'ye yönelten Su-Sp terimleri ve alanları kaldırıldı.
  C denkleminin kimyasal sağ tarafı doğrudan `reaction.omegaC()`'dir.
- Normalize c hesabında ve c tablo sorgusunda clamp yoktur. Tablo dışında
  sorgu yapılırsa durum/kaynak değiştirilmeden açık hata ile durulur.
- Python referans okuyucusu ve boundary hazırlayıcısı aynı C kontrolünü kullanır.
- `projectProgress true` ve `boundedImplicit`/`boundedExplicit` gibi eski
  ayarlar artık hata verir. Varsayılan raw kaynaktır; `rawExplicit` ve
  `projectProgress false` eski dosyalarla uyumluluk için kabul edilir.

Yuvarlama için normalize c'de 1e-8 tolerans vardır; bu tolerans içindeki
koordinat sıfıra/bire çekilmez, olduğu gibi değerlendirilir. C_b-C_u<=1e-10
ise koordinat çözümlenemez: c=0 kullanılır ve |C-C_u|>1e-10 açık hata verir;
taşınan C alanı değiştirilmez, ham kaynak sıfırlanmaz.

Bu değişiklik **C alanı/kaynağı/sorgusu** kapsamındadır. Z, varyans ve entalpi
sorgularının mevcut sınır davranışı ile standart OpenFOAM türbülans/yoğunluk
sınırları değiştirilmemiştir. Dolayısıyla tüm yazılımın hiçbir yerinde sınır
kontrolü olmadığı iddia edilmez.

Eski tablo ve case sonuçlarına dokunulmadı. Mevcut bir case, taşınan C'nin
yerel tablo aralığı dışına çıkması nedeniyle artık açıkça durabilir. Bu duruş
gizlenmiş bir kırpma değildir ve sayısal/temsil sorununun çözüldüğü anlamına
gelmez. Tablo dışında keyfi extrapolasyon eklenmemiştir.

Regresyonlar: `test_progress_no_clipping.py`, boundary testleri ve
`tests/progressSource/verify.py`. Son test artık ham kaynağın aynen kaldığını
kontrol eder; önceki sınırlı reaksiyon güncellemesi testi olarak yorumlanmaz.

Doğrulama: 12 Python testi ve gerçek NIST PDF tablosuyla 2100 C++ sorgusu
geçti. Pozitif yanmış uç kaynağı (örneklerde 37.7249 kg/m3/s'ye kadar) aynen
korundu. C=1.8 sorgusu beklenen hata ile reddedildi. Linux/Windows'ta altı
kütüphane ve beş çözücü derlendi; Windows runtime dosyaları yenilendi.

Ayrı NIST denemesinde Z/varyans çözümünden sonra, C denklemi çözülmeden önce
C=0.336891379962 ve yerel C_b=0.208596637775 bulundu. Yeni okuyucu bu ara
durumda açık hata verdi; C'yi veya kaynağı değiştirmedi. Bu **başarılı bir
tam NIST koşusu değildir**; kaldırılan sınırlamanın artık gizlemediği ara
durumu gösteren kontroldür. Log: `output/no-C-clipping-nist/log.no-clipping`.
