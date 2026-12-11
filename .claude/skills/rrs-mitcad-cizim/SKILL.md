---
name: rrs-mitcad-cizim
description: Ön tasarım parametrelerinden MitCad (mitcad-cli) betiği üretip swirler katı modelini ve tek sektör akış hacmini (plenum + swirler + yuvarlak liner) çizdirir, yüzeyleri inlet/outlet/periodic/wall olarak adlandırıp adlı STEP yazar.
---

# MitCad ile çizim ve akış hacmi

## Komut

```
cd rrs_ajan
python -m rrs ciz --calisma <c>                 # mitcad-cli varsa çizer
python -m rrs ciz --calisma <c> --yalniz-betik  # yalnız JSON betiği yazar (mitcad-cli yoksa)
python -m rrs ciz --calisma <c> --tam-daire     # sektör yerine 360° akış hacmi
```

mitcad-cli yolu: `RRS_MITCAD_CLI` ya da `MTAGWB_MITCAD_CLI` ortam değişkeni, PATH ya da `bilesenler/mitcad`
derleme klasörleri.

## Ne üretir (`<c>/02_cad/`)

- `mitcad_cizim.json` — MitCad komut betiği (eskiz + döndürme + kanat kesimleri + dairesel çoğaltma).
- `swirler_donanim.step` — swirler katı modeli (imalat / mekanik kontrol için).
- `cfd_akis.step` — tek sektör akış hacmi, yüzeyleri adlandırılmış (MitCad seçim kümeleri → STEP yüz adları).
- `yamalar.json` — yama adı → MitCad yüz listesi.
- `mitcad_meta.json` — sektör açısı (360/ebob(N_p, N_s)), sektör başlangıç açısı, eksen.

Yama adları: `inlet`, `outlet`, `periodic_1`, `periodic_2`, `wall_plenum`, `wall_swirler`, `wall_nozzle`,
`wall_chamber`.

## Kontroller

- `durum: tamam` olmalı ve çıktıdaki `yamalar` alanında (yama → yüz sayısı) sekiz yamanın hepsi sıfırdan büyük
  olmalı. `mitcad_cli_yok` / `mitcad_hata` dönerse `gunluk` dosyasını kullanıcıya göster.
- Sektör, kanat kenarlarından en uzak açıda başlatılır; kesme düzlemi kanadı kesmemelidir.

## Bilinen sınırlar

- Delik (`hole`) tipi kanatlarda silindirin dairesel çoğaltması MitCad sahte çekirdeğinde doğrulanamadı;
  gerçek OCCT çekirdeğiyle ilk çalıştırmada yamaları kontrol et.
