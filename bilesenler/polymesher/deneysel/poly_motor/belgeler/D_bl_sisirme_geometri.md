# Aşama D: sınır tabakası yumuşatma, sonradan şişirme, geometri onarımı

Üç araç da bağımsızdır, polyMesher'a bağlanmaz. Derleme: `bash araclar/derle_araclar.sh <dizin>`.

## D1. CAD'e bağlı sınır tabakası yumuşatma (`prototip/blduz.cpp`)

```
her duvar noktası için ray kur (duvar yüzü → karşı yüz → ...)
sabit: özellik kenarı (normal açısı > 20°), yama kenarı, CAD yüzü sınırı, çelişkili ray
her tur, 256'lık yığın:
  hedef = komşu duvar yüzü merkezlerinin alan ağırlıklı ortalaması, kendi CAD yüzüne izdüşürülür
  adaylar = kayma {1; 0,5; 0,25; 0} x normale dönme {0; 0,5; 1}; kat kalınlıkları ray boyunca aynı tutulur
  kabul = hiçbir kötü sayaç artmaz, yerel en kötü açı ve çarpıklık kötüleşmez, amaç azalır,
          duvara dik kalınlık ilk değerin %98–104'ünde
  aksi halde ray hiç oynamaz
```

| Vaka | checkMesh | En büyük / ortalama açı (önce → sonra) | Açı %99 | Çarpıklık en büyük |
|---|---|---|---|---|
| kutu_bl | OK → OK | 58,80 / 4,78 → 57,36 / 4,54° | 40,5 → 37,5° | 1,826 → 1,822 |
| boru_bl | OK → OK | 55,35 / 5,09 → 55,35 / 4,82° | 27,2 → 26,1° | 1,599 → 1,599 |
| basamak_bl | OK → OK | 60,22 / 11,86 → 60,22 / 11,43° | 44,6 → 44,5° | 2,539 → 2,471 |

Kat kalınlığı farkı en çok 1e-14 (bağıl), kat sayısı aynı. Duvar noktalarının CAD'e uzaklığı önce de sonra da sıfıra yakın (en çok 5e-18 m).
Kötüleşen değerler: kutu_bl'de çarpıklık %99 0,652 → 0,668 ve en küçük ortogonal kalite 0,454 → 0,451; basamak_bl'de çarpıklık %99 1,427 → 1,436.
Ara başarısızlık: ilk sürüm yüz merkezi tetlerini denetlemiyordu, checkMesh iki vakada 5 ve 19 tet hatası verdi. Ölçüt eklendi, hata kalmadı.

## D2. Ağ sonrası şişirme ve RBF (`prototip/sisirme.cpp`)

```
yön = duvar yüzlerine en iyi görünen normal, öteki yamalarda yama düzlemine izdüşürülür
çöz: Wendland C2, destek R = k T, bütün duvar noktaları denetim noktası (seyrek CG)
iç noktaları RBF ile taşı; duvar ile taşınan yüzey arasına n kat prizma koy
sınır aşan yıldızlarda kalınlık x 0,6, komşuya en çok 1,3 kat fark, baştan kur (en çok 12 tur)
en küçük kalınlık oranı < 0,3 olursa BAŞARISIZ, dosya yazılmaz
```

Kutu (2.122 hücre, 2.278 duvar noktası). Toplam hacim değişmedi; negatif hacim, piramit ya da bağlantı hatası yok.

| Ayar | Sonuç | Süre | En büyük açı | En küçük OQ | checkMesh'te kalan |
|---|---|---:|---:|---:|---|
| 3 kat, h1 0,1 mm, R = 5T | kabul | 0,02 s | 42,2° | 0,250 | 608 içbükey |
| 8 kat, h1 0,02 mm, R = 8T | kabul | 0,04 s | 42,7° | 0,247 | 1.582 içbükey, 6.319 küçük determinant |
| 3 kat, h1 0,2 mm, R = 5T | 556 noktada kısılarak | 0,08 s | 69,0° | 0,133 | 631 içbükey, 52 tet |
| 3 kat, h1 0,4 mm, R = 5T | **reddetti** | 0,36 s | | | |
| aynısı, 3 adımda | **reddetti** | 3,3 s | | | CG 2.000 yinelemede durdu |

Üretimdeki "önce sınır tabakası" yöntemi 3 kat, h1 0,1 ve 0,2 mm için aynı kutuda checkMesh OK verdi (açı 56,2 ve 57,7°, içbükey 0).
Karar: üretimdeki yöntemin yerini almaz. Kalın tabakada kalınlık korunamıyor, içbükey hücre bırakıyor.
Ölçekleme: bilinmeyen sayısı duvar noktasıdır; sıfır olmayan eleman R² ile büyür (5.168 → 38.648, R = 3T → 8T). Bu yüzden R ve denetim noktası sınırı gerekir. Büyük ağda sınanmadı.

## D3. STEP tanı ve onarım (`prototip/geotani.cpp`)

Tanı: açık kenar, boşluk genişliği, eksik yüz adayı, çok yüzlü kenar, çift yüz, kendini kesme, küçük kenar, küçük ve dar yüz, silindir çapları (delik listesi).
Onarım yalnız dikiş ve birebir çift yüz ayıklamadır. Tolerans üst sınırı: köşegenin 1e-4'ü, en kısa kenarın ve en küçük silindir çapının onda biri; en küçüğü.
Kabul: açık ve çok yüzlü kenar yok, BRepCheck geçerli, kendini kesme yok, alan aynı, delik listesi aynı, sapma tolerans içinde, her yüzün eşi var. Eski → yeni yüz numarası verilir.

| Yapay kusur | Sonuç |
|---|---|
| Yüzler ayrık (kutu) | onarıldı, 7/7 yüz eşlendi |
| 2 µm boşluk (kutu) | onarıldı, tolerans 2,6 µm |
| 2 µm boşluk (boru) | onarıldı |
| Çift yüz (kutu) | onarıldı, çift ayıklandı |
| Çift yüz (basamak) | onarıldı |
| 0,5 mm boşluk | reddetti: 10 açık kenar |
| Eksik yüz | reddetti: 2 açık kenar, kapatılmadı |
| Kesişen yüz | reddetti: 5 açık kenar |
| Çok yüzlü kenar | reddetti: BRepCheck geçersiz |

Ölçülen sapma en çok 2,5e-15 mm: dikiş yüzeyi oynatmaz, kenar toleransını büyütür.
Aerojet STEP dosyasında yalnız tanı koşuldu: 1 katı ve ona dikili olmayan 4 yüz (168–171), 33 açık kenar, 205 kesişme kaydı. Bu yüzler bilerek konmuş ara yüzler olabilir; dosyaya dokunulmadı. Çapı 1,6 mm'den başlayan delik listesi raporda.
