---
name: or-t-liner-sogutma-ve-d-karar-sirasi
description: "Liner soğutma ve duvar sıcaklığı: Karar sırası. Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Karar sırası

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-model-lefebvre-isi`, `or-t-liner-sogutma-ve-d-girdiler-si`, `or-t-liner-sogutma-ve-d-adimlar`, `or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a`, `or-t-liner-sogutma-ve-d-denetimler-tipik-d`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`, `or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s`.

1. **Işınım baskın** (birincil bölge, yüksek P3, zengin karışım): φ_pz'yi düşür; ısıl bariyer kaplama ekle
   (0,2–0,4 mm tipik).
2. **Film yarığı yetmiyor:** yarık adımını küçült (film etkinliği yarıktan uzaklaştıkça düşer; x/s yaklaşık 15'i
   geçmesin), sonra efüzyona geç.
3. **Üfleme oranı korelasyon dışı** (film korelasyonu 0,5 < m < 4 aralığında geçerli): yarık yüksekliğini değiştir.
4. **Hâlâ tutmuyor:** malzemeyi değiştir (ör. Hastelloy X → Haynes 230) ya da izin verilen sınırı kullanıcıyla görüş.
5. Küçük, düşük basınçlı motorlarda (mikro turbojet) ayrı soğutma olmayabilir: `cooling_type = none`; metal
   sıcaklığı anülüs taşınımı ve delik jetleriyle sınırlanır.
