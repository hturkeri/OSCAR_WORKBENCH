---
name: aj-a-yakinsama-ve-guven-adimlar
description: "Yakınsama ve güvenilirlik: Adımlar. Süren bir CFD koşusunu izlerken ya da bir kaydın sayılarını yorumlamadan önce çözümün oturup oturmadığına, kütle ve yakıt dengesinin kapanıp kapanmadığına ve sonucun kullanılabilir olup olmadığına karar vermek için kullan."
---

# Yakınsama ve güvenilirlik — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-yakinsama-ve-guven-amac`, `aj-a-yakinsama-ve-guven-karar-olcutleri`, `aj-a-yakinsama-ve-guven-yaniltici-durumlar`, `aj-a-yakinsama-ve-guven-sik-hatalar`, `aj-a-yakinsama-ve-guven-ornek-ornek-sayila`.

### A. Koşu sürerken
1. `ui_state` ya da `describe_project` / `get_update_status`: koşu var mı, hangi iterasyonda.
2. `solver_log` (ya da `tail_cell_log`): kalıntıların eğilimi, sonsuz/nan var mı, gaz sıcaklığının en küçük/en büyük
   değeri, sprey ve ışınım satırları.
3. `job_wait` ile bekle; `finished=true` olana dek yinele. Kısa aralıklarla boşuna sorgulama.
4. Kullanıcının pencerede yaptığı değişiklikleri `ui_watch` ile gör; `ui_screenshot` ile kalıntı grafiğini göster.
5. Koşuyu durdurmak (`interrupt`, `cancel_update`) kullanıcı kararıdır. Sen yalnız önerirsin: "kalıntılar nan, durdurmayı
   öneririm; onaylıyor musunuz?"

### B. Kayıt ölçüldükten sonra (her zaman bu sırayla)
1. **h13:** `ozet(kayit, "h13")` → hücre sayısı, iterasyon, `basınç_oynaması_%`, `kütle_farkı_%`, `oturmuş`, duvar y+.
2. **Kütle:** giriş + yakıt − çıkış farkı küçük mü (h13).
3. **Yakıt (reaktifse):** `ozet(kayit, "h16")` → `çıkan/verilen`, `kapanıyor`; `ozet(kayit, "h09")` → `yakıt_kapanması`,
   `güvenilir`.
4. **Zamanla değişim:** aynı koşunun iki ardışık kaydı için `karsilastir(a, b)`. İlgilenilen büyüklükler (paylar, kayıp,
   T4, OTDF, alev merkezi) hâlâ değişiyorsa oturmamıştır.
5. **Periyodiklik:** `cfd_kesitler(kayit)` → `periyodik_fark`. İki periyodik yüzdeki alanlar aynı olmalı.
6. **İç tutarlılık:** h01 payları %100'e, h14 kaynak yüzdeleri %100'e kapanıyor mu; enerji açısından T4, verilen yakıt ve
   havayla uyumlu mu (1D tahminle karşılaştır, bkz. `1d-cfd-karsilastirma-kalibrasyon`).
7. **Kararı yaz** ve gerekçesini tek satırda ver. Sonraki skill'ler bu kararı başlıkta taşır.

### Araçlar
`ui_state`, `case_get`, `solver_log`, `job_wait`, `ui_watch`, `ui_screenshot`, `interrupt` (onay); `describe_project`,
`get_update_status`, `tail_cell_log`, `watch_cell`, `cancel_update` (onay); `kayitlar`, `ozet`, `karsilastir`,
`cfd_kesitler`, `olc`.
