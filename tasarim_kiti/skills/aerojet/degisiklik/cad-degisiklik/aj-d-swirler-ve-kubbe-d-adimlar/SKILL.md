---
name: aj-d-swirler-ve-kubbe-d-adimlar
description: "Swirler ve kubbe değişikliği: Adımlar. Swirler kanat açısı/sayısı, göbek ve uç yarıçapı, örtü (shroud) ölçüleri ile kubbe ve alev tüpü ana ölçülerini (Dome_*, FT_l, FT_r_*) MitCad'de tek tek değiştirir, kanat/dolgu özelliklerinin ve akış hacminin bozulmadığını doğrular."
---

# Swirler ve kubbe değişikliği — Adımlar

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-swirler-ve-kubbe-d-amac`, `aj-d-swirler-ve-kubbe-d-parametreler-r02`, `aj-d-swirler-ve-kubbe-d-denetimler`, `aj-d-swirler-ve-kubbe-d-sik-yapilan-hatala`, `aj-d-swirler-ve-kubbe-d-ornek-ornektir`.

1. `ui_state` (`idle`, iletişim kutusu yok) ve `model_query {"query": {"query": "timeline"}}` (hata yok).
2. Mevcut değerleri oku (`mitcad_parametreler`). Bağımlıları gör:
   `model_query {"query": {"query": "parameter_uses", "name": "SW_Vane_angle"}}`.
3. İsteğe bağlı kuru deneme (belgeyi değiştirmez): `parameter_range` sorgusu değeri bir kopya üzerinde dener ve
   başarısız özellikleri bildirir. Alanlarını önce `model_reference {"query": "parameter_range"}` ile oku.
4. Değişikliği ve gerekçeyi göster, **onay al**.
5. **Bir seferde tek parametre** değiştir:
   `mitcad_parametre_ayarla {"degisiklikler": {"SW_Vane_angle": "40 deg"}}`.
6. `timeline` sorgusu: özellikle `SW_Vane_Angle`, `Extrude3`, `CircularPattern*`, `SW_Vane_Tip_Cut`, `Fillet1`,
   `Fillet2`, `Combine1`–`Combine4` `ok` mu.
7. `model_query {"query": {"query": "bodies", "properties": true}}`: gövde sayısı aynı mı; `CC` hacmi sıfırdan
   büyük ve değişim beklenen yönde mi (swirler katısı büyürse `CC` küçülür).
8. Başarısızlıkta: `model_command {"command": {"cmd": "undo"}}` → `mitcad-hata-ayiklama`. Daha küçük adımla dene.
9. Birden çok parametre gerekiyorsa 5–8'i her biri için yinele.
10. `cad-imalat-kurallari` (swirler–kubbe boşluğu, NGV örtme, anülüs boşluğu) → `kesit-ve-gorsel-denetim` →
    `revizyon-kaydetme-step-disa-aktarma`.
11. Yeni revizyonu 1D ile değerlendir: `python -m combustor analyze <ister.json> --mitcad <yeni.mitcad> -o runs/<ad>`.

### Birimler
- Açılar: `"40 deg"`. Çıplak `40` radyan sayılır (MitCad JSON) ya da birimsiz ifade olur (sarmalayıcı).
- Yarıçap ve boylar: `"4.6 mm"`. Kanat sayısı: `"8"`.
- Okurken `text` alanını kullan; `value` açıda radyandır.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
