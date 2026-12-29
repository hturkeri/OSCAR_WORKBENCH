---
name: aj-a-ag-bagimsizlik-cal-prosedur
description: "Ağ bağımsızlık çalışması: Prosedür. Coarse, medium ve fine ağlarda aynı kurulumla çözüm alıp izlenen büyüklükleri (basınç kaybı, delik debi dağılımı, çıkış sıcaklık profili, duvar sıcaklığı) Richardson ekstrapolasyonu ve GCI ile karşılaştırarak çalışma ağını seçer ve belgeleyen raporu üretir."
---

# Ağ bağımsızlık çalışması — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-bagimsizlik-cal-amac`, `aj-a-ag-bagimsizlik-cal-izlenen-buyuklukle`, `aj-a-ag-bagimsizlik-cal-rapor-bicimi`, `aj-a-ag-bagimsizlik-cal-kontroller`, `aj-a-ag-bagimsizlik-cal-sik-yapilan-hatala`, `aj-a-ag-bagimsizlik-cal-ornek-sayilar-uydu`.

1. Ön koşul denetimi: üç ağ aynı kuralla mı üretildi (`diff_cfg`: yalnız boyut anahtarları ve `growthRate`
   farklı), BL h1 aynı mı, hücre oranları ≈ 2 mi (`compare_runs`).
2. Sırayla çöz: coarse → medium (coarse sonucundan başlat) → fine (medium sonucundan başlat). Çözüm CFD skill'inin
   işidir; bu skill yalnız ağ tarafını ve karşılaştırmayı yönetir.
3. Her seviyede yakınsamayı doğrula: artıklar ve izlenen büyüklükler düzleşmiş olmalı; yakınsamamış çözüm
   bağımsızlık hesabına girmez.
4. Her seviyede `check_yplus(case_path=...)`: y+ dağılımı üç seviyede aynı strateji sınıfında kalmalı.
5. Sonuçları tabloya topla (post-process aracının çıktısından; elle okuma yok).
6. Hesabı betikle yap (ajan kafadan hesaplamaz). Her büyüklük f için, hücre sayıları N1 (fine) > N2 > N3:
   - etkin oranlar: r21 = (N1/N2)^(1/3), r32 = (N2/N3)^(1/3);
   - farklar: e21 = f2 − f1, e32 = f3 − f2;
   - yakınsama türü: R = e21/e32; 0 < R < 1 tekdüze yakınsama, R < 0 salınımlı, R > 1 ıraksama;
   - gözlenen mertebe (sabit r için): p = ln|e32/e21| / ln r;
   - ekstrapolasyon: f_ext = f1 + (f1 − f2)/(r21^p − 1);
   - GCI_fine = 1.25·|(f1 − f2)/f1| / (r21^p − 1); GCI_medium benzer biçimde e32 ile.
   p, 0.5'ten küçük ya da şemanın biçimsel mertebesinden çok büyük çıkarsa güvenme; biçimsel mertebeyi kullan ve
   emniyet katsayısını 3 al, bunu raporda belirt.
7. Karar:
   - Medium-fine farkları toleransta ve GCI_medium kabul edilebilir → çalışma ağı medium.
   - Yalnız fine yeterli → çalışma ağı fine; ya da farkın kaynağı olan bölgeyi (jetler, swirler) medium'da yerel
     incelt ve o seviyeyi yeniden karşılaştır.
   - Salınımlı / ıraksak → ağlar asimptotik bölgede değil: coarse'u hesaptan çıkar, daha ince bir dördüncü seviye
     gerekip gerekmediğini kullanıcıya sor.
8. Raporu yaz.
