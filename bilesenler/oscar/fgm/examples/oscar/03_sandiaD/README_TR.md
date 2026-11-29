# Sandia D — kaba ağlı eğitim vakası

5 derecelik wedge, x=0…0.72 m, dış yarıçap 0.108 m; 180 eksenel,
48 radyal hücre (8640 hücre). Jet çapı 7.2 mm; pilot halka çapları 7.7/18.2 mm.

| Giriş | Hedef hız | Sıcaklık | Saf CH4 referanslı Z |
|---|---:|---:|---:|
| jet | 49.6 m/s | 294 K | 0.1563722648 |
| pilot | 11.4 m/s | 1880 K | 0.04272602345 |
| coflow | 0.9 m/s | 291 K | 0 |

Jet hacimce yüzde 25 CH4 + yüzde 75 kuru havadır. Pilot yanmış gazdır.
Girişlerde 0.002 s hız rampası; k-epsilon + reactingFGMFoam; hedef süre 0.01 s.
Kaynak: [TNF/Sandia Release 2.1](https://tnfworkshop.org/wp-content/uploads/2019/02/SandiaPilotDoc21.pdf).

OSCAR CFD'de klasörü açıp hazır alanlarla Run Calculation kullanın; yeniden
Initialize yapmak hız rampasını değiştirebilir. Sıcaklık, Zmean ve cNorm inceleyin.
FGM_CResidual/FGM_hResidual tablo kapsamının takibine yardımcı olur.
`inlet_report.json` ham termokimyasal giriş hesabını içerir; GUI yazıcısı T/Z/c
üzerinden taşınan ha ve C'yi tabloya uygun yeniden belirler.
Bu kurulum deneysel doğrulaması tamamlanmış bir Sandia benchmark sonucu değildir.
