---
name: or-t-mimariye-gore-fark-mimari-basina-fark
description: "Mimariye göre farklar: Mimari başına farklar. Yanma odası düz akışlı annular değilse (ters akışlı annular turboşaft, can, can-annular, mikro turbojet, endüstriyel) boyutlandırma adımlarının nasıl değiştiğini ve hangi araçların geçerli olmadığını öğrenmek için kullan."
---

# Mimariye göre farklar — Mimari başına farklar

Mimari: ortak · Grup: tasarim / mimari. Aynı konunun diğer parçaları: `or-t-mimariye-gore-fark-amac`, `or-t-mimariye-gore-fark-arac-kapsami-bugun`, `or-t-mimariye-gore-fark-adimlar`, `or-t-mimariye-gore-fark-sik-yapilan-hatala`, `or-t-mimariye-gore-fark-fiziksel-yon-hatir`, `or-t-mimariye-gore-fark-ornek-girdiler-yer`.

### Düz akışlı annular (aero turbofan/turbojet, eksenel kompresör)
- Temel durum. A_ref = dış ve iç kasa arasındaki halka alanı; D_ref = halka yüksekliği.
- Delikler iç ve dış duvarda karşılıklı: Holdeman sabiti karşılıklı jet değeri.

### Ters akışlı annular (turboşaft, turboprop, santrifüj kompresörlü küçük motor)
- Hava dış anülüsten **geriye doğru** akar, kubbede 180 derece döner, liner içinde öne doğru yanar, çıkışta bir kez
  daha 180 derece dönerek türbine girer. Motor boyu kısalır, mil kısalır.
- Boyutlandırma farkları:
  - Liner yüzey alanı / hacim oranı büyük → **soğutma havası payı daha yüksek**; seyreltmeye kalan hava azalır.
  - Dönüş kanalları ek basınç kaybı getirir; PLF için annular değeri alt sınır kabul edilir (**doğrulanmalı**).
  - Anülüs debisi dış ve iç tarafta farklı yönde tükenir: delik sıralarının α ve K değerleri sıraya göre düz akıştan
    farklı sıralanır. `delik_cd` kullanılabilir ama α ve q_an doğru anülüs debisiyle verilmelidir.
  - Çıkış dönüş kanalı da soğutulmalıdır; PF, dönüş kanalındaki karışmadan etkilenir.
  - Ortalama yarıçap büyük, halka yüksekliği küçüktür: θ'daki D_ref küçülür, enjektör sayısı artma eğilimindedir.
  - Yakıt çoğu zaman savurmalı (slinger) ya da az sayıda basınçlı/hava üflemeli enjektörle verilir.
- **Kod desteği yok:** `geometry/mitcad_io.py` x ekseninde tek yönlü akış varsayar; `aero/network.py` anülüs debisini
  buna göre biriktirir. Ters akışlı geometri bu araçlara verilirse sonuç yanlıştır.
- **Yeni araç önerisi:** `ters_akis_anular_boyutla(ister)`; `mitcad_io` için akış yolu boyunca (yay uzunluğu) koordinat;
  `network` için yönlü anülüs debisi; dönüş kanalı kayıp katsayısı (`donus_kanali_kaybi`).

### Can (tubular; küçük endüstriyel, eski motorlar, deney düzenekleri)
- A_ref = kasa dairesel kesiti; D_ref = kasa çapı. PLF tipik 37 (literatür).
- Delikler tek duvardan girer: Holdeman tek taraflı sabiti; jet hedefi eksene ulaşmaktır.
- Liner/kasa alan oranı için klasik değer 0,7 civarıdır (**doğrulanmalı**).
- Boy/çap oranı annulardan büyüktür; ağırlık ve basınç kaybı fazladır, bakım ve deney kolaydır.
- **Yeni araç önerisi:** `can_boyutla(ister)`, `can_boyutlar(A_ref, k, can_sayisi)`.

### Can-annular (tubo-annular; endüstriyel ve bazı aero motorlar)
- Birden çok can ortak bir halka kasada. Toplam hava can sayısına bölünür; her can ayrı boyutlandırılır.
- PLF tipik 28. Canlar arası alev geçiş boruları tutuşmayı yayar.
- Geçiş kanalı (dairesel kesitten halka dilimine) PF'yi ve soğutma yükünü etkiler; 1D bağıntı bunu görmez.
- Anülüs akışı canlar arasında düzensizdir: delik Cd değerleri çevresel olarak değişir.

### Mikro turbojet (itki 1 kN altı; depodaki ana model AeroJET bu sınıftadır)
- Düşük basınç oranı → P3 ve T3 düşük → **θ ve verim kritik**; kimyasal ölçüt genellikle A_ref'i yönetir.
- Buharlaştırıcı boru/çubuk yaygındır: ayrı yol verme (gaz ya da kızdırma bujisi) gerekir; SMD kavramı doğrudan uygulanmaz.
- Genellikle ayrı film soğutma yoktur (`cooling_type = none`); metal sıcaklığı delik jetleri ve anülüs taşınımıyla sınırlanır.
- Küçük delik çapları imalat sınırına dayanır; düşük Reynolds sayısında Cd korelasyonu **doğrulanmalı**.
- İzin verilen basınç kaybı ve referans hız büyük motorlardan yüksek olabilir.
- Mevcut model için: `aerojet_ister_analiz`, `aerojet_revizyon`, `delik_siralari`, `delik_kaydir`.

### Endüstriyel (yer tipi gaz türbini)
- Yakıt çoğunlukla doğal gaz; fakir ön karışımlı (kuru düşük NOx) yanma. Jet-A'ya sabit araçlar
  (`far_hesapla`, `alev_sicakligi`) **geçersizdir**; yakıt parametreli araç gerekir.
- Boyutlandırmayı kalış süresi (CO yanması), sönme ve yanma dinamiği yönetir; ağırlık ikinci plandadır.
- Hava çoğunlukla ön karıştırıcıdan girer; seyreltme havası azdır ya da yoktur.
- Kısmi yükte CO için yakıt kademelendirme gerekir.
- **Yeni araç önerisi:** `alev_sicakligi_yakit`, `kalis_suresi`, `on_karisim_geri_tepme_denetimi`.
