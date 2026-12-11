# MitCad — Workbench CAD bileşeni

Kullanıcı isteği (2026-12-05): [MitCad](https://github.com/mitcad/Mitcad) Workbench'e CAD bileşeni olarak eklenecek,
kaynak kodu indirilecek; üzerinde geliştirme ve eklemeler yapılacak.

MitCad, MIT lisanslı açık kaynak parametrik masaüstü CAD uygulamasıdır: model ve çözücü Rust'ta, geometri
çekirdeği OpenCASCADE 8 (C++ cephe), arayüz Qt 6. Tasarım dosyası (`.mitcad`) okunabilir JSON'dur; geometri
saklanmaz, açılışta yeniden hesaplanır. Komut satırı aracı `mitcad-cli` başsız (ekransız) açma, parametre
değiştirme, yeniden hesap ve dışa aktarma yapar; Workbench entegrasyonu bunun üzerine kuruludur.

persistCAD yerinde kalır: MitCad **ikinci bir Geometri motoru** olarak eklenmiştir. Araç kutusundaki
**Bileşen Sistemleri ▸ Geometri (MitCad)** şablonu `mitcad` motorunu kullanır; mevcut projeler ve
**Akış Analizi (OSCAR)** şablonu persistCAD ile çalışmaya devam eder.

## 1. Klasör düzeni

```
bilesenler/mitcad/
  uygulama/          resmi Windows sürümü 0.81.0 (taşınabilir zip; Qt 6 + OCCT DLL'leri yanında, MSYS2 gerekmez)
    bin/mitcad.exe        tasarımcı (arayüz)
    bin/mitcad-cli.exe    başsız araç (Workbench güncellemesi bunu kullanır)
    licenses/, THIRD-PARTY-NOTICES.txt   üçüncü taraf lisansları (Qt, OCCT ... LGPL) — dağıtımda korunmalı
  kaynak/            github.com/mitcad/Mitcad git deposu (main, v0.81.0 = 6d32862e), tam geçmiş
  mitcad_indir.bat   uygulama/ klasörünü GitHub sürümünden yeniden indirir (MITCAD_VER=0.81.0)
  OKUBENI.md
```

`uygulama/` ve `kaynak/` Workbench deposuna girmez (`.gitignore`): `mitcad.exe` ve `mitcad-cli.exe` GitHub'ın
100 MB dosya sınırını aşar, `kaynak/` kendi git deposudur. Ekip içinde `mitcad_indir.bat` ve
`git clone https://github.com/mitcad/Mitcad.git kaynak` ile yeniden kurulur. Geliştirmeye başlarken MitCad'in kurum
içi bir çatalı (fork) açılıp `kaynak/` onun uzak deposuna bağlanmalıdır (bkz. §6).

İkili paket doğrulaması: Linux AppImage'ın SHA-256'sı resmi `update-manifest.json` ile birebir eşleşti
(`85ee61d4…bd2e`); Windows zip'i manifestte yer almıyor, GitHub sürüm sayfasından TLS ile indirildi
(SHA-256 `cc68e3f3bafbc6833c76d028ad41d2a5277ed5204aa121e331a7de6c3bdab641`).

## 2. Kullanım

1. Araç kutusundan **Geometri (MitCad)** sistemini şemaya sürükleyin.
2. Hücreye çift tıklayın: hücre dizininde boş `geometri.mitcad` oluşturulur ve MitCad açılır. Modeli kurup
   **Ctrl+S** ile kaydedin. Workbench belge içeriğinin değiştiğini (SHA-256) görür, parametreleri alır ve
   hücreyi arka planda günceller (persistCAD akışıyla aynı; pencere açık kalabilir).
3. Var olan tasarım için sağ tık:
   - **Geometri İçe Aktar (.mitcad / STEP / f3d …)** — `.mitcad` kopyalanır; STEP, IGES, BRep, STL, OBJ, glTF,
     `.f3d/.f3z`, FreeCAD `.FCStd` ve Inventor `.ipt` dosyaları `mitcad-cli` ile hücrenin belgesine aktarılır
     (kaynak dosyanın kopyası `kaynak_<ad>` olarak hücre dizininde kalır, eski belge `.mitcad.bak` olarak saklanır).
   - **STEP İçe Aktar (MitCad)** — yalnız STEP.
4. Ağ hücresine bağlayın (Geometri → Ağ), tasarım noktaları / DOE / optimizasyon persistCAD'de olduğu gibi çalışır.

### Parametreler

- Belgedeki sayısal parametrelerin tümü Workbench'e gelir. **Kullanıcı parametreleri** (bir özelliğe ait olmayan)
  ile MitCad'de **favori** ya da **yayınlanmış** işaretlenenler öne alınır ve varsayılan olarak yayınlanır;
  özelliklerin kendi ölçüleri (`d1`, `d2` …) listede yer alır, isterseniz yayınlarsınız.
- Değerler belgenin biriminde gösterilir; açılar derecedir (MitCad dosyada radyan saklar, motor çevirir).
  Güncellemede değerler birimiyle ifade olarak gönderilir (`"75 mm"`, `"12.5 deg"`).
- Çıkış parametreleri: hacim, yüzey alanı, gövde sayısı, kütle, sınır kutusu X/Y/Z, hatalı özellik sayısı.
  Kütle yalnız malzemesi olan gövdeler için hesaplanır; hücre ayarı `"density": 7.85` (g/cm³) malzemesiz
  gövdelere yoğunluk verir.

### Hücre ayarları (Özellikler / Ek seçenekler)

| Anahtar | Varsayılan | Anlamı |
|---|---|---|
| `mitcad` | — | Hücrenin belgesi (`geometri.mitcad`) |
| `overrides` | `{}` | Parametre değerleri (tasarım noktası değerleri bunların üzerine yazılır) |
| `bodies` | — | Yalnız bu gövdeler STEP'e (uid ya da ad) |
| `visible_only` | `true` | `bodies` yoksa yalnız görünen gövdeler (yardımcı gövdeleri gizleyin) |
| `step_schema` | `ap214` | `ap242` de olur |
| `allow_feature_errors` | `false` | Hatalı özellik varken de STEP üret (varsayılan: hücre başarısız) |
| `density` | — | Malzemesiz gövdeler için g/cm³ |

Seçenekler ▸ **MitCad dizini** (`mitcad_dir`) boşsa `bilesenler/mitcad` kullanılır. Motor `mitcad-cli`'yi sırayla
`uygulama/bin`, `bin`, `kaynak/build/{windows-release,dev}/{app,tools/cli}` altında arar; kaynaktan derlenen sürüm
böylece ayar değiştirmeden kullanılabilir (yalnız `uygulama/` kaldırılır ya da `mitcad_dir` değiştirilir).

## 3. Arayüz sözleşmesi (mitcad-cli 0.81.0 ile doğrulandı)

Güncelleme (belge değiştirilmez, `--save` yok):

```
mitcad-cli run <hücre>/wb_script.json --open geometri.mitcad --json --properties [--density G]
```

`wb_script.json`:

```json
[{"cmd": "set_parameter", "name": "genislik", "expression": "75 mm"},
 {"cmd": "set_parameter", "name": "aci", "expression": "12.5 deg"},
 {"cmd": "recompute"},
 {"cmd": "export", "path": "<hücre>/geometry.step", "format": "step", "schema": "ap214", "visible": true}]
```

stdout: `{"report": {"bodies": [...], "timeline": {"features": [{name, status, error, ...}]}}, "properties": {...}}`.
`status: "error"` olan bastırılmamış özellik hücreyi başarısız yapar (ör. parametre değişince dolgu kenarı
kaybolursa: `Fillet1: the body has no edge E{…}`). Diğer komutlar: tasarımcı
`mitcad.exe --no-recovery [--set AD=DEĞER …] geometri.mitcad`; içe aktarma `mitcad-cli import|import-f3d|
import-fcstd|import-ipt <dosya> --save <belge>`.

Kod: `workbench/engines/geometry_mitcad.py` (`MitCadEngine`), kayıt `workbench/core/registry.py`
(`geometry_mitcad` şablonu), denetleyici `create/import_geometry_document` motor seçimine göre
(`ProjectController._geometry_doc_module`). Testler: `tests/test_engines_mitcad.py` — sahte `mitcad-cli` ile akış
testleri; gerçek CLI testi `MTAGWB_MITCAD_DIR` (bilesenler/mitcad ya da açılmış AppImage'ın kökü) ve
`MTAGWB_MITCAD_SRC` (kaynak) verilince çalışır (`-m mitcad_real`).

## 4. Bilinen eksikler

- **Yüz adları (G1) geliştirme aşamasında.** MitCad 0.81 STEP'e yüz adı yazmıyor (`ADVANCED_FACE('')`) ve seçim
  kümeleri (selection sets) yüz tutmuyor; `mitcad-cli import` ile alınan `ADVANCED_FACE('inlet', …)` adı `export`
  sonrası kayboluyor. G1 MitCad dalı `tei/g1-named-faces` içinde geliştiriliyor: kalıcı adlandırılmış yüzler,
  `name_faces` komutu, `named_faces` sorgusu ve rapor anahtarı, STEP'e yüz adı yazılması ve STEP'ten okunması.
  **Workbench tarafı hazır:** hücre STEP'teki adları ve raporun `named_faces` dizisini `named_selections` olarak
  yayınlar (`n_named_selections` çıkış parametresi). Adlar yalnız **o daldan derlenen MitCad CLI** ile görünür;
  0.81 bu tasarımları açar ama adları yok sayar (yükleme uyarısı verir) ve `named_selections` boş kalır, polyMesher
  tek duvar yaması üretir.
  MitCad arayüzünde yüz adlandırma henüz yok. O zamana dek yüzler üç yoldan adlandırılır: (1) adlı yüzleri olan bir
  STEP'i içe aktarmak (adlar yüz grubu olur), (2) MCP ile `name_faces` komutu, (3) `mitcad-cli run --save` ile
  `name_faces` komutlarından oluşan bir betik:

  ```json
  [{"cmd": "name_faces", "uid": "F2.b0", "faces": ["F2:end(c1)"], "name": "inlet"},
   {"cmd": "name_faces", "uid": "F2.b0", "faces": ["F2:end(c2)"], "name": "outlet"},
   {"cmd": "name_faces", "uid": "F2.b0", "faces": ["F2:side(c1[c4,c2])"], "name": "wall_hot"}]
  ```

  (`mitcad-cli run adla.json --open geometri.mitcad --save geometri.mitcad`; yüzlerin topolojik adları
  `info --names` ile bulunur; adlandırılmış yüzler `info --json` / `run --json` çıktısında `named_faces` altında görülür.) Durumlar: `Ok`, `Partial` (bazı yüzler bulunamadı), `Lost` (yeniden hesapta kayboldu), `Empty`,
  `NotExported`; hepsi UYARI olarak günlüğe yazılır. Yeniden adlandırılmış yüzlerden bulunan ad "Ok" olur ve NOT düşer.
- Kütle malzemesiz gövdelerde 0 (`density` ayarı ya da MitCad'de malzeme atayın).
- Linux'ta Workbench testleri gerçek CLI'yı açılmış AppImage ile çalıştırır; Windows'ta `uygulama/bin`.

## 5. Geliştirme yol haritası (önerilen sıra)

| No | Kalem | Nerede (MitCad kaynağı) | Workbench tarafı |
|---|---|---|---|
| **G1** (geliştiriliyor: dal `tei/g1-named-faces`; Workbench tarafı hazır) | **Adlandırılmış yüzler (sınır bölgeleri):** topolojik adlarla (`F2:side(c1[…])`) saklanan, yeniden hesapta izlenen yüz grupları; STEP dışa aktarımında `ADVANCED_FACE('inlet', …)`; STEP içe aktarımında yüz adlarının okunması | `core/model` (yeni özellik ya da seçim kümelerine yüz üyesi), `core/model-api` (`commands.md` yeni bölüm), `geometry/io` STEP yazıcı/okuyucu | `named_selections` dolar; polyMesher yamaları; Swirler STEP'leri MitCad'den adıyla geçer |
| G2 | Workbench kipi: `--wb-save <yol>` ile "Workbench'e Kaydet" düğmesi, kayıtta parametre JSON'u | `app/` (komut tanımı `app/COMMANDS.md`) | `collect_edit` damga dosyasını okur (Swirler gibi) |
| G3 | Türkçe arayüz | `app/translations/` (`--language tr`, `docs/translations.md`) | — |
| G4 | Ölçüm çıktıları: seçilen yüz alanı, kesit alanı, en küçük cidar kalınlığı gibi tasarım çıktıları | `mitcad-cli measure`, `analysis` sorguları | Çıkış parametreleri → DX kısıtları, İsterler |
| G5 | Windows'ta kaynaktan derleme ve iç dağıtım paketi | `tools/dev-env/setup-windows.ps1`, `CMakePresets.json` (`windows-release`) | `mitcad_dir` → derleme klasörü |
| G6 | MCP: Workbench içinden yapay zekâ ajanıyla model kurma | `mitcad-cli mcp`, `docs/mcp.md` | İsteğe bağlı |

MitCad'e katkı kuralları (`kaynak/CLAUDE.md`, `docs/development.md`): kod, yorum, arayüz metni ve commit iletileri
İngilizce; her yeni dosyada SPDX satırı; MSVC `/W4` ve GCC `-Wall -Wextra -Wpedantic` uyarısız C++17; yeni kendi
mantığımız mümkünse Rust'ta; uygulama modele yalnız JSON komut/sorgularıyla konuşur; ortak kayıt listelerine
eklemeler tek blok halinde sona yapılır. Kurum içi değişiklikleri yukarı akışa (upstream) göndermek istenirse bu
kurallara uyulmalı; yalnız iç kullanım için de uyulması, ileride sürüm güncellemesini (rebase) kolaylaştırır.

## 6. Kaynaktan derleme (özet)

Gerekenler (sabit sürümler `kaynak/tools/dev-env/versions.sh`, Windows için `setup-windows.ps1`): Visual Studio 2022
(MSVC), CMake 3.25+, Ninja, Rust 1.99.0 (`rust-toolchain.toml`), vcpkg (OCCT 8.0.1 MitCad yamalarıyla,
`third_party/vcpkg-ports`), Qt 6.12 LTS. İlk yapılandırma OCCT ve görüntüleyici kütüphanelerini vcpkg ile derler
(~30 dk+). MitCad'in kuralı derleme ve testlerin yalıtılmış bir ortamda (VM / WSL) yapılmasıdır; bağımlılık
betikleri üçüncü taraf kod çalıştırır.

```bat
cd bilesenler\mitcad\kaynak
powershell -ExecutionPolicy Bypass -File tools\dev-env\setup-windows.ps1
cmake --preset dev && cmake --build --preset dev && ctest --preset dev
```

Kurum içi çatal için öneri: `git remote rename origin upstream`, kurum deposunu `origin` olarak ekleyin,
geliştirmeyi `tei/main` dalında yapın, MitCad sürümlerini `git fetch upstream --tags` + rebase ile alın.
