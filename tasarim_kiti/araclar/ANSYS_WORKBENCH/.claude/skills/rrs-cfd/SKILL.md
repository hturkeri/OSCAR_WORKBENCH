---
name: rrs-cfd
description: Tek sektör can tipi yanma odası CFD vakasını MiHAD Corrected (FoamStudio) ile kurar ve çalıştırır; önce soğuk (reaksiyonsuz, sıkıştırılamaz), sonra FGM ile reaktif. Sınır koşulları isterlerden ve kurallardan hesaplanır.
---

# CFD: soğuk ve reaktif

## Soğuk (önce)

```
cd rrs_ajan
python -m rrs isterler-dogrula --isterler isterler.json --asama cfd
python -m rrs cfd-kur --calisma <c> --isterler isterler.json --mod soguk
python -m rrs cfd-calistir --vaka <c>/04_cfd_soguk
```

- Giriş: kütle debisi girişi, debi = ister debisi × sektör açısı / 360.
- Çıkış: basınç çıkışı; çalışma basıncı = P3.
- Periyodik yamalar `cyclic`, duvarlar `wall`; türbülans k-ω SST, giriş türbülansı `CFD-01`, `CFD-02`.
- İterasyon sayısı `CFD-03`, ortalama penceresi `CFD-05`.
- Raporlar: `rrs_mdot`, `rrs_p` (+ reaktifte `rrs_T_ort`, `rrs_T_max`); örnekleme sözlüğü `system/rrsOrnekleme`
  (yakıt enjektörü düzleminden itibaren kesit düzlemleri + eksen yakını çizgi).

## Reaktif (soğuk sonuç isterleri sağladıktan sonra)

```
python -m rrs isterler-dogrula --isterler isterler.json --asama reaktif
python -m rrs cfd-kur --calisma <c> --isterler isterler.json --mod reaktif --fgm-tablosu <tablo_klasoru>
python -m rrs cfd-calistir --vaka <c>/05_cfd_reaktif
```

- Yanma modeli FGM; giriş karışım oranı Z, stokiyometrik oran ve φ'den hesaplanır (`cfd.Z_giris` defter kaydı).
- FGM tablosu (`table.npz`, `tableMetadata.json`) FoamStudio'da üretilir
  (Species > Flamelet Generated Manifold > Calculate FGM / PDF). Tablo yoksa komut `fgm_tablosu_yok` döner:
  tabloyu kendin uydurma, kullanıcıdan üretmesini iste.
- Sıvı yakıt spreyi bu sürümde desteklenmez.

## Çalıştırma

`cfd-calistir` OpenFOAM kurulumunu `RRS_FOAM_ROOT` ya da `bilesenler/mihad_corrected` altından bulur. Kurulum
bulunamazsa `arac_yok` döner. Uzun koşular için komutu arka planda çalıştır ve `log.*` dosyasını izle.
