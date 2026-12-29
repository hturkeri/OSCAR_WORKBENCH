---
name: olc
description: Bir Aerojet koşusunun kaydında 16 hesabı çalıştırır, özet tabloyu yeniler ve hız, sıcaklık, φ kesit resimlerini çizer.
argument-hint: "<tur no> [iterasyon]"
---
# /olc

İstek: $ARGUMENTS (iterasyon yoksa son kayıt)

1. `..\.venv\Scripts\python.exe komut\tur.py kayit N --it I`: kaydı `hesap\turlar.json` dosyasına "Tur N itI" adıyla ekler. Kayıt silinmişse var olanları yazar.
2. `..\.venv\Scripts\python.exe hesap\hepsi.py --tur "Tur N itI"` (yarım dakika kadar, 2 GB bellek). "HATA" satırı çıkarsa o hesabı "ölçülemedi" diye raporla.
3. `..\.venv\Scripts\python.exe hesap\tablo.py`: `SONUCLAR.md` ve `sonuclar.csv` yenilenir.
4. `..\.venv\Scripts\python.exe komut\sekil.py "Tur N itI"`: `sonuclar\Tur_N_itI_kesit.png`. Resmi aç ve göster.
5. Göbek boyunca ters akışın derinliği 16 hesabın içinde yoktur; gerekirse `..\calisma_mcp\aerojet_tur7_11_betik\kopma\kanal\` içindeki `kanal_oku.py <vaka> <x.npz> <zaman>` ve `kanal.py <x.npz> <zaman>` ile ölç.

Vaka dosyaları yalnız okunur, koşu sürerken de çalıştırılabilir. Sonucu kısa yaz: swirler payı, statik kayıp, geri akış, reaktifse yakıt dengesi ve alev kararı.
