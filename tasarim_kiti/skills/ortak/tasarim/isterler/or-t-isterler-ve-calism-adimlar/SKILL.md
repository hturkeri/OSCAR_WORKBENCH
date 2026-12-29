---
name: or-t-isterler-ve-calism-adimlar
description: "İsterler ve çalışma noktaları: Adımlar. Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Adımlar

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-amac`, `or-t-isterler-ve-calism-eksik-veri-once-so`, `or-t-isterler-ve-calism-girdiler-si`, `or-t-isterler-ve-calism-hangi-sayi-hangi-a`, `or-t-isterler-ve-calism-denetimler`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`, `or-t-isterler-ve-calism-ornek-yer-tutucu-s`.

1. **Mimariyi sor.** Annular düz akış değilse `mimariye-gore-farklar` skill'ini de oku.
2. **Tasarım noktasını topla.** Dört temel büyüklük (hava debisi, P3, T3, T4 ya da FAR) ve basınç kaybı olmadan
   devam etme.
3. **Tasarım dışı noktaları sor.** En az: rölanti (düşük P3/T3, CO ve LBO için kritik), en yüksek güç (NOx ve metal
   sıcaklığı), irtifa / yeniden tutuşma (θ ve tutuşma için kritik). Sivil aero motorda ICAO LTO noktaları
   (`takeoff`, `climb`, `approach`, `idle`). Mikro turbojette rölanti ve ara devirler.
4. **Birimleri denetle** (aşağıdaki tablo). Şüphe varsa kullanıcıya birimi sor; kendin çevirme.
5. **Dosyayı yaz**, sonra doğrula: `python -m combustor validate requirements/<ad>.json`.
6. Hata listesi boşalana dek 2–5'i yinele. Kalan varsayımları kullanıcıya tek listede göster ve onay iste.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
