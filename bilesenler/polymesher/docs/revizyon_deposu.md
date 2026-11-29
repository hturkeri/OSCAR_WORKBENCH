# Revizyon deposu (`pmgui/revisions.py`)

Dosya tabanlı, çökmeye dayanıklı durum yönetimi. Saf Python standart kütüphanesi (numpy isteğe bağlı), Qt yok,
worker thread'lerden kullanılabilir, Windows 10/11 NTFS ve Linux. Sembolik bağ kullanılmaz.

Karşıladığı gereksinimler (SARTNAME 2, 5, 6, 7): başarısız iş eski geçerli mesh'i korur; iptal yarım mesh bırakmaz;
başarılı çıktı ATOMİK olarak aktif sürüm olur; her çıktı kaynak parmak izi + parametre + araç sürümüne bağlıdır;
iyileştirme YENİ revizyon üretir ve eski rapor/önbelleği geçersiz kılar; Undo bit düzeyinde geri getirir (kabul g);
ekran görüntüsü/rapor doğru revizyonu gösterir (kabul h); parametre değişimi bağımlı çıktıları bayatlatır (kabul e);
geçersiz sonuç commit edilmez (kabul f); undo/geri yükleme sınırı kullanıcıya görünür (`undo_depth`).

## 1. Dizin yapısı

```
<çalışma dizini>/
  geometry.step  cad.vtk  ...            <- LEGACY konumlar (GUI, backend, kullanıcının solver'ları bunları okur)
  surface.vtk
  foamCase/constant/polyMesh/{points,faces,owner,neighbour,boundary}
  mesh.msh
  .pm/                                   <- depo (Windows'ta gizli)
    index.json        aktif revizyon (tür başına), geçmiş/undo yığını, saklama politikası, sayaç
    journal.json      yalnız bir aktivasyon sürerken vardır (commit noktası, bkz. 4)
    events.jsonl      yalnızca-ekleme denetim kaydı (commit, abort, undo, restore, prune, recover, ...)
    lock              süreçler arası kilit
    staging/<txn>/    çalışan işin ÖZEL çıktı dizini (owner.json = pid)
    revisions/<tür>/<rev_id>/
        manifest.json  log.txt
        files/<artefakt yolları>         <- DEĞİŞMEZ, salt-okunur
        attachments/<ad>, <ad>.meta.json <- rapor/önbellek (revizyona ve parmak izine bağlı)
    quarantine/<rev_id>/...  üzerine yazılmak üzere olan, depoya ait olmayan dosyaların kopyası (hard link)
```

Türler: `geometry`, `surface`, `volume` (genişletilebilir: ad `^[a-z][a-z0-9_]{0,23}$`).
`rev_id` = `<tür harfi><küresel sayaç 4 hane>-<8 hex>`, ör. `v0003-1a2b3c4d`.

Artefakt adları (hazırlık dizininde ve `files/` altında): `foam/constant/polyMesh/*`, `mesh.msh`, `surface.vtk`;
geometri için `geometry.step`, `geometry_scdoc.json`, `cad.vtk`, `face_identities.txt`, `boi_<n>.step/.vtk`
(adı legacy yolla aynıdır). Her artefaktın legacy hedefi manifestte `legacy` alanındadır
(`output openfoam X` satırından `X/constant/polyMesh/...`, `output fluent F` satırından `F`).

## 2. Aktif dosyalar legacy konumlara nasıl yerleşir: HARD LINK (kopya yedek)

Seçim: depodaki değişmez dosya ile legacy dosya aynı inode'un iki adıdır (`os.link`; NTFS destekler).
Bağlama başarısız olursa (başka birim, FAT/exFAT, bazı ağ paylaşımları, EPERM) o dosya için KOPYA yapılır
(`link_mode="copy"` ile hep kopya da seçilebilir). Gerekçe: 400 MB'lık polyMesh ve 200 MB'lık .msh için aktif sürüm
ek disk ve zaman istemez; Undo/Restore dosya adlarını değiştirmekten ibarettir. Backend çıktısı hazırlık dizininde
üretildiği için commit sırasında veri taşınmaz: `rename` ile depoya girer, legacy ad bu dosyaya bağlanır.

Ölçüm (bu makine, sıcak sayfa önbelleği, `swirler.cfg`: 129 832 hücre, polyMesh 52,9 MB + mesh.msh 48,0 MB = 100,9 MB;
2 çekirdek paylaşımlı; `fsync` açık):

| işlem | hard link | kopya modu |
|---|---|---|
| backend (swirler) | 15,4 s | - |
| commit (kontrol + sha256 + parmak izi + yayın + aktivasyon) | 0,36 s | 0,63 s |
| undo / redo (sha256 doğrulamalı) | 0,09 / 0,11 s | 0,30 / 0,33 s |
| derin doğrulama (aktif revizyon, `verify`) | 0,24 s | |
| devralma (adoption) 100,9 MB, dosya yeniden yazılmaz | 0,52 s | |
| diskte 1 revizyon (aktif) | 100,9 MB (ek yok) | 201,8 MB |
| diskte 2 revizyon (aktif + geçmiş) | 202,0 MB (2,0x) | 303,0 MB (3,0x) |

500 MB için tahmin (doğrusal ölçekleme, x4,96): commit ~1,8 s (link) / ~3,1 s (kopya); undo ~0,45 s / ~1,5 s;
her saklanan geçmiş revizyon +500 MB, aktif mesh için ek disk 0 (link) veya +500 MB (kopya). Gerçek Windows'ta
virüs tarayıcı ve soğuk disk nedeniyle bu değerler birkaç kat artabilir (doğrulanamadı).

### Hard link tuzağı: yerinde değiştirme

Legacy dosyayı YERİNDE yeniden yazan bir araç (OpenFOAM `renumberMesh -overwrite`, doğrudan backend çalıştırma),
inode ortak olduğu için depodaki revizyonu sessizce bozardı. Önlemler:

1. Depodaki artefaktlar salt-okunur yapılır (inode ortak olduğundan legacy ad da salt-okunur): yerinde yazma
   `PermissionError` ile engellenir. (Linux'ta root bu biti yok sayar; testte `IS_ROOT` dalı ayrıdır.)
2. Her erişimde ucuz denetim: `legacy_status(kind)` / `modified_externally(kind)` yalnız `stat` bakar
   (boyut + mtime_ns); fark varsa sha256 karar verir. Durumlar: `ok`, `missing`, `modified` (araç dosyayı
   yeni dosya olarak değiştirdi), `damaged-store (modified in place through the hard link)` (depo dosyası bozuldu).
   `is_stale` ve `verify` bunu raporlar; bozulmuş revizyona `restore` `DamagedRevision` ile reddedilir,
   önceki sağlam revizyona `undo` çalışır.
3. Yerinde yazması gereken araç için `detach(kind)`: legacy dosyalar yazılabilir özel kopyalara çevrilir; ardından
   düzenleme `adopt_external(kind)` ile YENİ revizyon olarak saklanır (değişmeyen dosyalar önceki revizyonla link
   paylaşır) ya da `restore(aktif)` ile geri alınır.
4. Depoya ait olmayan/değiştirilmiş bir legacy dosya üzerine yazılmadan önce `.pm/quarantine/<rev>/` altına
   hard link ile korunur (olay: `quarantine`).

Not: polyMesh dizinindeki depoya ait olmayan dosyalar (ör. `cellZones`) elle yönetilir; `verify` bunları "eski
olabilir" uyarısıyla listeler, silmez.

## 3. Yaşam döngüsü

```
  begin(kind, params, sources)              GUI: iş başlar
        |  .pm/staging/<txn>/ (özel, owner.json)
        v
  [backend / iyileştirici staging'e yazar]  legacy dosyalara DOKUNULMAZ
        |
   +----+-----------------------+----------------------+
   | iptal / hata                | tamamlandı           |
   v                             v                      
 abort(reason)               commit(validity, log, ...)
 staging silinir             1 tamamlık denetimi: beklenen dosyalar, FoamFile başlığı, sayılar (owner notu),
 aktif revizyon aynen            boundary, dosya sonu, .msh dengeli parantez, VTK satır sayısı, son RESULT satırı
                             2 geçerlilik hükmü (backend RESULT + çağıranın validity'si)
                             3 sha256 (+fsync) ve mesh parmak izi, manifest
                             4 staging -> revisions/<tür>/.new-<txn>/files   (tek rename)
                                manifest.json yazılır -> rename ile revisions/<tür>/<rev_id>   [yayın: eksiksiz ya da yok]
                             5 aktivasyon: journal.json (atomik)  <== COMMIT NOKTASI
                                legacy dosyalar: <ad>.pmnew'e link -> os.replace (dosya başına atomik)
                                index.json (atomik)  ->  journal silinir  ->  event
                             geçersiz ise: status "invalid", AKTİF OLMAZ, incelenmek üzere saklanır
```

Eksik/yarım çıktı -> `IncompleteOutput` (staging temizlenir, aktif revizyon dokunulmaz). Geçersiz hüküm ->
`status="invalid"` olarak saklanır (veya `on_invalid="refuse"` ile `InvalidRevision`). Aktivasyonda legacy dosya
kilitliyse (`ActivationError`) eski küme geri kurulur, yeni revizyon aktif olmadan saklı kalır
(`ActivationError.rev_id`; program kapanınca `restore(rev_id)`).

## 4. Çökme tutarlılığı argümanı

Değişmezler:

* **I1** Yayınlanmış bir revizyon dizini eksiksiz ve değişmezdir: `.new-<txn>` altında hazırlanır, manifest yazılır,
  tek `rename` ile görünür olur. İndekste olmayan dizin = yetim (silinir).
* **I2** Legacy dosyalar ile indeks arasındaki geçiş tek bir `journal.json` ile yönlendirilir. Journal'ın atomik
  yazılması (`yeni yaz + fsync + os.replace`) COMMIT NOKTASIDIR; journal hedef revizyonu, önceki revizyonu ve
  uygulanacak indeks değişikliğini (aktif, undo yığını, sayaç) içerir.
* **I3** Aktivasyonun her adımı idempotenttir: dosya `<ad>.pmnew`'e link/kopya edilip `os.replace` ile yerine konur;
  zaten aynı inode ise atlanır; önceki revizyonda olup hedefte olmayan yönetilen dosyalar silinir (silinmiş olsa da sorun yok).

Çökme noktası -> `recover()` sonucu:

| çökme anı | durum | recover |
|---|---|---|
| journal'dan önce (staging, `.new-*`, yayın, manifest) | legacy ve indeks eski haldedir | staging/`.new-*`/yetim dizin silinir -> ESKİ aktif revizyon (iş kaybı: yalnızca yayınlanmamış çıktı) |
| journal'dan sonra, indeksten önce (legacy kısmen yeni: karışık) | journal var | hedef revizyonu tam yerleştirir (ileri sarma), indeks uygulanır, journal silinir -> YENİ revizyon |
| indeks yazıldı, journal silinmedi | tutarlı | idempotent yeniden uygulama |
| journal silindi | tamam | - |

Sonuç: her çökme noktasından sonra legacy dosyalar TAM OLARAK bir geçerli revizyona eşittir (eski ya da yeni),
`verify(deep=True)` temizdir, `recover()` ikinci çağrıda iş bulmaz. Bu, `tests/test_revisions.py`'de her dosya
sistemi işleminden sonra (commit: 35 işlem, undo: 18 işlem) `SimulatedCrash` enjekte edilerek ve ardından
yeni bir `RevisionStore` ile `recover()` çalıştırılarak denenir (hem commit hem restore/undo; legacy adı değişen
senaryo dahil). Test kancası `BaseException` fırlattığı için `except Exception` temizliği çalışmaz (gerçek çökme gibi).

Varsayımlar: `os.replace` aynı birimde atomiktir (POSIX `rename`, NTFS `MoveFileEx(REPLACE_EXISTING)`); dosya
içeriği `fsync`/`FlushFileBuffers` ile (sha256 geçişinde) yazılır; POSIX'te dizinler de `fsync`'lenir.
Elden yönetilen işlem (ör. kilitli dosya): `ActivationError` sonrası geri alma `journal`'ı "eski revizyona" çevirir;
geri alma da başarısız olursa journal kalır ve bir sonraki `recover()` tamamlar.

Başlangıçta `recover()` şunları yapar: journal'ı ileri/geri sarar; ölü staging (pid canlı değil veya bu süreçte canlı
txn değil), `.new-*`, yetim revizyon dizinleri, `*.tmp`, `*.pmnew` kalıntılarını siler; depo dosyalarının salt-okunur
bitini yeniler; eksik aktif legacy dosyaları yeniden bağlar (değiştirilmiş olanları yalnızca raporlar);
indeks kayıpsa manifestlerden yeniden kurar.

## 5. Manifest

`rev_id, kind, created (UTC ISO), label, status (valid | adopted | invalid), invalid_reasons, warnings,
tool {gui, backend_sha256, backend, store_schema, python, platform}, params {cfg: işin TAM cfg metni (mantıksal, legacy
yollarla), state_slice: bağımlılık haritasına göre ilgili durum dilimi (düz, noktalı anahtarlar), extra},
parents {geometry, surface: {rev, fingerprint}; previous: {rev, fingerprint, operation}}, sources, operation,
artifacts [{path, legacy, size, sha256, mtime_ns}], fingerprint, mesh_fingerprint, summary (hücre/yüz/nokta,
çarpıklık, non-ortogonalite, negatif hacim, patch adları ... backend günlüğünden), result (RESULT satırı),
exit_code, duration_s, bytes, unchanged_from_previous`.

Parmak izleri:

* hacim: `mesh_fingerprint(polymesh_dir)` = `points, faces, owner, neighbour, boundary` dosyalarının bayt içeriğinin
  BU SIRAYLA birleştirilmesinin sha256 hex özeti (akışla okunur). Kalite modülü aynı tanımı kullanır:
  `from pmgui.revisions import mesh_fingerprint`.
* yüzey: `surface.vtk` sha256.
* geometri: yalnız `geometry.step` varsa onun sha256'sı; BOI `.step` dosyaları da varsa `"<yol> <sha>\n"` satırlarının
  sha256'sı (tesselasyon/scdoc yan dosyaları türetilmiştir, parmak izine girmez).
* diğer türler: `"<yol> <sha> <boyut>\n"` satırlarının sha256'sı.

`unchanged_from_previous` (iyileştirme çıktısı bayt bayt aynı) GUI'nin "iyileştirildi" demesini engellemek içindir.

## 6. API özeti

```python
from pmgui.revisions import RevisionStore, mesh_fingerprint, IncompleteOutput, InvalidRevision, ActivationError, \
    StoreBusyError, NothingToUndo, DamagedRevision

store = RevisionStore.open(workdir, gui_version=APP_VERSION, backend=backend_exe)   # init + recover() + adopt_legacy()

txn = store.begin(kind, params={"cfg": cfg_text, "state": gui_state}, sources=None, legacy_map=None,
                  label="", operation=None, parent=None)
txn.rewrite_cfg(text) / txn.write_cfg(text) -> '.pm/staging/<id>/job.cfg'   # çıktı satırlarını staging'e yönlendirir
txn.path(name) / txn.rel(name) / txn.stage_file(src, name)
rev = txn.commit(validity=None, log=None, exit_code=None, summary=None, label=None, duration=None,
                 activate=True, on_invalid="keep", require_result=None)
txn.abort(reason)                                   # iptal/hata; idempotent; `with store.begin(...) as txn:` da olur

store.active(kind), store.history(kind=None), store.get(rev_id)       # kilitsiz okuma (GUI thread'inde güvenli)
store.is_stale(kind, state, current_sources=None, current_cfg=None) -> (bool, [neden, ...])
store.staleness(state) -> {tür: (bool, nedenler)}
store.restore(rev_id) / undo(kind) / redo(kind)     # sha256 ile doğrulanmış, olay olarak kaydedilir
store.undo_depth(kind) -> {undo, redo, retained, limit, max_bytes, bytes, text, text_tr}   # kullanıcıya göster
store.attach(rev_id, name, data) / get_attachment(rev_id, name) / lookup(fingerprint, name) / lookup_active(kind, name)
store.active_label(kind, state)  # ekran görüntüsü/rapor başlığı: "volume v0003-1a2b3c4d [9432e2e5] 2026-... valid STALE: layers.n: 4 -> 6"
store.prune(policy=None, force=False, dry_run=False) / set_policy(keep_last, max_bytes) / policy()
store.export(rev_id, dest) / verify(deep=True, scope="active"|"all") / recover()
store.legacy_status(kind) / modified_externally(kind) / detach(kind) / adopt_external(kind) / adopt_legacy()
Revision: .id .kind .status .fingerprint .created .params .parents .summary .artifacts .tag .polymesh_dir .manifest .is_active
```

`commit(...)` parametreleri: `validity` = `None | bool | str(neden) | (ok, neden) | {"valid": bool, "reason": str,
"details": {}}`; `log` = backend'in TAM stdout'u (surface/volume için zorunlu: son boş olmayan satır `RESULT:` olmalı,
aksi halde çıktı "yarım" sayılıp reddedilir; `require_result=False` ile iyileştirme gibi backend'siz işlerde kapatılır);
`exit_code` RESULT ile çelişirse reddedilir. Backend hükümleri: `mesh valid, all quality limits met` -> valid;
`mesh valid, some cells exceed ...` -> valid + uyarı; `MESH INVALID ...` -> invalid; tanınmayan satır -> invalid.

### GUI'nin çağırma sırası

Cfg satırları (`write_cfg` bugün `workdir/mesh.cfg` yazıyor; aynı METNİ döndüren bir yardımcıya ayrılmalı, kullanıcı
görsün diye mantıksal cfg ayrıca `mesh.cfg`/`surface.cfg` olarak yazılabilir):

```
output openfoam foamCase     ->  output openfoam .pm/staging/<id>/foam      (polyMesh: foam/constant/polyMesh)
output fluent mesh.msh       ->  output fluent   .pm/staging/<id>/mesh.msh
surfaceOnly surface.vtk      ->  surfaceOnly     .pm/staging/<id>/surface.vtk
```
Backend'in çalışma dizini çalışma dizinidir (QProcess `setWorkingDirectory`), cfg'deki yollar ona görelidir; staging
yolu boşluksuz, ASCII'dir (backend yolları boşluğa göre ayırır). Kullanıcının `foamCase` adı backend'e hiç gitmediği
için boşluklu/Türkçe vaka adları artık sorun olmaz. `geometry geometry.step` ve `boiBody file ...` girdi yolları
değişmez (aktif revizyonun legacy bağı).

```python
# --- proje açılışı / çalışma dizini değişimi
self.rev = RevisionStore.open(self.workdir(), gui_version=APP_VERSION, backend=self.backend)   # recover + legacy devralma

# --- Generate the Volume Mesh
def generate_volume(self):
    ...                                           # mevcut doğrulamalar
    cfg = self.cfg_text(surface_only=False)       # write_cfg'nin metni (dosyaya yazmadan)
    self._txn = self.rev.begin("volume", {"cfg": cfg, "state": self.state})
    rel = self._txn.write_cfg(cfg)                # staging'e yönlendirilmiş cfg
    self.run_backend([rel], self._volume_done, "Generate the Volume Mesh")

# --- iş bitti (ok = exit 0 and RESULT; gerçek çıkış kodunu _proc_finished kaydetmeli: self._exit_code)
def _volume_done(self, ok, out):
    txn, self._txn = self._txn, None
    try:
        rev = txn.commit(log=out, exit_code=self._exit_code, on_invalid="keep")
    except IncompleteOutput as e:                 # yarım/eksik çıktı: eski mesh olduğu gibi duruyor
        return self._error("The mesh was not written completely; the previous mesh is kept.\n" + str(e))
    except ActivationError as e:                  # legacy dosya kilitli (ParaView?): yeni mesh saklı, eski aktif
        return self._error(f"{e}\nClose the program using the mesh files, then Edit > Restore {e.rev_id}.")
    except StoreBusyError as e:
        return self._error(str(e))
    if rev.status == "invalid":                   # saklandı ama AKTİF DEĞİL: incelemek için depo yolundan oku
        self.mesh = PolyMeshData(rev.polymesh_dir, scale)      # salt-okunur
        self._mark(T_VOLUME, "stale"); return self._error("Mesh stored for inspection only: " + "; ".join(rev.manifest["invalid_reasons"]))
    self.mesh = PolyMeshData(os.path.join(self.workdir(), foamCase, "constant", "polyMesh"), scale)  # legacy = aktif revizyon
    self.rev.attach(rev.id, "quality.txt", self.lbl_quality.text())     # rapor bu revizyona bağlı
    self._refresh_revision_ui()

# --- İptal (kullanıcı) ve hata
def cancel_job(self):
    if self.proc: self.proc.kill(); self.proc.waitForFinished(5000)     # _proc_finished -> ok=False
def _proc_finished(...):                          # ok == False ise (iptal, çökme, RESULT yok) _volume_done yerine:
    if self._txn: self._txn.abort("cancelled" if self._cancelled else "failed"); self._txn = None
    # eski mesh/legacy dosyalar hiç değişmedi; hata özetini göster

# --- Undo / Redo / Restore
def undo_volume(self):
    try: rev = self.rev.undo("volume")
    except NothingToUndo as e: return self._error(str(e))
    self.mesh = PolyMeshData(<legacy polyMesh yolu>, scale)
    self._refresh_revision_ui()

def _refresh_revision_ui(self):                   # parametre widget'ı değişince de çağır
    for kind, task in (("geometry", T_IMPORT), ("surface", T_SURFACE), ("volume", T_VOLUME)):
        stale, why = self.rev.is_stale(kind, self.state)       # viewer/threads değişimi bayatlatmaz
        self._mark(task, "stale" if stale else "done"); tooltip = "\n".join(why)
    self.lbl_undo.setText(self.rev.undo_depth("volume")["text"])                  # undo/geri yükleme sınırı
    self.viewer_title = self.rev.active_label("volume", self.state)               # ekran görüntüsü + rapor başlığı

# --- kalite/rapor modülü (doğru mesh'e bağlı)
cached = self.rev.lookup(self.rev.active("volume").fingerprint, "quality.json")  # başka mesh'in raporu asla dönmez

# --- mesh iyileştirme (yeni revizyon; kabul f)
txn = self.rev.begin("volume", {"cfg": prev_cfg, "state": self.state}, legacy_map={"foam": foamCase, "mesh.msh": fluentFile},
                     operation={"name": "auto node move", "params": {...}})     # parents.previous = aktif revizyon
improver.write(txn.path("foam/constant/polyMesh"))                               # staging'e yaz, legacy'ye değil
rev = txn.commit({"valid": ok_no_invalid_cells and protections_kept, "reason": "..."}, require_result=False)
if rev.manifest["unchanged_from_previous"]: ...     # "iyileştirildi" deme
```

Geometri içe aktarma da bir işlemdir: `begin("geometry", ...)`, `txn.stage_file(kaynak, "geometry.step")`, tesselasyon
`--tessellate <txn.rel("geometry.step")> <txn.rel("cad.vtk")> [<txn.rel("face_identities.txt")>]`, `commit(log=out,
require_result=True)`. `import_geometry` `workdir/geometry.step` dosyasına DOĞRUDAN yazmamalıdır (depo dosyası
salt-okunur ve revizyonla paylaşımlıdır).

## 7. Bayatlık (staleness) bağımlılık tablosu — `rev_deps.STATE_RULES`

Anahtarlar `default_state()` anahtarlarıdır (düz, noktalı). İlk eşleşen kural kazanır; eşleşmeyen anahtar
"sınıflandırılmamış" sayılır ve HER ŞEYİ bayatlatır (güvenli taraf; testte `default_state()`'in tüm anahtarlarının
sınıflı olduğu denetlenir).

| anahtar | geometry | surface | volume |
|---|---|---|---|
| `geometry`, `unit` | x | x | x |
| `zones`, `periodics`, `local` | | x | x |
| `sizing.*` (minSize, maxSize, growth, curvAngle, faceSizing, faceSizeRatio) | | x | x |
| `layers.*` (enabled, method, n, growth, transition, firstHeight, thickness, zones) | | | x |
| `volume.*` (maxNonOrtho, maxSkew, featureAngle, foamCase, fluent, fluentFile, faceTetPolish, renumber, maxCellSize, tetAlgorithm) | | | x |
| `volume.threads`, `volume.tetThreads` | | | |
| `workdir`; `viewer*`, `view*`, `display*`, `camera*`, `clip*`, `selection*`, `hidden*`, `ui*`, `colors*`, `window*`, `recent*` | | | |

Notlar: `tetThreads`'in sonucu değiştirmediği varsayılır (HXT paralelde belirleyici olmayabilir; öyleyse tabloya taşıyın).
`foamCase`/`fluent`/`fluentFile` değişimi hacmi bayat yapar (çıktı yeri/dosya kümesi değişti).
Ek olarak: kaynak parmak izi (`LINEAGE`: surface ve volume için geometri parmak izi; yüzey revizyonu yalnızca köken
olarak kaydedilir, çünkü hacim koşusu `surface.vtk` okumaz) ve legacy çıktı dosyalarının değiştirilmiş/eksik olması da
`is_stale` nedenidir. Nedenler değişen parametreyi adıyla söyler: `layers.thickness: "local" -> "face"`.
Durumu kayıtlı olmayan (devralınmış) revizyonlar için `current_cfg=` ile cfg anahtar sözcüğü karşılaştırması
(`CFG_RULES`) kullanılır.

## 8. Saklama politikası

`set_policy(keep_last=N | {tür: N, "*": N}, max_bytes=B)` (varsayılan: tür başına son 5, bayt sınırı yok); her başarılı
aktivasyondan sonra otomatik uygulanır, `prune()` ile elle de çağrılır (`dry_run`). Kurallar: AKTİF revizyon asla
silinmez (`force` ile bile); aktif bir revizyonun DOĞRUDAN ebeveyni (geometri, yüzey, önceki hacim revizyonu) `force`
olmadıkça silinmez; önce indeks güncellenir sonra dizin silinir (çökmeye dayanıklı); undo yığını budanır.
`undo_depth(kind)` kullanıcıya "Undo: 3 adım, redo: 1; son 5 sürümden eskileri silinir" gibi sınırı gösterir.
`quarantine` yalnızca `prune(purge_quarantine=True)` ile temizlenir.

## 9. Devralma (migration)

`RevisionStore.open` `.pm` olmayan bir çalışma dizininde legacy çıktıları (`geometry.step` + yan dosyalar,
`surface.vtk`, `mesh.cfg` içindeki `output openfoam X` -> `X/constant/polyMesh/*`, `output fluent F`; cfg yoksa en yeni
`*/constant/polyMesh` ve `mesh.msh`) 1. revizyon olarak `status="adopted"` ile devralır: büyük dosyalar yeniden
yazılmaz (hard link + salt-okunur; yalnızca sha256 için bir kez okunur). Parametreler eşleşen cfg'den alınır
(`surface.cfg`, `mesh.cfg`; durum dilimi bilinmediği için bayatlık cfg karşılaştırmasıyla). Yapısal denetimi geçemeyen
(yarım) çıktı `invalid` olarak saklanır, aktif olmaz.

## 10. Windows ayrıntıları

* `os.replace`/`rename`/`remove`: başka işlem dosyayı tutuyorsa (ParaView, OpenFOAM, Explorer önizleme, virüs tarayıcı)
  `PermissionError`/WinError 5,32,33 -> `RETRIES` (6) x `RETRY_DELAY` (0,25 s) yeniden denenir, sonra açık Türkçe/İngilizce
  mesajlı `StoreBusyError` (hangi dosya). `ActivationError`/geri alma için bkz. 3-4.
* Salt-okunur hedefin üzerine `os.replace`: öznitelik temizlenip yeniden denenir; `recover()` bitleri yeniler.
* Uzun yollar: >240 karakterde `\\?\` öneki (`lp`). Revizyon yolları kısa tutulur (`.pm/revisions/volume/v0001-xxxxxxxx/files/...`).
* Büyük/küçük harf duyarsızlığı: iki artefaktın legacy adı yalnızca harf farkıyla ayrışıyorsa commit reddedilir.
* Sembolik bağ yok; `os.link` NTFS'te çalışır, başarısızsa kopya.
* Süreçler arası kilit: `msvcrt.locking` (Windows) / `fcntl.flock`; iş sırasında yalnızca yayın+aktivasyon kilitlidir, sha256 ve
  denetimler kilit DIŞINDA yapılır; okuma (`active`, `history`, `is_stale`) kilitsizdir (indeks atomik değişir).

## 11. Komut satırı

```
python -m pmgui.revisions <çalışma_dizini> list | show <rev> | restore <rev> | undo <tür> | redo <tür> |
                          verify [--all] [--quick] | recover [--force] | prune --keep N [--max-gb G] [--force] [--dry-run] |
                          export <rev> <hedef>
```

## 12. Sınırlamalar ve doğrulanamayanlar

* Gerçek Windows dosya kilitleme ve NTFS hard link davranışı burada doğrulanamadı (Linux'ta `os.replace`/`os.link`
  monkeypatch ile taklit edildi). Salt-okunur özniteliğin hard link'lerde paylaşılması NTFS davranışına dayanır.
* Aktivasyon sırasında (milisaniyeler, hard link ile) legacy polyMesh dosyaları dosya dosya değişir: o anda okuyan
  harici bir program eski/yeni karışımı görebilir. GUI aktivasyon sırasında kendi okumalarını yapmaz; harici
  programlar için çökme halinde `recover()` bütünlüğü sağlar, canlı okuyucuya karşı koruma yoktur.
* Journal'dan önceki çökmede yayınlanmamış iş çıktısı kaybolur (yalnız mikrosaniyelik pencere; iş yeniden çalıştırılır).
* Çalışma dizinini zip/robocopy ile kopyalamak hard link'li dosyaları iki kez saklar ve bağları koparır; paylaşım için
  `export` kullanın. Başka birime taşınan dizinde bağlar kopyaya dönüşür (işlevsel olarak sorunsuz, disk 2x).
* `.msh` ile polyMesh'in aynı mesh olduğu yalnızca sayılarla (hücre) denetlenir.
* Yapısal denetim ASCII OpenFOAM içindir; ikili (`binary`) dosyalarda yalnızca başlık/boyut denetlenir.
  `faces` içindeki nokta indeksleri derin denetimde bile taranmaz (owner/neighbour taranır: etiket aralığı, üst üçgen sıra).
* `unit`/`geometry` yolunun değişmesi içerik aynı olsa da bayatlatır (içerik değil yol karşılaştırılır).
* Ağ paylaşımlarında `flock` güvenilir değildir; depo tek kullanıcılı yerel çalışma dizini içindir.
* 500 MB değerleri ölçekleme tahminidir.
* Aktif revizyon ayrı bir `foamCase` adına geçerse önceki vaka klasörünün yönetilen dosyaları kaldırılır
  (revizyonda durur; `undo` geri getirir). Kullanıcının kendi eklediği dosyalar silinmez.
* Varsayılan saklama 5 revizyon/tür: 500 MB'lık hacim için ~2,5 GB; GUI sınırı gösterir ve ayarlatır.

## 13. Testler

`python3 -m unittest tests.test_revisions -v` (pytest de çalışır). 54 test: gerçek backend ile commit/undo/redo bit düzeyi
eşitliği (boşluklu + Türkçe çalışma dizini), yarım `points`, killed swirler koşusu ve iptal, her dosya sistemi işleminden
sonra çökme (commit/undo/restore), bayatlık haritası (gerçek `default_state()` anahtarları, ast ile okunur),
ek/lookup/invalidasyon, prune/undo derinliği, devralma, kilitli hedef ve `os.link` yokluğu, yerinde değişiklik
tespiti, `detach`/`adopt_external`, CLI, swirler maliyet ölçümü (`PM_SKIP_SLOW=1` ile yavaş testler atlanır).
