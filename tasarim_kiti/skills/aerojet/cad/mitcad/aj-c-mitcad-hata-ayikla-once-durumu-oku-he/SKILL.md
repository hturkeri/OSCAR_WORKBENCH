---
name: aj-c-mitcad-hata-ayikla-once-durumu-oku-he
description: "MitCad hata ayıklama: Önce durumu oku (hepsi yalnız okur). MitCad araç retlerini ve model hatalarını (uygulama kapalı, izinsiz klasör, açık iletişim kutusu, kaydedilmemiş değişiklik, başarısız özellik, kaybolan yüz adı, birim hatası, dosya zaten var) belirtiden nedene giderek teşhis eder ve güvenli "
---

# MitCad hata ayıklama — Önce durumu oku (hepsi yalnız okur)

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-hata-ayikla-amac`, `aj-c-mitcad-hata-ayikla-belirti-neden-cozu`, `aj-c-mitcad-hata-ayikla-kurtarma-sirasi-ba`, `aj-c-mitcad-hata-ayikla-sik-yapilan-hatala`, `aj-c-mitcad-hata-ayikla-ornek-ornektir`.

1. `ui_state`: `mode`, `dialog` (açık iletişim kutusu), `blocked_reason`, salt okunur mu, kaydedilmemiş
   değişiklik, geri alma etiketi.
2. `ui_log {"limit": 50}`: uygulamanın son iletileri ve retler.
3. `model_query {"query": {"query": "timeline"}}`: `status: error` / `warning` olan özellikler ve `error` metni.
4. `model_query {"query": {"query": "feature", "uid": "<uid>"}}`: başarısız özelliğin tanımı ve bildirimleri.
5. `document_list`: etkin belge, yolu, izinli klasörler.
