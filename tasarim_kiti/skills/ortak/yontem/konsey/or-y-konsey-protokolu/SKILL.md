---
name: or-y-konsey-protokolu
description: "Düşük token'lı sistemde alt ajanların kısa görüş kartlarıyla haberleşip ortak karar vermesi."
---

# Konsey: alt ajanların ortak karar protokolü

Mimari: ortak · Grup: yontem / konsey.

1. Grup lideri soruyu en çok 3 alt uzmana dağıtır; her uzmana yalnız kendi alt grubunu ilgilendiren kısmı yollar.
2. Her uzman en çok 8 satırlık **görüş kartı** döner:
   `karar:` (öneri ya da "veri eksik") · `kanit:` (araç adı → alan = değer) · `guven:` yüksek/orta/düşük ·
   `itiraz:` (diğer alt gruplar için risk) · `soru:` (öğrenciye sorulacak eksik veri).
3. Lider kartları birleştirir: araç kanıtlı görüş kanıtsız görüşe üstün; çelişki varsa tek soruluk ikinci tur;
   hâlâ çelişki varsa iki seçeneği ödünleşimiyle öğrenciye sunar.
4. Denetçi vetosu: onay gerektiren adım, birim tutarsızlığı, geçerlilik dışı korelasyon veya kanıtsız sayı varsa
   karar geri döner.
5. Öğrenciye tek, birleşik yanıt gider; kartlar yanıta kopyalanmaz.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.