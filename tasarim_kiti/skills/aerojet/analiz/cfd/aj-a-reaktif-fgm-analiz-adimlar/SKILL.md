---
name: aj-a-reaktif-fgm-analiz-adimlar
description: "Reaktif (FGM) analiz: Adımlar. Soğuk akışı kabul edilmiş vakada FGM yanma, sprey ve ışınımla reaktif çözümü çalıştırıp yakıt dengesini, alevin tutunmasını, karışımı ve spreyi incelemek gerektiğinde kullan."
---

# Reaktif (FGM) analiz — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-reaktif-fgm-analiz-amac`, `aj-a-reaktif-fgm-analiz-kabul-olcutleri`, `aj-a-reaktif-fgm-analiz-sonucun-guvenilmez`, `aj-a-reaktif-fgm-analiz-sik-hatalar`, `aj-a-reaktif-fgm-analiz-fizik-hatirlatmasi`, `aj-a-reaktif-fgm-analiz-ornek-ornek-sayila`.

1. **Kurulumu denetle.** `settings_get` ile FGM tablosu, sprey enjektörü ve sprey başlangıç iterasyonunu oku; `check_case`
   hatasız olmalı. Işınım açıksa duvar koşullarına bak (bkz. `cfd-vaka-kurulumu`).
2. **Başlatma (onay gerekir).** Reaktif bölüm aynı koşunun devamıysa yalnız izlenir. Ayrı başlatılacaksa kullanıcıya
   "`initialize` var olan çözümü siler, `calculate` çözücüyü başlatır" de ve onay al. Duran koşuyu sürdürmek için Çözüm
   hücresinde `update` (onay); Kurulum hücresine dokunma, yeniden yazılırsa koşu baştan başlar.
3. **İzle.** `job_wait` / `get_update_status`; `solver_log` içinde gaz sıcaklığının en küçük/en büyük değeri, sprey
   satırları (buharlaşan, duvara çarpan, çıkıştan kaçan parsel) ve kalıntılar.
4. **Ölçüm kayıtlarını planla.** Sprey başladıktan hemen sonra (yakıt dengesi), ateşleme/patch kapandıktan sonra en az iki
   kayıt (alev kalıcı mı), sonra düzenli aralıkla. Çözücü yalnız son birkaç kaydı tutuyorsa kayıt silinmeden `olc` çağır.
5. **İLK İŞ: yakıt dengesi.** `ozet(kayit, "h16")`: verilen, buharlaşan, çıkan yakıt; `çıkan/verilen`, `kapanıyor`. Sonra
   `ozet(kayit, "h09")` içindeki `yakıt_kapanması` ve `güvenilir`. Kapanmıyorsa 6–9. adımların sayıları yorumlanmaz; durum
   kullanıcıya bildirilir.
6. **Alev tutunması.** `ozet(kayit, "h06")`: `karar` (SÖNDÜ / KUBBEYE YAKIN YANIYOR / AŞAĞI KAYMIŞ / ZAYIF), en yüksek
   sıcaklık, eksenel dilimlerde sıcak hacim payı, alev merkezinin x'i. Kalıcılık için iki kaydı `karsilastir` ile kıyasla.
7. **Karışım.** `ozet(kayit, "h07")`: birincil bölgede kütle ortalamalı φ, yanabilir pencere dışında kalan hacim, kesit
   karışmamışlığı. `hava_dagilimi(kayit)` PZ'deki gazın hangi açıklıktan geldiğini ve PZ φ'sini verir.
8. **Sprey.** `ozet(kayit, "h08")`: buharlaşan yüzde, D32, duvara yapışan ya da çıkıştan kaçan parsel kaybı.
9. **Süreler.** `ozet(kayit, "h12")`: birincil bölge kalış süresi, yükleme, Damköhler ortancası.
10. **Kısa tanı.** `tani_ozeti(kayit)` bütün anahtar büyüklükleri tek tabloda verir; kök neden skill'ine bu çıktı gider.
11. **Resim.** `ciz(kayit, "kesit")` (hız, sıcaklık, φ) ve `cfd_kesitler(kayit, alanlar="T,Ux,Zmean")`.

### Araçlar
`settings_get`, `check_case`, `initialize` (onay), `calculate` (onay), `update` (onay), `job_wait`, `get_update_status`,
`solver_log`, `tail_cell_log`, `interrupt` / `cancel_update` (onay), `olc`, `ozet`, `tani_ozeti`, `hava_dagilimi`,
`karsilastir`, `ciz`, `cfd_kesitler`.
