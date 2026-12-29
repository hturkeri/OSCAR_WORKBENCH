---
name: aj-a-geometri-ve-bolge-prosedur
description: "Geometri ve bölge tanıma: Prosedür. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (patch) üretir."
---

# Geometri ve bölge tanıma — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

1. `server_info` → çalışma klasörü yazılabilir mi, çalışan iş var mı.
2. `inspect_geometry(step_path=...)` → sınır kutusu, hacim listesi, yüz listesi (tür, alan, merkez, STEP adı),
   önerilen `minSize`/`maxSize`. `pending_job_id` dönerse `wait_job` ile bekleyip aynı aracı yeniden çağır.
   Yüz sayısı 300'ü aşıyorsa `max_faces` değerini artır.
3. `suggest_patches(step_path=..., mode="label")` → STEP yüz adları varsa adlara göre öneri. Ad yoksa
   `mode="faces"` ve aşağıdaki tanıma kurallarını uygula.
4. Yüzleri sınıflandır (bunu betikle yap; yüz listesi uzundur):
   - düzlem + eksene dik + uçlarda → giriş/çıkış;
   - düzlem + ekseni içeren → periyodik; iki yüzün normalleri arasındaki açı sektör açısını vermeli;
   - küçük silindirik yüz, ekseni liner normaline yakın, alan ≈ π·d·t → jet deliği; d'yi kaydet;
   - swirler ekseni çevresinde tekrar eden küçük yüz kümesi → kanat;
   - genişliği boyunun çok altında şerit → dar yüz (pah/yarık); genişliği kaydet.
5. Hacim listesinde STEP adı `BOI` ile başlayan gövdeleri (ör. `BOI_FlameTube`) ayır: bunlar akışkan değil,
   inceltme gövdesidir (`boiBody volume <no> <boyut>`). Birden çok gövde varsa ve BOI satırı yazılmazsa polyMesher
   gövdeyi akışkan olarak ağlar ve uyarı verir.
6. `region_suggestion` dönerse (birbirine değen katılar, CHT) `region` satırlarını kullanıcı onaylamadan yazma.
7. Bölge tablosunu yaz: yama adı, tür, yüz numaraları, karakteristik ölçü, ölçünün kaynağı (CAD parametresi ya da
   yüz alanından türetme).
