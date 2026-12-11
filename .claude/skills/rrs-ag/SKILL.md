---
name: rrs-ag
description: Adlı STEP akış hacminden polyMesher yapılandırmasını (boyutlar, sınır tabakası, periyodik eşleme) kurallardan hesaplayarak yazar, polyMesher'ı çalıştırır ve ağ kalitesini günlükten değerlendirir.
---

# Ağ (polyMesher)

## Komut

```
cd rrs_ajan
python -m rrs ag --calisma <c>                     # cfg + ağ
python -m rrs ag --calisma <c> --yalniz-cfg        # yalnız polyMesher cfg
python -m rrs ag --calisma <c> --cekirdek mimesh   # Gmsh yerine MiMesh çekirdeği
```

polyMesher yolu: `RRS_POLYMESHER` ya da `MTAGWB_POLYMESHER`.

## Sayıların kaynağı

- `minSize` = en dar geçit / `AG-01` (geçit başına hücre sayısı).
- `maxSize` = liner çapı / `AG-02`.
- İlk tabaka yüksekliği: `AG-03` y+ hedefi ile düz plaka sürtünme bağıntısından (`hesap`).
- Tabaka sayısı ve büyüme: `AG-04`, `AG-05`.
- Periyodik eşleme: sektör açısı `mitcad_meta.json`'dan.

## Kabul

- `durum: tamam` için polyMesher kararı `valid` / `valid_limits_exceeded` olmalı; değilse `ag_hatasi` döner ve
  `hatalar` alanı günlükten okunur.
- `kurallar` alanında `AG-07` (en büyük non-ortogonallik) sonucu bulunur. İhlal varsa kural değerini kendin
  değiştirme; kullanıcıya sınırı ve ölçülen değeri (`ozet.nonOrthoMax`) göster.
- Çıktı: `<c>/03_ag/openfoam_vaka/constant/polyMesh` ve `<c>/03_ag/defter.json`.
