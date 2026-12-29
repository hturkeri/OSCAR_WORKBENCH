---
name: or-t-performans-ve-emis-sorun-donus-adimi
description: "Performans ve emisyon: Sorun → dönüş adımı. Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gerektiğinde kullan."
---

# Performans ve emisyon — Sorun → dönüş adımı

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

| Sağlanmayan ister | Olası kök neden | Dönülecek skill / değişken |
|---|---|---|
| θ düşük, verim düşük (irtifa/rölanti) | hacim küçük, P3 düşük | `referans-boyutlandirma`: A_ref büyüt |
| CO / yanmamış hidrokarbon yüksek (rölanti) | birincil bölge soğuk/fakir, damla iri, kalış kısa | φ_pz hedefi, SMD, ikincil bölge boyu |
| LBO payı düşük | rölantide φ_pz çok fakir, birincil hacim küçük, damla iri | f_pz azalt (φ_pz yükselt), enjektör, kubbe payı |
| NOx yüksek (yüksek güç) | birincil bölge stokiyometriye yakın, kalış uzun | φ_pz'yi stokiyometriden uzaklaştır, hacmi küçült |
| PF yüksek | seyreltme boyu kısa, liner kaybı düşük, seyreltme havası az, nüfuz yanlış | `delik-ve-jet-tasarimi`, boy, ΔP_L |
| Tutuşma zor | referans hız yüksek, damla iri, yerel karışım fakir, P3/T3 düşük | enjektör türü, buji konumu, U_ref |
| Basınç kaybı yüksek | toplam etkin alan küçük | delik alanları, A_ref |
