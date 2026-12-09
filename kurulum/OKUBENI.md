## MiHAD Workbench — Windows kurulumu (2026.12.07)

**Kurulum:** kurulum exe'si artık depoda değil, GitHub **Releases**'te tek dosya olarak duruyor:
[Kurulum 2026.12.07](https://github.com/hturkeri/OSCAR_WORKBENCH/releases/tag/kurulum-2026.12.07) sayfasından
`MiHAD_Workbench_Kurulum_2026.12.07.exe`'yi indirin ve çalıştırın. SHA-256'yı doğrulamak için exe'yi bu klasöre koyup
`dogrula_ve_kur.bat`'a çift tıklayın (ya da `certutil -hashfile <exe> SHA256`). Depo özel olduğundan indirme için
GitHub'a giriş yapmış olmanız gerekir.

Yönetici yetkisi gerektirmeyen, kullanıcı başına kurulum. **Hiçbir ek paket gerekmez** (Python, MSYS2, Node, Qt, OpenFOAM
kurulu olmasa da çalışır). Sessiz kurulum: `MiHAD_Workbench_Kurulum_2026.12.07.exe /S /D=C:\Yol\MiHAD`.

- Kurulum yeri: `%LOCALAPPDATA%\Programs\MiHAD Workbench` (değiştirilebilir)
- Başlat menüsü: MiHAD Workbench, **opencode (MiHAD)**, **opencode ayari ve sinama**, Kullanım Kılavuzu, Kaldır
- `.wbpj` / `.wbpz` ilişkilendirmesi (yalnız bu kullanıcı); Denetim Masası ▸ Programlar'dan kaldırılabilir
  (`logs/`, `calisma/`, `calisma_mcp/` ve kullanıcı dosyaları korunur)

**İçerik:** gömülü Python 3.11 (PySide6, PyQt5, VTK, OCP, NumPy, SciPy, Matplotlib, PyVista, pyqtgraph, h5py, Cantera,
openpyxl, **mcp 2.3.0**; MSVC çalışma zamanı dahil), OpenFOAM v2106 Windows çalışma zamanı + MS-MPI (app-local),
OSCAR FoamStudio (+ OSCAR Private arayüz kopyası), polyMesher **v33.5** + Gmsh 4.15, **MitCad 0.81** (taşınabilir),
persistCAD (**Qt6/OpenCASCADE DLL'leri artık gömülü**, MSYS2 gerekmez), Swirler Designer. Komut satırı/journal: `mtagwb.bat`.

**opencode:** kurulum, kurulum yollarıyla `opencode.json` yazar: `workbench` (35 araç), `polymesher` (26 araç) ve `mitcad`
MCP sunucuları gömülü Python ile açılır; OSCAR çözücüsü workbench sunucusu üzerinden sürülür. opencode'u Başlat menüsündeki
**opencode (MiHAD)** ile açın (opencode bilgisayarda kurulu olmalı). Ayrıntı: kurulum klasöründe `OPENCODE.md` ve `AGENTS.md`.
Başka klasörlerde de kullanmak için `opencode_ayarla.bat genel`.

**2026.11.30'a göre değişenler:** MitCad eklendi; persistCAD çalışma zamanı gömüldü; polyMesher v33.5 (izdüşüm önbelleği,
hacim oranı düzeltmesi); MCP sunucuları ve opencode yapılandırması; örnek betikleri gömülü Python'u kullanır.

SHA-256 (exe): `27a38b5288e2fe2f95fef791043ed8925ee099473a2db8f9dd4cd6c59644bba8`
