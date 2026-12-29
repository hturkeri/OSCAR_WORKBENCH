---
name: reaktif
description: Aerojet turunun reaktif (spreyli, yanmalı) bölümünü izler; yakıt dengesini, alevin tutunmasını ve kayıtları ölçer. Duran koşuyu kaldığı yerden sürdürebilir.
argument-hint: "<tur no>"
disable-model-invocation: true
---
# /reaktif

Tur: $ARGUMENTS

Reaktif bölüm ayrı bir vaka değildir; `/soguk` ile başlayan koşu it. 500'de sprey ve patch ile sürer, patch it. 1000'de kapanır.

1. `tur.py durum N`. Koşu yoksa önce `/soguk` gerekir. Durdurulmuşsa ve kullanıcı sürmesini istiyorsa Çözüm hücresini yeniden `update` et. Kurulum hücresine dokunma: Kurulum yeniden yazılırsa koşu baştan başlar. Günlükte "Kaldığı yerden devam" satırını gör.
2. Koşu başlayınca `vaka.py bounded N` çalıştır; devam ettirmede ayar geri yazılmış olur.
3. Ölçüm kayıtları: it. 600 (yakıt dengesi), 1000 (patch kapanışı), 1200, 1700, sonra 400 iterasyonda bir. Her biri için `tur.py bekle N --it …`, ardından `olc`.
4. **İlk ölçümde h16 yakıt dengesi.** Buharlaşan ile çıkan arasındaki fark, sprey yeni başladığında birikmeden de gelir; aynı farkı it. 1000 ve sonrasında yeniden değerlendir. Çıkan yakıt buharlaşandan kalıcı olarak fazlaysa `bounded` düzeltmesi etkili olmamıştır: φ ve sıcaklıktan sonuç çıkarma, kullanıcıya söyle.
5. **Alev tutunuyor mu?** Patch kapandıktan sonraki en az iki kaydı `hesap\zaman_degisimi.py` ile karşılaştır (x 10–30 ve 30–50 mm'de 1500 K üstü hacim, en yüksek sıcaklık, alev merkezi). Tek kayıt "tutundu" demeye yetmez.
6. Bitirme kararı kullanıcınındır. Değerler durulduysa ya da alev söndüyse bunu yaz ve öner. Durdurma `cancel_update` ile; `force` kullanma.
