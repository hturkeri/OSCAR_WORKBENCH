# Yakıtın hep tam yanması: neden ve seçenekler

Ayarların hepsi varsayılan olarak **kapalıdır**. Kapalıyken tablo ve çözüm değişmez.

## Neden

Tablo integrali `c` ve `eta` için delta PDF kullanır: hücredeki gazın tamamı aynı ölçüde
yanmış sayılır. Yakıt kalmaması iki eksikten gelir:

1. **Karışım sınırı yok.** Yanmamış gaz kimyasal hızla tüketilir. NIST metanol sprey
   alevinde (kaynak ağırlıklı ortanca) tablonun hızı `omega/(rho (C_b-C))` 1,2e4 1/s,
   türbülansın karıştırma hızı `epsilon/k` ise 16 1/s'dir.
2. **Kaynak ısı kaybını görmüyor.** `source_enthalpy_policy adiabatic-volumetric-frozen`
   adyabatik alevin `omega_C` değerini bütün `eta` düzeylerine kopyalar.

## Seçenekler

| Yer | Anahtar | Anlam |
|---|---|---|
| `constant/fgmProperties` | `progressVariance yes;` | Aynı hücrede yanmış ve yanmamış gaz. Normalize `c`'nin varyansı (`cVariance` alanı) taşınır, `omega_C` beta dağılımı üzerinden ortalanır. Tablo değişmez. T, rho ve bileşim ortalama `c`'de okunur. |
| `constant/fgmProperties` | `progressVarianceDissipation C;` | Varyansın `C rho epsilon/k_t` ile sönümü, varsayılan 2. |
| `constant/fgmProperties` | `mixingRateConstant A;` | `omega_C = k (C_b-C)` içinde `k <= rho A epsilon/k_t`. Eddy-dissipation modelinin (Magnussen-Hjertager) olağan değeri 4. 0 = kapalı. `k_t = 0` olan hücre sınırlanmaz. `progressVariance` ile birlikte kullanılmaz. |
| `fgm.py` ayarı | `heat_loss_source true` | Her karışımda alev artan ısı kaybıyla, sönene dek yeniden çözülür; `omega_C(c, eta<0)` bu alevlerden gelir. Yalnız `strained-premixed`. `defect_number` en az 8, öneri 16. |
| `constant/fgmProperties` | `evaporationEnthalpy L;` | [J/kg]. Sıvı yakıtın buharlaşma ısısı `Z L` kadar entalpi eksiği yaratır. Kaynak `ha + Z L` ile okunur; T, rho ve bileşim değişmez. 0 = kapalı. Yalnız sprey ve ısı kayıplı tabloyla anlamlıdır. |

Isı kayıplı alevde entalpi `h(T,Y) = h_u - f (h_u - h(T_min,Y))`, `f = -eta`. Sönme düzeyi
`counterflow_k` gerinim hızına bağlıdır. Sönmenin ötesinde kaynak sıfırdır ve hiçbir düzeyde
adyabatik değeri aşmaz. `eta > 0` tarafı adyabatik değerde kalır.

Arayüz: Models > Species, Flamelet ve Premix sekmeleri.

Uygulama `src/FGMCombustion/FGMProgressSource.H` ve `FGMProgressPdf.H` içindedir (yalnız başlık
dosyaları). DLL'ler aynı kalır; altı çözücü yeniden derlenmelidir. Dağılım ağırlıkları
`tests/progressPdf/verify.py` ile tablo üreticisine karşı denetlenir. Eski çözücü anahtarları
sessizce yok sayar; arayüz hesap başlarken bunu denetler ve uyarır.

## Denendiği yer ve sınırı

NIST metanol sprey alevi, ışınım açık (P1), 12 499 hücre; hepsi aynı yakınsamış alandan sürdürüldü.
Deney: çıkışta yakıtın yaklaşık %80'i yanmış (karbon bilançosuna göre %63-84).

| Isı kayıplı tablo | A | Gerinim [1/s] | Çıkışta yanmış yakıt | Alev |
|---|---:|---:|---:|---|
| hayır | kapalı | 500 | %100,0 | Tmax 1667 K |
| evet | kapalı | 500 | %99,8 | Tmax 1667 K |
| hayır | 4 | 500 | %100,0 | Tmax 1546 K |
| evet | 8 | 500 | %99,6 | Tmax 1630 K |
| evet | 6 | 500 | %99,5 | Tmax 1605 K |
| evet | 4 | 500 | - | sönüyor |
| evet | 4 | 100 | - | sönüyor |

Karışım sınırıyla model ya neredeyse tam yakıyor ya da sönüyor.

`progressVariance yes` ile (aynı başlangıç, 500 1/s gerinim, `mixingRateConstant` kapalı):

| Isı kayıplı tablo | C | `evaporationEnthalpy` | Çıkışta yanmış yakıt | Tmax |
|---|---:|---:|---:|---:|
| hayır | 2 | 0 | %100,0 | 1564 K |
| evet | 2 | 1,168e6 | %99,0 | 1503 K |
| evet | 1 | 1,168e6 | %98,1 | 1318 K |
| evet | 2 | 0 | %96,0 | 1300 K |
| evet | 1 | 0 | %94,1 | 995 K |

Alev bu koşuların hiçbirinde sönmedi ve yakıt ilk kez kısmen yandı. Deneydeki yaklaşık %80'e
ulaşılmadı. İlk dört satır oturdu (son 250-500 iterasyonda değişim 0,3 puandan az, ilk satır
500 iterasyon); son satır 500 iterasyon koştu, oturduğu gösterilmedi. `evaporationEnthalpy 0`
buharlaşma ısısını ısı kaybı saydığı için yanmayı olduğundan yavaş gösterebilir. Çıkış sıcaklığı
bütün koşularda 630-635 K kaldı (ölçülen 517 K).

Seçenekler verim tahmini için doğrulanmış değildir; duyarlılık incelemesinde kullanılmalıdır.
Paralel koşu, gerçek Windows, zamana bağlı, rho ve gaz + metal çözücüleriyle denenmedi (yalnız derlendi).
