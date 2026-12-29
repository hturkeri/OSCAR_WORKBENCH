---
name: aj-c-mitcad-model-tanim-adimlar
description: "MitCad model tanıma: Adımlar. MitCad'de açık yanma odası modelinin gövdelerini (kasa/akış hacmi, liner, kubbe, swirler), özellik ağacını, sektör açısını, OL*/IL* delik sıralarını ve adlandırılmış yüzlerini (inlet/outlet/periodic/wall) tanıyıp özet çıkarır; her CAD işinden önce kullan."
---

# MitCad model tanıma — Adımlar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-model-tanim-amac`, `aj-c-mitcad-model-tanim-yanma-odasi-sozlug`, `aj-c-mitcad-model-tanim-birimler`, `aj-c-mitcad-model-tanim-denetimler`, `aj-c-mitcad-model-tanim-sik-yapilan-hatala`, `aj-c-mitcad-model-tanim-ornek-ornektir`.

1. `document_list` (ya da `mitcad_belgeler`): açık belgeler, `active` bayrağı, izinli klasörler (`folders`).
   "MitCad is not running" dönerse kullanıcıdan MitCad'i açmasını iste.
2. Model açık değilse `document_open {"path": "<yol>"}` (ya da `mitcad_ac`). Açık belgede kaydedilmemiş değişiklik
   varsa araç reddeder: `discard: true` **yalnız kullanıcı onayıyla**.
3. `ui_state`: `mode` `idle` olmalı; `comments.open` > 0 ise önce yorumları oku:
   `model_query {"query": {"query": "comments", "status": "open"}}`.
4. `model_query {"query": {"query": "document"}}`: birimler (`units.length`, `units.angle`).
5. `model_query {"query": {"query": "bodies", "properties": true}}`: gövde uid'leri, adları, hacim, sınır kutusu.
6. `model_query {"query": {"query": "timeline"}}`: her özelliğin `status` değeri (`ok`, `warning`, `error`,
   `suppressed`, `rolled_back`). `error` varsa dur → `mitcad-hata-ayiklama`.
7. `model_query {"query": {"query": "parameters"}}` (ya da `mitcad_parametreler`): `published: true` olanlar
   tasarım arayüzüdür.
8. `model_query {"query": {"query": "named_faces"}}`: yüz adları ve durumları. Boşsa STEP'te yama adı olmaz;
   bunu özetinde belirt (bkz. `revizyon-kaydetme-step-disa-aktarma`).
9. Çevrimdışı çapraz kontrol (MitCad kapalıyken de çalışır):
   `python -m combustor mitcad-info <yol>` ve `delik_siralari {"model": "R02"}` → sütunlar
   `[ad, duvar, x_mm, theta_deg, d_mm, N, adım_deg]`.
10. Özeti yaz (aşağıdaki biçim).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
