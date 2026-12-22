# Gömülü bileşenler

MTAG Workbench'in açtığı bileşen yazılımları bu klasöre kopyalanmıştır. Workbench bunları varsayılan olarak buradan
kullanır (Araçlar ▸ Seçenekler ▸ **Varsayılana dön**). Bu klasördeki dosyalar bileşenlerin kendi dosyalarıdır.
Workbench bu dosyaları değiştirmez.

Kopyalama tarihi: **2026-11-28**

| Klasör | Kaynak (özgün konum) | İçerik |
|---|---|---|
| `persistcad\` | `%USERPROFILE%\Downloads\designLoop\components\persistcad` | `build-clang64\bin` → `bin\` (persistcad.exe, persistcad_runner.exe, pc_mkapp.exe, pc_kesit.exe, pc_drawing_cli.exe), `build-clang64\share` → `share\` (exe'ler `..\share` klasörüne göreli bakar), ayrıca `src\`, `docs\`, `samples\` |
| `polymesher\` | `%USERPROFILE%\Downloads\Claude_Mesher_BL` | polyMesher.exe, gmsh-5.0.dll, polymesher_gui.py, pmgui\, scdoc_cad\, *.hpp, polyMesher.cpp, run.bat, tools\, tests\, docs\, `ornek\` (yalnız örnek geometri). `.venv`, `yedek_*` ve örnek çıktıları kopyalanmadı. |
| `mihad_corrected\` | ayrı kurulum (WB-025) | **Etkin tek CFD çözücüsü** (OpenCFD v2106). GUI\, openfoam\. `bilesenleri_guncelle.bat` dokunmaz. |
| `oscar\` (emekli; eski projeler ve ortak dosyalar) | `%USERPROFILE%\Downloads\designLoop\components\solver` | GUI\ (run_foamstudio.py, foamstudio\), openfoam\ (bin, mpi, etc), fgm\, packaging\ ... |
| `swirler\` (2026-11-29) | `%USERPROFILE%\Downloads\designLoop\components\cad` | Swirler Designer (Tasarım Araçları): app.py, gui\, swirler\, tools\ (`wb_bridge.py` = Workbench köprüsü), tests\. `.venv` ve `__pycache__` kopyalanmadı. Workbench için yapılan değişiklikler (isterler, köprü, `--wb-save` kipi) kaynağa da taşındı. |
| `mitcad\` (2026-12-05) | github.com/mitcad/Mitcad (MIT lisansı) | MitCad 0.81.0 — ikinci Geometri motoru (**Geometri (MitCad)** şablonu): `uygulama\bin` (mitcad.exe, mitcad-cli.exe; resmi taşınabilir Windows sürümü, Qt/OCCT DLL'leri yanında), `kaynak\` (git deposu, geliştirme), `mitcad_indir.bat`. Workbench deposuna girmez (.gitignore); ayrıntı `mitcad\OKUBENI.md`, `docs\MITCAD_ENTEGRASYON.md`. `bilesenleri_guncelle.bat` bu klasöre dokunmaz. |

## Dışarıda kalan bağımlılıklar

- **persistCAD çalışma zamanı:** exe'ler MSYS2 CLANG64 DLL'lerine (Qt6, OpenCASCADE) bağlıdır. Bu DLL'ler
  kopyalanmadı. Workbench persistCAD'i çalıştırırken `%USERPROFILE%\msys64\clang64\bin` klasörünü PATH'e ekler.
  MSYS2 başka bir yerdeyse Seçenekler ▸ Ek seçenekler alanına `{"msys_dir": "D:\\msys64"}` yazın.
- **Python paketleri:** polyMesher arayüzü (PyQt5, vtk) ve FoamStudio (PySide6, vtk, pyvista) Workbench'in kendi
  `.venv` ortamında çalışır. Workbench klasöründeki `install_windows.bat` dosyası bunları kurar.

- **Swirler Designer:** `cadquery-ocp`, `matplotlib`, `PyQt5`, `vtk`, `numpy` Workbench `.venv` ortamına
  `requirements-swirler.txt` ile kurulur (`install_windows.bat`). Kurulum başarısız olursa Workbench yine çalışır;
  yalnız Swirler Tasarımı hücresi "bileşen eksik" uyarısı (!) verir. Başka bir Python için Seçenekler ▸ Swirler
  Designer Python.

## Güncelleme

**Kendiliğinden eşitleme:** Workbench açılışta (ve Araçlar ▸ Bileşenleri Derle ve Güncelle ile) geliştirme
klasörlerindeki değişen dosyaları buraya kopyalar. `swirler\` için kurallar daha sıkıdır
(`swirler\.wb_sync_manifest.json`, dosya başına kaynak ve paket SHA-256'sı): kaynaktaki bir dosya yalnız pakette
yoksa ya da son eşitlemeden beri kaynakta değişmiş **ve** paket kopyası o sırada kaynakla aynıymış/değişmemişse
kopyalanır. İçeriği iki tarafta da aynı olan dosya "eşit" sayılır. Paketteki kopya Workbench için değiştirilmiş ve
kaynak da değişmişse dosya **kopyalanmaz**, Mesajlar paneline uyarı yazılır (değişikliği elle birleştirin).
Kaynak klasör Seçenekler ▸ Ek seçenekler `{"swirler_dev_dir": "..."}` ile değiştirilebilir.

### Elle güncelleme

Özgün klasörlerde yeni bir sürüm derlendiyse Workbench'i ve bileşen pencerelerini kapatın, ardından bu klasördeki
`bilesenleri_guncelle.bat` dosyasını çalıştırın. Dosya `robocopy /MIR` ile yukarıdaki kaynaklardan kopyalar.
`.venv` klasörlerine dokunmaz. polyMesher için `yedek_*` klasörlerini ve örnek çıktılarını atlar. Farklı kaynak
klasörleri için çalıştırmadan önce `PC_SRC`, `PM_SRC` ve `OSCAR_SRC` ortam değişkenlerini tanımlayın. Güncelledikten
sonra bu dosyadaki tarihi değiştirin.

`bilesenleri_guncelle.bat` (robocopy /MIR) `swirler\` klasörüne dokunmaz: `/MIR` paketteki Workbench
değişikliklerini silerdi. Swirler Designer yalnız yukarıdaki manifestli eşitlemeyle güncellenir.
