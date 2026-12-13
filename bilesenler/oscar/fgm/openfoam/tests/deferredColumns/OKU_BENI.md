# Ertelenmiş tür sütunları: bit-bit denetim ve hız ölçümü

`FGMCombustion::correct()` artık her çağrıda yalnızca etkin sütunları (tür olmayan 17
sütun) enterpole eder; 53 `Y_*` sütunu yazma anında aynı girdilerden hesaplanır.
`bench.cpp`, `FGMTable` / `FGMCombustion::correct` mantığının OpenFOAM'suz bir kopyasıdır:
eski yol (her çağrıda 70 sütun) ile yeni yolu (17 sütun + yazmada 53 tür) aynı girdilerle
koşturur, her `correct()` sonrası etkin sütunları ve her yazmadan sonra bütün sütunları bit
deseniyle karşılaştırır.

## Çalıştırma

```bash
pip install cantera scipy matplotlib numpy
# 1) gerçek tablo: fgm.py (13 Z, 51 c, 5 eta, GRI-3.0 CH4/hava) -> pdf_table.py -> prepare_table.py
# 2) ikili döküm (isteğe bağlı c/eta yeniden örnekleme: varsayılan üretim boyutu 101 c, 11 eta)
python3 -I dump_table.py <hazir_tablo>/table.npz default.bin 101 11
g++ -O3 -std=c++17 -o bench bench.cpp
./bench default.bin 200000 30 10    # hücre, iterasyon (3 correct/iter), kaç iterasyonda bir yazma
```

Çıkış kodu 0 = hiç bit farkı yok.

## Sonuç (2026-12-13, bulut, 4 çekirdek, g++ 13 -O3, tek iş parçacığı)

200 000 hücre, 30 iterasyon x 3 `correct()` (çözücü sırası: önce yalnız ha, sonra Z/Zvar,
sonra C değişir), 10 iterasyonda bir yazma. Noktaların %20'si g=0, %9'u Z=0, %14'ü eta=0
(saf hava/yakıt ve adyabatik bölgeler). Hızlanma eski koda göre, yazma maliyeti dahil.

| yol | 309 MB tablo (62x8x101x11) ms/correct | toplam | 71 MB tablo (62x8x51x5) ms/correct | toplam |
|---|---|---|---|---|
| eski (her çağrıda 70 sütun) | 270.8 | 1.00x | 186.3 | 1.00x |
| türler yazma anında | 129.9 | 1.98x | 75.1 | 2.35x |
| + seyrek tensör stencil (PR'da) | 107.5 | 2.37x | 65.5 | 2.69x |
| + Z/g ve c aşamasını yeniden kullanma (PR'da değil) | 98.1 | 2.59x | 61.8 | 2.84x |

`enthalpyAtTemperature` (sabit-T sınır yüzleri): 1.364 → 0.435 µs/yüz (3.14x, 309 MB);
0.606 → 0.288 µs/yüz (2.11x, 71 MB).

Bit denetimi: her `correct()` sonrası etkin sütunlar ve koordinatlar, her yazmadan sonra
bütün sütunlar, 50 000 `enthalpyAtTemperature` sonucu: 0 fark (`-march=native`/FMA ile de).

Son satır (Z/g ve c aşamasının değişmeyen girdilerde yeniden kullanılması) kodda yok:
hücre başına ~120 bayt ek bellek ister, kazancı ~%9.

Ölçülen yalnızca tablo sorgusudur; çözücünün toplam süresindeki payı kurulumla değişir.
