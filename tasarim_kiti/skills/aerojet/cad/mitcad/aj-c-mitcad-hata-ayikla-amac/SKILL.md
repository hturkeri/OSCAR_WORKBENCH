---
name: aj-c-mitcad-hata-ayikla-amac
description: "MitCad hata ayıklama: Amaç. MitCad araç retlerini ve model hatalarını (uygulama kapalı, izinsiz klasör, açık iletişim kutusu, kaydedilmemiş değişiklik, başarısız özellik, kaybolan yüz adı, birim hatası, dosya zaten var) belirtiden nedene giderek teşhis eder ve güvenli kurtarma adımını seçer."
---

# MitCad hata ayıklama — Amaç

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-hata-ayikla-once-durumu-oku-he`, `aj-c-mitcad-hata-ayikla-belirti-neden-cozu`, `aj-c-mitcad-hata-ayikla-kurtarma-sirasi-ba`, `aj-c-mitcad-hata-ayikla-sik-yapilan-hatala`, `aj-c-mitcad-hata-ayikla-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Bir MitCad adımı reddedildiğinde ya da geometri beklenmedik çıktığında körlemesine yeniden denemek yerine nedeni
bulmak, modeli son iyi durumuna döndürmek ve kullanıcıya ne olduğunu açıkça söylemek.

### Girdiler
- Başarısız çağrı (araç adı, argümanlar) ve dönen hata metni.
- Hatadan önceki son iyi durum (hangi parametre hangi değerdeydi).
