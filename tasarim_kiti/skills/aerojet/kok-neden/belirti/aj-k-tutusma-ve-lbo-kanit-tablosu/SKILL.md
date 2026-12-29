---
name: aj-k-tutusma-ve-lbo-kanit-tablosu
description: "Tutuşma, alev tutunma ve zayıf sönme (LBO): Kanıt tablosu. Alev tutunmuyor, aşağı akışa kayıyor, tutuşmuyor ya da zayıf sönme (LBO) payı yetersiz olduğunda geri akış bölgesi, birincil bölge karışım oranı, sprey ve yükleme kanıtlarıyla nedeni bulur; swirler göbeğinden kanala geri akışı ve yanma dinam"
---

# Tutuşma, alev tutunma ve zayıf sönme (LBO) — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-tutusma-ve-lbo-belirti-tanimi`, `aj-k-tutusma-ve-lbo-fiziksel-mekanizma`, `aj-k-tutusma-ve-lbo-atesleme-fizigi-ve`, `aj-k-tutusma-ve-lbo-aday-tasarim-degis`, `aj-k-tutusma-ve-lbo-yanma-dinamigi-aku`, `aj-k-tutusma-ve-lbo-sik-akil-yurutme-h`, `aj-k-tutusma-ve-lbo-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| Birincil bölge fakir (swirler payı fazla) | `h01.swirler_payı_%` > hedef; `h07.fi_x0-30_kütle_ort` düşük; `hava_dagilimi` → `bolgeler[PZ].fi` | pay > %27, φ < ~0.7 | `sw_yuksek` |
| Birincil jetler PZ'ye fazla hava döndürüyor | `hava_dagilimi` → `gruplar[..].PZ'ye_geri_dönen_%`, `bolgeler[PZ].kaynak_%` | birinci sıranın geri dönen payı büyük | `sw_yuksek` (PZ fakir) |
| Geri akış bölgesi zayıf/kısa | `h05.geri_akış_hacmi_x0-30_%`; `ozet(kayit,"h05")` eksende geri akış aralığı; `h03.S_x-2` | hacim küçük, S < ~0.6 | `sw_dusuk`/`kubbe` ile birlikte |
| Birincil bölge aşırı zengin, yanamıyor | `ozet(kayit,"h07")` zengin hacim payı; `h01.swirler_payı_%` düşük | pencere dışı hacim büyük | `sw_dusuk` |
| Yükleme yüksek / süre kısa (üfleyip söndürme) | `ozet(kayit,"h12")` kalış süresi, yükleme, `Damköhler_ortanca` | Damköhler düşük | `lbo` (yeni etiket önerisi) |
| Sprey geç buharlaşıyor | `h08.buharlaşan_%`, `h08.D32_mikron` | buharlaşan düşük, damla iri | `sprey` (yeni etiket önerisi) |
| Swirl çok güçlü: geri akış kanala giriyor | `h05.kanala_geri_debi_x-2_g_s` yüksek + `h03.S_x-2` yüksek | geri debi > ~0.5 g/s, S > ~0.85 | `gobek` |
| Akış asimetrik / kubbe jetten kopmuş | `ozet(kayit,"h11")` ayna farkı; `h04.yapışık_yay_%_0.5mm` | fark büyük, yay düşük | `kubbe` |
| Tutuşma: ateşleyici yakınında karışım/hız uygun değil | `cfd_kesitler(alanlar="Zmean,Umag,T")` ateşleyici kesitinde | yerel φ pencere dışı, hız yüksek | `tutusma` (yeni etiket önerisi) |
