---
name: aj-d-delik-sirasi-degis-denetimler
description: "Delik sırası değişikliği: Denetimler. Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Denetimler

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-amac`, `aj-d-delik-sirasi-degis-hangi-yol`, `aj-d-delik-sirasi-degis-adimlar-canli-mitc`, `aj-d-delik-sirasi-degis-adimlar-cevrimdisi`, `aj-d-delik-sirasi-degis-sik-yapilan-hatala`, `aj-d-delik-sirasi-degis-ornek-ornektir`.

- `_N` enjektör sayısının katı (sektör simetrisi). N'yi değiştirince çevresel köprü `(s − d)/d` yeniden denetlenir.
- Çap büyütünce: çevresel köprü, komşu sırayla köprü, büküm mesafesi, uç mesafesi (bkz. `cad-imalat-kurallari`).
- x kaydırınca: delik liner üzerinde mi, eğik yüzeye (çıkış daralması, kubbe pahı) girdi mi, cidarı tam kesiyor mu.
- Bastırılmış desen (R02: `IL4 Pattern`): `_N`'yi değiştirirsen modeldeki adet değişmez; raporla.
- Toplam delik alanı değişti → ΔP_L/P3 ve hava dağılımı değişir: `python -m combustor analyze ... --mitcad <yeni>`
  ile yeniden değerlendir. Alanı kafadan hesaplama.

### Onay gerektiren adımlar
- `set_parameter` / `mitcad_parametre_ayarla`, `delik_kaydir`, `aerojet_revizyon`, `undo`, kaydetme ve dışa aktarma.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
