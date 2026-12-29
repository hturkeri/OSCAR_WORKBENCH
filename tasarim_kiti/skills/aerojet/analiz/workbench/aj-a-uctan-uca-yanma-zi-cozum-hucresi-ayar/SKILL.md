---
name: aj-a-uctan-uca-yanma-zi-cozum-hucresi-ayar
description: "Uçtan uca yanma odası zinciri: Çözüm hücresi ayarları (5. adım). Yanma odası için MitCad STEP dışa aktarımından polyMesher ağına, MiHAD Corrected çözüm hücresine ve ölçüme kadar uzanan çok araçlı Workbench iş akışını onay kapılarıyla yürütme."
---

# Uçtan uca yanma odası zinciri — Çözüm hücresi ayarları (5. adım)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-uctan-uca-yanma-zi-amac`, `aj-a-uctan-uca-yanma-zi-zincir`, `aj-a-uctan-uca-yanma-zi-adimlar-ve-kapilar`, `aj-a-uctan-uca-yanma-zi-sema-kurulumu-4-ad`, `aj-a-uctan-uca-yanma-zi-denetimler`, `aj-a-uctan-uca-yanma-zi-sik-hatalar`, `aj-a-uctan-uca-yanma-zi-ornek-ozet-akis`.

- `run_mode`, `nprocs`, `iterations`: öğrencinin verdiği ya da önceki turun değerleri.
- `init_source`: `none` (sıfırdan) ya da geometri az değiştiyse `auto` / `linked` (önceki sonuçtan; Yerel
  Güncelleme). Hangisinin kullanıldığını raporla; çıktı `init_source_used`.
- Önceki turun çözümünü başlangıç yapmak için `solution → solution` bağı (`connect_cells`).
- Fizik kurulumu (FGM tablosu, sınır koşulları, modeller) CFD skill setinin işidir; `vaka("hazirla")` önceki turun
  ayarlarını taşır. MiHAD CFD kurulum penceresi için `mihad-cfd-canli` (CFD skill seti).

### İzleme (7. adım)
- `guncelleme_durumu(update_id)` 40 s bekler; `finished=true` olana dek yinele.
- `tail_cell_log(cell="<çözüm>", lines=40)`; görsel: `watch_cell(cell)`.
- Ara ölçüm: `tur_bekle(tur, iterasyon=500)` (0 yazıldı, 3 koşu durdu, 4 süre doldu) → `tur_kayit` → `olc`.
- Koşuyu durdurmak (`guncelleme_durdur`) ve yeni tur açmak öğrencinin kararıdır.

### Onay gerektiren (özet)
MitCad kaydet / STEP yaz, ağ işini başlat, şemayı uygula (dosya kipinde), `proje_kaydet`, `guncelle` / `update`,
`guncelleme_durdur`, `reset_cell`, `delete_system`, program ayarları, MiHAD CFD'de `initialize` / `calculate`.
Tek bir "evet" yalnız sorulan adım içindir; sonraki yazan adım için yeniden sor.
