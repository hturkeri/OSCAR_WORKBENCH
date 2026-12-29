---
name: aj-a-cikis-profili-otdf-adimlar
description: "Çıkış profili: OTDF, RTDF: Adımlar. Yanma odası çıkışındaki sıcaklık dağılımını (T4, T_maks, OTDF/pattern factor, RTDF/profil katsayısı) ölçmek, isterle karşılaştırmak ve sıcak noktanın nereden geldiğini bulmak gerektiğinde kullan."
---

# Çıkış profili: OTDF, RTDF — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cikis-profili-otdf-amac`, `aj-a-cikis-profili-otdf-tanimlar-referans`, `aj-a-cikis-profili-otdf-kabul-olcutleri`, `aj-a-cikis-profili-otdf-sonucun-guvenilmez`, `aj-a-cikis-profili-otdf-sik-hatalar`, `aj-a-cikis-profili-otdf-fizik-hatirlatmasi`, `aj-a-cikis-profili-otdf-ornek-ornek-sayila`.

1. **Güvenilirlik.** `ozet(kayit, "h13")`, `ozet(kayit, "h16")`. Sonra `ozet(kayit, "h09")` → `yakıt_kapanması`,
   `güvenilir`. `güvenilir` = false ise OTDF, EI_CO ve verim verilmez; yalnız "kullanılamaz" denir ve neden yazılır.
2. **Sayılar.** Aynı h09 çıktısından T4, T_maks, PF, profil katsayısı, çıkış Mach sayısı, verim.
3. **T4'ün akla yatkınlığı.** T4'ü 1D enerji dengesi tahminiyle karşılaştır (bkz. `1d-cfd-karsilastirma-kalibrasyon`).
   Belirgin fark yakıt dengesi ya da çıkış geri akışı sorununa işaret eder.
4. **Profilin biçimi.** `cfd_kesitler(kayit, alanlar="T,Zmean")` → çıkış kesitinin ort/min/maks değerleri, çıkıştan girişe
   kesit dizisi, meridyen kesitleri. Sıcak nokta iç duvarda mı, dış duvarda mı, ortada mı; hangi açıda?
5. **Kaynağı izle.** `sicak_paket(kayit)` çıkıştaki sıcak paketi geriye doğru izler ve göstergeler döndürür:
   - `zengin_paket` > 1,1: paket ortalamadan fazla yakıt taşıyor, yeterince hava almamış (karışım eksikliği).
   - seyreltme bölgesinde paketin r* değeri 0,3–0,7: jetler kanal ortasına ulaşmıyor.
   - `jet_arasi` < 0,5: paket jetler arasındaki açısal boşluktan geçiyor.
   - çıkışta r* < 0,15 ya da > 0,85: sıcak gaz duvar boyunca geliyor (iç/dış).
   - `gec_yanma` (çıkışta cNorm < 0,95): yanma çıkışa kadar sürüyor.
   - `hava_payi_dilimler` << 1: o dilimin havası paketi ıskalıyor (dilimin açısı ve tarafı verilir).
   - `kaynak_aci`: paketin yakıtın ilk göründüğü yerdeki açısı; sprey/swirler asimetrisi.
   Araç `olasi_nedenler` listesi de verir; bunlar adaydır, kararı sayılarla birlikte sun.
6. **Destekleyici ölçümler.** `ozet(kayit, "h10")` (seyreltme jetlerinin nüfuzu ve Holdeman C), `ozet(kayit, "h07")`
   (kesit karışmamışlığı), `hava_dagilimi(kayit)` (seyreltme payı).
7. **Karşılaştır.** Önceki turla `karsilastir(a, b)`; h09 satırlarına bak.
8. **Raporla.** T4, T_maks, OTDF, RTDF, hedef, durum; sıcak noktanın yeri (r*, açı); en güçlü iki gösterge; resim yolları.

### Araçlar
`ozet`, `cfd_kesitler`, `sicak_paket`, `hava_dagilimi`, `karsilastir`, `ciz`, `gorseller`, `kurallar`, `olc`.
