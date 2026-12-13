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

| tablo | eski ms/correct | yeni ms/correct | hızlanma (correct) | yazma başına tür hesabı | 10 iterasyonda bir yazma ile toplam |
|---|---|---|---|---|---|
| 62x8x51x5 (71 MB) | 185.4 | 82.9 | 2.24x | 136 ms | 2.12x |
| 62x8x101x11 (309 MB) | 311.5 | 157.0 | 1.98x | 251 ms | 1.88x |

Her iterasyonda yazma (en kötü durum, 309 MB tablo): 1.27x. `-march=native` (FMA) ile de
bit farkı yok. 200 000 hücre; bit denetimi 45.5 milyon değer, 0 fark.

Ölçülen yalnızca tablo sorgusudur; çözücünün toplam süresindeki payı kurulumla değişir.
