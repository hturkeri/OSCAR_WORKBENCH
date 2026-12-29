---
name: aj-a-aero-termal-son-is-adimlar
description: "Aero-termal son işleme (h01–h17): Adımlar. Bir CFD kaydından aero-termal büyüklükleri (h01–h17: debi dağılımı, basınç kaybı, Cd, swirl, geri akış, alev, karışım, sprey, çıkış, jet nüfuzu, simetri, süreler, yakınsama, hava kaynağı, duvar gazı, yakıt dengesi, liner) ölçmek, okumak ya da iki kaydı karş"
---

# Aero-termal son işleme (h01–h17) — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-aero-termal-son-is-amac`, `aj-a-aero-termal-son-is-hesap-ailesi`, `aj-a-aero-termal-son-is-sonucun-guvenilmez`, `aj-a-aero-termal-son-is-sik-hatalar`, `aj-a-aero-termal-son-is-fizik-hatirlatmasi`, `aj-a-aero-termal-son-is-ornek-ornek-sayila`.

1. `kayitlar` → kayıt ölçülmüş mü? Ölçülmemişse `olc(kayit)` (uzun sürer; yalnız bazı gruplar için `olc(kayit, "h09,h17")`).
   Kayıt daha önce ölçülmüşse `olc` sonucun üzerine yazar: onay al.
2. **Güvenilirlik:** `ozet(kayit, "h13")`, reaktifse `ozet(kayit, "h16")` ve h09 `güvenilir`. Kararı başlığa yaz (bkz.
   `yakinsama-ve-guvenilirlik`).
3. Genel bakış için `tani_ozeti(kayit)`; ayrıntı için `ozet(kayit, "hNN")`. Bütün grupları birden istemek yerine soruya uyan
   grubu iste: çıktı kısa kalır.
4. Okuma sırası: debi (h01) → kayıp (h02) → swirl ve geri akış (h03, h05, h04, h11) → jetler (h10) → [reaktif] alev (h06) →
   karışım ve sprey (h07, h08) → süreler (h12) → çıkış (h09) → duvar ve liner (h15, h17).
5. İki kayıt: `karsilastir(a, b)` (fark = B − A). Soğuk soğukla, reaktif reaktifle; aynı iterasyon dolayında.
6. Resimler: `gorseller(kayit)` hazır olanları listeler, `ciz` yenisini üretir.
7. Sonuç tablosu: büyüklük | değer (birim) | hedef | durum (sağlıyor / sağlamıyor / ölçülmedi) | kaynak (hNN).

### Araçlar
`kayitlar`, `olc`, `ozet`, `tani_ozeti`, `karsilastir`, `hava_dagilimi`, `cfd_kesitler`, `sicak_paket`, `liner`, `gorseller`,
`ciz`, `kurallar`.

### Kabul ölçütleri
- Her sayının yanında birimi, kaydı ve geldiği hesap var.
- Hedefle karşılaştırma `kurallar` çıktısına dayanıyor; hedefin zorunlu mu seçim mi olduğu belirtilmiş.
- Ölçülemeyen büyüklükler "ölçülmedi" ya da "bu modelle hesaplanamaz" diye yazılmış.
- Denetim toplamları tutuyor: h01 payları ve h14 kaynakları %100.
