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

## manifold_sk54

- `uret.py`: 50 Z noktalı manifoldu üretir. Sonuç: 48/48 iç alev çözüldü, 4 çekirdekte 278 s,
  alev başına 7 ile 43 s, en büyük |h − h_giriş| 1,7e-9 J/kg.
- `alevler.csv`: alev başına özet.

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
