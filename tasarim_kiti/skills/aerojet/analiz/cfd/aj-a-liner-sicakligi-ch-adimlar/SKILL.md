---
name: aj-a-liner-sicakligi-ch-adimlar
description: "Liner sıcaklığı ve CHT: Adımlar. Liner ve kubbe metal sıcaklığını değerlendirmek, sıcak noktanın yerini ve nedenini bulmak, kaplama (TBC) etkisini görmek ya da gaz ve metali birlikte çözen CHT vakasına geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Liner sıcaklığı ve CHT — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-liner-sicakligi-ch-amac`, `aj-a-liner-sicakligi-ch-kabul-olcutleri`, `aj-a-liner-sicakligi-ch-sonucun-guvenilmez`, `aj-a-liner-sicakligi-ch-sik-hatalar`, `aj-a-liner-sicakligi-ch-fizik-hatirlatmasi`, `aj-a-liner-sicakligi-ch-ornek-ornek-sayila`.

1. **Güvenilirlik.** `ozet(kayit, "h13")`, `ozet(kayit, "h16")`. Yakıt dengesi kapanmıyorsa gaz sıcaklığı fazladır ve liner
   sonucu verilmez.
2. **Duvar gazı.** `ozet(kayit, "h15")`: hangi yüzey (kubbe, dış liner, iç liner) sıcak gaz görüyor.
3. **Metal tahmini.** `liner(kayit)` → her yüzey için en yüksek, p99, ortalama sıcaklık, en sıcak noktanın x'i ve açısı,
   eşik üstü alan yüzdesi, adyabatik duvar sıcaklığı, varsayımlar ve duyarlılık. h17 ölçülmemişse `olc(kayit, "h17")`.
4. **Duyarlılığı oku.** `liner` çıktısındaki `duyarlılık` her varsayımı tek tek değiştirir (ısı taşınım katsayısı yöntemi,
   yayıcılık, is). En yüksek ve en düşük sonucu birlikte ver; tek sayı verme.
5. **Sıcak noktanın nedenini ara.**
   - Yerini eksenel kesitlerle eşle: `cfd_kesitler(kayit, alanlar="T,Ux")`, `ciz(kayit, "liner")`.
   - Delik jetinin arkasındaki iz mi, film havasının bittiği yer mi, kubbe köşesindeki geri dolaşım mı, aleve doğrudan
     bakan yüzey mi?
   - `hava_dagilimi(kayit)` soğutma/film havasının payını ve duvar yanındaki gazın kaynağını verir.
6. **Karşılaştır.** İki kayıt: `ciz(kayit, "liner_fark", kayit2=önceki)`. Kaplamalı–kaplamasız: `ciz(kayit, "tbc")`.
   Üç boyutlu görünüm: `ciz(kayit, "liner_3b")`. Resim yolunu kullanıcıya ver, yorumu dönen `sayilar` ile yap.
7. **CHT'ye geçiş kararı.** Düzey 2 sonucu izin verilen sıcaklığa yakınsa (duyarlılık aralığı sınırı kesiyorsa) ya da
   yapısal analize sıcaklık alanı gerekiyorsa CHT öner.
8. **CHT kurulumu** (bkz. `cfd-vaka-kurulumu`): metal bölgeli ağ; `settings_catalog` ile bölge ve duvar alanlarını bul; her
   metal bölgeye malzeme (`settings_set`); ortak duvarlar *Coupled*; dış duvar koşulu; gaz–metal eşleme tekrar sayısı;
   `check_case`. Çözüm başlatma onay ister.
9. **Yapısal analize aktarım.** Sıcaklık alanı hazırsa `yapisal(kayit, step_yolu, ad)` gerilme, kalıcı şekil değişimi,
   kaplama soyulması ve ısıl burkulmayı hesaplar (çok uzun sürer; başlatmadan önce sor).

### Araçlar
`ozet`, `liner`, `olc`, `ciz` (liner, liner_3b, tbc, liner_fark), `gorseller`, `cfd_kesitler`, `hava_dagilimi`,
`karsilastir`, `yapisal`; CHT için `settings_catalog`, `settings_get`, `settings_set`, `check_case`, `case_write` (onay),
`initialize` (onay), `calculate` (onay), `job_wait`.
