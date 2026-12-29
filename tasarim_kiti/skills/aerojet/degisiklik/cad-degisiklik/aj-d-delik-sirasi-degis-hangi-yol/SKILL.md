---
name: aj-d-delik-sirasi-degis-hangi-yol
description: "Delik sırası değişikliği: Hangi yol?. Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Hangi yol?

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-amac`, `aj-d-delik-sirasi-degis-adimlar-canli-mitc`, `aj-d-delik-sirasi-degis-adimlar-cevrimdisi`, `aj-d-delik-sirasi-degis-denetimler`, `aj-d-delik-sirasi-degis-sik-yapilan-hatala`, `aj-d-delik-sirasi-degis-ornek-ornektir`.

| İş | Yol | Araç |
|---|---|---|
| Çap değişikliği (az sayıda sıra) | Canlı MitCad | `mitcad_parametre_ayarla` / `model_command` `set_parameter` |
| İsterlere göre tüm çapları ölçekleme | Çevrimdışı | `aerojet_revizyon` (ya da `python -m combustor tune`) |
| Eksenel/çevresel kaydırma | Çevrimdışı | `delik_kaydir` |
| Adet (`_N`) değişikliği | Canlı MitCad | `set_parameter` + desen denetimi |

Çevrimdışı araçlar `.mitcad` dosyasını doğrudan yazar, var olan dosyanın üzerine yazmayı reddeder ve 1D analizi
yeniden koşar. Sonra dosya MitCad'de açılıp yeniden hesaplandığı doğrulanır.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
