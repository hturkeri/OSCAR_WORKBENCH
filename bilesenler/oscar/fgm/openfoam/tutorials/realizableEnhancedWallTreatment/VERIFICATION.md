# Linux / OpenCFD v2412 sayısal doğrulama

27 Ekim 2026: libfgmEnhancedWallTreatment temiz derlendi; aşağıdaki testlerin
tamamı `check_realizable_ewt.py` denetiminden geçti. Native Windows DLL'leri
bu çalışma kapsamında güncellenmedi.

| Ölçüt | İnce FGM | Kaba FGM | Kaba rhoSimpleFoam |
|---|---:|---:|---:|
| Hücre | 6400 | 480 | 480 |
| İterasyon | 2400 | 2400 | 2400 |
| Duvar y+ aralığı | 0.287–0.446 | 69.65–96.41 | 69.65–96.41 |
| Duvara giren ısı [W] | 5.00879 | 3.50475 | 3.50476 |
| Bağıl kütle dengesizliği | 1.52e-11 | 3.51e-12 | 3.07e-12 |
| Bağıl enerji dengesizliği | 1.38e-7 | 6.87e-10 | 8.88e-10 |
| Dış bölge Cmu aralığı | 0.0354–0.2447 | 0.0165–0.2311 | — |

- Kaba FGM/native termo karşılaştırmasında maksimum T farkı 0.000172 K,
  maksimum U bileşeni farkı 0.000200 m/s altında.
- Dış bölge limiti testinde k, epsilon, nut, T, p ve U alanları native
  realizableKE ile yazdırılan hassasiyette aynı (20 iterasyon).
- Mevcut fgmEWTKEpsilon 20 iterasyonluk regresyon testini geçti.
- Kontrol edilen U/k/ha başlangıç artıkları 1e-4 altında; k/epsilon pozitif,
  nut/alphat negatif değil. Ham epsilon artığı cebirsel iki-katmanlı kapanış
  nedeniyle bu yakınsama ölçütüne dahil değildir.

## Sınırlar

İnce/kaba ağ toplam duvar ısısı farkı yaklaşık **%30.03**. Bu iki aşırı farklı
ağ ağdan bağımsızlık göstermez; özellikle ısı transferi öngörüsü için ek ağ
çalışması ve deneysel karşılaştırma gerekir. FGM/native karşılaştırması tablo
ve termo bağlantısının sayısal tutarlılığını denetler; her ikisi de aynı EWT
kütüphanesini kullanır. Fluent ile birebir veya deneysel doğrulama yapılmadı.

İlk gevşetme ayarlarıyla ince ağ kararsızdı. Son test üniform başlangıçtan,
SIMPLE p=0.3/U=0.7 ve nutRelaxation=0.2 ile geçti. Ön çözüm aktarımı gerekmiyor.
Kaba FGM/reference case'lerinde de nutRelaxation=0.2 kullanıldı. Tek basınçlı
tablo toleransı %5 olarak korundu; basınç veya C kırpması eklenmedi.

Ham rapor: `openfoam/tests/realizable_ewt_results.json`.
Grafik: `openfoam/tests/realizable_ewt_channel.png`.
Bunlar Allrun sonunda yeniden üretilir; kaynak ZIP'i hesaplama sonuçları yerine
bu özet raporu ve tekrar üretilebilir test girdilerini içerir.
