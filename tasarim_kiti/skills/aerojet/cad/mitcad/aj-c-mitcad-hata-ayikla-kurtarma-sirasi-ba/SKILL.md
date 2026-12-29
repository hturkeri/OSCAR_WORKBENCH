---
name: aj-c-mitcad-hata-ayikla-kurtarma-sirasi-ba
description: "MitCad hata ayıklama: Kurtarma sırası (başarısız özellik). MitCad araç retlerini ve model hatalarını (uygulama kapalı, izinsiz klasör, açık iletişim kutusu, kaydedilmemiş değişiklik, başarısız özellik, kaybolan yüz adı, birim hatası, dosya zaten var) belirtiden nedene giderek teşhis eder ve güvenli "
---

# MitCad hata ayıklama — Kurtarma sırası (başarısız özellik)

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-hata-ayikla-amac`, `aj-c-mitcad-hata-ayikla-once-durumu-oku-he`, `aj-c-mitcad-hata-ayikla-belirti-neden-cozu`, `aj-c-mitcad-hata-ayikla-sik-yapilan-hatala`, `aj-c-mitcad-hata-ayikla-ornek-ornektir`.

1. Yeni değişiklik ekleme. Hata metnini ve düşen özelliği kaydet.
2. Reddedilen komut dizisi kendiliğinden geri alınmıştır; **uygulanmış ama başarısız** özellik ise zaman
   çizelgesinde kalır. Hangisi olduğunu sonuçtaki `entry` / `stopped_at` / `failed_features` alanlarından anla.
3. Kendi son adımını geri al: `model_command {"command": {"cmd": "undo"}}` (tek başına çalışır). Yalnız **kendi**
   adımını geri al (`ui_state` geri alma etiketinde "(agent)" yazar); kullanıcının işini geri alma.
4. `timeline` ve `parameters` ile son iyi duruma dönüldüğünü doğrula.
5. Nedeni gider: daha küçük adım, doğru birim, önce bağımlı ölçüyü düzelt. Kuru deneme için `parameter_range`
   sorgusu (belgeyi değiştirmez).
6. Açıklanamayan sonuçta: `model_reference {"guide": "bug-reporting"}` oku, kanıtı topla, kullanıcıya raporla.

### Birimler
Hataların büyük bölümü birimdendir. Kural: JSON'da çıplak sayı mm ve radyan; derece `"40 deg"` metniyle yazılır.
Okurken `text` alanını kullan. Dönüşümü kafadan yapma.

### Denetimler
- Kurtarmadan sonra: `timeline` temiz, gövde sayısı ve adları ilk tanıma özetiyle aynı, `named_faces` `Ok`.
- Orijinal dosya değişmedi: `python -m combustor mitcad-info models/AeroJET-CC-R02.mitcad`.
- Aynı çağrıyı değiştirmeden ikinci kez deneme; önce nedeni değiştir.

### Onay gerektiren adımlar
- `undo`, `auto_fix`, `name_faces`, `suppress_feature`, `delete_feature`, `document_open` `discard: true`,
  `overwrite: true`.
- Okuyan teşhis çağrıları onaysız.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
