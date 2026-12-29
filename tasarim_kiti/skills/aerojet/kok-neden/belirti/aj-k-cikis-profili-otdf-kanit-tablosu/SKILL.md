---
name: aj-k-cikis-profili-otdf-kanit-tablosu
description: "Çıkış profili: OTDF, RTDF, sıcak paket: Kanıt tablosu. Çıkış sıcaklık profili isterleri (OTDF/pattern factor, RTDF, sıcak nokta) sağlanmadığında sıcak paketi geriye izleyerek nedenini (seyreltme nüfuzu, jet arası boşluk, dış/iç dengesizlik, duvar boyunca sıcak gaz, geç yanma) bulur ve tek değişkenli"
---

# Çıkış profili: OTDF, RTDF, sıcak paket — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-cikis-profili-otdf-belirti-tanimi`, `aj-k-cikis-profili-otdf-fiziksel-mekanizma`, `aj-k-cikis-profili-otdf-aday-tasarim-degis`, `aj-k-cikis-profili-otdf-sik-akil-yurutme-h`, `aj-k-cikis-profili-otdf-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| Seyreltme jetleri merkeze ulaşmıyor | `tani_ozeti` → `delik_siralari[bölge=seyreltme].nüfuz/kanal`; `sicak_paket` → `gostergeler.nufuz_r_yildiz_seyreltme` | nüfuz/kanal < ~0.3; r* 0.35–0.65 (paket kanal ortasında) | `seyreltme` |
| Jetler arası açısal boşluk | `sicak_paket` → `gostergeler.jet_arasi_min` | < 0.5 | `seyreltme` |
| Dış/iç dengesizlik | dış ve iç seyreltme `nüfuz/kanal` ve `pay_%` farkı; `h09.profil_katsayısı` yüksek | bir taraf zayıf, öteki aşırı | `dengesiz` |
| Sıcak gaz duvar boyunca | `sicak_paket` → `gostergeler.duvar_r_yildiz_cikis` | < 0.15 (iç) ya da > 0.85 (dış) | `dengesiz` / `liner` ile birlikte |
| Karışım eksikliği (paket az hava almış) | `sicak_paket` → `gostergeler.zengin_paket` | > 1.1 | `seyreltme` ya da kaynağa göre |
| Bazı dilimlerin havası paketi ıskalıyor | `gostergeler.iskalayan_hava_dilimleri` (x, taraf, oran) | oran < 0.75 | sıranın yeri/açısı |
| Geç yanma | `gostergeler.gec_yanma_cNorm_cikis`; `h09.yanma_verimi_%`; `h06.alev_merkezi_x_mm` | cNorm < 0.95, verim düşük, alev aşağıda | `co` / `sw_yuksek` |
| Kaynakta asimetri (sprey/swirler) | `gostergeler.kaynak_aci_derece`; `ozet(kayit,"h11")` ayna farkı | paket ilk dilimde eksenden kaçık | `sprey` (yeni etiket önerisi) |
| Liner basınç düşümü düşük | `h02.liner_dp_%` | düşük; bütün sıralarda nüfuz zayıf | `kayip_dusuk` |

`sicak_paket` → `olasi_nedenler` yalnız göstergelerin eşik karşılaştırmasıdır; **kararı sen ver** ve en az bir
bağımsız kanıtla (h10 nüfuz, h01 pay, h09 verim) eşle. `paket_izi` sütunları:
`[x_mm, paket_T, bölge_T, paket_Z, bölge_Z, r*, hava payı oranı]` — paketin hangi x'te ortalamadan ayrıldığı,
kök nedenin eksenel yerini verir. Resim için `ciz(kayit, "kesit")` ve `cfd_kesitler` (çıkış ve meridyen kesitleri).
