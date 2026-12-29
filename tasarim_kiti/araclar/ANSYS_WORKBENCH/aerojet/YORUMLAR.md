# Sohbetteki Tur 9–11 yorumlarının sayıları nereden geldi?

"Yeniden hesap" sütunu bu klasördeki `hesap/` koduyla bulut kopyasında yeniden üretildi. "Eski betik" yorum yazılırken kullanılan betiktir (`orijinal/tur7_11/`).
**Uyarı:** Tur 7–11 reaktif koşularında yakıt dengesi kapanmıyor (`SONUCLAR.md`, h16). Karışım ve sıcaklık sayıları bu yüzden kesin değildir.

| Koşu | Yorumdaki sayı | Değer | Yeniden hesap | Betik (yeni) | Eski betik / dosya | Not |
|---|---|---|---|---|---|---|
| Tur 9 it.500 | Basınç kaybı (%) | 7,1 | 7,14 | yorumlar.py | soguk10.py | giriş basıncı serisinden |
| Tur 9 | Birincil bölgede φ | ≈0,75 | 0,76 | h01_debi_dagilimi.py | debip.py | yakıt / (swirler + birincil hava) |
| Tur 9 | En yüksek sıcaklık (K) | 2417 | 2417 | h06_alev_tutunma.py | alev.py |  |
| Tur 9 | Ortalama T, x 30–40 (K) | 1861 | 1861 | h06_alev_tutunma.py | alev.py |  |
| Tur 9 it.1200 | Ortalama T, x 10–20 / 20–30 / 30–40 / 40–50 / 50–65 (K) | 1404 / 1633 / 1701 / 1651 / 1559 | – | – | orijinal/tur7_11/ciktilar/tur9_reaktif_0.012.txt (alev.py) | eski çıktı dosyası; burada yeniden koşulmadı |
| Tur 9 it.1000 | Ortalama T, x 30–40 (K) | 1870 | – | – | alev.py | çıktısı da kaydı da saklanmamış: yeniden üretilemez |
| Tur 9 | Aşağı akışın soğuması (K) | ≈210 | – | – | bulunamadı | bu sayıyı veren betik ya da çıktı bulunamadı; dayanak olarak kullanılmamalı |
| Tur 10 it500 | Yapışık yay, 0,5 mm (%) | 95 | 95 | h04_kubbe_yapisma.py | soguk10.py |  |
| Tur 10 it800 | Swirler payı (%) | 21,6 | 21,6 | h01_debi_dagilimi.py | pay10.py |  |
| Tur 10 it800 | Basınç kaybı (%) | 4,5 | 4,49 | h02_basinc_kaybi.py | soguk10.py |  |
| Tur 10 it800 | Yapışık yay, 0,5 mm (%) | 65 | 65,8 | h04_kubbe_yapisma.py | soguk10.py |  |
| Tur 10 | Swirler payı (%) | 21,5 | 21,5 | h01_debi_dagilimi.py | pay10.py |  |
| Tur 10 | Birincil pay (%) | 19,5 | 19,5 | h01_debi_dagilimi.py | pay10.py |  |
| Tur 10 | İkincil pay (%) | 23,4 | 23,4 | h01_debi_dagilimi.py | pay10.py |  |
| Tur 10 | Basınç kaybı (%) | 4,48 | 4,48 | h02_basinc_kaybi.py | soguk10.py |  |
| Tur 10 | Yapışık yay, 0,5 mm (%) | 64 | 65 | h04_kubbe_yapisma.py | soguk10.py | 120 açıda bir açı = %0,8 |
| Tur 10 | Yapışık yay, 1,0 mm (%) | 77 | 77,5 | h04_kubbe_yapisma.py | soguk10.py |  |
| Tur 10 | Eksende geri akış (mm) | 1,5–45 | 1,50…45 | h05_geri_akis.py | soguk10.py |  |
| Tur 10 | Komşu jetle çarpışma yeri (sektör açısı) | +19° (it. 500), +15° (it. 600) | – | – | orijinal/tur7_11/kopma/z4.py + carpisma.py; çıktı kopma/ciktilar/carpisma_tur10.txt | betik sonradan yeniden yazıldı; o işte yeniden koşulup aynı değerler bulundu, burada koşulmadı |
| Tur 11 it.500 | Basınç kaybı (%) | 4,2 | 4,23 | yorumlar.py | soguk10.py | giriş basıncı serisinden |
| Tur 11 it.500 | Swirler payı (%) | 20,5 | – | – | pay10.py | kayıt diskte yok: yeniden üretilemez |
| Tur 11 soğuk | Swirler payı (%) | 20,9 | 21,0 | h01_debi_dagilimi.py | debip.py / pay10.py | it. 557 |
| Tur 11 soğuk | Basınç kaybı (%) | 4,3 | 4,28 | h02_basinc_kaybi.py | soguk10.py | it. 557 |
| Tur 11 it.571 | En yüksek sıcaklık (K) | 1328 | 1328 | yorumlar.py | çözücü günlüğü, "T gas min/max" |  |
| Tur 11 it.1057 | Ortalama T, x 10–20 / 20–30 / 30–40 / 40–50 / 50–65 (K) | 1256 / 1428 / 1701 / 1823 / 1738 | – | – | orijinal/tur7_11/ciktilar/r11_0.01057.txt (alev.py) | eski çıktı dosyası; bu ara kayıt diskte kalmadı (patch biterken) |
| Tur 11 it1257 | Ortalama T, x 10–20 (K) | 990 | 989,6 | h06_alev_tutunma.py | alev.py |  |
| Tur 11 it1257 | Ortalama T, x 20–30 (K) | 1162 | 1162 | h06_alev_tutunma.py | alev.py |  |
| Tur 11 it1257 | Ortalama T, x 30–40 (K) | 1534 | 1534 | h06_alev_tutunma.py | alev.py |  |
| Tur 11 it1257 | Ortalama T, x 40–50 (K) | 1719 | 1719 | h06_alev_tutunma.py | alev.py |  |
| Tur 11 it1257 | Ortalama T, x 50–65 (K) | 1710 | 1710 | h06_alev_tutunma.py | alev.py |  |
| Tur 11 it1257 | Yanamayacak kadar zengin hacim, x 10–20 (%) | 84 | 84,3 | h07_karisim.py | karisim.py | yakıt dengesi kapanmıyor: olduğundan zengin |
| Tur 11 it1257 | Basınç kaybı (%) | 6,95 | 6,93 | h02_basinc_kaybi.py | soguk10.py |  |
| Tur 11 it.1457 | Swirler kanalında ters akış: derinlik (mm), hız (m/s), sıcaklık (K) | ≈4; ≈12; 610–740 | – | – | orijinal/tur7_11/kopma/kanal/kanal_oku.py + karsilastir.py; çıktı kopma/kanal/ciktilar/karsilastir.txt | eski çıktı dosyası; bu ara kayıt diskte kalmadı |
| Tur 11 it.1757 | Yakıt: buharlaşan / verilen / çıkan (g/s) | 1,67 / 1,75 / 2,52 | – | – | hesap/h16_yakit_dengesi.py | bu kayıt için h16 burada koşulmadı; en yakın kayıt it. 1657: 1,67 / 1,75 / 2,73 |
| Tur 9 | Yakıt buharı debisi, damlacık kaybı (%) | 0 | 0 | h08_sprey.py | çözücü günlüğü, "Parcel fate" |  |
| Tur 8 it.1300 | φ ve buharlaşmanın yeri | (φ 4,2; %84’ü φ > 4’te) | – | – | orijinal/tur7_11/kopma/z.py, z2.py | it. 1300 kaydı diskte yok: yeniden üretilemez. Betiklerin it. 1600 çıktısı kopma/ciktilar içinde |

## Tahminler (CFD sonucu değil)

| Tahmin | Hesaplayan |
|---|---|
| Swirler havasına göre φ: 2,3 → 1,3 (Tur 10/11 planı) | hesap/tahminler.py |
| Tur 10 payı %24, kayıp %4,7; Tur 11 payı %23,7, kayıp %4,65 | orijinal/tur7_11/kopma/alan_orani.py (sonradan yeniden yazıldı; ilk hesap kaydedilmemişti) |
| Tur 11’de φ ≈ 1,5 (yakıt 1,75 g/s, swirler havası 17,74 g/s) | hesap/tahminler.py |
| Uç yarıçapı 9,0 → yaklaşık 9,5 mm | hesap/tahminler.py (kaba alan oranı); CAD işinin hesabı: orijinal/tur7_11/kopma/kanal/oneri12.py |
| Tur 12 swirler payı %22–23, kanala geri akış yok | orijinal/tur7_11/kopma/kanal/oneri12.py (sürtünmesiz akım tüpü hesabı) |
