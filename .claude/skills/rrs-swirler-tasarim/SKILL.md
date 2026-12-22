---
name: rrs-swirler-tasarim
description: Radyal-radyal swirler (döndürücü) tasarım projesinin ana akışı. Aero isterlerinden ön tasarım, MitCad çizimi, akış hacmi, polyMesher ağı, tek sektör can yanma odası CFD (önce soğuk, sonra reaktif), değerlendirme ve optimizasyon adımlarını sırayla yürütür. Kullanıcı swirler / döndürücü tasarımı, yeniden tasarım ya da optimizasyon istediğinde ilk bu skill okunur.
---

# Radyal-radyal swirler tasarım akışı (ana skill)

Bu skill bir orkestratördür. Her adımın ayrıntısı kendi skill'indedir; sayı üreten her iş
`rrs_ajan/` altındaki Python araçlarıyla yapılır.

## Değişmez kural: sayı uydurma yok

1. Raporladığın, önerdiğin ya da bir dosyaya yazdığın **her sayı** şu kaynaklardan birinden gelmelidir:
   isterler dosyası (kullanıcı), `rrs_ajan/rrs/veri/kurallar.json`, bir `python -m rrs ...` komutunun JSON çıktısı,
   bir `defter.json` kaydı ya da CFD / ağ günlüğü. Akıldan, "tipik değer", "genelde" diye sayı yazma.
2. Bir değer eksikse **tahmin etme**: `isterler-dogrula` çıktısındaki `eksik` listesini kullanıcıya sor.
3. Tasarım parametresini elle değiştirmek ancak kullanıcının söylediği değerle (`--set anahtar=değer`) olur;
   kendi seçtiğin bir değeri `--set` ile verme. Parametre aramak gerekiyorsa `rrs-optimizasyon` skill'ini kullan.
4. Kullanıcıya bir özet yazmadan önce metni dosyaya kaydedip denetle:
   `python -m rrs denetle --calisma <c> --metin ozet.md` → `kaynaksiz` listesi boş olmalı.
   Boş değilse o sayıları ya kaldır ya da kaynağını gösteren komutu çalıştır.
5. Bir komut `durum` olarak `tamam` dışında bir şey döndürürse (çıkış kodu 2) dur, `mesaj` / `hatalar` alanını
   kullanıcıya aynen aktar; geçici çözüm için sayı uydurma.

## Hazırlık

Bütün komutlar depo kökündeki `rrs_ajan/` klasöründen çalıştırılır:

```
cd rrs_ajan
python -m rrs araclar           # mitcad-cli, polyMesher, OpenFOAM/MiHAD Corrected bulunuyor mu
```

Araç yolları ortam değişkenleriyle verilebilir: `RRS_MITCAD_CLI`, `RRS_POLYMESHER`, `RRS_FOAM_ROOT`.
Eksik araç varsa ilgili adım `arac_yok` döner; o adımı atla ve kullanıcıya hangi aracın eksik olduğunu söyle.

## Adımlar

Çalışma klasörü `<c>` (örn. `calisma/tasarim_01`) şu düzeni kullanır:
`01_on_tasarim`, `02_cad`, `03_ag`, `04_cfd_soguk`, `05_cfd_reaktif`, `06_optimizasyon`.

| # | Adım | Skill | Komut |
|---|------|-------|-------|
| 1 | İsterleri topla ve doğrula | `rrs-isterler` | `python -m rrs isterler-dogrula --isterler ist.json` |
| 2 | Ön tasarım | `rrs-on-tasarim` | `python -m rrs on-tasarim --isterler ist.json --calisma <c>` |
| 3 | Katı model + akış hacmi | `rrs-mitcad-cizim` | `python -m rrs ciz --calisma <c>` |
| 4 | Ağ | `rrs-ag` | `python -m rrs ag --calisma <c>` |
| 5 | Soğuk CFD | `rrs-cfd` | `python -m rrs cfd-kur --calisma <c> --isterler ist.json --mod soguk` + `cfd-calistir` |
| 6 | Değerlendirme | `rrs-degerlendirme` | `python -m rrs degerlendir --calisma <c> --isterler ist.json --vaka <c>/04_cfd_soguk` |
| 7 | Reaktif CFD | `rrs-cfd` | `--mod reaktif` (soğuk sonuç isterleri sağladıktan sonra) |
| 8 | Optimizasyon (gerekirse) | `rrs-optimizasyon` | `python -m rrs optimize ...` |
| 9 | Rapor | — | `python -m rrs rapor --calisma <c>` → `<c>/rapor_sayisal.md` |

Tüm zinciri tek komutla da çalıştırabilirsin (ilk hatada durur):

```
python -m rrs akis --isterler ist.json --calisma <c> --adimlar on_tasarim,ciz,ag,cfd_soguk
```

## Karar kuralları

- Soğuk CFD isterleri (debi toleransı, ΔP/P3, swirl sayısı bandı, CRZ) sağlamıyorsa reaktife geçme.
  Önce `kalibre` (CFD C_d'si ile tasarımı yeniden boyutlandırma) ya da `optimize` çalıştır.
- Kural ihlali seviyesi `hata` ise tasarımı çizdirme; `uyari` ve `bilgi` kullanıcıya bildirilir.
- `kurallar.json` içinde `"dogrulama": "dogrulanmali"` olan kurallar başlangıç değerleridir; raporda bunu belirt.
- Kullanıcıya sonuç verirken `rapor_sayisal.md` tablolarını kullan; kendi cümlende geçen her sayı o tablolarda olmalı.
