---
name: ts-d-rc-ht
description: "R_c veya H_t değiştirmenin kayıp, yüzey, boy ve profil üzerine iki yönlü etkisi."
---

# Turboşaft değişikliği: dönüş kanalı

Mimari: turbosaft · Grup: degisiklik / donus.

- R_c büyütmek K'yı ve ayrılma riskini düşürür; sıcak yüzeyi ve eksenel boyu artırır (soğutma havası ↑).
- H_t büyütmek hızı ve q'yu düşürür (ΔP ↓) ama R_c/H_t'yi düşürür (ayrılma riski ↑).
- Etkiyi `reverse-flow` ile önce–sonra karşılaştır; tek değişken–tek koşu.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.