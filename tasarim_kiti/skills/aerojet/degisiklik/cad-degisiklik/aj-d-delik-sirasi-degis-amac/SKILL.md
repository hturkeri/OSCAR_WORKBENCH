---
name: aj-d-delik-sirasi-degis-amac
description: "Delik sırası değişikliği: Amaç. Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Amaç

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-hangi-yol`, `aj-d-delik-sirasi-degis-adimlar-canli-mitc`, `aj-d-delik-sirasi-degis-adimlar-cevrimdisi`, `aj-d-delik-sirasi-degis-denetimler`, `aj-d-delik-sirasi-degis-sik-yapilan-hatala`, `aj-d-delik-sirasi-degis-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Bir ya da birkaç delik sırasını değiştirmek: çap (`_d`), adet (`_N`), eksenel konum (`_x`), çevresel faz (`_theta`).
Değişiklik küçük adımlarla, geri alınabilir biçimde ve yeni revizyona yazılarak yapılır.

### Girdiler
- Kaynak model/revizyon (ör. `R02`), hedef revizyon adı (ör. `R04`).
- Değişiklik listesi ve gerekçesi (1D analiz, CFD ya da kök neden analizinden gelir; sayıyı sen uydurma).
- `mitcad-model-tanima` ve `parametre-okuma-ve-adlandirma` çıktıları.
