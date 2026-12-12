# HDF5 kayıt dosyaları ve restart (Faz 0)

OSCAR Private vakayı ve çözümü Fluent'teki case / data ikilisine benzer iki HDF5 dosyasına yazar. İç şema bize aittir
(Fluent düzeni kopyalanmaz). Dosyalar **global sıradadır**: 8 çekirdekle yazılan kayıt 1, 4 ya da 16 çekirdekle (seri,
masaüstü `--np N`, küme `--comm tcp|mpi`) açılıp sürdürülebilir. Okuyan rank yalnız kendi hücrelerini seçer; ağ
bölümlemesi bellekte (`--np`) ya da `--decompose` ile yapılır.

| dosya | içerik | ne zaman |
|---|---|---|
| `<output.dir>/<ad>.ocas.h5` | ağ (noktalar, yüzler, sahip/komşu, yamalar), XDMF topolojisi, vaka JSON metni | koşu başında bir kez |
| `<output.dir>/<ad>.odat.h5` | hücre / sınır / yüz alanları, kalıntı geçmişi, çözücü durumu | her `write_interval` iterasyonda ve sonda |
| `<output.dir>/<ad>.xmf` | XDMF eki: ParaView ağı `.ocas.h5`'ten, alanları `.odat.h5`'ten okur | her `.odat.h5` yazımında |

`.odat.h5` atomik değiştirilir (önce `.tmp`, sonra yeniden adlandırma): yazım sırasında kesilen koşu son sağlam kaydı bozmaz.

## Vaka anahtarları

```json
"output": {"dir": "results",
           "hdf5": {"enabled": true, "name": "oscar", "write_interval": 100, "xdmf": true,
                    "compression": 1, "aggregators": 0, "keep": 0}},
"control": {"write_interval": 100},
"restart": {"file": "results/oscar.odat.h5"}
```

- `output.hdf5`: `true` / `false` kısaltması ya da nesne. Anahtar yoksa hiçbir şey yazılmaz (davranış öncekiyle bayt aynı).
- `write_interval`: ara kayıt aralığı (iterasyon). Verilmezse `control.write_interval`; 0 = yalnız sonda.
  `control.write_interval` artık etkilidir (output.hdf5 kapalıyken uyarı verir ve yok sayılır).
- `keep` > 0: ara kayıtlar `<ad>-<iterasyon>.odat.h5` olarak yazılır, bu koşunun en yeni `keep` tanesi kalır; son
  kayıt her zaman `<ad>.odat.h5`. Önceki koşuların dosyalarına dokunulmaz.
- `compression`: 0..9 (shuffle + deflate). Her veri kümesine ayrıca HDF5 Fletcher-32 sağlama filtresi konur.
- `aggregators`: dosyaya yazan birleştirici rank sayısı (0 = otomatik: MPI-IO'da min(P, 64), diğer kiplerde min(P, 8)).
- `restart.file`: sürdürülecek `.odat.h5` (göreli yol vaka dizinine göre). Komut satırında `--restart <dosya>` buna üstündür.
- `mesh.type = "ocas"`, `mesh.path = "<ad>.ocas.h5"`: ağı kayıttan okur (seri ve `--np`).

Restart'ta `control.iterations` **ek** iterasyon sayısıdır; iterasyon numarası kayıttan sürer (30 + 30 → 60).
`residuals.csv` tüm geçmişi içerir. `output.reports` dosyaları koşu başında yeniden oluşturulur (restart'tan sonraki
iterasyonlar).

## Komut satırı

```
oscar_private vaka.json --restart results/oscar.odat.h5           # seri
oscar_private vaka.json --np 16 --restart results/oscar.odat.h5   # masaüstü, 16 rank
oscar_private vaka.json --decompose 64                             # küme: önce ayrıştırma (parça = rank)
srun ... oscar_private vaka.json --comm tcp --restart results/oscar.odat.h5
```

## Şema (sürüm 1)

Kök öznitelikleri (iki dosyada): `format = "OSCAR-H5"`, `kind = "case" | "data"`, `schema_version`, `oscar_version`,
`git_commit`, `hdf5_library`, `created_utc`, `writer_ranks`, `n_cells`, `n_faces`, `n_internal_faces`, `n_points`,
`mesh_owner_checksum`, `mesh_neighbour_checksum`. `.odat.h5` ayrıca `iteration`, `converged`, `case_file`, `flow`,
`energy`, `turbulence_model`.

`.ocas.h5`

| yol | tür / boyut | anlam |
|---|---|---|
| `/mesh/points` | f64 [nP, 3] | nokta koordinatları (ağ ölçeklendikten sonra) |
| `/mesh/faces_offsets`, `/mesh/faces` | i64 [nF+1], i64 [Σ] | yüz f'nin noktaları `faces[off[f] .. off[f+1])` (sahipten dışarı) |
| `/mesh/owner`, `/mesh/neighbour` | i64 [nF], i64 [nI] | sahip / komşu hücre (iç yüzler üst üçgen sırada) |
| `/mesh/patch_names`, `/mesh/patch_types` | dizge [nPatch] | yama adı ve tipi |
| `/mesh/patch_start`, `/mesh/patch_size` | i64 [nPatch] | yamanın ilk yüzü ve yüz sayısı |
| `/mesh/xdmf_topology[_offsets]` | i64 | hücre başına XDMF çokyüzlü kaydı `[16, nYüz, (n, p1..pn)...]` |
| `/case/settings_json` | dizge [1] | vaka JSON metni; `/case@case_file` kaynak yolu |

`.odat.h5`

| yol | boyut | anlam |
|---|---|---|
| `/cells/U`, `/cells/gradP` | [nC, 3] | hız; Green-Gauss ∇p (iterasyon sınırındaki çözücü durumu) |
| `/cells/p`, `/cells/T` | [nC] | gösterge basıncı [Pa], sıcaklık [K] |
| `/cells/k`, `/cells/omega`, `/cells/mut` | [nC] | türbülanslıysa |
| `/cells/<model alanı>` | [nC] | modelin ek alanları (`TurbulenceModel::restartFields`; ör. k-ε'de `epsilon`) |
| `/boundary/...` | [nB] ya da [nB, 3] | fiziksel sınır yüzü değerleri (U, p, T, qWall; türbülanslıysa k, omega, mut, yPlus, kWall, model alanları); global sınır numarası = global yüz − nI |
| `/faces/phi` | [nF] | kütle akısı [kg/s], global yüz yönünde |
| `/solver@...` | öznitelik | `inflow_mass`, son kalıntılar, `pressure_iterations` |
| `/solver/history` | dizge [iterasyon] | `residuals.csv` satırlarının kaynağı |

Her veri kümesinin `oscar_checksum` özniteliği, satırların konuma duyarlı ve toplanabilir sağlamasıdır
(Σ karıştır(global satır, satır baytları) mod 2^64). Restart her rank'ın okuduğu satırlardan aynı toplamı hesaplar ve
karşılaştırır; ayrıca HDF5 her parçanın Fletcher-32 sağlamasını okurken denetler. Ağ boyutu ya da sahip/komşu sağlaması
uyuşmayan kayıt ("başka ağın kaydı") ve farklı türbülans modeliyle restart açık hata verir.

## Paralel yazım

1. Her rank satırlarını global numaralarıyla K birleştiriciye (global numara blokları) gönderir (`io/output/GlobalIo`).
2. Birleştirici bloğunu bitişik tek hiperdilim olarak yazar:
   - **MPI + paralel HDF5** (`derle_mpi.sh`, `hdf5_derle.sh --hedef mpi`): dosya tüm rank'larda MPI-IO ile açık,
     bloklar aynı anda tek toplu yazımla yazılır (`OSCAR_HDF5_MPIO=0` sırayla kipe döndürür).
   - **TCP küme ve masaüstü `--np`**: birleştiriciler dosyayı sırayla açıp yazar (paylaşılan dosya sistemi yeterli).
3. Üstveri ve dizgeler rank 0'dan yazılır.

İki kipin dosya içeriği aynıdır (`tests/hdf5_mpi_testi.sh` M2). Rank sayısı ne olursa olsun ağ dosyası bit düzeyinde
aynıdır (`tests/hdf5_restart_testi.py` R4, K1).

## Garantiler ve sınırlar (ölçüldü, 2026-12-12)

- Aynı rank sayısıyla restart, kesintisiz koşuyla **bit düzeyinde aynıdır** (seri, `--np 4`, `mpirun 4`; k-ω SST,
  k-ε, realizable k-ε) — basınç çözücüsü PCG iken.
- `pressure_solver = GAMG` (varsayılan) ile restart bit aynı değildir: GAMG kümeleme deseni ilk çözümdeki matristen
  kurulur ve restart'ta o andaki matristen yeniden kurulur. İlk iterasyonda kalıntılar 4. anlamlı basamakta ayrışır;
  yakınsamış çözüm aynıdır.
- Farklı rank sayısıyla sürdürme (G0): 4 rank'la 40. iterasyonda yazılan kayıttan seri, `--np 16` ve küme TCP 16 rank
  ile sürdürülen çözümün kesintisiz seri çözümden en büyük bağıl farkı 5e-10; kesintisiz `--np 4`'ün seriden farkı 7.5e-10.
- Küme kipinde ağ `--decompose` ile hazırlanır; kayıttaki (`.ocas.h5`) ağdan doğrudan küme bölümlemesi henüz yok.
- `processor<K>/` klasörlü OpenFOAM biçimli çıktı (`output.foam`) seçenek olarak aynen durur.

## Testler

```
python3 -B tests/hdf5_restart_testi.py <oscar_private> [çalışma dizini]     # R1-R4, G0, K1, B1, B2, M1, X1, W1
bash tests/hdf5_mpi_testi.sh <oscar_private_mpi> [<oscar_private>]          # M1-M4 (mpirun)
```
