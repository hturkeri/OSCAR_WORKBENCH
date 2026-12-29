---
name: aj-a-sinir-tabakasi-ve-prosedur
description: "Sınır tabakası ve y+: Prosedür. Hedef y+ ve duvar modeline göre ilk hücre yüksekliğini check_yplus ile belirler, polyMesher layers satırını (katman sayısı, büyüme, firstHeight/transition, yamalar) ve periyodik eşlemeyi yazar, çözümden sonra y+'ı denetler."
---

# Sınır tabakası ve y+ — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-sinir-tabakasi-ve-amac`, `aj-a-sinir-tabakasi-ve-girdiler`, `aj-a-sinir-tabakasi-ve-strateji-tablosu`, `aj-a-sinir-tabakasi-ve-layers-satiri`, `aj-a-sinir-tabakasi-ve-kabul-olcutleri`, `aj-a-sinir-tabakasi-ve-sik-yapilan-hatala`, `aj-a-sinir-tabakasi-ve-ornek-gercek-olcum`.

1. Stratejiyi seç ve kullanıcıya bildir (maliyet etkisi büyüktür).
2. Her kritik bölge için tahmin al:
   `check_yplus(speed_m_s=..., length_m=..., temperature_K=..., pressure_Pa=..., target_yplus=..., flow="duct"|"plate", growth=...)`.
   `duct`: boy = hidrolik çap (delik, swirler geçidi, anülüs); `plate`: boy = hücum kenarından uzaklık.
   Araç h1 ve katman sayısı önerir. Girdileri 1D sonuç dosyasından oku; uydurma.
3. En sıkı (en küçük) h1'i al. Değeri aracın verdiği birimle kaydet; cfg mm ister, dönüşümü betikle yap.
4. Katman yamalarını seç: `wall_jets`, `wall_swirler_body`, `wall_swirler_blade`, `walls` (hepsi `wall`).
   `create_cfg(..., layer_patches=[...], params={"layers_n":..., "layers_growth":..., "layers_firstHeight":...})`
   ya da `edit_cfg(set={"layers_n":..., "layers_growth":..., ...})`.
5. Dar yerleri kontrol et: toplam BL kalınlığı (betikle: h1·(r^N − 1)/(r − 1)) en dar geçidin yaklaşık üçte
   birini aşmamalı (iki duvar + çekirdek). Aşıyorsa N'i ya da r'yi düşür, h1'e dokunma.
6. Periyodik eşlemeyi yaz ve doğrula:
   `periodic <A> <B> rotational ox oy oz ax ay az <açı>`. Periyodik yanlara değen duvarların BL sütunları iki
   yanda birbirinin tam görüntüsüdür. `splitAngle 360` geçici çözümü v33.9'dan beri gerekmez.
7. `validate_cfg` → ağ üret (onayla) → `get_mesh_result(job_id, include=["bl","quality"])`:
   yama başına "tüm N katmanlı duvar yüzü" oranına bak.
8. Çözümden sonra: `check_yplus(case_path=<OpenFOAM vakası>)` → yama başına gerçek h1, y+ medyan ve %95,
   `Re_y < 200` içindeki hücre sayısı ve bir sonraki ağ için `h1_next_um`. Uzun sürerse `pending_job_id` →
   `wait_job` → `get_job_result`.
9. Hedef tutmuyorsa `layers_firstHeight`'ı `h1_next_um`'a göre güncelle ve ağı yeniden üret.
