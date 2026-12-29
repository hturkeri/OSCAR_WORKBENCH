---
name: or-t-isterler-ve-calism-ornek-yer-tutucu-s
description: "İsterler ve çalışma noktaları: Örnek (yer tutucu sayılar; gerçek tasarım verisi değildir). Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Örnek (yer tutucu sayılar; gerçek tasarım verisi değildir)

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-amac`, `or-t-isterler-ve-calism-eksik-veri-once-so`, `or-t-isterler-ve-calism-girdiler-si`, `or-t-isterler-ve-calism-adimlar`, `or-t-isterler-ve-calism-hangi-sayi-hangi-a`, `or-t-isterler-ve-calism-denetimler`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`.

Kullanıcı: "5 kg/s, 12 bar, 700 K giriş, 1500 K çıkış, %5 kayıp, annular."
Asistan sayı hesaplamaz; önce eksikleri sorar: (1) 12 bar toplam basınç mı, Pa karşılığını araçla alayım mı?
(2) akış düz mü ters mi? (3) yakıt Jet-A mı? (4) zarf yarıçapları ve en büyük boy? (5) rölanti ve irtifa noktaları?
(6) hedef PF ve liner metal sıcaklığı sınırı? Yanıtlar gelince dosyayı yazar ve `validate` çalıştırır; verilmeyen
her alanı `_varsayimlar`'a ekler.

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 1 ve 4; Mellor (ed.), *Design of Modern Turbine Combustors*.
Depodaki karşılığı: `.claude/skills/yanma-isterler`.
