---
name: rrs-on-tasarim
description: Doğrulanmış isterlerden radyal-radyal swirler ön tasarımını Python koduyla hesaplar (Swirler Designer modeli, benzerlik ölçekleme + en küçük kareler), tasarım/mekanik/imalat kurallarını denetler ve kaynak defterini yazar.
---

# Ön tasarım

## Komut

```
cd rrs_ajan
python -m rrs on-tasarim --isterler isterler.json --calisma <c>
```

Çıktılar (`<c>/01_on_tasarim/`):
- `tasarim.json` — Swirler Designer biçiminde parametre seti (Swirler Designer GUI'de de açılır).
- `defter.json` — her sayının kaynağı (ister / kural / hesap / varsayilan).
- `ozet.json` — hesaplanan değerler, isterlerin sağlanıp sağlanmadığı, kural ihlalleri.

## Yöntem (kod ne yapıyor)

1. İsterlerdeki `on_ayar` numaralı Swirler Designer ön ayarı başlangıç geometrisidir.
2. Etkin alan `C_d·A` hedefi debi, ΔP ve yoğunluktan; C_d başlangıcı `OT-01` kuralından gelir.
3. Geometri benzerlikle ölçeklenir; et kalınlığı ve boşluklar imalat kurallarının (`IM-EK-*` / `IM-TL-*`)
   altına inmez; zarf ve venturi boğazı isterlerine göre sınırlanır.
4. Kanat açıları ve kanal yükseklikleri `scipy.optimize.least_squares` ile debi, primer payı ve swirl sayısı
   hedeflerine oturtulur; sonuç ParamSpec ondalık çözünürlüğüne yuvarlanıp yeniden hesaplanır.

## Sonucu okuma

- `durum`: `tamam` değilse `mesaj` alanını kullanıcıya aktar.
- `isterler`: her ister için `deger`, `sinir`, `ok`.
- `kurallar`: `seviye` `hata` olan ihlal varsa çizime geçme; `uyari` / `bilgi` kullanıcıya bildirilir.

## Tek bir tasarımı yeniden hesaplamak

```
python -m rrs hesapla --calisma <c> [--tasarim yol/tasarim.json] [--set prim_angle=45] [--anahtar S_mw]
```

`--set` yalnızca kullanıcının verdiği değerler içindir. Değerin kaynağını kullanıcıya sormadan `--set` kullanma.
