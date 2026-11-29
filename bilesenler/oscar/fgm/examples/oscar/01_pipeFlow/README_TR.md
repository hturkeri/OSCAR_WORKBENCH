# Dairesel boru akışı

- Eksen: x; uzunluk 0.5 m, çap 0.02 m.
- Hava, sabit özellikler, enerji kapalı; SST k-omega RANS.
- `inlet`: 10 m/s, yüzde 5 türbülans, hidrolik çap 0.02 m.
- `outlet`: 0 Pa gösterge basıncı. `walls`: kaymama, adyabatik.
- simpleFoam, 500 iterasyon; kaba tetrahedral ağ.

OSCAR CFD'de bu klasörü File > Open Case ile açın. Hazır başlangıç alanlarını
kullanarak Run Calculation ile başlayın. Komut satırı: `Allrun.ps1`.
Basınç düşüşünü ve çıkışa doğru gelişen hız profilini inceleyin. Giriş düz profildir;
Poiseuille tam gelişmiş laminer akış çözümü bu türbülanslı örneğin referansı değildir.
Duvar çözünürlüğünü yPlus ile kontrol edin; bu ağ nicel sürtünme doğrulaması değildir.
