---
name: aj-a-coarse-medium-fine-prosedur
description: "Coarse / medium / fine seviyeleri: Prosedür. Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, toplam hücre aralığı) tanımlar ve bir cfg'yi seviyeler arasında tutarlı ölçekler."
---

# Coarse / medium / fine seviyeleri — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-amac`, `aj-a-coarse-medium-fine-seviye-olcutleri`, `aj-a-coarse-medium-fine-olcekleme-kurali`, `aj-a-coarse-medium-fine-kontroller`, `aj-a-coarse-medium-fine-sik-yapilan-hatala`, `aj-a-coarse-medium-fine-ornek-r-1-3-medium`.

1. Referans (medium) cfg'yi oku: `read_cfg(cfg_path)`.
2. Seviye cfg'lerini betikle üret (çarpma işlemini ajan metin içinde yapmaz): `mesh_coarse.cfg`,
   `mesh_medium.cfg`, `mesh_fine.cfg`; her birinin `output openfoam <klasör>` satırı farklı olmalı.
   Yazma için `create_cfg` (yeni dosya) ya da kopya üzerinde `edit_cfg(set=..., append=...)`.
3. Her seviye için N tablosunu denetle: ölçü / boyut ≥ tablo değeri mi? Sağlamayan satırı yalnız o bölgede
   incelt (ör. en küçük delik sırası), bütün ağı değil.
4. `validate_cfg` (üçü de) → `diff_cfg(medium, coarse)` ve `diff_cfg(medium, fine)`: değişen anahtarlar yalnız
   boyut anahtarları ve `growthRate` olmalı.
5. Önce coarse'u üret (en hızlı; kurulum hatalarını yakalar), sonra medium, sonra fine. `max_jobs` genelde 1'dir:
   işleri sırayla başlat.
   `start_mesh_job(cfg_path, mode="volume", label="coarse")` → `wait_job` döngüsü (`finished=true` olana dek;
   her çağrı en çok ~50 s bekler) → `get_mesh_result(job_id)`.
6. `compare_runs(a=<coarse job>, b=<medium job>)` ve medium-fine: hücre sayısı oranı, kalite ve BL farkları.
7. Seviye özet tablosunu yaz (aşağıdaki biçim).

### Seviye özet tablosu (rapor biçimi)
| Seviye | cfg | hücre | min/max boyut | N_delik (en küçük sıra) | N_geçit | BL (N, r, h1) | non-ortho max | skewness max | tüm katmanlı % | karar | süre |
|---|---|---|---|---|---|---|---|---|---|---|---|
