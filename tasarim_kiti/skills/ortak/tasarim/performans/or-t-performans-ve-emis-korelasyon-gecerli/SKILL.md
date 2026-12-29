---
name: or-t-performans-ve-emis-korelasyon-gecerli
description: "Performans ve emisyon: Korelasyon geçerlilik aralığı <!-- kit-ek-2026-12 -->. Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gere"
---

# Performans ve emisyon — Korelasyon geçerlilik aralığı <!-- kit-ek-2026-12 -->

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

Emisyon, LBO, verim ve sıcaklık korelasyonları belirli bir yakıt sınıfı (sıvı hidrokarbon, kerosen), basınç/sıcaklık
aralığı ve oda tipi için kalibre edilmiştir. Aşağıdaki durumlarda **sayı verme**; korelasyonun neden uygulanamadığını
söyle ve yalnız nitel eğilim ver:
- Yakıt değişimi (hidrojen, metan, amonyak; farklı alev sıcaklığı, alev hızı, difüzivite). SAF/HEFA gibi kerosen benzeri
  yakıtlarda bile LHV, H/C ve aromatik farkını belirt.
- Başka bir motora/ölçeğe taşıma (ör. mikro turbojet geometrisiyle yüksek basınçlı turbofan değeri). O motorun V_c,
  debi, T3 verisi olmadan hesap yapılmaz.
- Korelasyonun ürettiği değerin fiziksel sınırı aşması (ör. sönme FAR'ının stokiyometrik FAR'ı geçmesi): bu sonuç
  değil, geçerlilik dışına çıkıldığının kanıtıdır.
Emisyon indeksi (g/kg yakıt) ile ppm (ve %15 O2 düzeltmesi) farklı büyüklüklerdir; dönüşüm ayrı bir araç hesabıdır.
