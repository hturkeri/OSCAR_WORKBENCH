---
name: cad
description: Yeni Aerojet turunun CAD modelini önceki turdan üretir, STEP yazar, kuralları ölçer ve kesit resmini gösterir.
argument-hint: "<yeni tur no> <değişecek ölçüler>"
disable-model-invocation: true
---
# /cad

İstek: $ARGUMENTS

1. `..\.venv\Scripts\python.exe komut\tur.py yeni N --onceki M`. Klasör: `..\calisma_mcp\swirler_dudak_yuvarlatma\turN` (önceki çizim betiğinin kopyası ve `plan.md`).
2. `plan.md`: ölçülen sorun, değişecek ölçüler, beklenen sonuç. Sonra `turN_yap.py` içinde yalnız bu ölçüleri değiştir. Sık değişenler: `BIRINCIL_X` (birincil delik x), `R` varsayılanı (swirler uç yarıçapı), `KIR` ve `P1` (kanal cidarı), `P('OL4_d',…)` / `P('IL4_d',…)` (seyreltme delikleri), `SW_Vane_N`, `SW_Vane_angle`, `SW_Vane_l`. Baştaki açıklamada önceki turdan farkları güncelle.
3. MitCad derlemesi, ağ ya da çözücü çalışmıyorsa üret (yaklaşık 3 dakika):
   `..\.venv\Scripts\python.exe ..\calisma_mcp\swirler_dudak_yuvarlatma\turN\turN_yap.py`
   Çıktılar: `turN.mitcad`, `cc.step`, `b.json`. "HATALI OZELLIK" çıkarsa dur ve satırı göster; köşe filetosu (F208/F209) hatasında R'yi 0,01–0,05 mm kaydırmak işe yarar.
4. `py -3.11 komut\kural_denetle.py N`, uygunsa `py -3.11 komut\kesit.py N M`.
5. `turN\kesit.png` dosyasını aç, gözle denetle (sac kopuk mu, bilezik kalmış mı, kanat cidara değiyor mu) ve kullanıcıya göster. Ölçü tablosuyla birlikte onay iste.

Kaynak model `tur10\tur10.mitcad` salt okunurdur. Önceki turların dosyalarını değiştirme.
