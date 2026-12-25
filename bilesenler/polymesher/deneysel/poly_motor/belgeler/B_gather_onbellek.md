# Aşama B: yarışsız gather ve ayrışım önbelleği

Dosyalar: `prototip/dny_gather.hpp`, `gather_bench.cpp`, `dny_ayrisim.hpp`; `yama/01_ayrisim_onbellegi.patch`, `yama/02_gather.patch`.

## Gather

Girdi: her öge i için `emit(i, add)`; çıktı: satır başına artan öge listesi (CSR).

```
AYRIK:  paralel t: sayac[t][satir]++ (yalnız t'nin ögeleri)
        paralel satir: t sırasıyla önek; start[satir+1] = toplam
        seri: start öneki
        paralel t: list[start[satir] + sayac[t][satir]++] = i
KOVA:   paralel t: (satir, oge) çiftlerini satır aralığına göre kovala
        paralel aralık: kovaları t sırasıyla say, sonra doldur
```

Atomik işlem, kilit ve sıralama yoktur. Her bellek hücresini tek iş parçacığı yazar. Ögeler blok sırasıyla birleştiği için sonuç seri sayma sıralamasıyla aynıdır.
Seçim ortam değişkeniyle: `PM_GATHER=atomik` (varsayılan, eski yol), `ayrik`, `kova`, `seri`, `oto`. `oto`, sayaç belleği 128 MB'yi aşarsa kovaya geçer.

aerojet ağı, 4 iş parçacığı, ortanca (ms):

| Liste | Seri | Atomik (bugünkü) | Ayrık | Kova |
|---|---:|---:|---:|---:|
| hücre → yüz | 24,8 | 40,5 | 12,0 | 24,7 |
| nokta → yüz | 194 | 237 | 116 | 111 |
| 64 satırlı yapay çekişme | 61 | 1.124 | 32,6 | 85 |

Ek bellek (4 iş parçacığı): ayrık 8,8 ve 48,9 MB, kova 55 ve 146 MB. Yanlış paylaşım riski yalnız blok sınırındaki önbellek satırındadır; sayaçlar iş parçacığı başına ayrı ayrılır.
Bugünkü atomik yol bu makinede 4 iş parçacığında seri döngüden yavaştır. Mutlak kazanç çağrı başına 0,03–0,12 s ile sınırlıdır.

Yarış denetimi: clang 18 ThreadSanitizer + Archer (OpenMP eşzamanlamasını tanır), `prototip/gather_yaris.cpp`, 2/4/8 iş parçacığı: 0 uyarı, sonuç seri ile aynı. Bilerek yarışlı kontrol programında 1 uyarı verdi, yani denetim çalışıyor. Bütün polyMesher ThreadSanitizer ile koşulmadı.

## Ayrışım önbelleği

Kalite motoru aynı ağı dört kez baştan ölçüyordu (`review20 measure`). Önbellek yüz merkezini, normalini ve üçgen yelpazesini saklar.
Sürüm / geçersizleme: nokta koordinatları bit bit karşılaştırılır; oynayan noktanın yüzleri ve onların hücreleri yeniden hesaplanır. Topoloji değişirse önbellek bütünüyle kurulur.
Denetim: `PM_ONBELLEK_DENETLE=1` her çağrıda eski ölçümle bit bit karşılaştırır; beş vakada fark yok.
kutu_300k: `measure` toplamı 2,73 → 0,45 (yalnız paralel) → 0,22 s (paralel ve önbellekli); yüz hesabı 4,18 M → 1,07 M; bellek +80 MB (tepe RSS 456 → 511 MB).

## Komutlar

```
bash araclar/derle_deney.sh <gmsh-sdk> <calisma> pm_yeni
python3 araclar/kosu.py --ikili temel=pm_base --ikili yeni=pm_yeni@PM_GATHER=oto --vaka kutu_300k --is 1,2,4,8 --tekrar 3 --json x.json
```

## Yapılmayan

`review15/src/local.hpp` yerel aramasının kesin hızlandırması tasarlandı, uygulanmadı: önbellekten sonraki profilde bu bölümün payı küçüktü ve profil düzleşti.
Geri alma: ortam değişkeni verilmezse gather eski yolu kullanır; `PM_AYRISIM=eski` ölçümü eski haline döndürür.
