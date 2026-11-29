# Ölçekleme taban çizgisi (v22)

İkili: v22 (6af043f) + yalnız `[MEM]` Windows eşdeğeri (çıktı aynı). Makine: 2 çekirdek, 7 GB, **paylaşımlı** (başka
ölçümler aynı anda koşuyordu: duvar süresi CPU süresinden ~%60 büyük). `PM_THREADS=2`. 35k: 3 tekrarın en küçüğü;
255k / 300k / 1M: tek koşu (1M bilerek bir kez). Araç: `tools/olcekleme.py`; vaka seti: `run/bench/` (README'ye bak).
Tepe RSS: çocuk sürecin `ru_maxrss` değeri. Tarih 2026-11-22.

## 1. Ölçülen

| Vaka | Hücre | Duvar s | CPU s | Tepe RSS MB | ms/hücre (duvar) | ms/hücre (CPU) | KB/hücre (tepe) |
|---|---|---|---|---|---|---|---|
| kutu 35k | 34 941 | 9.6 | 5.8 | 147 | 0.275 | 0.166 | 4.30 |
| kutu 300k | 292 760 | 93.2 | 57.9 | 1021 | 0.318 | 0.198 | 3.57 |
| kutu 1M | 1 026 115 | 312.2 | 243.0 | 3656 | 0.304 | 0.237 | 3.65 |
| swirler 255k | 254 754 | 126.0 | 73.7 | 829 | 0.495 | 0.289 | 3.33 |

Hedef hücre sayılarına yakınlık (kutu): 35k -0.2 %, 300k -2.4 %, 1M +2.6 % (boyutlar `maxSize` 1.0 / 0.42 / 0.2546;
`minSize = maxSize/30`; hücre ∝ maxSize^-2.45).

## 2. Aşama süreleri (s, duvar) ve payları

| Vaka | SURFACE | REGIONS | BL | TET | TETREFINE | POLY | BLJOIN | POLYQUALITY | PLANAR | CHECK | WRITE |
|---|---|---|---|---|---|---|---|---|---|---|---|
| kutu 35k | 0.61 | 0.01 | 0.13 | 0.74 | 0.26 | 1.84 | 0.08 | 1.17 | 3.31 | 1.02 | 0.16 |
| kutu 300k | 4.37 | 0.11 | 1.23 | 12.70 | 4.49 | 21.10 | 0.78 | 10.78 | 27.49 | 8.19 | 1.23 |
| kutu 1M | 13.10 | 0.30 | 3.69 | 43.28 | 26.60 | 70.69 | 4.66 | 53.13 | 72.09 | 19.11 | 3.44 |
| swirler 255k | 5.39 | 0.14 | 2.02 | 13.69 | 3.38 | 21.02 | 1.25 | 27.89 | 38.05 | 9.55 | 2.33 |

Pay (%, aşama toplamına göre):

| Vaka | SURFACE | BL | TET | TETREFINE | POLY | POLYQUALITY | PLANAR | CHECK | diğer |
|---|---|---|---|---|---|---|---|---|---|
| kutu 35k | 6.6 | 1.4 | 8.0 | 2.8 | 19.8 | 12.5 | 35.4 | 10.9 | 2.7 |
| kutu 300k | 4.7 | 1.3 | 13.7 | 4.9 | 22.8 | 11.7 | 29.7 | 8.9 | 2.2 |
| kutu 1M | 4.2 | 1.2 | 14.0 | 8.6 | 22.8 | 17.1 | 23.2 | 6.2 | 2.7 |
| swirler 255k | 4.3 | 1.6 | 11.0 | 2.7 | 16.9 | 22.4 | 30.5 | 7.7 | 3.3 |

Gözlem: PLANAR + POLY + POLYQUALITY toplamı her vakada ~%65-75; TET / TETREFINE payı büyüdükçe artıyor (%11 -> %23,
1M'de TETREFINE 10x hücreye 100x süre: 0.26 -> 26.6 s; muhtemelen Gmsh HXT çalışma belleği / sayfalama, ölçülmedi).

## 3. Ölçekleme eğrisi

Süre hücreyle yaklaşık doğrusaldır: duvar 0.27-0.32 ms/hücre, CPU 0.17-0.24 ms/hücre (CPU/hücre 35k'dan 1M'ye +%43:
hafif üstel). Bellek: tepe 3.6-3.7 KB/hücre (35k'da 4.3, sabit yük). Kutu 3 nokta için en küçük kareler doğrusu:
**304 s / milyon hücre** (duvar), **242 s / M** (CPU), **3.55 GB / M** (tepe RSS).

## 4. Doğrusal TAHMİN (ölçülmedi)

| Hücre | Duvar süresi (tahmin) | Tepe RSS (tahmin) |
|---|---|---|
| 5 M | ~1520 s (~25 dk) | ~17.8 GB |
| 20 M | ~6080 s (~1.7 sa) | ~71 GB |

Bu iki satır yalnız kutu 35k / 300k / 1M noktalarından doğrusal uzatmadır. CPU/hücre artışı ve TETREFINE'ın üstel
görünümü yüzünden süre için alt sınır sayılmalıdır; bellek doğrusal ise 5M bile 7 GB'ı, 20M tipik iş istasyonunu
(64 GB) aşar: büyük mesh için bellek azaltma (aşama içi bırakma, bölge bölme) süreden önce gerekir.

## 5. Ölçüm altyapısı değişikliği

- `PM_MEM=1` artık Windows / MinGW'de de `[MEM] stage=... rss=... tepe=...` yazar: `K32GetProcessMemoryInfo`
  (kernel32; WorkingSetSize / PeakWorkingSetSize). `-lpsapi` gerekmez: `DERLEME.txt` komutu aynı. Bildirimler
  `<windows.h>` olmadan elle yapıldı (min/max makroları girmesin). Anahtar kapalıyken hiçbir şey okunmaz / yazılmaz.
  Windows çapraz derleme geçti (`/tmp/infra.exe`, içe aktarma tablosunda `K32GetProcessMemoryInfo`); Windows'ta
  çalıştırılmadı (wine yok), yani Windows değerlerinin doğruluğu henüz görülmedi.
- Bayt özdeşliği (kutu ve swirler, `PM_THREADS` 1 ve 2): points / faces / owner / neighbour / boundary ve Fluent
  `.msh` referansla özdeş; `PM_MEM` kapalıyken log aynı (swirler'de tek fark süre satırındaki boşluk hizası).
