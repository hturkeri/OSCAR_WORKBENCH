# oscarLive: canlı alan kanalı

Çözücü koşarken seçilen alanları seçilen yüzeylerde **çözücünün belleğinden** örnekler ve adlandırılmış
paylaşımlı belleğe kopyalar. MiHAD CFD (FoamStudio) grafiği bu bellekten okur. Vaka klasörüne sonuç dosyası
yazılmaz, okunmaz; çözücü GUI'yi hiç beklemez.

Fonksiyon objesi olduğu için çözücü kaynağı değişmez: stok OpenFOAM çözücüleri (simpleFoam,
buoyantSimpleFoam ...) ve bütün FGM çözücüleri `controlDict` üzerinden aynı kütüphaneyi yükler.

```
functions
{
    oscarLive
    {
        type        oscarLiveFields;
        libs        ("liboscarLive.dll");      // Linux: liboscarLive.so
        token       a1b2c3d4e5f6;              // GUI ile ortak ad (foamstudio.json > live.token)
        interval    100;                       // kaç iterasyonda / zaman adımında bir
        fields      (U p T);                   // volScalarField / volVectorField; olmayan ad atlanır
        surfaces
        {
            kesit { type plane; point (0 0 0); normal (0 0 1); }
            duvar { type patch; patches (wall); }
            // herhangi bir sampledSurface tanımı da olur (isoSurface, cuttingPlane ...)
        }
    }
}
```

## Nasıl çalışır

| Blok | Ad | İçerik |
|---|---|---|
| kontrol | `OSCAR-live-<token>-ctl` (65536 bayt) | durum, işlemci sayısı, geçerli veri nesli, GUI isteği |
| veri (işlemci başına) | `OSCAR-live-<token>-<runId>-r<rank>-g<nesil>` | JSON dizin, yüzey geometrisi (bir kez), alan değerleri (float32) |

- Windows: sayfa dosyası destekli `CreateFileMapping` (`Local\<ad>`). Linux: `shm_open` (`/dev/shm`, RAM).
- Paralel koşuda her işlemci kendi parçasını keser ve kendi bloğuna yazar; ana işleme toplama yoktur.
- Alan değerleri seqlock ile yazılır (sayaç tek = yazılıyor). Okuyucu yarım yazımı fark edip yeniden okur.
- Yüzey ya da alan listesi değişince yeni **nesil** açılır; aynı nesilde yalnız değerler üzerine yazılır.
- GUI kontrol bloğuna aynı sözdiziminde istek yazar (`interval`, `fields`, `surfaces`, `publishNow true`);
  çözücü bir sonraki adımın sonunda uygular, yeniden başlatma gerekmez.
- Koşu bitince (`end()`) son değerler bir kez daha yayınlanır.
- Hata olursa (bellek açılamadı, yüzey kurulamadı) uyarı yazılır ve yayın durur; çözücü etkilenmez.

Bayt düzeyi düzen `oscarLiveShm.H` başındadır; Python okuyucu `GUI/foamstudio/core/live_fields.py`.

## Derleme

- Kurulu OpenFOAM ortamı: `wmake libso src/oscarLive` (`Allwmake` içinde).
- wmake'siz (Windows çapraz derleme dahil): `tools/build_oscarlive.sh`.
  `openfoam/bin/liboscarLive.dll` bu betikle, MinGW-w64 GCC 9.3 (posix) ve v2106 başlıklarıyla derlendi.

## Sınama

- `tests/test_canli_alan.py` (depo kökü): protokol, okuyucu, vaka yazıcı, Çözüm hücresi ayarları.
- `tests/oscarLive/run_live_check.py`: gerçek çözücüyle uçtan uca; son çerçeve çözücünün yazdığı alanla
  hücre hücre karşılaştırılır.

## Sınırlar

- Kanal aynı makinedeki süreçler içindir. SSH ile kümede (HPC) koşan işlerde kullanılamaz.
- Değerler float32 aktarılır (grafik için); hesap çözücüde çift duyarlıklı kalır.
- Çok bölgeli (cht) çözücülerde fonksiyon objesine `region <ad>;` eklenmelidir (GUI henüz yazmıyor).
