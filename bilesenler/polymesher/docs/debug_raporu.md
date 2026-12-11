# Tam debug raporu (`debug on|full`)

polyMesher'ın bir koşuda yaptığı bütün hesaplama adımlarını dosyaya yazan rapor kipi. Amaç: ağ atarken çıkan sorunları
koşunun ekran çıktısını kaybetmeden, aşama ve zaman bilgisiyle okuyabilmek; Claude Code'un (polymesher MCP üzerinden)
raporu okuyup çözüm planı yapabilmesi. Kod: `pm_debug.hpp`; testler: `tests/cpp/debug_tests.cpp`.

## Açma

| Yol | Örnek |
|---|---|
| cfg anahtarı | `debug full` (ya da `debug on`; `debug off` varsayılan) |
| rapor yeri (isteğe bağlı) | `debugFile rapor/benim.log` (`.json` aynı adla yanına) |
| komut satırı | `polyMesher --debug kasa.cfg` (= full), `polyMesher --debug=on kasa.cfg` |
| ortam değişkeni | `PM_DEBUG=full` (Workbench hücreleri ve betikler için) |
| arayüz | Hacim Ağı paneli > **Debug raporu**: kapalı / açık / tam (projeye kaydedilir) |
| MCP | `start_mesh_job(..., debug="full")`, `gui_command(action="set_debug", target="full")` |

Komut satırı ve `PM_DEBUG`, cfg'deki `debug` değerinin önüne geçer.

## Seviyeler

* **on**: `diagnostics full` (yalnız rapor üreten ağır denetimler: gerçekleşen büyüme, dual doğrulama, kenar/yüz oranı,
  yüz geometrisi, kap geçişi raporu) + `PM_PROF` (her zamanlayıcının duvar/CPU süresi ve belleği, aşama içi paralel pay)
  + `PM_MEM=1` (her aşama sonunda bellek / tepe bellek).
* **full**: on + `PM_DIAG` (bütün aşamaların ayrıntılı tanı satırları), `PM_MEM=2`, `PM_BLPROF`, `PM_ORDER_DIAG`,
  `PM_BAD_DIAG`, `PM_YUZEY_TANI`, `PM_FFDIAG`, `MIMESH_TET_ZAMAN`. Koşu yavaşlar.

Kullanıcının ortamda kendisi verdiği bir anahtar olduğu gibi bırakılır (raporda `(kullanici)` diye yazar).

**Ağ değişmez.** Açılan anahtarların hepsi yalnız rapor üretir. Doğrulama: `ornek/sektor.cfg` debug kapalı ve
`--debug` ile koşturulup `points faces owner neighbour boundary` dosyaları bayt bayt karşılaştırıldı (CI'da da
koşar). Debug kapalıyken ekran çıktısı da öncekiyle aynıdır (yalnız süreler değişir).

## Dosyalar

Varsayılan yer çalışma kaydıyla (`polyMesher_kayit.json`) aynı klasördür: OpenFOAM durum klasörü, yoksa Fluent
dosyasının klasörü, yoksa koşunun çalışma klasörü. Arayüz koşuları `<çalışma klasörü>/debug/polyMesher_debug_yuzey.log`
ve `..._hacim.log` yazar (aşamalı çıktı klasörünün dışında; başarısız koşunun raporu da kalır).

### `polyMesher_debug.log`

Programın yazdığı her satır (stdout ve stderr; Gmsh ve MiMesh dahil) değişmeden konsola gider ve buraya önekle yazılır:

```
[+     2.012s o+e PLANAR     ]     result: 42163 faces, 179 above the tolerance ...
```

* geçen süre (programın başından), akış (`out` / `err`; ikisi aynı yere gidiyorsa tek boruyla `o+e`: sıra korunur;
  `dbg` = debug katmanının kendi notu), o an çalışan aşama (`[STAGE] X begin` ile `end/skip/fail` arası).
* Başta `#` satırları: sürüm, komut, çalışma klasörü, açılan anahtarlar ve cfg'nin numaralı kopyası; sonda
  `# son: durum=... cikis_kodu=... hata=... uyari=...`.

### `polyMesher_debug.json` (sema `polyMesher.debug/1`)

| Alan | İçerik |
|---|---|
| `durum` | `calisiyor` / `bitti` / `cikis` / `coktu` |
| `cikis_kodu`, `gecen_s`, `gecis` | çıkış kodu (-1: bilinmiyor/çöktü), süre, layerJunctionThinning geçişi |
| `asamalar[]` | `ad`, `durum` (`calisiyor` `tamam` `atlandi` `basarisiz` `yarim` `coktu`), `basla_s`, `sure_s`, `bellek_mb`, `tepe_mb`, `not` |
| `calisan_asama` | rapor yazıldığında çalışan aşama (çöküşte sorunun yeri) |
| `hatalar[]`, `uyarilar[]` | `{t, asama, metin}` (ilk 400), `*_sayisi` toplam |
| `sonuc` | RESULT satırı |
| `etiketler`, `etiket_son_satirlar` | `[TAG]` başına satır sayısı ve son 30 satır |
| `zamanlayicilar[]` | `{ad, sure_s, oz_s, cagri}` |
| `son_satirlar` | başarısız / çöken koşuda son 200 satır |
| `cfg`, `komut`, `anahtarlar`, `cokme` | girdi ve ortam; çöküş nedeni |

JSON her aşama sınırında yeniden yazılır (önce `.tmp`, sonra yer değiştirme): çöken bir koşuda son aşamanın durumu kalır.
Windows istisna süzgeci ve `std::terminate` işleyicisi raporu `coktu` olarak kapatır.

## Okuma (Claude Code / polymesher MCP)

* `diagnose_debug(job_id | case_dir | path)`: kural tabanlı bulgular (başarısız aşama, hata desenleri, kalite ihlali,
  geçersiz ağ, yavaş aşama, tepe bellek, otomatik onarımlar) ve sıralı çözüm planı.
* `read_debug_report(..., section=summary|stages|errors|warnings|tags|timers|log|cfg|raw_json, stage=, tag=, grep=)`:
  ham kanıt.
* `plan_from_debug` istemi bu ikisini sırayla kullanır.
