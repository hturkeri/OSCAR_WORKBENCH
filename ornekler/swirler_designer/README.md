# Örnek: Swirler Designer + Akış Analizi (Tasarım Araçları)

`olustur.py` bir journal betiğidir. Swirler Designer sistemini kurar, Swirler Tasarımı hücresinden
**Yeni Sisteme Veri Aktar ▸ Akış Analizi (OSCAR)** ile akış zincirini bağlar, Swirler'a bir **İsterler** hücresi
bağlar (araç kutusunda İsterler'i Swirler Tasarımı'nın üstüne bırakmakla aynı; docs/ISTERLER.md), bir Doğrudan
Optimizasyon sistemi ekler ve projeyi `swirler_designer.wbpj` olarak kaydeder.

```bat
.venv\Scripts\python.exe run_workbench.py -B -R ornekler\swirler_designer\olustur.py
rem Swirler hücresi ve geometri de güncellensin (cadquery-ocp gerekir):
set MTAGWB_ORNEK_GUNCELLE=1
.venv\Scripts\python.exe run_workbench.py -B -R ornekler\swirler_designer\olustur.py
```

| Sistem | Ne yapar |
|---|---|
| C İsterler | C1: 9 ister (IST-001 … IST-009), Swirler'ın ister kataloğundan aracın mevcut değerleriyle doldu; IST-001 ve debi isterine kaynak/gerekçe yazıldı. Sınırlar Swirler build'ine `--set req_*=` ile gider; sağ tık ▸ Uygunluk Raporu… → `uygunluk.html/.csv` |
| A Swirler Designer | A1 Swirler Tasarımı: `swirler.json` (ön ayar 0 — CFM56 tipi CR swirl cup). `wb_bridge.py build` → `build\swirler_cfd.step` (CFD akış alanı, yüz adları = yama adları), `swirler_hardware.step`, `results.json` |
| B Swirler soğuk akış | B1 Geometri: A1'in CFD STEP'i olduğu gibi alınır; isimli seçimler STEP yüz adlarından (`inlet`, `outlet`, `wall_swirler`, `wall_plenum`, `wall_chamber`, `wall_nozzle`). B2 Ağ → B3 Kurulum → B4 Çözüm → B5 Sonuçlar (polyMesher ve OSCAR ayarları kullanıcıya kalır) |

Parametre Kümesi'ne Swirler'in yayınladığı 19 tasarım/çalışma girdisi ve 31 çıktısı (ölçülen değerler + `req_*_margin`
ister payları) açılır. İsterler bağlı olduğundan Swirler'ın kendi `req_*` girdileri yayınlanmaz; ister sınırları C1'in
parametreleridir (ör. `IST-001 En büyük dış çap ≤`, `role=requirement`; DOE/optimizasyon değişken listelerinde gizli) ve
C1 çıktıları `İsterler sağlanan` / `İsterler ihlal`. D1 (sekonder açı taraması, debi en büyüklenir) "İsterleri kısıt
olarak ekle" açık: çalıştırınca 9 ister payı `≥ 0` kısıtı olur.

| DP | Değişen | Amaç |
|---|---|---|
| DP0 | — | ön ayar 0 (9 isterin tümü sağlanır) |
| DP1 | Sekonder çıkış açısı α = 65° | swirl sayısı etkisi |
| DP2 | `IST-001 En büyük dış çap ≤` = 35 mm (DP'ye özgü ister) | ister ihlali: `req_max_od_margin` < 0, `İsterler ihlal` = 1, hücreler güncel kalır, uyarı verir |

Kayıtlı projede C1, A1 ve B1 günceldir (Linux, OCP 8.0.1; 9/9 ister sağlanıyor). Tüm DP'ler için **Tüm Tasarım Noktalarını Güncelle**.
Arayüzde aynı şema: Araç Kutusu ▸ **Tasarım Araçları ▸ Swirler Designer**'ı Akış Analizi'nin Geometri hücresine
sürükleyin (bkz. `docs/KULLANIM.md` §3.2).
