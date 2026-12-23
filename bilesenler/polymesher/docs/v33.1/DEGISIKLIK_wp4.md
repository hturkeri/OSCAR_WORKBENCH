# DEGISIKLIK_wp4 - CHECK kuralları ve onarım puanı (gen5 planı WP4 / K4)

Dal `fix/gen5-wp4` (taban `fix/gen5` 8630428). Sınıf A: geçerli ağlarda mesh dosyaları, varsayılan log ve kayıt v33 ile bayt bayt aynı.

## Ne değişti

1. **`pm_topocheck.hpp` (yeni)**: `ptc::fewFaceCells`, `ptc::cellFaceCounts`, `ptc::boundaryTopo` ([TOPOCHECK] sayımı, `report()`
   içinden taşındı, kod aynen; ek olarak çift yüzlerin yüz numaralarını döndürür), `ptc::parseGmshInvalid`.
2. **4'ten az yüz kuralı** (`polyMesher.cpp`): `Quality::nFewFaces` (struct Quality), `valid()` bunu da ister; `checkQuality` hücre bayrak
   döngüsünde sayar ve `q.bad[c]=1` işaretler; `QualityTracker` aynı kuralı `cellFlags`'te uygular, sayıyı `reflag()`'te bir kez hesaplar
   (topoloji izleyici ömrü boyunca sabit), `make()` aktarır; `PM_VERIFY` karşılaştırmasına `nFewFaces` eklendi. `report()` yalnız
   `nFewFaces > 0` iken `ERROR: N cell(s) with fewer than 4 faces` + ilk 5 hücrenin numarası/konumu + `[CHECK] yuz_az_hucre=N` yazar.
3. **Topoloji hataları puana girer**: ana akışta `JT / AUTO-SURF / AUTO-BL` bloklarından önce `ptc::boundaryTopo` (yalnız `B.active`)
   hesaplanır; `topoPen = nFewFaces + topoloji kusuru`; JT puanı `1000*(negVol+negPyr+topoPen)+nBadF`, AUTO-SURF ve AUTO-BL puanı
   `... + 1000*(negVol+negPyr+topoPen) + nBadCells`. Çift yüzlerin hücreleri AUTO-BL "katmana değen başarısız hücre" (nearBl) ölçütünde
   başarısız sayılır. Karar satırlarına (AUTO-SURF / AUTO-BL) yalnız `topoPen > 0` iken `, cells with fewer than 4 faces N, topology
   defects M` eklenir. Sonuç `report()`'a geçirilir (sayım iki kez yapılmaz); AUTO-BL "pass 1 restored" dalında geçersiz sayılır
   (`topoPreValid=false`, report yeniden hesaplar).
4. **Göreli sıfır hacim: yalnız rapor** (`relativeVolume`): `V/köşegen³` ve `V/A_max^1.5` en küçükleri, hücre numaralarıyla. Eşik yok.
   Satır `[CHECK] hacim_goreli_min=… hucre=… hacim_alan_orani_min=… yalniz_rapor=evet` yalnız `diagnostics full` ya da geçersiz ağda.
5. **Gmsh "elements remain invalid" uyarısı**: `GmshInvalidCapture` (RAII, `gmsh::logger::start/get/stop`) iki `generate(2)` çağrısını
   (geçiş 1 ve geçiş 2) sarar; konsol çıktısı değişmez (uyarı satırları Gmsh'ten aynen basılmaya devam eder). Uyarı varsa
   `[SURFACE] gmsh_gecersiz_eleman yuz=S adet=N gecis=P ...` yazılır. Tetikleyici değil.
6. **Kayıt** (`polyMesher_kayit.json`): `kalite_ek` {`yuz_az_hucre`, `topoloji_kusuru`, `hacim_goreli_min`, `hacim_goreli_hucre`,
   `hacim_alan_orani_min`, `hacim_alan_orani_hucre`, `yalniz_rapor`} ve `gmsh_gecersiz_eleman` [{gecis, yuz, adet}] yalnız değer varken;
   geçerli ağda kayıt değişmez. Ham JSON blok olarak `run.extra`'ya yazılır (pmgui okuyucuları bilinmeyen anahtarı yok sayar; pytest geçti).
7. Test kancası (yalnız `PM_TEST_HOOKS=1`): `PM_TOPO_FORCE=n` puana n topoloji kusuru ekler (akışı geçersiz ağ olmadan sınamak için).

Dokümanlar: `docs/kalite_metrikleri.md` §9, `DERLEME.txt` (CHECK kuralları maddesi).

## Doğrulama

* **REG-A** (`--ref /home/claude/pm_v33`, 1 ve 2 iş parçacığı, `--is-dizini /tmp/wp4_is`): kutu_silindir, keskin_kama, kama_aralik,
  aralik_1x, basamak, boru, l_kanal, ince_plaka, kutu_tum_duvar + `kutu_silindir_first`, `boru_first` (son ikili: 11 vaka x 2 = 22 OZDES);
  ara derlemede ayrıca `ince_plaka_first`, `keskin_kama_first`: hepsi `SONUC: fark yok` (8 dosya + günlük). Hepsi katmanlı (B.active), yani
  `boundaryTopo` önhesabı da çalıştı.
* **kutu_300k** (2 iş parçacığı): `SONUC: fark yok`.
* **tests/cpp/topocheck_tests.cpp**: 31/31 PASS (2 / 3 yüzlü hücre, tet = 4 yüz bayraklanmaz, çift yüz duvar / iç, tekrarlı nokta, açık
  kenar, iki bölge, Gmsh uyarı ayrıştırma).
* **pytest** (PyQt5 gerektiren 5 GUI dosyası ortamda yok, atlandı): 307 geçti, 33 atlandı; yeni `test_cells_with_fewer_than_four_faces_are_invalid`.
* **MinGW** `x86_64-w64-mingw32-g++-posix -fsyntax-only -O2 -std=c++17 -fopenmp polyMesher.cpp`: temiz.
* **gen5 r2 (v33 çıktısı, `/home/claude/gen5/r2/foamCase`)**: `ptc::fewFaceCells` = **2** (hücre 11815, 807725; ikisi de 2 yüzlü, `kontrol`
  aracının `cellnf` çıktısıyla aynı), `boundaryTopo`: çift yüz = 2 (dupWall 0), manifold dışı 0, ters yönlü 0, bölge 1. Yani v33'te
  `valid=false` (topoOk) olan ağın puanı artık 1000 × (2 + 2) = 4000 olur. 960 k hücrede sayım ≈ 2.7 s (okuma dahil).
* **Gmsh uyarısı**: gen5 geometrisi, faceSize walls 3, `surfaceOnly`: konsolda `Warning : 2 elements remain invalid in surface 78 / 147`
  aynen duruyor, ardından iki `[SURFACE] gmsh_gecersiz_eleman` satırı (gecis=2).
* **Puan yolu**: `PM_TEST_HOOKS=1 PM_TOPO_FORCE=1` boru vakasında AUTO-BL satırında `cells with fewer than 4 faces 0, topology defects 1`.
* `diagnostics full` boru: `[CHECK] hacim_goreli_min=4.2e-07 hucre=3068 ... hacim_alan_orani_min=0.0789` (geçerli BL ağı: rapor, kural değil);
  kayıtta `kalite_ek`.

## Kalan riskler / açık

* Tam gen5 koşusu yapılmadı (planın WP7 matrisi); WP2 ile `13092–13145` (AUTO-SURF puanı) bölgesinde birleştirme çakışması beklenir:
  WP4 yalnız `topoPen` terimini ve `topoNote` biçim argümanını ekledi.
* Puan açıklama metinlerindeki ("score = 1e9 x open cells + ... + cells beyond the limits") formül metni topoloji terimini anmıyor
  (yalnız `topoPen>0` iken değişen karar satırına not düştü); geçerli ağ logunu korumak için bilinçli.
* `nFewFaces` hücreleri nokta taşıyan onarımla giderilemez; `autoBlLocalRepair` bu hücreleri `bad` görür ama iyileştirmez (puan hiç artmaz,
  geri alınır). Çift yüzün kendisini kaldıran bir onarım WP3'ün (buildDual) işi.
* AUTO-BL "birleşim inceltme" geçişi dual/yüzey kusurunu düzeltmez; topoloji kusuru tek başına AUTO-BL'yi `nearBl` koşulu (katmana değen hücre)
  sağlanırsa tetikler, aksi halde "none of its failing cells is a layer cell" satırı yazar (yalnız zaten geçersiz ağlarda).
* `[TOPOCHECK]` önhesabı yalnız `B.active` akışında; katmansız koşuda puan zaten kullanılmıyor (AUTO-BL / AUTO-SURF `B.active` kapılı; WP2 bunu açacak).
* Göreli hacim eşiği için veri: bu pakette yalnız boru (4e-7 / 0.079) ölçüldü; CRM + gen5 dağılımı WP7'de.
