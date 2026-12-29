---
name: or-y-konsey-protokolu
description: "Düşük token'lı sistemde alt ajanların kısa görüş kartlarıyla haberleşip ortak karar vermesi."
---

# Konsey: alt ajanların ortak karar protokolü

Mimari: ortak · Grup: yontem / konsey.

1. Grup lideri soruyu en çok 3 alt uzmana dağıtır; her uzmana yalnız kendi alt grubunu ilgilendiren kısmı yollar.
2. Her uzman en çok 8 satırlık **görüş kartı** döner:
   `karar:` (öneri ya da "veri eksik") · `kanit:` (araç adı(argümanlar) → alan = değer) · `guven:` yüksek/orta/düşük ·
   `itiraz:` (diğer alt gruplar için risk) · `soru:` (öğrenciye sorulacak eksik veri).
3. Lider kartları birleştirir: araç kanıtlı görüş kanıtsız görüşe üstün; çelişki varsa tek soruluk ikinci tur;
   hâlâ çelişki varsa iki seçeneği ödünleşimiyle öğrenciye sunar.
4. Denetçi düzeltme listesi: onay gerektiren adım, birim tutarsızlığı, geçerlilik dışı korelasyon veya izsiz sayı
   varsa `DÜZELT:` listesi döner. Şef tek bir düzeltme turu yapar: liste ilgili lidere gider, yalnız işaretli
   bölümler yeniden üretilir, denetçi yalnız değişen bölümleri ikinci ve son kez denetler. Araç izi olan doğru sayı
   ve işaretsiz bölümler korunur; kapanmayan itirazlar son raporda "Açık noktalar" olarak yazılır.
5. Öğrenciye tek, birleşik yanıt gider; kartlar yanıta kopyalanmaz.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.