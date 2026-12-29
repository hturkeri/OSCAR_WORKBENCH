---
name: tasarla
description: Yeni bir Aerojet tasarım turunu baştan sona yürütür (kural, CAD, kesit onayı, ağ, soğuk, reaktif, ölçüm, değerlendirme, sonraki öneri) ya da yarım kalan turu sürdürür.
argument-hint: "[ne değişsin] örnek: birincil delikleri x=25 mm yap | devam 13"
disable-model-invocation: true
---
# /tasarla

İstek: $ARGUMENTS

Bir turu aşağıdaki sırayla yürüt. Her adımın ayrıntısı kendi dosyasındadır; o adıma gelince `.claude/skills/<ad>/SKILL.md` dosyasını oku ve uygula (`N` = yeni tur, `M` = önceki tur).

1. **Durum.** `..\.venv\Scripts\python.exe komut\tur.py durum`. İstek "devam N" ise o turun kaldığı adımdan sürdür. Başka bir ağ ya da çözücü çalışıyorsa bunu söyle; CAD ve kural adımlarını yap, ağır adımdan önce dur.
2. **Plan.** İstek boşsa ya da yalnız sorunu anlatıyorsa `oner` adımıyla ölçülere çevir. Değişecek ölçüleri `plan.md` tablosuna yaz. Zorunlu bir kurala ters düşen isteği uygulamadan önce hangi kuralın bozulduğunu söyle ve sor.
3. **CAD** (`cad`) ve **kural denetimi** (`kural`). Kural uymuyorsa ölçüyü düzelt, yeniden çiz; ağa geçme.
4. **ONAY.** Kesit resmini (`turN\kesit.png`) aç ve göster. Değişen ölçüleri önceki turla yan yana yaz. Kullanıcı onaylayana kadar dur. Kullanıcı istekte "onay bekleme" dediyse durma, ama kesiti yine göster.
5. **Ağ** (`ag`).
6. **Soğuk akış** (`soguk`): koşuyu başlatır, it. 500'de ölçer.
7. **Reaktif akış** (`reaktif`): aynı koşu it. 500'den sonra sprey ve patch ile sürer.
8. **Ölçüm** (`olc`) ve **değerlendirme** (`degerlendir`).
9. **Sonraki tur önerisi** (`oner`). Yeni turu kendiliğinden başlatma.

Her adım bitince bir iki cümleyle sonucu yaz: ne ölçüldü, sınırın içinde mi, sırada ne var. Bir adım başarısız olursa dur, nedenini günlükten göster.
