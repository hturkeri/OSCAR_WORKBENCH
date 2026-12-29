---
name: aj-a-uctan-uca-yanma-zi-adimlar-ve-kapilar
description: "Uçtan uca yanma odası zinciri: Adımlar ve kapılar. Yanma odası için MitCad STEP dışa aktarımından polyMesher ağına, MiHAD Corrected çözüm hücresine ve ölçüme kadar uzanan çok araçlı Workbench iş akışını onay kapılarıyla yürütme."
---

# Uçtan uca yanma odası zinciri — Adımlar ve kapılar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-uctan-uca-yanma-zi-amac`, `aj-a-uctan-uca-yanma-zi-zincir`, `aj-a-uctan-uca-yanma-zi-sema-kurulumu-4-ad`, `aj-a-uctan-uca-yanma-zi-cozum-hucresi-ayar`, `aj-a-uctan-uca-yanma-zi-denetimler`, `aj-a-uctan-uca-yanma-zi-sik-hatalar`, `aj-a-uctan-uca-yanma-zi-ornek-ozet-akis`.

| # | Aşama | Araçlar | Kapı (geçmeden ilerleme) |
|---|---|---|---|
| 0 | Durum | `tur_durum()`, `server_info()`, `proje_ozeti()` | Koşan iş yok, disk yeterli |
| 1 | CAD | mitcad skill seti: aç, parametre değiştir (en çok 3 ölçü), ONAY: yeni adla kaydet, STEP yaz | Orijinalin üzerine yazılmadı; STEP var |
| 2 | Kural | CAD kural denetimi | 0 dönmeden ağa geçme |
| 3 | Ağ | mesher skill seti: hazırla → doğrula → ONAY: başlat → bekle → sonuç | non-ortho en yüksek ≤ 70 (70-80 raporla, 80 üstü ret), skewness ≤ 4 |
| 4 | Şema | `apply_operations(dry_run=true)` → ONAY → uygula (bkz. `apply-operations-atomik-kurulum`) | `validate_project(deep=true)` temiz |
| 5 | Kurulum | `hucre_ayarla` / `set_cell_settings`; `vaka("hazirla", tur, onceki)`, `vaka("kontrol", tur)` | `kontrol` 0 döndü |
| 6 | Kaydet | ONAY: `proje_kaydet()` / `save_project()` | `saved: true` |
| 7 | Koşu | `plan_update` → ONAY: `guncelle(hucre)` / `update(scope="cell", target=...)` → `guncelleme_durumu` döngüsü | `finished=true`, hücre `uptodate` |
| 8 | Ölçüm | `tur_bekle(tur, iterasyon)`, `tur_kayit(tur, iterasyon)`, `olc(kayit)` | Ölçüm kaydı yazıldı |
| 9 | Değerlendirme | CFD inceleme ve kök neden skill setleri | Karar öğrencinin |
