# CHT doğrulama sonuçları — 22 Ekim 2026

OpenCFD v2412 üzerinde iki yeni çözücü ve `libfgmThermalCoupling.so` derlendi.

## Reaksiyonsuz benchmark karşılaştırması

| Ağ / koşu | Maksimum sıcaklık farkı [K] | Arayüz akısı farkı [W/m²] | Göreli akı farkı |
|---|---:|---:|---:|
| 8+8 hücre, Kararlı | 1.45472e-06 | 6.75104e-05 | %7.4261e-06 |
| 8+8 hücre, Geçici | 0.000155202 | 0.00073944 | %0.16332 |
| 16+16 hücre, Kararlı | 2.63287e-06 | 9.23168e-05 | %1.0155e-05 |
| 16+16 hücre, Geçici | 0.000138741 | 0.00131641 | %1.1966 |

Kararlı analitik çözüm: q = 909.090909 W/m², arayüz T = 309.090909 K.
FGM analitik sıcaklık hatası kaba ağda 7.953e-07 K, ince ağda 2.445e-06 K.

Geçici karşılaştırma t=0.02 s anındadır. Isı dalgası arayüze henüz zayıf ulaşmıştır: ince ağ referans akısı yaklaşık 0.110 W/m² olduğundan 0.00132 W/m² mutlak fark yaklaşık %1.20 göreli fark verir. Sıcaklık farkı 0.00014 K civarındadır. Bu iki ağ/zaman adımı kontrolü, tam bir mertebe yakınsaması çalışması değildir.

Kabul koşulları: eş çözücüler arasında ΔT < 0.01 K, Δq < 0.01 W/m²; ayrıca iki bölgenin arayüz sıcaklığı ve enerji akısı sürekliliği, sıfır reaksiyon kaynağı ve tablo entalpi artık değeri denetlenir.

![Sıcaklık profilleri](tests/cht_temperature_profiles.png)

## Gerçek tablo entegrasyon testleri

| Case | Gaz enerji akısı [W/m²] | Katı akısı [W/m²] | Göreli akı uyumsuzluğu |
|---|---:|---:|---:|
| methanolSprayWall | 189.12142 | 189.12143 | 6.736e-08 |
| reactingGasWall | 10455.545 | 10455.544 | 1.439e-07 |

Metanol spray: buharlaşma debisi 1e-10 kg/s; 100 global iterasyonda tam 100 bulut ilerletmesi. Enerji eşleşmesi iterasyonları enjeksiyonu tekrar etmedi.
Reaksiyonlu heptan gazı: 2 µs sonunda ortalama fiziksel C artışı 0.00286528; maksimum kaynak 19669.1 kg/(m³ s).

Bunlar küçük ağlı entegrasyon ve korunum testleridir; deneysel alev/spray validasyonu değildir. FGM lookup, tür toplamı, entalpi/progress artık değerleri ve gerçek entalpi denklemi arayüz akısı ayrıca kontrol edildi.

## MPI ve yeniden başlatma

İki MPI işleminde her iki çözücü çalıştırılıp tüm bölgeler yeniden birleştirildi.
- steady: maksimum gaz T farkı 1.36792e-06 K; ha farkı 0.00136792 J/kg.
- transient: maksimum gaz T farkı 1.289e-08 K; ha farkı 1.289e-05 J/kg.
- restart: maksimum gaz T farkı 1.67e-08 K; ha farkı 1.67e-05 J/kg.

Yeniden başlatma: 0.02 s kaydından 0.025 s’ye devam ile 0→0.025 s kesintisiz koşu karşılaştırıldı.

Makine tarafından okunabilir sonuçlar: `tests/cht_results.json`, `tests/cht_fine_results.json`, `tests/cht_validation_results.json`, `tests/cht_parallel_restart_results.json`.
Çalıştırma ve kapsam: [CHT_README.md](CHT_README.md).
