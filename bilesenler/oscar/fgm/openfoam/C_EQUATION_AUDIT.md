# C denklemi, laminer manifold ve PDF denetimi

**Sonraki kullanıcı talebi:** [C kırpma/kaynak sınırlaması kaldırıldı](NO_C_CLIPPING.md).
Aşağıdaki boundedImplicit testleri tarihsel denetim sonuçlarıdır; bu kaynak
kapanışı artık kodda yoktur. Güncel davranış ham kaynak ve tablo dışı C'de hatadır.

## Kapsam ve sonuç

26 Ekim 2026: NIST metanol case'inin mevcut tablosu kullanıldı. `fgm.py` ve
`pdf_table.py` üretim yöntemleri değiştirilmedi; yeni flamelet/tablo üretilmedi.
Her entalpide ayrı flamelet çözümü yaklaşımı uygulanmadı.

Birim, fiziksel/normalize kaynak karışıklığı veya PDF entegrasyon çarpanı hatası
saptanmadı. Eski kaynak işlemi taşınan C tablo dışına çıktığında, tablonun c=1
ucundaki pozitif kaynağı vermeye devam ediyordu. Bu, tablo dışındaki bileşim
değişimini temsil etmeyen sabit bir kaynak uzantısıdır. Kaynağın büyüklüğü
tek başına hata değildir; aynı sınırlanmış bileşimi tekrar tekrar kullanmak
reaktif türlerin tüketilmesini izleyemez.

## Denklem ve spray

Fiziksel C için denklem:

`d(rho*C)/dt + div(phi*C) - div((alpha + mut/Sct)*grad(C)) = omega_C + sum(w_i*Srho_i)`

Kararlı çözücüde zaman türevi yoktur. `phi` kg/s; difüzyon katsayısı kg/(m s);
`omega_C = sum(w_i*W_i*wdot_i)` kg/(m3 s). Cantera'nın kmol/(m3 s) hızı,
kg/kmol molekül ağırlığıyla çarpılır. Ek rho çarpanı/böleni gerekmez.
Fiziksel C denkleminde `omega_c` kullanılmaz.

OpenFOAM `Srho_i = rhoTrans_i/(deltaT*V)` verir; FGM kaynakları tekrar deltaT
veya hacme bölünmez. Basınç denklemindeki `Srho()` aynı tür katkılarının toplamıdır.
Saf CH3OH için progress ağırlığı sıfırdır. Buharlaşma C'nin sağ tarafına ürün
eklemez; kütle artışı süreklilik/konservatif taşınım üzerinden seyreltir.
Bu konservatif denkleme ayrıca `-C*Sm` eklemek seyrelmeyi çift sayar.

`tests/spraySources` gerçek OpenFOAM Euler matrisiyle kapalı hücre deneyini
kontrol eder: `C_new = (rho_old*V*C_old + dm*C_vapor)/(rho_old*V+dm)`.
Hem CH3OH+CO2 karışımı hem yalnız CH3OH denenir; yalnız yakıtta C azalmalıdır.
Linux'ta deltaT=1 ve 0.01 s, Windows'ta deltaT=0.01 s testleri geçti.

## Laminer flamelet kontrolü

- 31 Z noktasının 30'u kayıtlı yakınsamış çözümdür. Z=0.2225581715 noktası
  komşu çözümlerden enterpolasyondur; bağımsız alev çözümü değildir.
- Ham adyabatik yanmış uçta en büyük mutlak progress kaynağı yaklaşık
  3.96e-5 kg/(m3 s). Adyabatik tablo ucunda da aynı mertebededir.
- Yeniden örnekleme/entalpi projeksiyonunda en büyük sıcaklık değişimi 2.749 K;
  kaynak yeniden hesaplamasının en büyük mutlak değişimi 7.735 kg/(m3 s).
  Bu değerler fiziksel ağ yakınsamasının kanıtı değildir.
- Son manifoldda sum(Y) hatası 6.67e-16; C ile ağırlıklı tür toplamı farkı
  1.12e-16; negatif tür yok. Ham çözümlerde küçük tür toplamı hataları vardır
  (en büyüğü saf yakıt ucunda yaklaşık 2.33e-6); bunlar raporda saklanmıştır.
- Counterflow'da sıcak denge ürünleri giriş şartıdır. Yakınsama, kendi kendini
  sürdüren bir alev veya deneysel alevlenebilirlik doğrulaması değildir.

## PDF kontrolü ve sorunlu hücrenin kaynağı

- 100 çözümlü manifold durumundaki fiziksel kaynak Cantera ile yeniden
  hesaplandı: en büyük fark 1.37e-12 kg/(m3 s).
- 100 PDF düğümünde `rho_bar * E_F[omega_C/rho]` kontrolü: fark <1.14e-13.
- Üreticinin beta ağırlıklarını kullanmayan, her Z aralığında ayrı QUADPACK
  integrasyonu ile 8 ek sorgu: fark <6.83e-13. Uçlarda tekil beta yoğunluğu
  ağırlıklı quadrature ile işlenir. Tüm Z aralığını tek adaptif integralde
  değerlendirmek dar ağ aralıklarını atlayabildiği için referans olarak kullanılmaz.

Eski 300 alanındaki maksimum C hücresi:

| Büyüklük | Değer |
|---|---:|
| C | 1.78313469247 |
| Tablo C_b | 0.122673089712 |
| c sorgusu | 1 |
| eta sorgusu | -0.1001266350 |
| Kullanılan fiziksel kaynak | 5.18191429164 kg/(m3 s) |
| Tablodaki ortalama yerel normalize kaynak (kullanılmıyor) | 15.5883254093 |
| Spray C kaynağı | 0 |
| Aynı Zmean/g/c, eta=0 kaynağı | 2.3572e-6 kg/(m3 s) |

Kaynağın 0.15494 kg/(m3 s), yaklaşık %2.99'u enterpole edilen Z düğümünden
gelir. En büyük katkı, çözümlü Z=0.151019 flameletinden 1.06824 kg/(m3 s)'dir.
Gerçek Zmean/g noktasında doğrudan beta entegrasyonu 5.35080 verir; mevcut
Zmean/g eksenlerindeki interpolasyon 5.18191 verir (yaklaşık %3.16 düşük).
Bu bir ağ çözünürlüğü etkisidir; C=1.8'i açıklayan bir kaynak çarpanı değildir.

Ek termodinamik teşhis (tabloya uygulanmadı): Z=0.151019, eta=-0.1 yanmış
durumunda kaynak 37.2892 iken, aynı entalpide HP dengeye gidildiğinde C yalnızca
0.346252819'dan 0.347243679'a çıkar. Sonlu kimyasal ilerleme ile bu başlangıç
kaynağını süresiz uygulamak aynı şey değildir. Bu teşhis yeni flamelet çözümü değildir.

## Çözücü değişikliği ve kontroller

Varsayılan `boundedImplicit` kaynak işlemi korunur: dışarı yönlü kaynak ilk/son
c aralığında sıfıra gider, Su-Sp şeklinde örtük çözülür. Ham tablo saklanır.
Bu, sonlu manifold için açık bir sınır kapanışıdır; tam fiziksel kinetikle
özdeş olduğu iddia edilmez. İç düğümlerdeki kinetik kaynaklar değiştirilmez.

**C alanının çözüm sonrasında yerel aralığa kırpılması artık varsayılan olarak
kapalıdır** (`projectProgress false`). Önceki korunumlu olmayan alan düzeltmesi
normal çözüm mekanizması değildir. İstenirse eski teşhis için açıkça etkinleştirilebilir.

`constant/fgmProperties` teşhis seçenekleri:

```
progressSourceMode boundedImplicit; // normal kullanım
projectProgress false;
auditProgress true;
```

`rawExplicit` eski hatalı sınır davranışını yeniden üretmek içindir;
`boundedExplicit` örtükleştirme etkisini ayrı incelemek içindir. İkisi de
üretim için önerilen varsayılan değildir. `auditProgress` fiziksel, gevşetilmemiş
C matrisinin residual'ını ve gevşetilmiş doğrusal sistem residual'ını ayrı
raporlar. Küçük doğrusal residual, fiziksel denklemin yakınsadığını göstermez.

## NIST testleri

Tablo, ağ ve başlangıç koşulları değiştirilmeden ayrı kopyalar kullanıldı.
Tüm karşılaştırmalarda `projectProgress false`.

- Aynı eski 300 alanından 5 iterasyon: rawExplicit Cmax=1.78107;
  boundedImplicit Cmax=1.62575. Eski taşmış alan, kırpılmadığı için bir anda
  düzelmez; başlangıçtan çalışmak gerekir.
- Özgün 0'dan 100 iterasyon, boundedImplicit: Cmax=0.214193630212;
  tüm 100 iterasyondaki en büyük C=0.33683828672;
  C ile tablodaki ürün toplamı farkı <8.08e-11; FGM_CCorrection tamamen sıfır.
  Çalışma normal bitti. Bu bir sayısal regresyon testidir, yakınsamış veya
  deneysel olarak doğrulanmış NIST alev sonucu değildir. Fiziksel C bilançosu
  henüz yakınsamamıştır; sıcaklık/alev kararlılığı için sonuç kullanılmamalıdır.
  Son fiziksel matris residual L1=0.108752 kg/s iken gevşetilmiş doğrusal
  sistem residual L1=1.186e-7 kg/s'dir; bu fark raporda özellikle korunur.

Veri ve makine tarafından okunabilir raporlar `output/C-equation-audit/`
altındadır. Orijinal NIST case'ine ve tablosuna dokunulmadı.
