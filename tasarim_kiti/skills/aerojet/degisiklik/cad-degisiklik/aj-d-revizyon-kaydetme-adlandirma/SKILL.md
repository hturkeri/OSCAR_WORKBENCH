---
name: aj-d-revizyon-kaydetme-adlandirma
description: "Revizyon kaydetme ve STEP dışa aktarma: Adlandırma. Değiştirilmiş yanma odası modelini orijinalin üzerine yazmadan yeni revizyon .mitcad olarak kaydeder ve CFD akış hacmi (CC gövdesi) ile donanım gövdelerini adlandırılmış yüzlerle STEP olarak dışa aktarır; kullanıcı onayından sonra kullan."
---

# Revizyon kaydetme ve STEP dışa aktarma — Adlandırma

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-revizyon-kaydetme-amac`, `aj-d-revizyon-kaydetme-adimlar`, `aj-d-revizyon-kaydetme-yuz-adlandirma-adl`, `aj-d-revizyon-kaydetme-sik-yapilan-hatala`, `aj-d-revizyon-kaydetme-ornek-ornektir`.

| Çıktı | Ad örneği |
|---|---|
| Revizyon | `models/AeroJET-CC-R04.mitcad` |
| Akış sektörü | `AeroJET-CC-R04_akis_sektor.step` (yalnız `CC` gövdesi) |
| Donanım | `AeroJET-CC-R04_donanim.step` (`FT`, `SW`, `SW_Shroud`, `Ferrule`) |

Yama (yüz) adları: `inlet` (difüzör çıkışı), `outlet` (NGV girişi), `periodic_a`, `periodic_b`, `wall_*`.
**Hiçbir ad bir diğerinin alt dizesi olmamalı** (polyMesher alt dize ile eşler): `wall_liner` ile
`wall_liner_sicak` birlikte kullanılamaz.
