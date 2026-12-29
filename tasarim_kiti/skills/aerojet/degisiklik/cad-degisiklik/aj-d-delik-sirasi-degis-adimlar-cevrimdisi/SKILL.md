---
name: aj-d-delik-sirasi-degis-adimlar-cevrimdisi
description: "Delik sırası değişikliği: Adımlar — çevrimdışı kaydırma. Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Adımlar — çevrimdışı kaydırma

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-amac`, `aj-d-delik-sirasi-degis-hangi-yol`, `aj-d-delik-sirasi-degis-adimlar-canli-mitc`, `aj-d-delik-sirasi-degis-denetimler`, `aj-d-delik-sirasi-degis-sik-yapilan-hatala`, `aj-d-delik-sirasi-degis-ornek-ornektir`.

1. `delik_siralari {"model": "R02"}`: `[ad, duvar, x_mm, theta_deg, d_mm, N, adım_deg]`.
2. Hareketi tanımla. Anahtarlar: `x` (mutlak, mm), `dx` (mm), `theta` (mutlak, derece), `dtheta` (derece),
   `dtheta_adim` (sıra adımının katı; `0.5` = delikler eskilerin arasına).
3. **Onay al**, sonra: `delik_kaydir {"hareketler": {"OL3": {"dx": 2, "dtheta_adim": 0.5}}, "revizyon": "R04", "model": "R02"}`.
4. Çıktıyı oku: `uyarilar` (liner dışı x, cidarı kesmeyen delik çizgisi, delik kenarları arası < 1 mm),
   `siralar[*].cakisma_mm`, `sonra_analiz`. Uyarı varsa dosyayı kullanma; yeni revizyon adıyla düzelt.
5. `mitcad_ac` ile yeni dosyayı aç → `timeline` hatasız mı → kural ve kesit denetimi.

Çevresel kaydırmada araç sıraya kendi yapı düzlemini (`Plane_<sıra>`) ve yayınlanmış `<sıra>_theta` parametresini
ekler; sonraki değişikliklerde yalnız bu parametre değişir.

### Birimler
- `_x`, `_d`: mm. `_N`: birimsiz, 360° adedi. `_theta`: derece metni (`"5.625 deg"`).
- `delik_kaydir` girdileri sayıdır: `dx`/`x` mm, `theta`/`dtheta` **derece** (bu araç MitCad JSON'u değil).
- `set_parameter`'da çıplak açı sayısı radyandır: daima `"... deg"` yaz.
