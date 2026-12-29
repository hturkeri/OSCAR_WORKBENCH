---
name: aj-a-aero-termal-son-is-sonucun-guvenilmez
description: "Aero-termal son işleme (h01–h17): Sonucun güvenilmez olduğunu gösteren işaretler. Bir CFD kaydından aero-termal büyüklükleri (h01–h17: debi dağılımı, basınç kaybı, Cd, swirl, geri akış, alev, karışım, sprey, çıkış, jet nüfuzu, simetri, süreler, yakınsama, hava kaynağı, duvar gazı, yakıt dengesi, lin"
---

# Aero-termal son işleme (h01–h17) — Sonucun güvenilmez olduğunu gösteren işaretler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-aero-termal-son-is-amac`, `aj-a-aero-termal-son-is-hesap-ailesi`, `aj-a-aero-termal-son-is-adimlar`, `aj-a-aero-termal-son-is-sik-hatalar`, `aj-a-aero-termal-son-is-fizik-hatirlatmasi`, `aj-a-aero-termal-son-is-ornek-ornek-sayila`.

- h13 `oturmuş` = false; h16 `kapanıyor` = false; h09 `güvenilir` = false.
- `olc` çıktısında "HATA" satırı: o hesap "ölçülemedi" diye raporlanır, eski değeri kullanılmaz.
- Geometri değişmiş ama sabit koordinatlı hesap (ör. bölge sınırları x'e göre tanımlı h01, h06) eski sınırlarla çalışmış:
  `hava_dagilimi` ve `cfd_kesitler` ile çapraz denetle.
- İki araç aynı büyüklüğü farklı veriyor (ör. h03 ile `hava_dagilimi` swirl sayısı): kesit yeri ve tanım farkını yaz,
  birini seçip ötekini gizleme.
