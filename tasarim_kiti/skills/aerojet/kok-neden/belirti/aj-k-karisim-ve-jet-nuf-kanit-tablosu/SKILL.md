---
name: aj-k-karisim-ve-jet-nuf-kanit-tablosu
description: "Jet nüfuzu, delik akış katsayısı (C_d) ve karışım: Kanıt tablosu. Delik jetleri yeterince ya da aşırı nüfuz ettiğinde, bir sıradan beklenenden az hava geçtiğinde (düşük C_d) ya da karışım zayıf kaldığında nedenini momentum akısı oranı, delik çapı/sayısı, anülüs akışı ve liner basınç düşümü kanıtları"
---

# Jet nüfuzu, delik akış katsayısı (C_d) ve karışım — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-karisim-ve-jet-nuf-belirti-tanimi`, `aj-k-karisim-ve-jet-nuf-fiziksel-mekanizma`, `aj-k-karisim-ve-jet-nuf-aday-tasarim-degis`, `aj-k-karisim-ve-jet-nuf-sik-akil-yurutme-h`, `aj-k-karisim-ve-jet-nuf-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| Jet momentumu düşük (J küçük) | `h02.liner_dp_%` düşük; h10 J küçük; **bütün** sıralarda `nüfuz/kanal` düşük | liner_dp < ~2.5 | `kayip_dusuk` |
| Delikler çok ve küçük | bir bölgede `çap_mm` küçük, delik sayısı çok; yalnız o bölgede `nüfuz/kanal` düşük; liner_dp olağan | nüfuz/kanal < ~0.3 | `seyreltme` (seyreltmedeyse) |
| Jetler arası boşluk büyük (az ve iri delik) | h10 Holdeman C en iyi değerin çok üstünde; `sicak_paket` → `jet_arasi_min` < 0.5 | — | `seyreltme` |
| Aşırı nüfuz | `nüfuz/kanal` > ~0.6–0.7; karşı duvarda sıcak/soğuk iz | jet karşı duvara ulaşıyor | `dengesiz` |
| Dış/iç dengesi bozuk | dış ve iç sıraların `nüfuz/kanal` farkı | bir taraf zayıf, öteki aşırı | `dengesiz` |
| C_d düşük: anülüs akışı jeti eğiyor | o sıranın `Cd` düşük; `ozet(kayit,"h01")` sıra `dp_Pa`, `jet_hızı_m_s` | Cd < ~0.45, ötekiler olağan | `cd` |
| C_d düşük: anülüs havası tükenmiş (son sıralar) | düşük `Cd` en aşağı akıştaki sıralarda | — | `cd` |
| C_d düşük görünüyor ama ağ kaynaklı | delik kenarında ağ kalitesi kötü; komşu sıralar olağan | — | önce ağ (sayısal) |
| Ana akış beklenenden hızlı/yavaş | h10 ana akış büyüklükleri; `cfd_kesitler(alanlar="Ux")` | J tasarımdan farklı | kaynağa göre |
