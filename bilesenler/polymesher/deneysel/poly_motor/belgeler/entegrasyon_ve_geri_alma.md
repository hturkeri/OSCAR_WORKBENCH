# Entegrasyon ve geri alma planı

Hiçbiri ana koda uygulanmadı. Her madde ayrı PR ve ayrı onay ister.

## 1. Ayrışım önbelleği (öneri: al)

- Değişen dosyalar: `quality/engine.cpp`, `quality/kernels.hpp`, `quality/native.cpp`; yeni başlık `dny_ayrisim.hpp` (üretimde `quality/decomposition_cache.hpp`). Deney zamanlayıcıları alınmaz.
- Kapı: bütün regresyon ağlarında bayt eşitliği; `PM_ONBELLEK_DENETLE=1` ile bir tam koşu; 1/2/4/8 iş parçacığı; Windows derlemesi.
- Bedel: hücre başına yaklaşık 0,46 KB ek bellek (173 bin hücrede 80 MB).
- Geri alma: `PM_AYRISIM=eski`, kalıcı olarak PR'ın geri alınması. Ağ aynı olduğu için veri göçü yoktur.

## 2. Atomiksiz gather (öneri: al, küçük kazanç)

- Değişen dosyalar: `polyMesher.cpp` (`rowsAscending`), `pm_dual.hpp` (`fillAscending`), `pm_itemrows.hpp`; yeni başlık.
- Kapı: bayt eşitliği, `cpp` birim sınaması (seri ile eşitlik, 1–8 iş parçacığı), OpenMP'yi tanıyan ThreadSanitizer (Archer) denetiminin motorun tamamında tekrarı.
- Geri alma: `PM_GATHER=atomik`.

## 3. Uyarlamalı dual merkez (öneri: henüz alma; hacim oranı ölçütü eklenince periyodik ağlar için isteğe bağlı anahtar)

- Ağ değişir. cfg anahtarı varsayılan kapalı gelmeli; periyodik ve arayüzlü ağ dışında uyarı vermeli.
- Kapı: periyodik eşleşme, checkMesh, gerçek swirler ağı, çözücüde kısa karşılaştırma koşusu (yapılmadı).
- Geri alma: anahtarı kapatmak; seçim topolojiyi değiştirmez.

## 4. Kalite bitişinde kısmi kabul (öneri: ayrı inceleme)

- `quality/finish.hpp`: kalan içbükey hücre varken, öteki bütün denetimler geçerse azalmayı kabul eder.
- Geri alma: `PM_FINISH_KISMI=0`.

## 5. Araç olarak kalabilecekler

- STEP tanı: Workbench geometri hücresinde yalnız rapor olarak. Onarım, yüz numarası eşlemesi cfg yamalarına bağlanmadan alınmamalı.
- Sınır tabakası yumuşatma: önce büyük ve dönel geometride sınanmalı; periyodik yamada bugünkü sürüm yama kenarını sabit tutar.

## Alınmayacaklar

- Genel hücre birleştirme, ağ sonrası şişirme, izdüşümlü dual nokta (`PM_DUAL_PROJECT`) varsayılanı.

## Ortak geri alma

Deneyin tamamı `bilesenler/polymesher/deneysel/poly_motor/` altındadır; klasörü silmek yeterlidir. Üretim derlemesi bu klasörü okumaz.
