---
name: aj-d-delik-sirasi-degis-adimlar-canli-mitc
description: "Delik sırası değişikliği: Adımlar — canlı MitCad (çap / adet). Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Adımlar — canlı MitCad (çap / adet)

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-amac`, `aj-d-delik-sirasi-degis-hangi-yol`, `aj-d-delik-sirasi-degis-adimlar-cevrimdisi`, `aj-d-delik-sirasi-degis-denetimler`, `aj-d-delik-sirasi-degis-sik-yapilan-hatala`, `aj-d-delik-sirasi-degis-ornek-ornektir`.

1. `ui_state`: `mode` `idle`, açık iletişim kutusu yok. `model_query {"query": {"query": "timeline"}}`: hata yok.
2. Mevcut değerleri oku (`mitcad_parametreler`); "önce" tablosunu yaz.
3. Değişikliği ve gerekçeyi kullanıcıya göster, **onay al**.
4. Uygula (bir turda en çok 3 ölçü):
   `mitcad_parametre_ayarla {"degisiklikler": {"OL4_d": "6.2 mm"}}`
   ya da doğrudan
   `model_command {"command": [{"cmd": "set_parameter", "name": "OL4_d", "expression": "6.2 mm"}]}`.
   Dizi tek geri alma adımıdır; reddedilen giriş öncekileri de geri alır.
5. Sonucu oku: `isError`, `failed_features`. Sonra `timeline` sorgusu: değişen sıranın `OLi Hole` ve
   `OLi Pattern` özellikleri ile sondaki `Combine*` özellikleri `ok` mu.
6. `parameters` sorgusuyla "sonra" değerlerini doğrula.
7. Başarısız özellik varsa: `model_command {"command": {"cmd": "undo"}}` (tek başına çalışır) → `mitcad-hata-ayiklama`.
8. `cad-imalat-kurallari` → `kesit-ve-gorsel-denetim` → `revizyon-kaydetme-step-disa-aktarma`.
