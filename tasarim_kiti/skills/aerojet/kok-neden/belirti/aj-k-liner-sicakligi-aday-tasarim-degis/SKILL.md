---
name: aj-k-liner-sicakligi-aday-tasarim-degis
description: "Liner ve kubbe metal sıcaklığı, sıcak noktalar: Aday tasarım değişiklikleri. Liner ya da kubbe metal sıcaklığı sınırı aştığında ya da sıcak nokta görüldüğünde nedenini (soğuk tabaka yok, jet izi, duvarda yanma, kubbeden kopan swirler jeti, zayıf soğuk taraf) h17/h15/h04 kanıtlarıyla bulur ve soğutma"
---

# Liner ve kubbe metal sıcaklığı, sıcak noktalar — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-liner-sicakligi-belirti-tanimi`, `aj-k-liner-sicakligi-kanit-tablosu`, `aj-k-liner-sicakligi-fiziksel-mekanizma`, `aj-k-liner-sicakligi-sik-akil-yurutme-h`, `aj-k-liner-sicakligi-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim |
|---|---|---|
| Sıcak banda efüzyon delikleri ekle | duvar gazı ve metal ↓ | hava seyreltmeden alınır → OTDF ↑; duvarda CO donması |
| Sıcak bandın önüne film yarığı ekle | bant boyunca metal ↓ | aynı; film ömrü sınırlı |
| TBC (ısıl bariyer kaplama) | metal ↓ (yüzey sıcak kalır) | kaplama ömrü/soyulma; **kaplamasız sonucu da raporla** |
| Sıcak bandın yanındaki delik sırasını eksenel kaydır (`delik_kaydir`) | korumasız uzunluk kısalır | PZ/ikincil hacmi ve karışım değişir |
| Karşı tarafın aşırı nüfuz eden jetini küçült | çarpma ↓ | OTDF dengesi |
| Kanat açısını artır / kubbe eğimini jet açısına yaklaştır | kubbe yapışması ↑, kubbe metali ↓ | swirler payı ve kayıp değişir; 45° köşe kuralı |
| Kubbeye soğutma (çarpma/efüzyon) ekle | kubbe metali ↓ | PZ fakirleşir (kubbe havası PZ'ye girer) |
| Anülüs hızını artır (kesiti daralt) | soğuk taraf taşınımı ↑ | anülüs dinamik basıncı ↑ → C_d ↓ |
| Birincil bölgeyi fakirleştir | alev sıcaklığı ve ışınım ↓ | LBO payı ↓ |

Soğutma türü ve bütçesi için kitin soğutma skill'ine, C_d etkisi için `karisim-ve-jet-nufuzu` skill'ine bak.

### Doğrulama ölçüsü
`liner` → ilgili yüzde `maks_K` < 1200, `>1200K_alan_%` = 0 (kaplamasız durumda da raporlanır);
kubbe için `h04.yapışık_yay_%_0.5mm` > 90. Bozulmaması gerekenler: `h09.PF`, `h09.yanma_verimi_%`, `h02`.
İki tur farkı: `karsilastir` ve `ciz(..., "liner_fark", ...)`.
