# Optimizasyon izleme — sözleşme (çekirdek ↔ arayüz)

Amaç: optimizasyon (ve DOE) sürerken kullanıcı her an görsün: neyi en iyiliyor, neleri taradı, şu an hangi noktayı ve
zincirin hangi adımını çözüyor, en iyi nokta hangisi ve dosyaları nerede; bitince/durunca en iyi konfigürasyona tek
tıkla erişsin. Çekirdek (workbench/core) Qt'siz kalır; arayüz olaylarla ve diskteki kayıtlarla beslenir.

## 1. Olay: `project.emit("dx_progress", payload)`
İşçi iş parçacığından yayılır (arayüz Qt sinyaline köprüler). `payload["cell"]` = DX hücre uid'i, `payload["run_id"]`.

| phase | alanlar |
|---|---|
| `start` | method, objective `{pid,name,unit,goal}`, variables `{pid: {name,unit,lo,hi,x0}}`, constraints `[{pid,name,op,value}]`, max_evals, keep, started_at (epoch s), run_dir |
| `eval_start` | eval (1..), inputs `{pid: değer}`, dp_name, eval_dir, cached (bool: önbellekten, çözülmeyecek) |
| `stage` | eval, cell (zincir hücresi uid), cell_type (geometry/mesh/setup/solution/results), state (pending/running/uptodate/failed), message, log (varsa motorun günlük dosyası yolu; çözücü için `log.simpleFoam` vb.) |
| `eval_end` | eval, row (aşağıda), best (şu ana kadarki en iyi satır ya da None), elapsed_s, mean_eval_s, eta_s |
| `end` | status (`done`/`stopped`/`failed`/`budget`), best (satır), best_dp (DP adı), best_dir, report (rapor.html yolu), csv |

`row`: `{"eval","ok","feasible","score","objective","duration_s","dp_name","eval_dir","message", <pid>: değer ...}`
— girdiler, çıktılar ve türetilmiş parametrelerin hepsi pid anahtarıyla; `violations: {pid: miktar}`.

## 2. Disk kayıtları: `<dx hücre dizini>/run/`
- `status.json` — her olayda atomik güncellenir: son `start` bilgisi + `phase`, `eval`, `stage`, `current_log`, `best`,
  `evaluations`, `elapsed_s`, `eta_s`, `status` (`running`/`done`/`stopped`/`failed`), `updated_at`.
- `history.jsonl` — her `eval_end` satırı bir JSON satırı (yarıda kesilse de kalır).
- `history.csv` — ; ayraçlı, başlıkta parametre adı + birim; her değerlendirmede yeniden yazılır.
- `rapor.html` — bitişte (ve durdurulunca) tek dosya HTML: problem tanımı, en iyi nokta, geçmiş tablosu, yakınsama ve
  değişken–amaç grafikleri (satır içi SVG), dosya yolları.
- Arayüz kapansa ve yeniden açılsa bile izleme ekranı bu dosyalardan doldurulur.

## 3. Değerlendirme dosyaları ve en iyiye erişim
Hücre ayarı `keep`: `"best"` (varsayılan: yalnız en iyi değerlendirmenin dizini tutulur, eskisi en iyilik el
değiştirince silinir), `"all"`, `"none"`. Bitişte en iyi değerlendirme dizini `<dx hücre dizini>/en_iyi/` altına
kopyalanır (taşınabilir; proje-göreli) ve en iyi nokta DP tablosuna eklenir (`insert_best`).
`dx.best_paths(project, uid) -> dict` : `geometry_pcad`, `geometry_step`, `mesh_case`, `mesh_cfg`, `setup_case`,
`solution_case`, `solution_log`, `results_dir`, `dir` (yoksa anahtar yok).
`dx.apply_best(project, uid) -> str` : en iyi DP'yi geçerli tasarım yapar (DP0'a kopyalar, hücreleri güncelleme
gerekli işaretler), DP adını döndürür.

## 4. Sürdürme
Aynı problem imzası (değişkenler+sınırlar, amaç, kısıtlar, yöntem) ile yeniden Çalıştır → `history.jsonl`'deki
değerlendirmeler önbellekten okunur (`cached: true`), çözülmez; kalan bütçe yeni noktalara harcanır. "Sıfırdan başlat"
seçeneği eski `run/`'ı `run_<zaman>/` olarak arşivler.

## Notlar (çekirdek uygulaması — sözleşmeden sapmalar ve ekler)
- **`cell` alanı:** tüm olaylarda `cell` = DX hücre uid'i, **yalnız `stage`'de** tablo gereği zincir hücresinin uid'i.
  Yönlendirme için her olayda `dx_cell` (DX uid) ve `cid` (DX kalıcı cid) vardır; `stage` ayrıca `stage_cid` taşır.
- **Ek olay alanları:** `start`: `kind` (`optimization`/`doe`), `cached_available` (önbellekteki satır sayısı),
  `archived` (arşivlenen eski run_ dizini ya da None). `end`: `best_paths` (dict), `message` (optimizer hatası).
  `row`: ayrıca `cached` (bool) ve `files` (değerlendirmenin best_paths anahtarlı yolları). `apply_best` ek olarak
  `phase="applied"` (`best_dp`) yayar.
- **Yollar:** olaylarda ve `cell.outputs`'ta mutlak (kayıtta `@files/` olur); **disk kayıtlarında (status.json,
  history.jsonl) `@files/…` proje-göreli**. Mutlak hali için `dx.read_run(project, uid) -> {"status", "history",
  "run_dir"}`. Ek yardımcılar: `dx.run_dir(project, uid)`, `dx.best_dir(project, uid)`, `dx.problem_signature(problem)`.
- **status.json ek alanları:** `signature`, `current` (son eval_start: eval/inputs/dp_name/eval_dir/cached), `stage`
  (son stage: cell/cell_type/state/message/log), `mean_eval_s`, `best_paths`, `best_dir`, `report`, `csv`.
  `status` değerleri: `running`/`done`/`stopped`/`failed`/`budget`.
- **Günlük yolu (`stage.log`):** `running`'de tahmin: motorda `log_path(ctx)` varsa o; çözüm hücresinde OSCAR için
  `<workdir>/case/log.<çözücü>`, sahte motorda `<workdir>/log.<çözücü>` (çözücü = üst Kurulum `outputs["solver"]`).
  Dosya henüz olmayabilir. `uptodate`/`failed`'de motorun `outputs["log"]`'u. Diğer hücrelerde genelde None.
- **Aşamalar:** her değerlendirmenin başında zincirin tüm hücreleri için `pending`; sonra `running` → `uptodate`/`failed`.
  Üst hücre başarısızsa alt hücre `failed` ("Üst hücre güncel değil").
- **Updater API:** `evaluate(values, name, cancel, keep_files, on_stage=None)`, `run_design_point(dp, cancel,
  keep_files, on_stage=None)`; `on_stage(info)` → `{cid, cell, cell_type, state, message, log, outputs, workdir}`.
- **DP adları:** `opt<N>` (dizin `dp_opt<N>`); çakışmada `opt<N>_<k>`.
- **keep=best:** en iyi olmayan/başarısız değerlendirmenin dizini hemen silinir, satırın `eval_dir`'i "" olur; en iyi el
  değiştirince eskisi silinir. Bitişte (durdurmada da) `en_iyi/` kopyalanır; özgün `dp_opt<N>` en iyi dizini de kalır.
  `keep=none` → `en_iyi/` yok, `best_paths` yalnız var olanları döndürür. Geçersiz `keep` → hücre ATTENTION.
- **Durdurma:** yarıda kesilen değerlendirme için `eval_end` (row.message="İptal edildi") yayılır ama history.jsonl'e ve
  geçmişe **yazılmaz** (sürdürmede yeniden çözülür). Durdurulunca da en iyi nokta DP tablosuna eklenir (önceden eklenmiyordu).
- **Sürdürme:** imza = değişkenler+sınırlar, amaç pid + **goal**, kısıtlar, yöntem (DP0'daki diğer sabit girişler
  imzada **yok** — değiştiyse "Sıfırdan başlat" gerekir). Önbellekten gelen satırlar `max_evals` bütçesine sayılır
  (belirlenimci yöntemde kesilen çalıştırma kaldığı yerden sürer; bitmiş çalıştırma tekrar edilirse hiç çözüm yapılmaz).
  İmza farklıysa eski `run/` de otomatik `run_<zaman>/` olarak arşivlenir. `restart: true` tek seferliktir (çekirdek
  tüketince ayardan siler).
- **DOE:** aynı olay/kayıt düzeni (objective=None, score=None, best=None; `keep` = `settings.keep_dp_files`'a göre
  `all`/`none`); sürdürme yok, her çalıştırmada `run/` sıfırlanır.
- **CSV:** `;` ayraç, `.` ondalık, UTF-8 BOM (Excel); sütunlar `eval;ok;feasible;score;objective;duration_s;cached;dp_name;
  <pid ad [birim]>…;violations;message;eval_dir`.
- **JSON:** numpy skalerleri float/int/bool'a, NaN/inf → null (ör. ölçülemeyen kısıt ihlali).
