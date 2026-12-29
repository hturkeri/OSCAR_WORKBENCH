---
name: aj-k-birincil-bolge-ve-kanit-tablosu
description: "Birincil bölge (PZ) karışım oranı ve hava dağılımı: Kanıt tablosu. Swirler payı, birincil bölge karışım oranı (φ) ya da bölgelere hava dağılımı hedefte olmadığında nedenini (swirler etkin alanı, birincil jetlerin geri dönen payı, dış/iç dengesizliği, kubbe akışı) bulur ve alan ya da kanat açısı düze"
---

# Birincil bölge (PZ) karışım oranı ve hava dağılımı — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-birincil-bolge-ve-altin-kural-yon`, `aj-k-birincil-bolge-ve-belirti-tanimi`, `aj-k-birincil-bolge-ve-fiziksel-mekanizma`, `aj-k-birincil-bolge-ve-aday-tasarim-degis`, `aj-k-birincil-bolge-ve-sik-akil-yurutme-h`, `aj-k-birincil-bolge-ve-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| Swirler etkin alanı küçük | `h01.swirler_payı_%` düşük; PZ φ yüksek | pay < %22 | `sw_dusuk` |
| Swirler kanalında daralma / giriş ayrılması | `h03.akış_açısı_x-2_derece` kanat açısından sapıyor; `ozet(kayit,"h11")` düzgünlük düşük | sapma büyük | `sw_dusuk` |
| Swirler etkin alanı büyük | `h01.swirler_payı_%` yüksek; PZ φ düşük; `h06` alev aşağıda | pay > %27 | `sw_yuksek` |
| Birincil jetler PZ'ye çok hava döndürüyor | `gruplar` içinde birinci sıranın `PZ'ye_geri_dönen_%` değeri; `bolgeler[PZ].kaynak_%` içinde delik sırası payı büyük | swirler payı hedefte ama PZ φ düşük | `sw_yuksek` (PZ fakir) |
| Birincil jetler hiç geri dönmüyor | aynı alanlar küçük; PZ φ yüksek | PZ neredeyse yalnız swirler havası | `sw_dusuk` (PZ zengin) |
| Öteki açıklıklar büyük/küçük (pay göreli) | `delik_siralari[].çap_mm`, `pay_%`; `h02.liner_dp_%` | swirler alanı değişmediği halde pay değişmiş | `kayip_dusuk` / `kayip_yuksek` |
| Dış/iç dağılım dengesiz | dış ve iç sıraların `pay_%` toplamları; `Cd` farkı | bir taraf belirgin fazla | `dengesiz` |
| Bir sırada C_d düşük | `delik_siralari[].Cd` | < ~0.45 | `cd` |
| Kubbe akışı kopuk, PZ yapısı bozuk | `h04.yapışık_yay_%_0.5mm`; `h05.geri_akış_hacmi_x0-30_%` | yay < %90 | `kubbe` |
| Kubbe/soğutma havası PZ'ye karışıyor | `bolgeler[PZ].kaynak_%` içinde S/Y grupları | soğutma payı büyük | `sw_yuksek` (PZ fakir) |
