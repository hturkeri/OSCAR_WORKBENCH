---
name: aj-t-tune
description: "Hedeflere göre delik çaplarını tune ile ayarlayıp yeni revizyon yazma."
---

# AeroJET delik ayarı (tune)

Mimari: aerojet · Grup: tasarim / mevcut-geometri.

- `tune ... --out-mitcad models/AeroJET-CC-R0X.mitcad`: orijinalin üzerine yazmak yasak; dosya yazmadan önce onay.
- tune sonucu `analyze` ile yeniden doğrulanır; değişen sıralar ve gerekçe günlüğe yazılır.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.