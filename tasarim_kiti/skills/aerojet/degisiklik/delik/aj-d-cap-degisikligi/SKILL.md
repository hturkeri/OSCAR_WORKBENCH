---
name: aj-d-cap-degisikligi
description: "Çap değişikliğinin debi payı, liner ΔP, J ve nüfuz üzerine iki yönlü etkisi."
---

# AeroJET delik çapı değişikliği

Mimari: aerojet · Grup: degisiklik / delik.

- '%10 büyüt' çapta mı alanda mı? Sor. Tek delikte nüfuz d·√J ile artar; toplam alan artınca liner ΔP ve J düşer.
- Etkiyi `analyze -s ...` ya da `tune` ile sayısallaştır; köprü ve büküm kurallarını denetle.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.