---
name: or-y-gorus-karti
description: "Alt uzmanın lidere döndüğü kısa kartın biçimi ve token sınırı."
---

# Görüş kartı yazma kuralı

Mimari: ortak · Grup: yontem / konsey.

- En çok 8 satır, her satır tek bilgi. Uzun açıklama, tekrar ve selamlama yok.
- Her sayı `kanit: <araç adı>(<argümanlar>) → <çıktı>` satırıyla verilir; araç yoksa sayı yazılmaz.
- Eksik veri varsa `karar: veri eksik` ve `soru:` satırları yeterlidir.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.