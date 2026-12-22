# Örnek: persistCAD'de çizilmiş boru — persistCAD → polyMesher → OSCAR, parametrik

> Kayıtlı `.wbpj` ve aşağıdaki sonuçlar emekli MiHAD CFD (OSCAR) ile üretildi ve açılmaya devam eder. `olustur.py` artık projeyi
> MiHAD Corrected ile kurar: A Geometri (persistCAD) → B Akış Analizi (MiHAD); bu yeni zincir gerçek çözücüyle henüz koşulmadı.

Proje: `boru_ornek.wbpj` (A: Akış Analizi). Çalıştırma: `ornek_boru_calistir.bat` (tüm DP'ler, `sonuclar.csv`) ya da
Workbench → Dosya → Aç → Parametre Kümesi → Tümünü Güncelle.

**Geometri (`boru.pcad`, persistCAD):** XZ düzleminde dikdörtgen profil (yarıçap D/2 × boy L), V ekseni etrafında 360°
döndürme → Ø D × L silindirik akış hacmi. Adlandırılmış seçimler: `inlet` = Boru_Don.rev.e10 (z = 0 diski),
`outlet` = Boru_Don.rev.e12 (z = L diski), `yan` = Boru_Don.rev.e11 (silindir). Kalıcı yüz adları sayesinde D/L
değişince seçimler kendiliğinden doğru yüzde kalır. Parametreler: D = 50 mm, L = 500 mm. İmalat denetimi kapalı
(akış hacmi). Geometri hücresine çift tık → persistCAD bu belgeyle açılır; Ctrl+S ile kaydedip kapatınca geometri ve
aşağı akış kendiliğinden güncellenir.

**Ağ:** polyMesher, maxSize 4 mm, minSize 0.5 mm, `yan` üzerinde 3 sınır tabakası. Yamalar persistCAD'in adlarından
(STEP yüz adları + geometrik eşleme, aşağıya bakın).
**Kurulum:** simpleFoam, k-ω SST, hava ρ = 1.225; inlet 2 m/s (yüzeye dik), outlet 0 Pa; raporlar p_inlet, p_outlet,
mdot_inlet. **Çözüm:** en çok 800 iterasyon, kalıntı 1e-4, 2 işlemci.
**Türetilmiş:** P12 Darcy sürtünme katsayısı f = Δp / ((L/D)·½ρV²).

## Doğrulama (2026-11-28, bulut Linux: aynı kaynaklardan derlenen persistCAD + polyMesher v30, OpenFOAM v1912)

| DP | D [mm] | L [mm] | Hücre | OQ min | İter. | Δp [Pa] | ṁ [kg/s] | f |
|---|---|---|---|---|---|---|---|---|
| DP0 | 50 | 500 | 41 040 | 0.203 | 157 | 1.429 | 0.004806 | 0.0583 |
| DP1 | 40 | 500 | 29 920 | 0.215 | 154 | 1.802 | 0.003074 | 0.0588 |
| DP2 | 60 | 500 | 53 347 | 0.202 | 163 | 1.182 | 0.006923 | 0.0579 |
| DP3 | 50 | 1000 | 81 222 | 0.201 | 226 | 2.099 | 0.004806 | 0.0428 |

Hepsi yakınsadı, 4 DP toplam 77 s. Denetim: ṁ = ρVπD²/4 analitikle aynı (DP0 0.004810); ṁ D² ile ölçekleniyor.
f, L/D = 10'da giriş bölgesi etkisiyle Blasius'un (Re ≈ 6 700 → 0.035) üstünde; L/D = 20'de (DP3) ona yaklaşıyor.
Ham tablo: `dogrulama_sonuclari_linux.csv`. Windows'ta (OSCAR v2106 çalışma zamanı) sayılar küçük farklarla aynı olmalı.
