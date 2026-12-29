---
name: degerlendir
description: İki Aerojet turunun ya da kaydının ölçülmüş sonuçlarını karşılaştırır ve değişikliğin işe yarayıp yaramadığını söyler.
argument-hint: "<tur ya da kayıt> [karşılaştırılacak kayıt]"
---
# /degerlendir

İstek: $ARGUMENTS (ikinci kayıt yoksa önceki turun aynı türden, en yakın iterasyondaki kaydı)

1. `..\.venv\Scripts\python.exe komut\tur.py karsilastir "Tur M itA" "Tur N itB"`. Soğuk kayıt soğukla, reaktif reaktifle karşılaştırılır. Tur 8 ve öncesinin şartları farklıdır: yalnız payları ve yüzdeleri karşılaştır.
2. İki kesit resmini aç, akışa gerçekten bak: geri dolaşım üstte ve altta benzer mi, birincil jetler eksene ulaşıyor mu, kanala sıcak gaz giriyor mu, zengin bölge ve alev nerede.
3. `turN\plan.md` içindeki beklenen sonuçları ölçülenle tek tek karşılaştır: tuttu, tutmadı ya da ölçülmedi.
4. Yakıt dengesi kapanmıyorsa φ, sıcaklık, verim ve emisyon üzerine karar kurma.

Cevap sırası: tur işe yaradı mı (bir cümle), en önemli 5–8 sayının tablosu, neden böyle olduğuna dair açıklama (ölçüm ile tahmini ayır), kalan sorun. `plan.md` dosyasının "Sonuç" bölümünü doldur.
