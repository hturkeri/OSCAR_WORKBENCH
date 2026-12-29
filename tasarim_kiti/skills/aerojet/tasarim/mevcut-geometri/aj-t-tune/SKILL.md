---
name: aj-t-tune
description: "Hedeflere göre delik çaplarını tune ile ayarlayıp yeni revizyon yazma."
---

# AeroJET delik ayarı (tune)

Mimari: aerojet · Grup: tasarim / mevcut-geometri.

- `tune ... --out-mitcad models/AeroJET-CC-R0X.mitcad`: orijinalin üzerine yazmak yasak; dosya yazmadan önce onay.
- tune sonucu `analyze` ile yeniden doğrulanır; değişen sıralar ve gerekçe günlüğe yazılır.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.