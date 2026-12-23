# MiChem doğrulama betikleri ve özet sonuçlar

MiChem, `../laminar_flame.py` içindeki entalpiyi koruyan gerinimli premixed laminer alev
çözücüsünün adıdır (ayar anahtarı `strained-premixed`). Bu klasör, çözücünün 22 Aralık 2026'da
yapılan doğrulamalarında kullanılan betikleri ve küçük sonuç dosyalarını saklar. Manifold
tabloları (`manifold.npz`) büyük olduğu için burada yoktur; `manifold_sk54/uret.py` ile yeniden
üretilir.

Betikler çözücüyü bir üst klasörden yükler. Çıktılarını `/tmp/lf`, `/tmp/exp` altına yazar ve
bazıları Cantera counterflow manifoldunu `/mnt/project-files/sk54_manifold_16p4bar/` altında
arar; başka bir makinede bu yolları değiştirmek gerekir. Gereken paketler: cantera, numpy,
scipy, matplotlib. Tek başına koşarken `OMP_NUM_THREADS=1` kullanın.

## Koşul

Yao 2017 SK54 n-dodekan mekanizması, hava 713 K, yakıt 300 K, 16,4 bar, K = 500 1/s.

## 22 Aralık 2026 akşamı: çözücü değişiklikleri ve yeni sayılar

Bu belgenin geri kalanındaki karşılaştırma sayıları bu değişikliklerden önceki çözücüyle
üretildi; hangilerinin eskidiği "Eskiyen sayılar" bölümünde yazıyor.

Ne değişti:

1. Taşınım terimi ikinci mertebe. Tür ve momentum taşınımı merkezî farkla, hücre Peclet sayısı
   büyüdükçe yumuşak biçimde upwind'e geçerek hesaplanıyor (upwind payı
   1 − 2/(Pe⁴+16)^¼; Pe ≤ 1 için %1,5'in altında). Pinin taze tarafında çözümün değiştiği her
   hücrede Pe ≤ 1 olana kadar ağ inceltiliyor. Eski şema `convection='upwind'` ile seçilebilir.
2. Giriş konumu tam. Yakınsamadan sonra iki giriş de tam `inlet_peclet` (30) difüzyon boyuna
   taşınıp alev yeniden yakınsatılıyor. Ulaşılan Pe ve yaklaşma boyu alev özetinde
   (`inlet_peclet`, `approach_length_m`).
3. Komşudan başlangıç. Stokiyometriye en yakın alev soğuk başlar; her iki yana doğru, Z adımı
   Zst'nin %10'unu geçmedikçe alev, stokiyometri tarafındaki komşusunun yakınsamış çözümünü
   ilk tahmin olarak alır. Her 8. alev ve büyük Z adımının ardındaki her alev soğuk başlar.
   Komşudan sonuca hiçbir şey taşınmaz: her alev kendi denklemlerinde, soğuk başlangıçla aynı
   toleransa yakınsatılır. Plan yalnız Z ağına bağlıdır, CPU sayısına değil.
4. İkinci başlangıç denetimi. Taze gazı alevin 10 difüzyon boyu önünde kendi kendine 0,5 K'den
   fazla ısınan alevler (düşük sıcaklık kimyası) başka bir başlangıçtan ikinci kez çözülür.
   İki alev hızı %3 + 0,02·√(α_u K)'dan fazla ayrılırsa alev `multi_solution` olarak
   kaydedilir ve stokiyometri tarafından süreklilikle gelen çözüm kabul edilir (öyle bir komşu
   yoksa sabit sıradaki ilk yakınsayan soğuk başlangıç).

Tek alev, varsayılan ağ, dört başlangıç hızı tahmini (0,4 / 0,1 / 1,5 / 0,03 m/s). Hata, yeni
şemanın ince ağdaki (slope 0,01, giriş tam Pe = 30) referans alev hızına göredir. Fakir
alevlerde eski çözücünün hatasına giriş konumu farkı da dahildir. Süreler 4 çekirdekte 4 koşu
aynı anda çalışırken ölçüldü.

| φ | Referans S [m/s] | Önce: hata | Önce: yayılma | Önce: giriş [mm] | Sonra: hata | Sonra: yayılma | Sonra: giriş [mm] | Süre önce / sonra [s] |
|---|---|---|---|---|---|---|---|---|
| 0,32 | 0,03317 | +%13,8 … +%18,7 | %4,9 | 0,828 … 0,945 | +%0,07 … +%0,51 | %0,44 | 0,7863 … 0,7865 | 12,8 / 13,2 |
| 0,49 | 0,18223 | +%6,9 … +%15,5 | %8,7 | 0,500 … 0,576 | −%0,13 … −%0,02 | %0,11 | 0,5260 … 0,5261 | 18,7 / 19,6 |
| 0,99 | 0,70490 | +%0,97 … +%1,01 | %0,04 | 0,171 … 0,197 | −%0,03 … −%0,02 | %0,01 | 0,1887 | 9,2 / 10,8 |
| 3,60 | 0,06107 | +%4,2 … +%6,9 | %2,7 | 0,468 … 0,853 | −%0,86 … −%0,19 | %0,67 | 0,4946 … 0,4951 | 9,8 / 10,5 |

Süre, yakınsayan başlangıçların ortalamasıdır. φ 0,99'da 0,03 m/s tahmini önce de sonra da
yakınsamadı (üretimde sıradaki tahmin denenir). φ 10,5'te (Z = 0,413) eski çözücü ince ağ
referansının %20,6 üstündeydi, yenisi %1,9 altında.

Soğuk başlangıç için 34 noktalı kaba ilk ağ denendi ve alınmadı: φ 0,11 ve 0,22'de bir koşu
150 s zaman aşımına uğradı, biri 81 s sürdü.

## manifold_sk54

- `uret.py`: 50 Z noktalı manifoldu üretir. Yeni çözücüyle: 48/48 iç alev çözüldü, 4 çekirdekte
  108 / 126 / 108 s (üç koşu), 2 çekirdekte 176 s; alev başına 0,4 ile 23 s; en büyük
  |h − h_giriş| 2,0e-9 J/kg. 25 alev komşudan, 23 alev soğuk başladı. Dört fakir alev (φ 0,11 /
  0,22 / 0,32 / 0,41) iki başlangıçtan çözüldü; alev hızları 0,00975 / 0,00989, 0,016034 /
  0,016029, 0,03338 / 0,03341, 0,092771 / 0,092791 m/s: çok çözüm bulunmadı. 2 ve 4 çekirdekle
  üretilen tablolar bit düzeyinde aynı.
- `alevler.csv`: alev başına özet (yeni çözücü; başlangıç türü, yaklaşma boyu, giriş Pe,
  kendiliğinden ısınma ve ikinci başlangıç hızı sütunları eklendi).
- Eski tabloya göre alev hızı: φ 0,56 ile 1,8 arasında %1,0 ile %1,5 düştü; φ 0,49'da %4,
  φ 0,11 ile 0,41'de %8 ile %15; φ 2,1 ile 3,6'da %1,5 ile %4,4; φ 4,4 ile 10,5'te %6 ile %20.
  φ 13'ün üstünde alev yok (S < 0,3 mm/s), oradaki oranlar anlamsız.

## Eskiyen sayılar

Aşağıdaki bölümler eski (birinci mertebe upwind, giriş konumu ölü bantlı) çözücünün
sonuçlarıdır ve yeniden üretilmedi:

- "Değişiklikten önce: manifold_sk54" bölümü (278 s, 7 ile 43 s).
- `cantera_karsilastirma`: MiChem alev hızları ve T(c), ω_C farkları. Cantera'nın kendisi de
  taşınımda upwind kullandığı için, aynı inceltme ölçütleriyle MiChem artık Cantera'nın altında
  çıkması beklenir (ölçülmedi). `tum_alevler.json`, `z007/z024/z032.json`, `farklar.json`
  eski çözücüye aittir.
- `deney_dogrulama`: "MiChem ile Cantera birim Lewis serbest alev: +%0,1 ile +%1,6" satırı ve
  `sonuclar.*` içindeki MiChem sütunları.
- `capraz_dogrulama` etkilenmez: `nozzle.py` kendi (upwind) artık fonksiyonunu kullanır; yeni
  çözücüyle çalışması için `convection='upwind'` ve sabit giriş eklendi. `nozzle_cold.py 4`
  yeniden koşuldu: T(c) farkı 3,414 K, ω_C farkı %22,84 (yayımlananla aynı).

## Değişiklikten önce: manifold_sk54

- 48/48 iç alev çözüldü, 4 çekirdekte 278 s, alev başına 7 ile 43 s, en büyük
  |h − h_giriş| 1,7e-9 J/kg.

## cantera_karsilastirma

- `cmp2.py`, `an.py`: aynı Z'de MiChem ile Cantera FreeFlame (birim Lewis, aynı yaklaşma boyu).
  φ 0,63 / 1,00 / 1,54: alev hızı %0,3 ile %1,2 içinde, T(c) en çok 0,9 K, ω_C tepenin %0,4'ü
  içinde. Cantera entalpi sapması 870 ile 1220 J/kg. Sonuçlar `z007.json`, `z024.json`,
  `z032.json`, `farklar.json`.
- `an52.py`, `var.py`: Cantera counterflow manifolduyla 50 alevin tamamı (`tum_alevler.json`,
  `tum_alevler.png`). φ 0,66 ile 1,9 (24 alev): T(c) en çok 2,9 K, ω_C en çok %1,2. Zayıf
  alevlerde fark büyük: φ 0,18 ile 0,60'ta 27 K ve %82'ye, φ 2,2 ile 11,6'da 147 K ve %88'e kadar.
- `gerinim_denemeleri.jsonl`: zengin alevde gerinim etkisi.

## capraz_dogrulama

Cantera'nın counterflow problemi (düz girişli iki lüle, verilen kütle akıları, basınç gradyanı
özdeğeri) MiChem'in ayrıklaştırması ve h = sabit koşuluyla yeniden çözüldü.

- `nozzle.py` → `nozzle.jsonl`: Cantera'nın kayıtlı çözümünden başlayarak 22 alev. T(c) en çok
  1,1 K, ω_C tepenin en çok %1,9'u.
- `nozzle_cold.py` → `nozzle_cold.jsonl`: Cantera'dan bağımsız kaba başlangıç. Zengin φ 3,7 / 5,3
  / 9,4: 1,9 ile 2,0 K ve %1,6 ile %3,1. Fakir φ 0,34 / 0,48: 3,4 / 9,5 K ve %23 / %13 (tam
  oturmadı; düşük sıcaklık kimyası nedeniyle çözümün tek olmadığı düşünülüyor, kanıtlanmadı).

Sonuç: iki manifold arasındaki zayıf alev farkı problem tanımından (gerinim alanı, alan boyu)
geliyor, çözücü hatasından değil.

## deney_dogrulama

n-dodekan/hava, 1 atm alev hızı ölçümleri: Kumar ve Sung 2007 (400 K, 470 K), Ji ve ark. 2010
(403 K). 26 nokta, Blanquart ve ark. CaltechMech raporundaki (`report_SL_NC12.pdf`, 2015) vektör
şekilden okundu (`deney.json`).

- `deney.py` → `sonuclar.csv`, `sonuclar.json`, `deney_karsilastirma.png`.
- Mekanizma (SK54, Cantera, gerçek taşınım) ile deney: Ji 2010'a göre φ 0,72 ile 1,3'te +%0,6
  ile +%5,4, φ 1,39 ve 1,5'te +%10,5 ve +%12,6. Kumar ve Sung'a göre 400 K'de −%19,8 ile +%4,6,
  470 K'de −%17,1 ile −%0,5. Zengin tarafta iki deney birbirini tutmuyor (φ 1,4'te 37,4 ve
  49,5 cm/s).
- MiChem (K = 20 1/s, tüketim hızı) ile Cantera birim Lewis serbest alev: 26 noktada +%0,1 ile
  +%1,6. Cantera entalpi sapması 1178 ile 1615 J/kg, MiChem'de en çok 1,4e-9 J/kg.
- Birim Lewis varsayımı alev hızını gerçek taşınıma göre φ 1,0'da %23, φ 1,5'te %9 düşürüyor.

## Doğrulanmayan

16,4 bar ve 713 K koşulu ile φ 0,6'nın altı ve 1,5'in üstü için deney verisi bulunamadı.
