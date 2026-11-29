# BL ölçüm yöntemi (nihai poly mesh) — `tools/bl_olcum.py`, `tools/lb_olcum.py`

Dayanak: BL_SARTNAME bölüm 6, 11.3, 12, 14, 15. Ölçüm araçları yalnız numpy (+ `pmgui.meshio_poly`) kullanır;
h5py yalnız Fluent `.msh.h5` okunurken tembel olarak yüklenir. Sahibin referans sayıları araçlara gömülü
DEĞİLDİR; yalnız `tests/beklenen_referans.json` içinde ve karşılaştırma/testte kullanılır.

## 1. Tanımlar (uygulanan haliyle)

**Sütun yürüyüşü (sıkı prizma ölçütü).** Her duvar yüzü (giriş kapağı, k düğüm) için sahibi hücreye girilir.
Hücre katman sayılır ancak ve ancak:
1. hücrenin yüz sayısı k+2,
2. giriş kapağıyla ortak düğümü olmayan tam bir yüz var (karşı kapak),
3. karşı kapak k düğümlü,
4. kalan k yan yüzün her biri dörtgen; 2 düğümü giriş kapağında, 2 düğümü karşı kapakta,
5. yan yüz kenarlarından okunan kapaklar arası düğüm eşlemesi birebir (her alt düğümün tek üst eşi, üst eşler
   farklı) ve yan yüzlerde iki kapağın da tam k kenarı görülüyor.

Karşı kapak bir sonraki hücrenin giriş kapağıdır. Duruş nedenleri kaydedilir: `yuz_sayisi`, `karsi_kapak_yok`,
`kapak_dugum_sayisi`, `yan_yuz_dortgen_degil`, `dugum_eslemesi`, `sinir` (karşı kapak sınır yüzü; katman
sayılır), `dongu`, `derinlik_siniri` (varsayılan derinlik max(N+1, 4); son kutu "N+1 veya fazla").
Tanınmayan hücre **"BL yok" değildir**: rapor "tanınmayan / geçiş" der.

"Karşı kapak hangisi" belirsizliği: ölçüt (2) karşı kapağın *tek* olmasını zorunlu kılar; birden çok ortak
düğümsüz yüz varsa hücre tanınmaz (`karsi_kapak_yok`). Referansta bu nedenle duran yüz yoktur (bkz. §3).

**Düğüm yolu.** Duvar yüzünün her düğümü eşleme zinciriyle izlenir: x_0 (duvar), x_1, ... x_k.
d_i = |x_i − x_(i−1)|; t_i = (x_i − x_(i−1))·n_duvar (n_duvar: duvar yüzünün akışkana doğru birim normali,
Newell alan vektöründen); uçtan uca = |x_N − x_0|.

**İstatistikler.**

| büyüklük | tanım |
|---|---|
| tanınan / toplam | ilk N ardışık hücresi tanınan duvar yüzü sayısı / duvar yüz sayısı |
| d_i medyanı | yüz değeri = düğüm yolları üzerinden medyan; yama = yüz değerlerinin medyanı (eşit ağırlık, alan ağırlığı yok); ilk N hücresi tanınan yüzler |
| d_(i+1)/d_i medyanı | oran aynı düğüm yolunda; yüzde medyan; yüzler arasında medyan (tablo medyanlarının oranı değil) |
| toplam | yüz başına Σ_i medyan_yüz(d_i); ilk N hücresi tanınan yüzler arasında medyan |
| yol / normal izdüşüm / uçtan uca | düğüm başına Σd_i, Σt_i, \|x_N−x_0\|; yüzde medyan; yüzler arasında medyan (bölüm 11.3: üç ayrı ad) |
| min izdüşüm | tanınan yüzlerin tüm düğümlerinde ilk N hareketin t_i değerlerinin en küçüğü; pozitif olmayan sayısı |
| konum sapması | yüz başına düğümler üzerinden max \|dx_(i+1) − r·dx_i\| / \|dx_i\|; yüzler arasında medyan (bölüm 12'deki i=2) |
| üçüncü hücre tanınmayan | derinliği N'den küçük yüz sayısı, durma nedenine göre dökümü |
| medyan | çift sayıda değerde iki orta değerin ortalaması (`numpy.median`) |
| dağılımlar | min / P5 / medyan / P95 / maks, `numpy.percentile` 'linear' |

Genel N: `--n N`; yama başına derinlik histogramı (0..D+), gerçekleşen N histogramı (min(derinlik, N)), N üstü
prizma yüz sayısı, ilk yükseklik / katman / büyüme / toplam dağılımları, durma nedenleri. Çıktılar: Türkçe
metin özeti, `--json` (mesh parmak izi: polyMesh için `pmgui.meshio_poly.mesh_fingerprint`, h5 için dosya
sha256; birim; tanımlar metni), `--csv` (yama özeti), `--yuz-csv` (yüz başına).

Birim: Fluent h5 `units` özniteliği (referans: `mm`); OpenFOAM polyMesh metre kabul edilir (polyMesher `scale`
ile yazar) → ×1000. `--birim-carpani` ile değiştirilebilir. Bütün çıktılar mm.

**Sütun kimliği modu** (`--kayit bl_kayit.json`): BL sonrası / tet öncesi kayıt (şema: `docs/bl_kayit_semasi.md`)
ile nihai mesh sütunlarının karşılaştırması: başlangıç/son d_i, toplam yol, ilk adım yön değişimi (derece),
kayıt n ↔ son tanınan katman. Eşleme `son_yuz` kimliğiyle yapılırsa "kimlik"; yoksa duvar düğümü çakışması
veya en yakın duvar yüzü (geometrik) — geometrik eşlemede yüzde fark üretilmez (bölüm 15 son cümlesi).

**L_b** (`tools/lb_olcum.py`, bölüm 15): düğüme bağlı üçgenlerin bütün düğümleri, x0 hariç, düğüm kimliğine
göre tekil → J; L_b = ortalama |x_j − x0|; h_istenen = L_b/A. m=0, sonlu olmayan koordinat, sıfır uzunluk
açık hata kodu verir; 1/2/4 üçgenli düğümler ayrıca sayılır (farklı kural uygulanmaz).

## 2. Araç doğrulaması: sahibin ölçümlerinin yeniden üretimi

`python3 tools/referans_karsilastir.py` (beklenenler `tests/beklenen_referans.json`). Referans mesh sha256
ec1ed052…ef58c (doğrulandı), yüzey TaskObject11 sha256 39afd26d…1b67 (doğrulandı). "Basamak" = eşleşen bağıl
anlamlı basamak (−log10|a−b|/|b|); sahibin sayıları 9 ondalıkla verildiği için ~8–10 basamak tam eşleşme demektir.

| büyüklük | sahip | araç | eşleşen basamak |
|---|---:|---:|---:|
| plenum_wall: tanınan yüz | 983 | 983 | tam |
| plenum_wall: toplam yüz | 1157 | 1157 | tam |
| plenum_wall: d1 medyan mm | 0.593023689 | 0.593023689 | 9.2 |
| plenum_wall: d2 medyan mm | 0.692454025 | 0.692454025 | 9.2 |
| plenum_wall: d3 medyan mm | 0.800453453 | 0.800453453 | 9.3 |
| plenum_wall: d2/d1 medyan | 1.182572521 | 1.182572521 | 10.7 |
| plenum_wall: d3/d2 medyan | 1.175949745 | 1.175949745 | 9.5 |
| plenum_wall: toplam medyan mm | 2.098465566 | 2.098465566 | 10.2 |
| plenum_wall: min izdüşüm mm | 0.209809067 | 0.209809067 | 8.7 |
| plenum_wall: üçüncü hücre tanınmayan | 174 | 174 | tam |
| plenum_wall: konum sapması (dx3 vs 1.2dx2) medyan | 0.064547337 | 0.064547337 | 8.4 |
| plenum_wall: izdüşümler hepsi pozitif | evet | evet | tam |
| chamber_wall: tanınan yüz | 5026 | 5026 | tam |
| chamber_wall: toplam yüz | 5198 | 5198 | tam |
| chamber_wall: d1 medyan mm | 0.851994207 | 0.851994207 | 9.7 |
| chamber_wall: d2 medyan mm | 1.012193611 | 1.012193611 | 9.5 |
| chamber_wall: d3 medyan mm | 1.178907504 | 1.178907504 | 9.9 |
| chamber_wall: d2/d1 medyan | 1.197484711 | 1.197484711 | 9.5 |
| chamber_wall: d3/d2 medyan | 1.196943790 | 1.196943790 | 9.6 |
| chamber_wall: toplam medyan mm | 3.058472887 | 3.058472887 | 10.2 |
| chamber_wall: min izdüşüm mm | 0.055575423 | 0.055575423 | 8.1 |
| chamber_wall: üçüncü hücre tanınmayan | 172 | 172 | tam |
| chamber_wall: konum sapması (dx3 vs 1.2dx2) medyan | 0.048770450 | 0.048770450 | 8.2 |
| chamber_wall: izdüşümler hepsi pozitif | evet | evet | tam |
| swirler_wall: tanınan yüz | 28360 | 28360 | tam |
| swirler_wall: toplam yüz | 31279 | 31279 | tam |
| swirler_wall: d1 medyan mm | 0.074366141 | 0.074366141 | 8.4 |
| swirler_wall: d2 medyan mm | 0.089234275 | 0.089234275 | 9.0 |
| swirler_wall: d3 medyan mm | 0.107861240 | 0.107861240 | 9.5 |
| swirler_wall: d2/d1 medyan | 1.203644659 | 1.203644659 | 9.4 |
| swirler_wall: d3/d2 medyan | 1.200838844 | 1.200838844 | 9.9 |
| swirler_wall: toplam medyan mm | 0.270935626 | 0.270935626 | 8.9 |
| swirler_wall: min izdüşüm mm | 0.010249894 | 0.010249894 | 7.8 |
| swirler_wall: üçüncü hücre tanınmayan | 2919 | 2919 | tam |
| swirler_wall: konum sapması (dx3 vs 1.2dx2) medyan | 0.060939649 | 0.060939649 | 8.9 |
| swirler_wall: izdüşümler hepsi pozitif | evet | evet | tam |
| L_b: düğüm sayısı | 247 | 247 | tam |
| L_b min mm | 2.656499200 | 2.656499200 | 9.9 |
| L_b p5 mm | 2.948084761 | 2.948084761 | 9.8 |
| L_b medyan mm | 3.485594580 | 3.485594580 | 10.0 |
| L_b p95 mm | 4.545626667 | 4.545626667 | 10.1 |
| L_b maks mm | 4.988794892 | 4.988794892 | 10.4 |
| h_istenen min mm | 0.501783182 | 0.501783182 | 9.2 |
| h_istenen p5 mm | 0.556860455 | 0.556860455 | 9.4 |
| h_istenen medyan mm | 0.658390087 | 0.658390087 | 9.2 |
| h_istenen p95 mm | 0.858618370 | 0.858618370 | 9.4 |
| h_istenen maks mm | 0.942327924 | 0.942327924 | 11.0 |

**Sonuç: 47/47 sayı 9 ondalıkta eşleşti.** Hiçbir sayı için tanım değişikliği gerekmedi; eşleşmeyi sağlayan
(seçilmesi gereken) kurallar:

* birim: h5 koordinatları **mm** (`units = mm`); dönüşüm yok.
* toplam: bölüm 12'deki "tam üç katman tanınan yüzler" ifadesi, **ilk üç hücresi tanınan** (derinlik ≥ 3,
  yani 983 / 5026 / 28360) yüzler olarak alınmalı; yalnız derinliği tam 3 olan (971 / 4954 / 28191) yüzlerle
  sonuç farklıdır (plenum 2.097326002, chamber 3.045186264, swirler 0.271409879). Araç ikisini de raporlar,
  birincil değer sahibin sayısını veren tanımdır.
* medyan: `numpy.median` (çift sayıda değerde iki orta değerin ortalaması). Alt medyan seçeneği (`--alt-medyan`)
  karşılaştırma için vardır, sahibin sayılarını vermez.
* izdüşüm normali: duvar yüzünün (çokgen) birim normali, akışkana doğru; sınır yüzü okuma sırasında OpenFOAM
  kuralına çevrilir (normal sahip hücreden dışarı) ve işareti ters alınır.
* karşı kapak: tek ve ortak düğümsüz olmalı; birden fazla aday varsa tanınmaz — referansta bu durum hiç oluşmuyor
  (durma nedenleri: plenum 174 × kapak düğüm sayısı farklı; chamber 168 × kapak düğüm sayısı + 4 × yüz sayısı;
  swirler 2670 × kapak düğüm sayısı + 249 × yüz sayısı).
* L_b örneği: bölge `plenum_wall` (TaskObject11'de zone id 26), silindir = x eksenli r = 30 mm yüzey (|r−30| ≤
  0.03 mm), −12 ≤ x ≤ 3; 'origin-*' (CAD faset) bölgeleri atlanır. Bu bantta "bölge sınırında değil" ve
  "en az 5 üçgen" filtreleri bağlayıcı değildir (247 düğümün hepsi zaten sağlar; m dağılımı 5:30, 6:188, 7:28,
  8:1). Yüzdelik: `numpy.percentile` 'linear' (varsayılan).

Ek gözlem (sahibin tablosunda yok): plenum'da yol uzunluğu medyanı (2.098465566) katman medyanları toplamına
eşit, duvar-normali izdüşüm toplamı 2.019031450, uçtan uca 2.096758719 mm; chamber 3.064628687 / 2.760453244 /
3.059828094; swirler 0.270965088 / 0.263925081 / 0.270456270 mm. d2/d1 konum sapması (i=1) medyanları 0.17362 /
0.04330 / 0.06439.

Süreler (2 çekirdek paylaşımlı konteyner): referans h5 (231 300 hücre, 1.22 M yüz) okuma 1.9 s, sütun yürüyüşü
1.0 s (37 634 duvar yüzü), ölçüm 0.3 s; ürünün swirler mesh'i (129 832 hücre, OpenFOAM ASCII) okuma 0.4 s,
yürüyüş 0.5 s, ölçüm 0.2 s. L_b (72 418 üçgen) 0.06 s.

### L_b: referans ile ürünün yüzey ağı (aynı bölge; yargı değil, gözlem)

Ürün: `polyMesher_ref` + `run/swirler.cfg` ayarları + `surfaceOnly surface.vtk` (40 908 üçgen; plenum_wall
4 992 üçgen; referans yüzeyde plenum_wall 2 066 üçgen). Aynı seçim (`--bolge plenum_wall --silindir-x 30
--x-min -12 --x-max 3 --sinir-disi --min-ucgen 5`):

| | düğüm | L_b min | P5 | medyan | P95 | maks (mm) | h_istenen medyan (A_1) |
|---|---:|---:|---:|---:|---:|---:|---:|
| referans TaskObject11 | 247 | 2.656499200 | 2.948084761 | 3.485594580 | 4.545626667 | 4.988794892 | 0.658390087 |
| ürün surface.vtk (eski backend) | 726 | 1.809792267 | 2.079832774 | 2.090211006 | 2.090254639 | 2.192350493 | 0.394817634 |

Ürünün plenum silindiri üzerinde yüzey boyutu neredeyse düzgün (~2.09 mm, curvature 18° ile belirlenen tek
yüz boyutu), referansta 2.66–4.99 mm aralığında değişken. Bütün silindir (x filtresi yok): referans medyan
3.264, ürün 2.090 mm. Bu fark boyut alanından gelir; hangi değerin "doğru" olduğu bu ölçümden çıkarılamaz.

## 3. Mevcut backend (`polyMesher_ref`, katmanlar poly mesh'ten sonra) — "önce" tablosu

Swirler, `run/accept/swirler_ref3.cfg` (referansa benzer istek: N=3, r=1.2, transition 0.272) ve
`swirler_n4.cfg` (ürün varsayılanı N=4); referans satırları aynı araçla Fluent mesh'inden:

| kaynak | test | duvar | tanınan/toplam (ilk N) | d1/d2/d3.. medyan mm | d(i+1)/d(i) medyan | toplam mm | min izdüşüm mm | izdüşüm<=0 | hücre | OQ min | OQ<0.1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| referans (Fluent) | swirler_poly_bl3 | plenum_wall | 983/1157 | 0.5930/0.6925/0.8005 | 1.183/1.176 | 2.0985 | 0.2098 | 0 | 231300 | 0.2012 | 0 |
| referans (Fluent) | swirler_poly_bl3 | chamber_wall | 5026/5198 | 0.8520/1.0122/1.1789 | 1.197/1.197 | 3.0585 | 0.0556 | 0 | 231300 | 0.2012 | 0 |
| referans (Fluent) | swirler_poly_bl3 | swirler_wall | 28360/31279 | 0.0744/0.0892/0.1079 | 1.204/1.201 | 0.2709 | 0.0102 | 0 | 231300 | 0.2012 | 0 |
| eski | swirler_ref3 | plenum_wall | 2386/2697 | 0.3960/0.4753/0.5703 | 1.200/1.200 | 1.4416 | 0.1095 | 0 | 107033 | 0.0490 | 41 |
| eski | swirler_ref3 | chamber_wall | 2161/2607 | 0.4587/0.5505/0.6606 | 1.200/1.200 | 1.6698 | 0.1023 | 0 | 107033 | 0.0490 | 41 |
| eski | swirler_ref3 | swirler_wall | 13602/17495 | 0.1162/0.1395/0.1674 | 1.200/1.200 | 0.4233 | -0.0693 | 65 | 107033 | 0.0490 | 41 |
| eski | swirler_n4 | plenum_wall | 2386/2697 | 0.3301/0.3961/0.4753/0.5703 | 1.200/1.200/1.200 | 1.7718 | 0.0859 | 0 | 129832 | 0.0490 | 39 |
| eski | swirler_n4 | chamber_wall | 2161/2607 | 0.3813/0.4575/0.5490/0.6588 | 1.200/1.200/1.200 | 2.0466 | 0.0675 | 0 | 129832 | 0.0490 | 39 |
| eski | swirler_n4 | swirler_wall | 13602/17495 | 0.0963/0.1157/0.1386/0.1665 | 1.200/1.200/1.200 | 0.5173 | -0.0283 | 62 | 129832 | 0.0490 | 39 |

Not: eski backend'de büyüme oranları tam 1.200 (katmanlar ideal oranla ötelenir), referansta 1.176–1.204.
Swirler duvarında eski backend'de 65 (N=3) / 62 (N=4) düğüm hareketinin duvar normaline izdüşümü pozitif
değil (min −0.069 mm): keskin kenarlarda sarmalanan sütunlar; referansta hepsi pozitif. Tanınan oran: eski
plenum 88 %, chamber 83 %, swirler 78 %; referans 85 / 97 / 91 %. Hücre sayıları eski 107 033 / 129 832,
referans 231 300 (sahibin uyarısı: hücre sayısını zorla tutturmak hedef değil).

Kabul geometrileri (`run/accept/*.cfg`, mevcut sözdizimi, `tools/kabul_testi.py --hepsi --checkmesh`):

| kaynak | test | duvar | tanınan/toplam (ilk N) | d1/d2/d3.. medyan mm | d(i+1)/d(i) medyan | toplam mm | min izdüşüm mm | izdüşüm<=0 | hücre | OQ min | OQ<0.1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| eski | kutu_tek_duvar | alt_duvar | 284/284 | 0.2000/0.2400/0.2880 | 1.200/1.200 | 0.7280 | 0.2000 | 0 | 2988 | 0.5027 | 0 |
| eski | kutu_tek_duvar_tr | alt_duvar | 284/284 | 0.3611/0.4334/0.5201 | 1.200/1.200 | 1.3146 | 0.3144 | 0 | 2988 | 0.5027 | 0 |
| eski | kutu_tum_duvar | duvar | 979/1139 | 0.2006/0.2407/0.2888 | 1.200/1.200 | 0.7301 | 0.2000 | 0 | 5553 | 0.4752 | 0 |
| eski | kutu_bl_yok | duvar | 0/1139 | -/-/- | -/- | - | - | 0 | 2136 | 0.5027 | 0 |
| eski | boru | boru_duvar | 1119/1119 | 0.1034/0.1241/0.1489 | 1.200/1.200 | 0.3764 | 0.0943 | 0 | 5358 | 0.4604 | 0 |
| eski | boru_bl_yok | boru_duvar | 0/1119 | -/-/- | -/- | - | - | 0 | 2001 | 0.6733 | 0 |
| eski | kutu_silindir | walls | 4205/4633 | 0.1889/0.2267/0.2720 | 1.200/1.200 | 0.6876 | 0.1547 | 0 | 26610 | 0.3557 | 0 |
| eski | kutu_silindir_bl_yok | walls | 0/4633 | -/-/- | -/- | - | - | 0 | 12711 | 0.2849 | 0 |
| eski | aralik_1x | alt_duvar | 287/287 | 0.0600/0.0720/0.0864 | 1.200/1.200 | 0.2184 | 0.0005 | 0 | 2362 | 0.0625 | 1 |
| eski | aralik_1x | ust_duvar | 287/287 | 0.0600/0.0720/0.0864 | 1.200/1.200 | 0.2184 | 0.0012 | 0 | 2362 | 0.0625 | 1 |
| eski | aralik_2x | alt_duvar | 284/284 | 0.1200/0.1440/0.1728 | 1.200/1.200 | 0.4368 | 0.0022 | 0 | 2442 | 0.0793 | 1 |
| eski | aralik_2x | ust_duvar | 284/284 | 0.1200/0.1440/0.1728 | 1.200/1.200 | 0.4368 | 0.0025 | 0 | 2442 | 0.0793 | 1 |
| eski | aralik_4x | alt_duvar | 284/284 | 0.2000/0.2400/0.2880 | 1.200/1.200 | 0.7280 | 0.2000 | 0 | 2756 | 0.2203 | 0 |
| eski | aralik_4x | ust_duvar | 287/287 | 0.2000/0.2400/0.2880 | 1.200/1.200 | 0.7280 | 0.0706 | 0 | 2756 | 0.2203 | 0 |
| eski | kama_aralik | alt_duvar | 353/353 | 0.1148/0.1377/0.1653 | 1.200/1.200 | 0.4178 | 0.0008 | 0 | 3104 | 0.1186 | 0 |
| eski | kama_aralik | ust_duvar | 362/362 | 0.1154/0.1385/0.1649 | 1.200/1.200 | 0.4169 | 0.0005 | 0 | 3104 | 0.1186 | 0 |
| eski | l_kanal | duvar | 1031/1319 | 0.2073/0.2488/0.2986 | 1.200/1.200 | 0.7547 | 0.1409 | 0 | 5780 | 0.4304 | 0 |
| eski | l_kanal_bl_yok | duvar | 0/1319 | -/-/- | -/- | - | - | 0 | 1823 | 0.2649 | 0 |
| eski | basamak | duvar | 792/1032 | 0.2076/0.2491/0.2989 | 1.200/1.200 | 0.7556 | 0.1409 | 0 | 4443 | 0.3386 | 0 |
| eski | ince_plaka | kanal_duvar | 643/825 | 0.2053/0.2463/0.2958 | 1.200/1.200 | 0.7472 | 0.0638 | 0 | 4092 | 0.2497 | 0 |
| eski | ince_plaka | plaka | 72/128 | 0.2045/0.2454/0.2944 | 1.200/1.200 | 0.7443 | 0.0639 | 0 | 4092 | 0.2497 | 0 |
| eski | keskin_kama | alt_duvar | 278/288 | 0.1631/0.1958/0.2349 | 1.200/1.200 | 0.5938 | 0.0017 | 0 | 2590 | 0.0242 | 160 |
| eski | keskin_kama | ust_duvar | 290/300 | 0.1768/0.2121/0.2545 | 1.200/1.200 | 0.6434 | 0.0016 | 0 | 2590 | 0.0242 | 160 |
| eski | kutu_tek_duvar_cm | alt_duvar | 286/286 | 0.2000/0.2400/0.2880 | 1.200/1.200 | 0.7280 | 0.2000 | 0 | 3012 | 0.5318 | 0 |

## 4. Sınırlamalar — bu ölçümden ne çıkarılamaz

* Sıkı prizma topolojisi BL **kökenini** kanıtlamaz: çekirdekte tesadüfen prizmatik hücreler N+1. derinliği
  verebilir (referans: 12 / 72 / 169 yüz derinlik 4+). Tersine, köşe geçişlerindeki veya iyileştirmede
  değiştirilmiş hücreler ölçütü sağlamaz; bunlar "tanınmayan / geçiş" olarak raporlanır, "BL yok" olarak değil.
* Ölçüt hücrenin dışbükeyliğini, düzlemselliğini veya geometrik dikliğini denetlemez; pozitif izdüşüm pozitif
  hacim veya çakışmasızlık kanıtı değildir (hacim ve sarım sayısı denetimleri `tools/kabul_testi.py`'dedir).
* Konum sapması yön değişimini de içerir; yükseklik yüzdesi hatası değildir. Sapmanın sıkıştırma, normal
  değişimi veya son iyileştirmeden hangisinden geldiği bu ölçümden çıkarılamaz (bölüm 12).
* Başlangıç (BL sonrası, tet öncesi) yükseklikler son mesh'ten ölçülemez; bunun için `--kayit` modu ve
  backend'in yazacağı kayıt gerekir. Geometrik eşlemede (kimlik yok) yüzde fark verilmez.
* L_b yalnız genel üçgensel fan dalıdır; 1/2/4 üçgenli düğümler ve özel yüz bayrakları için farklı davranış
  tanımlanmamıştır (sayılır ve raporlanır).
* Fluent h5 okuyucu yüz yönünü çoğunluk testiyle OpenFOAM kuralına çevirir (`pmgui.meshio_poly.read_fluent_h5`);
  referansta yön ters çevrilmiştir (notlarda kayıtlı).
