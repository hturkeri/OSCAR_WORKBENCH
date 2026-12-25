# DEGISIKLIK_f5 (dal feat/f5, taban main c651651): cadFeatures GUI anahtari ve dokumanlar

Surum notu (SURUM_NOTLARI_v33.2.txt) bilerek yazilmadi: entegrasyonda (F6) yazilacak. C++ kaynagina dokunulmadi.

## GUI / cfg
- pmgui/run_settings.py: VOLUME_DEFAULTS["cadFeatures"] = True; normalize_volume bool; TIPS["cadFeatures"];
  volume_cfg_lines yalniz `cadFeatures off` yazar (varsayilan on: satir yok, eski projelerin cfg'si bayt esit;
  proje dosyasinda anahtar yoksa on okunur). `effects`'e girmez: her yontemde (BL-once, legacy, katmansiz) etkili, gri olmaz.
- polymesher_gui.py: default_state aynasi, Yuzey paneli gelismis ayarlarda `chk_cad_features` (featureEdges satirinin altinda),
  durum yukleme / toplama, sinyaller (_options_changed, parametre izleme T_VOLUME).
- pmgui/rev_deps.py: "cadFeatures": V (yalniz hacim eskir; yuzey ve cfg'de yuzey calistirmasina yazilmaz).

## Testler
- tests/test_run_settings.py: anahtar listeleri, `cadFeatures off` vakalari, yeni test_cad_features_is_written_only_when_off_in_every_method
  (varsayilan satir yok, effects'te yok, katmansiz/legacy'de off yazilir, eski proje on okunur), acik-varsayilan testine "cadFeatures on".
- tests/test_ayar_gui.py: test_cad_features_checkbox_writes_only_off + stale testine cadFeatures (PyQt5 ister; ortamda yok, calistirilamadi).

## Dokumanlar
docs/ayar_gui.md (tablo + stale), docs/bl_once_mimari.md (§5 kural + iğne koruması + [FEAT] sayaci, §6 sektor sinirlari),
docs/yuzey_iyilestirme.md (§6 "pürüzsüz dikis ozellik olmaz" v33.1 / cadFeatures off olarak isaretlendi, v33.2 maddesi, cfg tablosu, madde 6 "cad siniflamasi uygulanmadi"),
docs/yuzey_denetim.md (A.7 v33.1 notlari), docs/tet_poly_donusum.md (yeni bolum), docs/ozellik_envanteri.md (5.33), DERLEME.txt (anahtar aciklamasi).
F2 dalinda DERLEME.txt / docs degisikligi yok (git diff c651651..F2 yalniz kaynak + test), cakisma beklenmez; `pm_surf.hpp:785` alintisi docs'ta
bulunmadi (yalnizca yukaridaki cumleler duzeltildi). Dokuman metni alt ajansiz, elle yazildi.

## Test sonuclari
`python3 -m pytest tests --continue-on-collection-errors`: 326 gecti, 83 atlandi, 1 toplama hatasi (tests/test_buyuk_mesh_gui.py: PyQt5 yok, f5'ten once de var).
Atlananlar: PyQt5/vtk/X ekrani gerektirenler (test_ayar_gui dahil) ve ./polyMesher + run/kutu_silindir.step gerektirenler (STEP dosyasi yok).
Mantik GUI'siz test_run_settings'te sinandi.
