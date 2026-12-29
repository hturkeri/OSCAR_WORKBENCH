---
name: soguk
description: Ağı hazır Aerojet turu için Workbench'te yeni CFD hücresi kurar, koşuyu başlatır ve sprey başlamadan önceki soğuk akışı it. 500'de ölçer.
argument-hint: "<tur no>"
disable-model-invocation: true
---
# /soguk

Tur: $ARGUMENTS

Tek koşu kurulur: ilk 500 iterasyon spreysizdir (soğuk akış), sonra sprey ve patch kendiliğinden başlar. Tur 12 böyle kuruldu. Yeniden başlatma ya da alan aktarımı yoktur.

**Kur** (workbench MCP; proje `..\proje.wbpj`, MiHAD penceresi açıksa değişiklikler orada görünür)
1. `add_system(template_id="external_data", title="Tur N: tam ağ")`; ilk hücresine `set_cell_settings(settings={"path": "<…>/turN/ag/foamCase", "copy": true})`.
2. `add_system(template_id="mihad_corrected", transfer_from=<ağ hücresi>, title="Tur N: 370 kPa, 85 g/s")`. Başlık "Tur N" ile başlamalı, betikler turu bundan bulur.
3. Çözüm hücresine: `{"run_mode":"parallel","nprocs":6,"init_source":"none","init_geometry_follow":"off","iterations":3000}`. `init_source: none` zorunludur: önceki sonuçtan alan uyarlanmaz.
4. `save_project`. Sonra `..\.venv\Scripts\python.exe komut\vaka.py hazirla N --onceki M`: önceki turun ayarlarını ve FGM tablosunu yeni, boş Kurulum klasörüne koyar.
5. Ağ hücresini, ardından Kurulum hücresini `update(scope="cell", target=…)` ile güncelle ve `get_update_status` ile bitişini bekle.
6. `vaka.py kontrol N` 0 dönmeli. Uymayan satır varsa çözücüyü başlatma.

**Başlat ve ölç**
7. `tur.py durum`: başka koşu yok, boş disk ≥ 10 GB. Çözüm hücresini `update` ile başlat. Günlükte ilk iterasyonlar görünsün, artıklar sonsuz ya da nan olmasın.
8. `..\.venv\Scripts\python.exe komut\vaka.py bounded N`. Bunu it. 500'den önce yap; günlükte `fvSchemes` dosyasının yeniden okunduğunu doğrula. Düzeltme sınanmamıştır, sonuçta bunu yaz.
9. `tur.py bekle N --it 500` komutunu arka planda çalıştır (`--dk 180`). Yaklaşık süre için günlükteki iterasyon süresini kullan.
10. Kayıt gelince `olc` adımını it. 500 için uygula. it. 700 yazılınca bu kayıt silinir, bekletme.
11. Bak: swirler payı (%22–27 hedef), statik kayıp (< %5 hedef), kütle farkı, eksende geri akış, swirler kanalına geri debi, üst/alt simetri. Hedefleri Claude seçti; dışında kalırsa söyle. Koşuyu durdurmayı ancak kullanıcı isterse yap; `cancel_update` naziktir, sonucu yazıp durur.
