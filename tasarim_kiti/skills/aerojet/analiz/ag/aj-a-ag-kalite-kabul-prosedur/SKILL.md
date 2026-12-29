---
name: aj-a-ag-kalite-kabul-prosedur
description: "Ağ kalite kabul: Prosedür. Biten polyMesher ağını karar, non-ortogonallik, çarpıklık, ortogonal kalite, sınır tabakası kapsamı, periyodik uyum, checkMesh ve y+ ölçütlerine göre kabul / raporla / reddet olarak sınıflandırır ve kanıtıyla raporlar."
---

# Ağ kalite kabul — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-kalite-kabul-amac`, `aj-a-ag-kalite-kabul-kabul-tablosu`, `aj-a-ag-kalite-kabul-rapor-bicimi`, `aj-a-ag-kalite-kabul-kontroller`, `aj-a-ag-kalite-kabul-sik-yapilan-hatala`, `aj-a-ag-kalite-kabul-ornek-gercek-kosu`.

1. `get_mesh_result(job_id)` → `verdict`, `result_line`, `mesh.cells`, `quality` (`non_ortho_max`,
   `non_ortho_avg`, `skewness_max`, `oq_below`, `negative_volumes`, `limits`, `violations`), BL özeti,
   `warnings_tr`, `errors`. Sarmalayıcı `ag_sonucu(job_id)` aynı bilginin kısaltılmışını verir.
2. Sonuçta `tani` bloğu varsa kötü hücrelerin yerini oku: `tani.sayilar` (küme başına sayı) ve `tani.kumeler[]`
   (`kotuHucreler`, `nonOrthoHucreler`, `carpikHucreler`, `gecersizHucreler`, `dusukOQHucreler`,
   `nonOrthoYuzler`, ...; her biri `kutu` min/max, `tur_sayilari` katman/gecis/cekirdek, en kötü kayıtlar).
3. Ayrıntı gerekiyorsa `check_mesh_quality(case_path=...)`: tanı dosyası varsa hemen döner; histogram ve
   yüzdelikler için `source="compute"` (iş olarak koşar; `pending_job_id` → `wait_job` → `get_job_result`).
4. Çözücünün gözünden bak: `run_check_mesh(case_path=...)` (`-allGeometry -allTopology`). Vakaya
   `log.checkMesh` ve küme dosyaları yazar, ağı değiştirmez. `mesh_ok`, başarısız denetim sayısı, hata satırları.
5. Kötü hücre kutularını bölge tablosuyla eşleştir (hangi bölgede?). Koordinatlar `scale` uygulanmış birimdedir.
6. BL kapsamı: yama başına "N katmanın tamamını taşıyan duvar yüzü" oranı. Log satırı biçimi:
   `layers on <yama>: X wall faces, Y with all N layer cells, ...`.
7. Periyodik: logda `periodic A/B: ... conformal` satırı var mı (`tail_job_log(job_id, contains="periodic")`).
8. Çözüm varsa `check_yplus(case_path=...)` (bkz. `sinir-tabakasi-ve-yplus`).
9. Her ölçütü tabloya işle; en kötü sınıf genel karardır. Karar "raporla" ise kullanıcıya sor; "reddet" ise
   `ag-hata-ayiklama-ve-iyilestirme` skill'ine geç.
