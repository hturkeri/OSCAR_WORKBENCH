# polyMesher MCP sunucusu

polyMesher, OpenFOAM için bir sonlu hacim ağ üreticisidir. Bu MCP sunucusu, polyMesher'ı Claude Code, Codex ve opencode gibi yapay zekâ istemcilerinden güvenli biçimde kullanmayı sağlar: geometri incelemek, sınır koşulu yamalarını önermek, cfg dosyası üretip doğrulamak, ağ üretimini arka planda çalıştırmak ve sonuçların kalitesini ölçmek.

Sunucu yalnızca standart kütüphane ile `mcp` SDK'sını kullanır. polyMesher'ın kendi dosyalarını değiştirmez ve kabuk komutu çalıştırmaz.

## Gereksinimler

- Depo kökünde `.venv` (önce `install_windows.bat` çalıştırılmış olmalı).
- polyMesher çalıştırılabilir dosyası (`bilesenler\polymesher\polyMesher.exe`, ya da `PM_MCP_POLYMESHER` ile belirtilen yol).
- İnternet veya kurumsal proxy yoksa `mcp_servers\polymesher\wheels\` klasörüne önceden indirilmiş wheel dosyaları konabilir.

## Kurulum

Depo kökünden:

```bat
mcp_servers\polymesher\kur_windows.bat hepsi
```

Bu komut sırayla:

1. `.venv` Python'unu kullanarak `requirements.txt` bağımlılığını kurar. `wheels\` klasörü varsa çevrimdışı kurar.
2. `--selftest` çalıştırır: depo, polyMesher dosyası, gmsh DLL'i, pmgui importu, mcp sürümü ve çalışma klasörünün yazılabilirliğini sınar. Hata varsa kurulum durur.
3. İstenen istemcilerin yapılandırmasını yazar veya günceller.

Kullanım:

| Komut | Ne yapar |
|---|---|
| `kur_windows.bat` | Yalnızca bağımlılık kurar ve selftest çalıştırır. |
| `kur_windows.bat claude` | `<repo>\.mcp.json` dosyasını yazar. |
| `kur_windows.bat codex` | `<repo>\.codex\config.toml` dosyasını yazar. |
| `kur_windows.bat codex-global` | `%USERPROFILE%\.codex\config.toml` dosyasını yazar. Bu dosya tüm Codex projelerini etkiler. |
| `kur_windows.bat opencode` | `<repo>\opencode.json` dosyasını yazar. |
| `kur_windows.bat hepsi` | `claude`, `codex` ve `opencode` için kaydeder. `codex-global` buna dahil değildir. |

Çıkış kodları: `0` başarılı, `1` `.venv` yok, `2` pip hatası, `3` selftest hatası, `4` istemci kaydı hatası, `5` kullanım hatası.

Yapılandırma dosyaları birleştirilir: diğer sunucu girdileri ve ayarlar korunur. Bir dosya değiştirilmeden önce `<dosya>.bak` yedeği alınır. Komut tekrar çalıştırılırsa dosya değişmez.

Kök `.gitignore` dosyasına `mcp_servers\polymesher\gitignore_ekleri.txt` içindeki satırları (`calisma_mcp/` ve `.pm_mcp/`) ekleyin.

## İstemcileri elle kurmak

Betik kullanılmıyorsa `mcp_servers\polymesher\istemci_ornekleri` altındaki şablonlarda `{PYTHON}`, `{SCRIPT}` ve `{REPO}` yer tutucularını şu değerlerle doldurun:

- `{PYTHON}`: `<repo>\.venv\Scripts\python.exe`
- `{SCRIPT}`: `<repo>\mcp_servers\polymesher\run_polymesher_mcp.py`
- `{REPO}`: `<repo>`

Başlatma komutu her zaman şu biçimdedir:

```
<repo>\.venv\Scripts\python.exe -I <repo>\mcp_servers\polymesher\run_polymesher_mcp.py --repo <repo>
```

- **Claude Code**: `claude_mcp.json` şablonu `<repo>\.mcp.json` içine `mcpServers.polymesher` olarak eklenir. Alternatif olarak `claude mcp add --scope project --transport stdio polymesher -- <python> -I <script> --repo <repo>` komutu kullanılabilir.
- **Codex**: `codex_config.toml` şablonu `<repo>\.codex\config.toml` (proje) ya da `%USERPROFILE%\.codex\config.toml` (genel) dosyasına eklenir.
- **opencode**: sürüm 2 ve sonrası için `opencode_v2.jsonc` (`mcp.servers.polymesher`), eski sürümler için `opencode_v1.json` (`mcp.polymesher`) kullanılır. Sürümü `opencode --version` ile kontrol edin.

## Araçlar (31)

**Bilgi**

- `server_info`: Sunucu sürümü, yollar, sınırlar, çalışan işler ve uyarılar.

**Geometri**

- `inspect_geometry`: STEP geometrisinin yüzeylerini, hacimlerini, sınır kutusunu ve önerilen boyutları çıkarır. Birbirine değen katılar varsa çok bölgeli (CHT) ağ için bölge türü ve adı da önerir (`region_suggestion`).
- `suggest_patches`: STEP etiketlerinden sınır koşulu yamalarını (patch) önerir.

**Cfg**

- `cfg_key_reference`: polyMesher cfg anahtarlarını, varsayılanlarını ve etkilerini arar.
- `read_cfg`: Bir cfg dosyasını ayrıştırır; anahtarları, yamaları, katmanları ve dosya referanslarını gösterir.
- `validate_cfg`: Bir cfg metnini veya dosyasını, çalıştırmadan doğrular.
- `create_cfg`: Geometriden ve yama tanımlarından yeni bir cfg dosyası üretir.
- `edit_cfg`: Bir cfg dosyasında anahtar ekler, değiştirir veya siler; önce `.bak` yedeği alır.
- `diff_cfg`: İki cfg (ya da çalışma kaydı) arasındaki farkları ve yüzey/hacim yeniden kullanımına etkisini gösterir.

**İşler (uzun çalışan ağ üretimi)**

- `start_mesh_job`: Bir cfg ile arka planda ağ üretimi başlatır.
- `get_job`: Bir işin durumunu, aşamalarını, ilerlemesini ve sonucunu gösterir.
- `wait_job`: İş bitene kadar en fazla birkaç dakika kadar bekler; bekleme sırasında ilerleme bildirir.
- `tail_job_log`: İş günlüğünün son satırlarını, aşama, etiket, hata veya uyarı filtresiyle gösterir.
- `cancel_job`: Çalışan işi iptal eder ve polyMesher süreç ağacını sonlandırır.
- `list_jobs`: Kayıtlı işleri durum ve tür filtresiyle listeler.

**Sonuç, kalite ve karşılaştırma**

- `get_mesh_result`: Bir işin veya elle çalıştırılmış bir durumun ağ sonucunu (aşamalar, kalite, BL, uyarılar) özetler. Vaka klasöründe `polymesher_tani.json` varsa kısa `tani` bloğunu da verir (aşağıda "Tanı çıktıları").
- `check_mesh_quality`: OpenFOAM ağının kötü hücre / yüz yerlerini ve kalite ölçütlerini verir. `polymesher_tani.json` varsa ağı yeniden okumadan oradan (`source: tani_json`), yoksa ölçütleri hesaplayarak (`source: computed`; histogram ve en kötü hücreler).
- `check_yplus`: EWT için ilk hücre yüksekliği. Hız ve boydan hedef y+ için h1 ve katman sayısı tahmini; bir vakada duvar duvar gerçek h1, çözüm varsa y+ ve bir sonraki ağ için h1 (`bilesenler/polymesher/docs/yplus_ewt.md`).
- `get_job_result`: Tamamlanmış bir işin sonuç dosyasını getirir.
- `compare_runs`: İki çalışmayı süre, hücre sayısı, kalite ve cfg farkı açısından karşılaştırır.
- `list_cases`: Örnek ve kabul durumlarını, varsa son sonuçlarıyla listeler.
- `prepare_case`: Bir cfg'yi ve okuduğu dosyaları çalışma klasörüne kopyalar. Salt okunur örnekler doğrudan değil, bu kopya üzerinden çalıştırılmalıdır.
- `list_docs`: polyMesher belgelerini ve sürüm notlarını listeler.
- `read_doc`: Bir belgeyi veya bir bölümünü okur.
- `open_gui`: polyMesher masaüstü arayüzünü (PyQt5) bilgisayarda ayrı bir süreç olarak açar; isteğe bağlı bir .step / .scdoc ya da proje .json dosyasıyla ve `task` ile açılacak iş akışı göreviyle (ör. `surface`).
- `gui_command`: open_gui ile açılmış arayüzü uzaktan sürer; yapılanlar arayüzde eş zamanlı görünür: `status`, `select_task`, `list_controls` (görevin düğmeleri), `click` (düğme yazısıyla, ör. `target='Ayarları Güncelle', task='layers'`), `load_cfg` (cfg → arayüz projesi), `load_project`, `generate_surface` / `generate_volume`, `cancel`, `wait`. Eylem adları sunucuda serbesttir: yeni arayüz eylemleri için yalnız arayüzün yeniden açılması yeter. Her koşunun logu dosyaya da yazılır; `get_mesh_result(log_path=..., case_dir=...)` ile çözümlenir.
- `tune_mesh`: Logdan otomatik ayar iyileştirme işi (aşağıya bakın).

**Tam debug raporu**

- `read_debug_report`: polyMesher'ın tam debug raporunu (`polyMesher_debug.json` + `.log`) okur; `job_id`, `case_dir` ya da `path` ile. Bölümler: `summary`, `stages`, `errors`, `warnings`, `tags`, `timers`, `log` (`stage` / `tag` / `grep` süzgeçleriyle ham satırlar), `cfg`, `raw_json`.
- `diagnose_debug`: Rapordan kural tabanlı bulgular (öncelik, aşama, kanıt satırları, öneriler) ve sıralı çözüm planı.

**Arayüzü canlı izleme**

- `gui_sessions`: Bilgisayarda açık polyMesher arayüzlerini listeler (elle açılmış olanlar dahil).
- `gui_snapshot`: Bir arayüzün anlık durumu: görev, görev durumları, çalışan iş, bütün proje ayarları, bir sonraki koşunun cfg önizlemesi, son RESULT, debug raporu yolu, konsolun sonu.
- `gui_watch`: Kullanıcının arayüzde yaptığı değişiklikleri `since_seq`'ten itibaren döndürür; yoksa `wait_sec` kadar bekler (ayar, görev, iş başladı/bitti, hata, konsol olayları).

## Tanı çıktıları (`tani` bloğu)

polyMesher, sınır dışı hücre / yüz ya da ortogonal kalitesi 0,1 altında hücre olan koşuların sonunda vaka klasörüne
`polymesher_tani.json` ve `constant/polyMesh/sets/` altına kötü hücre / yüz kümelerini yazar (cfg `diagSets auto|on|off`,
`diagFields on|off`, ortam `PM_TANI`; ayrıntı `bilesenler/polymesher/docs/tani_ciktilari.md`). Sunucu bu dosyayı iki yerde kullanır;
kod `polymesher_mcp/tani.py`.

**`get_mesh_result` / `get_job_result` (ağ işi).** `quality` bölümü istenmişse (varsayılan) ve dosya o ağa aitse sonuca `tani`
anahtarı eklenir. Dosya yoksa (eski polyMesher, temiz ağda `diagSets auto`, `diagSets off`), bozuksa ya da hücre / yüz sayısı
klasördeki ağla tutmuyorsa anahtar hiç gelmez ve sonucun kalanı değişmez. Alanlar:

- `sayilar`: `hucre`, `yuz`, `ic_yuz` ve her kümenin eleman sayısı (boş kümeler 0).
- `sinirlar`: `maxNonOrtho`, `maxSkewness`, `oq_esik`. `katman`: `var`, `katman_hucre`, `sutun`, `en_buyuk_katman`, `tutarli`.
- `alanlar`: yazılmışsa `0/katmanNo`, `0/sutunNo`, `0/taniKodu`. `notlar`: motorun uyarıları (varsa).
- `kumeler[]`: boş olmayan her küme için `ad` (dosyası `constant/polyMesh/sets/<ad>`), `tur` (`cellSet` | `faceSet`), `sayi`,
  `olcut` (`deger` alanının anlamı), `tur_sayilari` (`katman` / `gecis` / `cekirdek`, yüzde ayrıca `sinir`), `kutu` (`min`, `max`)
  ve `en_kotu` (en kötü 3 kayıt; hücrede `hucre`, `merkez`, `deger`, `nonortho_derece`, `carpiklik`, `oq`, `tur`, `katman`, `sutun`;
  yüzde `yuz`, `merkez`, `deger`, `tur`, `sahip`, `komsu`).
- `merkez` ve `kutu` yazılan `points` dosyasının birimindedir (cfg `scale` uygulanmış). Sayılar 6 anlamlı basamağa yuvarlanır.

Örnek (kabul vakası `keskin_kama`, `mesher mimesh`, `PM_BL_CONST_DROP=0 PM_TANI=alan`; kümelerin ve kayıtların çoğu kısaltıldı):

```json
"tani": {
  "schema": "polymesher-tani/1", "kip": "on", "kume_klasoru": "constant/polyMesh/sets",
  "sinirlar": {"maxNonOrtho": 70, "maxSkewness": 4, "oq_esik": 0.1},
  "sayilar": {"hucre": 2588, "yuz": 13060, "ic_yuz": 11505, "kotuHucreler": 49, "nonOrthoHucreler": 49, "carpikHucreler": 0,
              "gecersizHucreler": 0, "dusukOQHucreler": 62, "nonOrthoYuzler": 32, "carpikYuzler": 0, "gecersizYuzler": 0},
  "katman": {"var": true, "katman_hucre": 1716, "sutun": 572, "en_buyuk_katman": 3, "tutarli": true},
  "alanlar": ["0/katmanNo", "0/sutunNo", "0/taniKodu"],
  "kumeler": [
    {"ad": "kotuHucreler", "tur": "cellSet", "sayi": 49,
     "olcut": "asim = max(nonortho / maxNonOrtho, carpiklik / maxSkewness) (gecersiz hucre: en basta)",
     "tur_sayilari": {"katman": 47, "gecis": 2, "cekirdek": 0},
     "kutu": {"min": [0.0236618, -2.01662e-20, -1.88651e-20], "max": [0.025, 0.008, 0.000235555]},
     "en_kotu": [{"hucre": 2417, "merkez": [0.0245601, 0.00401265, 2.28699e-05], "deger": 1.19131, "nonortho_derece": 83.3919,
                  "carpiklik": 1.31029, "oq": 0.0389462, "tur": "katman", "katman": 3, "sutun": 246}, "..."]},
    "... nonOrthoHucreler, dusukOQHucreler, nonOrthoYuzler"
  ]
}
```

Bu örnekte bloğun JSON boyutu yaklaşık 4 KB'dir (4 küme, küme başına 3 kayıt). Sonuç 58 000 karakter sınırını aşarsa önce
`en_kotu` listeleri küme başına 1 kayda indirilir (`truncated_keys` içinde `tani.en_kotu`).

**`check_mesh_quality`.** Yeni parametre `source`:

| `source` | davranış | sonuçtaki `source` |
|---|---|---|
| `auto` (varsayılan) | tanı dosyası kullanılabiliyorsa ve `metrics`, `patches`, `bl_patch`, `independent_audit` verilmediyse dosyadan; yoksa hesap | `tani_json` ya da `computed` |
| `tani` | yalnız dosya; yoksa `not_found` hatası | `tani_json` |
| `compute` | her zaman hesap (bugünkü yol: worker işi, numpy) | `computed` |

Dosyadan gelen sonuç iş başlatmaz, hemen döner ve ağı Python'da yeniden okumaz: `mesh` (hücre / yüz sayıları), `limits`,
`bad_cells`, `tani` (yukarıdaki blok; `en_kotu` küme başına `worst_n` kayıt, motor en çok 10 yazar) ve `source_tr` (hangi yolun
kullanıldığı). Histogram ve yüzdelikler bu yolda yoktur; gerekirse `metrics=[...]` ya da `source="compute"` verin. Hesaplanan
sonuçta da dosya varsa kısa `tani` bloğu eklenir.

**cfg anahtarları.** `cfg_key_reference(keys=["diagSets", "diagFields"])` iki anahtarı `diagnostics` kategorisinde,
`affects: none` (ağı değiştirmez) olarak verir; `validate_cfg` `diagSets` için `auto | on | off` dışındaki değeri reddeder.
Anahtar kataloğunun anlık görüntüsü (`polymesher_mcp/data/cfg_keys_snapshot.json`; `polyMesher.cpp` yokken kullanılır)
`polyMesher.cpp` değişince `python -m polymesher_mcp.keyref --write-snapshot` ile yenilenir (`tests/test_keyref.py` eskimiş
görüntüyü yakalar).

## Tam debug raporu ve canlı izleme

**Debug raporu.** polyMesher `debug on|full` açıkken ekrana yazdığı her satırı süre ve aşama adıyla `polyMesher_debug.log`'a,
aşama zaman çizelgesini, hataları, uyarıları, etiket sayılarını ve zamanlayıcıları `polyMesher_debug.json`'a yazar; ağ değişmez
(ayrıntı: `bilesenler/polymesher/docs/debug_raporu.md`). Açmanın yolları: `start_mesh_job(..., debug="full")` (tek koşu, otomatik
ayar kapalı), arayüzde Hacim Ağı > **Debug raporu**, `gui_command(action="set_debug", target="full")`, cfg'de `debug full`,
`polyMesher --debug kasa.cfg` ya da ortamda `PM_DEBUG=full`. Okuma: önce `diagnose_debug`, kanıt için `read_debug_report(section="log", ...)`;
hazır istem: `plan_from_debug`.

**Canlı izleme.** Açık her polyMesher arayüzü saniyede bir `%LOCALAPPDATA%\MiHAD\polyMesher\canli\<pid>\` altına yayın yapar
(`PM_CANLI_DIR` ile değişir, `PM_GUI_CANLI=0` ile kapanır): `durum.json` (anlık durum), `olaylar.jsonl` (artan `seq` ile olaylar),
`konsol.log`. MCP araçları `gui_sessions`, `gui_snapshot`, `gui_watch` bunu okur. Claude Code'da sürekli izlemek için arka planda
çalıştırın:

```bat
.venv\Scripts\python.exe mcp_servers\polymesher\run_polymesher_mcp.py --canli --takip
```

Her olay tek satırlık Türkçe açıklama olarak yazılır (`--json` ham JSON, `--tur ayar` süzgeç, `--pid`, `--seq`).

## Tipik iş akışı

1. `inspect_geometry`: STEP dosyasını inceleyin ve yüzey etiketlerini alın.
2. `suggest_patches`: Etiketlerden yama önerisi alın.
3. `create_cfg`: Yamalar ve boyutlarla cfg üretin.
4. `validate_cfg`: Cfg'yi çalıştırmadan doğrulayın.
5. `start_mesh_job`: Ağ üretimini başlatın (`mode` olarak `volume` veya yalnızca yüzey için `surface`).
6. `wait_job` döngüsü: İş bitene kadar tekrar çağırın. `state` değeri `running` olduğu sürece bekleyin.
7. `get_mesh_result`: Sonucu, aşamaları ve uyarıları okuyun.
8. `check_mesh_quality`: Kaliteyi ölçün; sınır aşan yüzler varsa `diagnose_failed_mesh` ve `improve_mesh_quality` istemlerini kullanın.

## Ayarlar ve ortam değişkenleri

Öncelik sırası: komut satırı argümanı, ortam değişkeni, varsayılan.

| Ayar | Argüman / ortam değişkeni | Varsayılan |
|---|---|---|
| Depo kökü | `--repo` / `PM_MCP_REPO` | Paketten yukarı doğru `bilesenler\polymesher` ve `workbench\` bulunana kadar çıkılır |
| Mesher klasörü | `--mesher-dir` / `PM_MCP_MESHER_DIR` | `MTAGWB_MESHER_DIR`, yoksa `<repo>\bilesenler\polymesher` |
| Çalıştırılabilir dosya | `--polymesher` / `PM_MCP_POLYMESHER` | `POLYMESHER`, sonra `<mesher>\polyMesher.exe` |
| Çalışma klasörü | `--work-dir` / `PM_MCP_WORK_DIR` | `<repo>\calisma_mcp` |
| Durum klasörü | `--state-dir` / `PM_MCP_STATE_DIR` | `<repo>\.pm_mcp` |
| Ek kökler | `--allow-root YOL[:rw]` / `PM_MCP_ROOTS` | Yok |
| Eşzamanlı iş sayısı | `PM_MCP_MAX_JOBS` | `1` |
| Thread sınırı | `PM_MCP_MAX_THREADS` | CPU sayısı eksi 2 |
| En fazla bekleme | `PM_MCP_MAX_WAIT` (saniye) | `50` |
| Eşzamanlı araç süre bütçesi | `PM_MCP_SYNC_BUDGET` (saniye) | `40` |
| İş önceliği | `PM_MCP_PRIORITY` (`normal` veya `below_normal`) | `below_normal` |
| İş kaydı saklama | `PM_MCP_KEEP_DAYS` | `30` |
| Test/geliştirme önek | `PM_MCP_POLYMESHER_PREFIX` (JSON listesi) | Yok |
| Codex ortam aktarımı | `env_vars` (`codex_config.toml`) | Yukarıdaki `PM_MCP_*`, `POLYMESHER`, `MTAGWB_MESHER_DIR` değişkenleri |

## Güvenlik modeli

- Her yol `Sandbox` üzerinden geçer. `..`, sembolik bağlantı veya bağlantı noktası ile kök dışına çıkış, UNC yolu ve NTFS alternatif veri akışı reddedilir.
- Depo kökü okunabilir. `calisma_mcp` yazılabilir. `bilesenler\` hiçbir zaman yazılamaz.
- cfg içindeki dosya referansları da aynı kurallara tabidir: okunacak dosyalar okunabilir, yazılacak dosyalar yazılabilir kökte olmalıdır.
- Kabuk yoktur: süreçler `shell=False` ve liste argümanlarıyla başlatılır.
- İşler ayrık (detached) süreçte çalışır. Sunucu MCP stdio borularını alt süreçlere miras bırakmaz.
- `cancel_job` ve `lost` durumu, süreç kimliğini doğrulayarak yalnızca kendi süreç ağacını sonlandırır.
- Sunucu araçları bir silme işlemi yapmaz. Kayıtların temizliği yalnızca sunucunun kendi durum klasörü için, başlangıçta yapılır.

## Windows doğrulama listesi

Kurulumdan sonra aşağıdakileri sırayla kontrol edin:

1. `kur_windows.bat hepsi` tamamlanır ve `--selftest` yeşil olur.
2. Her istemci 31 aracı listeler. Codex, ek bir başlangıç ayarı olmadan 10 saniye içinde başlar.
3. `ornek\swirler_polyMesher` geometrisi (ya da bir persistCAD STEP dosyası) ile gerçek `inspect_geometry` çalışır ve yüzey etiketleri gelir.
4. `ornek\sektor_polyMesher` için `prepare_case` ardından ağ üretimi yapılır; RESULT satırı ve hücre sayısı kayıtla karşılaştırılır.
5. En az 10 dakika süren bir çalışmada (SSAM veya CRM) Codex'te `wait_job` döngüsü varsayılan `tool_timeout_sec` ile çalışır; Claude Code ilerlemeyi gösterir.
6. `cancel_job` sonrası Görev Yöneticisi'nde kalan `polyMesher.exe` süreci olmamalıdır.
7. Çalışma sürerken istemci kapatılır. İşin devam edip etmediği ve başka bir istemcinin `get_job` ile görüp görmediği kaydedilir.
8. Yol adlarında ve günlükte Türkçe karakterler (cp1254 yedeğiyle) doğru görünür.
9. Effective cfg içinde thread sınırı görünür; makine düşük öncelikli çalışırken duyarlı kalır.
10. Milyon hücreli bir ağda kalite işçisinin bellek ve süre tüketimi ölçülür; sunucu duyarlı kalır.
11. opencode sürüm tespiti doğru biçimi seçer; opencode ve Codex kaynakları ve istemleri gösteriyor mu, not edilir. Göstermiyorsa belge araçları (`list_docs`, `read_doc`) kullanılır.

## Sorun giderme

**Codex sunucuyu başlatamıyor ya da zaman aşımı veriyor.** Codex'in varsayılan başlangıç zaman aşımı 10 saniyedir; şablon bunu `startup_timeout_sec = 30` ile yükseltir. Araç zaman aşımı varsayılanı 60 saniyedir; şablon `tool_timeout_sec = 300` kullanır. `wait_job` en fazla `PM_MCP_MAX_WAIT` (varsayılan 50 saniye) bekler, bu yüzden daha uzun işlerde döngü ile çağrılır.

**Codex ortam değişkenlerini sunucuya aktarmıyor.** Codex, MCP sunucularına yalnız sabit bir ortam değişkeni listesini aktarır. Şablon ve `istemci_kaydet.py --client codex`, `PM_MCP_*`, `POLYMESHER`, `PM_MCP_POLYMESHER` ve `MTAGWB_MESHER_DIR` değişkenlerini `env_vars` listesine yazar; böylece Codex'i başlatan kabukta tanımlı değerler sunucuya ulaşır. Betik, `[mcp_servers.polymesher]` içindeki kendi anahtarlarınızı, `.env` değişkenlerinizi ve `.tools.*` alt tablolarınızı korur.

**Codex proje yapılandırmasını okumuyor.** Codex, `<repo>\.codex\config.toml` dosyasını yalnızca güvenilir projelerde okur. Projeyi Codex'te güvenilir olarak işaretleyin ya da `codex-global` kaydını kullanın.

**Claude Code sunucuyu başlatmıyor.** Proje kapsamlı `.mcp.json` sunucuları ilk kullanımda onay ister. Claude Code'da `/mcp` ekranından `polymesher` için onay verin. Onay vermediyseniz araçlar görünmez.

**Türkçe karakterler bozuk görünüyor.** Sunucu `python -I` ile başlar; `-I` kipi `PYTHONUTF8` gibi `PYTHON*` ortam değişkenlerini yok sayar, bu yüzden şablonlarda `PYTHONUTF8` yoktur ve eklemek etkisizdir. Çıktılar sunucu içinde UTF-8 olarak yazılır ve okunur; sorun sürerse polyMesher'ın kendi çıktısının kod sayfasını denetleyin.

**opencode biçimi tanınmadı.** `opencode --version` çalışmıyorsa betik hiçbir dosya yazmaz ve iki şablonun yolunu yazdırır (çıkış kodu `3`). `--opencode-format v1` veya `--opencode-format v2` ile biçimi elle seçebilirsiniz.

**`opencode.json` yorum içeriyor.** Betik yorumları koruyarak birleştiremez; dosyayı değiştirmeden çıkar (çıkış kodu `2`). Yazılması gereken bloğu şablondan elle ekleyin.

**`.bak` dosyaları.** Her değiştirilen dosyanın `.bak` kopyası yanında durur. Yeni bir kayıt çalıştırıldığında önceki `.bak` üzerine yazılır.

**Selftest başarısız.** Çıktıdaki satırlar hangi kontrolün başarısız olduğunu gösterir. En sık neden `polyMesher.exe` yolunun bulunamamasıdır; `PM_MCP_POLYMESHER` ile belirtin.

## Dosyalar

- `run_polymesher_mcp.py`: Giriş noktası (sunucu, `--runner`, `--worker`, `--selftest`).
- `requirements.txt`: `mcp>=2.3,<3`.
- `kur_windows.bat`: Kurulum ve istemci kaydı.
- `istemci_kaydet.py`: İstemci yapılandırmalarını birleştirir.
- `istemci_ornekleri\`: Elle kurulum için şablonlar.
- `gitignore_ekleri.txt`: Kök `.gitignore` için eklenecek satırlar.
- `tests\test_istemci_kaydet.py`: Kayıt betiğinin testleri.


## Claude masaüstü uygulaması

`kur_windows.bat claude-desktop`, sunucuyu `%APPDATA%\Claude\claude_desktop_config.json` dosyasına (`mcpServers.polymesher`) ekler; dosyadaki diğer ayarlar korunur, değişiklikten önce `.bak` yedeği alınır. Ardından Claude uygulamasını tamamen kapatıp (tepsi simgesi → Quit) yeniden açın. Bu bilgisayara bağlı Claude sohbetleri de polyMesher araçlarını (ör. `open_gui`) kullanabilir.


## Otomatik ayar iyileştirme (varsayılan)

Hacim ağı `start_mesh_job` ile istendiğinde sunucu varsayılan olarak **otomatik ayar iyileştirme** yapar (`auto_tune=true`;
tek koşu için `auto_tune=false`, varsayılanı kapatmak için ortam değişkeni `PM_MCP_AUTO_TUNE=0`). `tune_mesh` aynı işi doğrudan başlatır.

1. Temel koşu: kullanıcının cfg'si olduğu gibi.
2. Her koşunun logu ve kayıtları okunur; ölçüler çıkarılır (geçerlilik, sınır ihlalleri, non-ortho, çarpıklık, ortogonal kalite,
   komşu hücre hacim oranı, düzlemsellik, hücre sayısı) ve tek bir puana çevrilir (düşük = iyi; geçersizlik ve ihlaller baskın,
   hücre sayısının 1,6 katını aşması cezalı).
3. Logdaki teşhise göre o ana kadarki en iyi ayarlardan TEK bir değişiklik denenir: hacim geçişi için `maxVolumeRatio 8/5`,
   `volumeSizeScale` ×0,85; non-ortho/çarpıklık/OQ için `faceTetPolish`, `smoothTarget`, `smoothPerturb`. İyileşmeyen geri alınır;
   en iyi ayar değişince reddedilmiş öneriler bir kez daha denenir.
4. **Dokunulmayanlar:** geometri, yamalar, periyodik, katman tanımı, min/maxSize, çıktı yolları. Kullanıcının cfg'si değişmez;
   en iyi ayarlar `<ad>.ayarli.cfg` olarak yazılır.
5. Yürütme: arayüz `open_gui` ile açıksa turlar **arayüzde eş zamanlı** koşar ve her tur arayüz konsoluna `[OTOMATİK AYAR]` satırı
   olarak yazılır; değilse arka planda `_ayar/tur_N/` altında koşar ve en iyi ağ cfg'nin çıktı yollarına kopyalanır. Yüzey ağı
   yeniden kullanıldığından turlar yalnız hacim aşamalarını koşturur.

Sonuç: `get_mesh_result(job_id)` en iyi turu (ve `tune` özetini), `get_job_result(job_id)` bütün turları, teşhisleri ve ayarlı cfg yolunu verir.
