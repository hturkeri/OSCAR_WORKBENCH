# Aşama E: süre, ölçekleme, regresyon ve Gmsh 5 karşılaştırması

`temel` = değişmemiş main; `yeni` = yama 01 + 02 (`PM_GATHER=oto`). Ağlar her satırda bayt bayt aynı.

## Ölçekleme (3 koşunun ortancası)

| Vaka | İş parçacığı | Temel (s) | Yeni (s) | Fark | Temel hızlanma / verim | Yeni hızlanma / verim | Tepe RSS (MB) |
|---|---:|---:|---:|---:|---|---|---|
| kutu_300k | 1 | 22,05 | 19,92 | −%10 | 1,00 / %100 | 1,00 / %100 | 453 → 509 |
| kutu_300k | 2 | 17,51 | 15,03 | −%14 | 1,26 / %63 | 1,33 / %66 | 455 → 509 |
| kutu_300k | 4 | 15,64 | 12,01 | −%23 | 1,41 / %35 | 1,66 / %41 | 456 → 511 |
| kutu_300k | 8 (4 çekirdekte) | 15,96 | 13,77 | −%14 | 1,38 / %17 | 1,45 / %18 | 459 → 514 |
| aerojet | 4 | 42,49 | 41,40 | −%3 | | | 1.442 → 1.440 |

aerojet farkı gürültü düzeyindedir (tek tek koşular 40,7–53,8 ve 41,3–43,7 s). Kalite motoru periyodik ağda çalışmadığı için önbelleğin etkisi yoktur.
Sekiz çekirdekli gerçek makinede ölçüm yapılmadı.
aerojet, 1 iş parçacığı: ilk tek koşuda yeni sürüm daha yavaş çıktı (82,2 → 95,5 s). Sırası ters çevrilmiş 2 tekrarda 100,5 → 96,9 s. Fark makine gürültüsüdür; bu vakada hız kazancı iddia edilmiyor.

## Regresyon (4 iş parçacığı)

kup, kutu_bl, boru_bl, aralik_bl, plaka_bl, basamak_bl, kama_bl, sektor_bl, aerojet_kaba: 9/9 vakada SHA-1 ve checkMesh sonucu temel ile aynı. kutu_300k ve aerojet da aynı.
Baseline'da kalan checkMesh ölçütleri yeni sürümde de aynen kalır (bkz. `A_mimari.md`).

## Gmsh 5.0.0 ve MiMesh

Aynı CAD, boyut ayarı, sınır tabakası ve poly dönüştürme; yalnız yüzey ve tet çekirdeği değişir. 4 iş parçacığı.

| Vaka | Hücre MiMesh / Gmsh | Süre (s) | Tepe RSS (MB) | En büyük açı | Ortalama açı (cm) | İçbükey | checkMesh |
|---|---|---|---|---|---|---|---|
| kutu_300k (3 koşu) | 173.346 / 191.285 | 11,0 / 15,5 | 511 / 661 | 55,0 / 57,5° | 5,57 / 7,02° | 0 / 0 | OK / OK |
| aerojet_kaba (3 koşu) | 71.015 / 63.153 | 5,6 / 12,2 | 227 / 291 | 72,9 / 65,1° | 7,57 / 9,51° | 4.544 / 6.887 | kaldı / kaldı |
| aerojet (Gmsh 1 koşu) | 579.774 / 501.522 | 41,4 / 85,4 | 1.440 / 1.691 | 65,1 / 65,1° | | 29.027 / 45.198 | kaldı / kaldı |

Bu üç çift **eşdeğer ağ değildir**: hücre sayıları %10–16 farklıdır. 100 bin hücre başına süre MiMesh / Gmsh: 6,4 / 8,1 s; 7,9 / 19,3 s; 7,1 / 17,0 s.
Hücre sayısı %6'dan yakın olan küçük vakalarda (kup, kutu_bl, plaka_bl, basamak_bl, kama_bl, sektor_bl) süreler 3 s altında, kalite birbirine yakındır; iki çekirdek de aynı vakalarda checkMesh'ten geçer ya da kalır.
aerojet'te Gmsh süresinin 30,4 s'i yüzey, 30,0 s'i tet aşamasıdır (MiMesh 1,8 ve 20,4 s).
Gmsh'in iyi olduğu yer: aerojet_kaba'da en büyük açı, tet hatası (26'ya karşı 158 yüz), düşük determinant (0'a karşı 16) ve küçük hacim oranı (11'e karşı 284) daha iyidir.
Gmsh varsayılan yapılmadı. Lisans: Gmsh 5 paketi AGPLv3+ olarak yayımlanıyor.

Boyut dağılımı (komşu hacim oranı %99): kutu_300k 2,97 / 2,93; aerojet_kaba 10,40 / 10,52.
