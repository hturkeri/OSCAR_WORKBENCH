---
name: aj-k-yanma-verimi-co-kanit-tablosu
description: "Yanma verimi, CO ve UHC: Kanıt tablosu. Yanma verimi düşük ya da CO/UHC yüksek çıktığında nedenini (ikincil bölgede erken söndürme, kısa kalış süresi, fakir ya da aşırı zengin birincil bölge, duvar filmi, zayıf sprey) kanıtla ayırır ve düzeltme önerir; NOx eğilimini ödünleşim olarak izler."
---

# Yanma verimi, CO ve UHC — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-yanma-verimi-co-belirti-tanimi`, `aj-k-yanma-verimi-co-fiziksel-mekanizma`, `aj-k-yanma-verimi-co-aday-tasarim-degis`, `aj-k-yanma-verimi-co-nox-odunlesimi-nit`, `aj-k-yanma-verimi-co-sik-akil-yurutme-h`, `aj-k-yanma-verimi-co-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| İkincil bölgeye erken/fazla hava: CO oksidasyonu donuyor | `h01.ikincil_payı_%`, `delik_siralari[bölge=ikincil].pay_%`; `hava_dagilimi` → `bolgeler[].fi`, `kaynak_%` | ikincil pay yüksek, ikincil bölge φ çok düşük | `co` |
| Kalış süresi kısa / yükleme yüksek | `ozet(kayit,"h12")` → `kalış_süresi_birincil_x<30_ms`, yükleme, `Damköhler_ortanca` | süre kısa, Damköhler düşük | `co` |
| Birincil bölge fakir, alev aşağıya kaymış | `h07.fi_x0-30_kütle_ort` düşük; `h06.karar`, `h06.alev_merkezi_x_mm` büyük; `h01.swirler_payı_%` yüksek | φ < ~0.7, alev x > 30 mm | `sw_yuksek` |
| Birincil bölge aşırı zengin: CO çok, yakacak hava geç geliyor | `h07.fi_x0-30_kütle_ort` yüksek; `ozet(kayit,"h07")` zengin hacim payı; `h01.swirler_payı_%` düşük | φ > ~1.5 | `sw_dusuk` |
| Yanma çıkışa kadar sürüyor | `sicak_paket` → `gostergeler.gec_yanma_cNorm_cikis` | < 0.95 | `co` |
| Duvar filmi / soğutma havası tepkimeyi donduruyor | `ozet(kayit,"h15")` duvar gazı soğuk + `hava_dagilimi` → `gruplar` (tip soğutma) payı yüksek | soğutma payı büyük | `co` |
| Sprey: iri damla, geç buharlaşma, duvar ıslanması (UHC) | `h08.buharlaşan_%`, `h08.D32_mikron`, `ozet(kayit,"h08")` parsel kaybı | buharlaşan düşük, kayıp var | `sprey` (yeni etiket önerisi) |
| Geri akış zayıf: sıcak ürün taze karışıma dönmüyor | `h05.geri_akış_hacmi_x0-30_%`, `h03.S_x-2` | geri akış hacmi küçük, S düşük | `sw_dusuk`/`kubbe` ile birlikte |
