# Örnek: swirler soğuk akış — parametrik çalışma

> Kayıtlı `.wbpj` emekli MiHAD CFD (OSCAR) ile kuruldu ve açılmaya devam eder. `olustur.py` artık projeyi MiHAD Corrected ile kurar.

Geometri `Claude_Mesher_BL\ornek\swirler.scdoc` (SpaceClaim). Proje: `swirler_ornek.wbpj`.

| Sistem | Ne yapar |
|---|---|
| A Dış Veri | `swirler.scdoc` → polyMesher'in `scdoc_cad` okuyucusuyla `geometry.step` (mm) + yüz kimlikleri; adlandırılmış seçimler: inlet, outlet, plenum_wall, chamber_wall, swirler_wall |
| B1 Geometri | A1'den veri aktarımı (STEP olduğu gibi geçer) |
| B2 Ağ | polyMesher; şablon `ornek\swirler_polyMesher\mesh.cfg` ile aynı (BL 3 katman, local boyutlandırma). Yamalar `--tessellate … face_identities.txt` → `MATCH` satırlarıyla adlandırılmış seçimlerden |
| B3 Kurulum | OSCAR/FoamStudio CaseModel: simpleFoam, k-ω SST, hava ρ=1.225; inlet hız (yüzeye dik), outlet 0 Pa; raporlar p_inlet, p_outlet, mdot_inlet |
| B4 Çözüm | 1500 iterasyon üst sınırı, kalıntı ölçütü 1e-4, 4 işlemci (mpiexec) |
| B5 Sonuçlar | p_inlet, p_outlet, pressure_drop = p_inlet − p_outlet, mdot_inlet |

Parametreler: P1 azami hücre boyutu [mm], P2 katman sayısı, P3 giriş hızı [m/s], P4 iterasyon üst sınırı → çıktılar P5–P12,
türetilmiş P13 = K = Δp / (0.5·ρ·V²).

| DP | Değişen | Amaç |
|---|---|---|
| DP0 | — (maxSize 4.825, 3 katman, 10 m/s) | taban |
| DP1 / DP2 | V = 5 / 15 m/s | hız taraması (K'nın Re ile değişimi) |
| DP3 | maxSize 3.5 mm | ağ bağımsızlığı |
| DP4 | 5 katman | sınır tabakası duyarlılığı |

Çalıştırma: `ornek_swirler_calistir.bat` (başsız, tüm DP'ler, `sonuclar.csv` yazar) ya da `run_windows.bat` → proje aç →
Parametre Kümesi → **Tümünü Güncelle**. İşlemci sayısını Çözüm hücresinin Özellikler'inden ya da P4 yanında açığa çıkarılan
parametreyle değiştirin. Projeyi yeniden kurmak için `swirler_ornek.wbpj` ve `swirler_ornek_files` silinip
`python run_workbench.py -B -R ornekler\swirler\olustur.py` çalıştırılır.

Doğrulama (2026-11-28, Linux'ta gerçek polyMesher v30 derlemesi + gerçek FoamStudio CaseWriter): A1→B3 zinciri hatasız;
DP0 253 347 hücre (OQ min 0.200), DP3 276 102, DP4 311 306; vaka dosyaları her DP'de doğru hız ve katmanla yazıldı.
Çözüm adımı yalnız Windows'taki OSCAR OpenFOAM çalışma zamanında çalışır, burada koşulmadı.
