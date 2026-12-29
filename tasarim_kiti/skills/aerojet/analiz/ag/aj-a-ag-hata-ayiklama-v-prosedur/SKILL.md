---
name: aj-a-ag-hata-ayiklama-v-prosedur
description: "Ağ hata ayıklama ve iyileştirme: Prosedür. Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-amac`, `aj-a-ag-hata-ayiklama-v-belirti-neden-ilk`, `aj-a-ag-hata-ayiklama-v-kontroller`, `aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad`, `aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala`, `aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka`.

1. `get_job(job_id)` / `get_mesh_result(job_id)` → karar ve başarısız aşama.
2. `tail_job_log(job_id, filter="errors")`, sonra `filter="stages"`; belirli etiket için `contains="[AUTO-BL]"`
   gibi düz metin arama. Sarmalayıcı: `ag_gunlugu(job_id, "errors")`.
3. Kalite sorunuysa `tani` bloğundan kötü hücrelerin türünü (katman / gecis / cekirdek) ve kutusunu al; kutuyu
   bölge tablosuna eşle. Gerekirse `check_mesh_quality(case_path, worst_n=10)`.
4. Kanıt yetmiyorsa debug raporu: `start_mesh_job(cfg_path, debug="full")` (tek koşu, otomatik ayar kapalı; ağ
   değişmez, koşu yavaşlar; onay al) → `diagnose_debug(job_id)` (bulgular + sıralı plan) →
   `read_debug_report(job_id, section="log", stage=..., grep=...)`.
5. Hipotezi tek cümleyle yaz ("jet deliği cidarında BL sütunları bükülüyor çünkü yüzey boyutu delik çapının
   üçte biri"). Tablodan hamleyi seç; anahtarı `cfg_key_reference(keys=[...])` ile doğrula. İlgili belge için
   `list_docs` / `read_doc` (ör. `kalite_metrikleri`, `bl_once_mimari`, `bl_sabit_h1_n`, `tani_ciktilari`).
6. `edit_cfg(cfg_path, set={...}, dry_run=true)` → farkı göster → uygula. Bir turda en çok 1-3 anahtar.
   `edit_cfg` `.bak` bırakır; yine de seviye cfg'sinin bir kopyası üzerinde çalış.
7. `diff_cfg(onceki, yeni)` → `surface_reusable` true ise `start_mesh_job(..., surface_reuse="auto")` ile
   yüzey ağını yeniden kullan (süre kısalır).
8. Yeniden üret (onayla) → `wait_job` döngüsü → `compare_runs(a=<önceki>, b=<yeni>)`: karar, hücre sayısı,
   kalite ve BL farkı. İyileşme yoksa değişikliği geri al, hipotezi değiştir.
9. Yalnız kalite ince ayarı gerekiyorsa (geometri/BL tanımı doğru): `tune_mesh(cfg_path, max_iterations=4)` ya da
   `start_mesh_job(auto_tune=true)`. Bu araçlar yalnız `maxVolumeRatio`, `volumeSizeScale`, `faceTetPolish`,
   `smoothTarget`, `smoothPerturb` dener; geometri, yama, periyodik ve katman tanımına dokunmaz. En iyi ayar
   `<ad>.ayarli.cfg` olarak yazılır.
10. Açık pencerede çalışılıyorsa (`polymesher-canli`): `ui_state` → `settings_set(...)` → `generate` →
    `job_wait` → `ui_screenshot`; geri almak için `settings_undo`.
11. Günlüğe yaz: belirti, kanıt satırı, hipotez, değişen anahtarlar (eski → yeni), sonuç (önce/sonra tablosu).

### Durma ölçütü
- Ağ `ag-kalite-kabul` tablosunda KABUL oldu, ya da
- 3 tur üst üste iyileşme yok → dur, kanıtlarla kullanıcıya bildir (çoğu zaman sorun CAD'dedir: mikro kenar,
  bıçak sırtı, periyodik düzlemin kestiği delik). CAD düzeltmesi MitCad skill'inin işidir.
