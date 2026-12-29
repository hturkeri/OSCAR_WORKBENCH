---
name: aj-a-liner-sicakligi-ch-amac
description: "Liner sıcaklığı ve CHT: Amaç. Liner ve kubbe metal sıcaklığını değerlendirmek, sıcak noktanın yerini ve nedenini bulmak, kaplama (TBC) etkisini görmek ya da gaz ve metali birlikte çözen CHT vakasına geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Liner sıcaklığı ve CHT — Amaç

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-liner-sicakligi-ch-adimlar`, `aj-a-liner-sicakligi-ch-kabul-olcutleri`, `aj-a-liner-sicakligi-ch-sonucun-guvenilmez`, `aj-a-liner-sicakligi-ch-sik-hatalar`, `aj-a-liner-sicakligi-ch-fizik-hatirlatmasi`, `aj-a-liner-sicakligi-ch-ornek-ornek-sayila`.

"Metal ne kadar ısınıyor, nerede, neden?" sorusunu üç doğruluk düzeyinde yanıtlamak ve hangi düzeyin kullanıldığını her
sonucun yanına yazmak.

| Düzey | Araç | Ne verir | Sınırı |
|---|---|---|---|
| 1. Duvar gazı | `ozet(kayit, "h15")` | Duvara komşu ilk hücredeki gaz sıcaklığı | Metal sıcaklığı DEĞİLDİR; yalnız "hangi yüzey sıcak gaz görüyor" |
| 2. Korelasyon | `liner(kayit)` (h17) | Metal sıcaklığı tahmini: taşınım + ışınım dengesi, sac içinde iletim | Malzeme, yayıcılık, is varsayımdır; belirsizlik büyüktür |
| 3. CHT | MiHAD CFD çok bölgeli vaka | Gaz ve metal birlikte çözülür | Metal bölgeli ağ ister; bazı modellerle birlikte kullanılamaz |

### Girdiler
- Güvenilirlik denetimini geçmiş reaktif kayıt; salınan çözümde ortalama kayıt.
- Malzeme ve izin verilen metal sıcaklığı (ister dosyası). Bilinmiyorsa sor; varsayım yapılırsa açıkça yaz.
- Sac kalınlığı, kaplama kalınlıkları (varsa), soğutma düzeni (film, efüzyon, yok).
