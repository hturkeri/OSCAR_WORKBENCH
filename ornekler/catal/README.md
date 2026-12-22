# Örnek: boru çatallanması — 2. kata %30 hava, orifis çapı optimizasyonu

> Kayıtlı `.wbpj` ve aşağıdaki sonuçlar emekli MiHAD CFD (OSCAR) ile üretildi ve açılmaya devam eder. `olustur.py` artık projeyi
> MiHAD Corrected ile kurar: A Geometri (persistCAD) → B Akış Analizi (MiHAD); bu yeni zincir gerçek çözücüyle henüz koşulmadı.

Proje: `catal.wbpj` (kaydedilmiş, çözülmüş). Workbench → Dosya → Aç → `ornekler\catal\catal.wbpj`.

**Problem:** Ø100 mm ana hattan 5 m/s gelen hava (ṁ = 0.0481 kg/s), girişten 500 mm sonra ana hatta dik Ø50 mm hatla
800 mm yukarıdaki 2. kata dağıtılıyor. Hedef: 2. kata giden debi = girişin %30'u. İki çıkış 0 Pa (yerçekimi yok).

**Neden orifis:** Çıkışlar eşit basınçta iken hava çoğunlukla düz devam ediyor: yan hat çapı d = 50 mm'de %4.9,
d = 80 mm'de %8.6. %30 için ana hattın kısılması gerekiyor — tesisattaki dengeleme damperi/orifisi gibi, çatalın
akış aşağısında (x = 900 mm) 5 mm kalınlığında orifis halkası eklendi; değişken iç çapı `do`.

**Şema:** A Akış Analizi (persistCAD `catal.pcad` → polyMesher ~100 bin hücre, `duvar`da 3 sınır tabakası →
OSCAR simpleFoam k-ω SST → Sonuçlar), B Doğrudan Optimizasyon (Nelder–Mead, do ∈ [25, 100] mm, amaç |oran − 0.30|).
Adlandırılmış seçimler: inlet, outlet_ana, outlet_kat2, duvar (orifis yüzleri varsayılan `walls` duvarı).

## Optimizasyon geçmişi (11 değerlendirme, 34 dk, 2 çekirdek)

| do [mm] | 2. kat oranı | Giriş basıncı [Pa] |
|---|---|---|
| 41.25 | 0.585 | 156.4 |
| 50.63 | 0.455 | 98.6 |
| 60.00 | 0.340 | 56.7 |
| 62.34 | 0.311 | 48.4 |
| 62.93 | 0.304 | 46.4 |
| **63.22** | **0.301** | **45.5** |
| 63.52 | 0.297 | 44.5 |
| 64.10 | 0.291 | 42.8 |
| 64.69 | 0.285 | 41.3 |
| 69.38 | 0.239 | 29.3 |
| 78.75 | 0.149 | 13.6 |

**Sonuç:** do ≈ 63.2 mm → 2. kat 0.01446 kg/s (%30.1), ana hat 0.03361 kg/s, giriş basıncı 45.5 Pa. Bu tasarım
projenin geçerli noktası (DP0) olarak çözülüp kaydedildi.

## Bağımsız denetim (özet)
- Kütle korunumu her noktada ≤ %0.09; giriş debisi analitik ρVA'dan %0.08 farklı (yama çokgen alanı). Geçti.
- Oran–do ilişkisi monoton ve fiziksel; giriş basıncı orifis + T kayıplarıyla aynı mertebede. Geçti.
- Yakınsama şüpheli: kalıntılar ~200. iterasyondan sonra bir bantta salınıyor (p ~4e-2), 1e-4 ölçütü sağlanmıyor;
  oran 1000 ile 1400 iterasyon arasında ~0.001 değişiyor. Optimum "do = 63.2 ± 0.1–0.3 mm, oran 0.30 ± 0.01" diye
  okunmalı.
- Ağ bağımsızlığı yapılmadı (tek ağ ~100 bin), yerçekimi/yükseklik yok, orifis yüzlerinde sınır tabakası yok.
  Kesin tasarım için: son 200–300 iterasyonun ortalaması, 2–3 ağ seviyesi ve 3000 iterasyonla do = 63.2 doğrulaması.

Hesap: 2026-11-29, bulut Linux (aynı kaynaklardan persistCAD + polyMesher v30, OpenFOAM v1912). Windows'ta OSCAR v2106
ile yeniden çözüldüğünde küçük farklar beklenir. Projeyi baştan kurmak: `python run_workbench.py -B -R ornekler\catal\olustur.py`.
