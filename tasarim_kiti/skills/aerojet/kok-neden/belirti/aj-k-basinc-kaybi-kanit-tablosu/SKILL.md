---
name: aj-k-basinc-kaybi-kanit-tablosu
description: "Basınç kaybı: yüksek ya da düşük: Kanıt tablosu. Yanma odası basınç kaybı hedefin üstünde ya da liner basınç düşümü gereğinden düşük çıktığında kaybın nerede oluştuğunu (toplam etkin alan, düşük C_d'li sıra, swirler, yanma kaynaklı kayıp) ayırır ve alan değişikliğini kayıp–nüfuz ödünleşimiyle önerir"
---

# Basınç kaybı: yüksek ya da düşük — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-basinc-kaybi-belirti-tanimi`, `aj-k-basinc-kaybi-fiziksel-mekanizma`, `aj-k-basinc-kaybi-aday-tasarim-degis`, `aj-k-basinc-kaybi-sik-akil-yurutme-h`, `aj-k-basinc-kaybi-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| Toplam etkin alan (ΣC_d·A) küçük | `h02.liner_dp_%` yüksek ve statik kayba yakın; `delik_siralari[].çap_mm`, `pay_%` | kaybın çoğu linerde | `kayip_yuksek` |
| Bir sırada C_d düşük | `delik_siralari[].Cd` | bir sıra < ~0.45, ötekiler 0.55–0.75 | `cd` |
| Swirler dar / tıkalı | `h01.swirler_payı_%` düşük, `h03.akış_açısı_x-2_derece` kanat açısından sapıyor | pay < %22 | `sw_dusuk` |
| Kayıp liner dışında (difüzör, anülüs, çıkış) | `statik_kayıp_%` − `liner_dp_%` farkı büyük | fark > ~1–1.5 puan | `kayip_yuksek` (yer: liner dışı) |
| Yanma kaynaklı ek kayıp | aynı geometrinin soğuk ve reaktif kaydı (`karsilastir`) | reaktifte kayıp yüksek, soğukta hedefte | arıza olmayabilir |
| Açıklık alanları gereğinden büyük | `h02.liner_dp_%` düşük; bütün sıralarda `nüfuz/kanal` düşük; reaktifte `h09.PF` yüksek | liner_dp < ~2.5 | `kayip_dusuk` |
| Geometri hatası / kaçak (beklenmeyen açıklık) | `hava_dagilimi` → `gruplar` listesinde beklenmeyen grup; `tupe_giren_g_s` | fazladan açıklık | `kayip_dusuk` |
