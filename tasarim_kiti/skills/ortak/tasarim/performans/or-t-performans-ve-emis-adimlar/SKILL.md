---
name: or-t-performans-ve-emis-adimlar
description: "Performans ve emisyon: Adımlar. Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gerektiğinde kullan."
---

# Performans ve emisyon — Adımlar

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

1. `python -m combustor run` (sentez) ya da `python -m combustor analyze` (mevcut geometri) çalıştır.
2. `tasarim.json: ozet.basarisiz` listesini önce, `uyarilar` listesini sonra oku. Her kontrolde `deger`, `limit`,
   `pay`, `not` vardır.
3. `performans[]` tablosunu nokta nokta çıkar: φ_pz, birincil bölge sıcaklığı, verim, θ, EI_NOx, EI_CO, EI_UHC,
   sönme FAR'ı, LBO payı, `LBO_kalibre`.
4. PF'yi denetle: `pattern_factor(L_bolu_D, dPL_bolu_qref, A)`.
5. Sağlama: `python -m combustor audit runs/<ad>`.
6. Sağlanmayan her ister için aşağıdaki tablodan dönüş adımını seç, tek değişkeni değiştir, yeniden çalıştır,
   `iterasyon_gunlugu.md`'ye yaz.
7. Tutuşma için araç yok: aşağıdaki nitel denetimi yap ve yeni araç önerisini belirt.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
