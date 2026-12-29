---
name: yanma-cad-kurallari
description: Yanma odası CAD/imalat tasarım kurallarını (min cidar, delik çapı, delikler arası ve delik-büküm mesafesi, eğik yüzeye delik, büküm yarıçapı, anülüs/NGV boşlukları, ısıl uzama ve kayma payı, sektör simetrisi) MitCad modeli üzerinde kontrol etme ve eşikleri düzenleme. Mekanik tasarım ya da yeni revizyon öncesi kullan.
---
# CAD / imalat kuralları

Kod: `combustor/mech/cad_rules.py`; eşikler: `combustor/data/cad_rules.json` (her kural: `deger`, `onem` hata/uyari, `gerekce`). `analyze` komutu kuralları otomatik çalıştırır; raporda "CAD / imalat kuralları" bölümü ve `kontroller` içinde `kategori=cad`.

## Kurallar
- Liner cidar ≥ min; delik çapı ≥ min ve d/t ≥ 1 (zımbalama; altı lazer/EDM)
- Çevresel köprü (s−d)/d ≥ 1; ardışık sıralar arası köprü (açılmış yüzeyde, faz farkı dahil) ≥ 1 d
- Delik kenarı – büküm teğet noktası ≥ 1.5 d; kubbe/çıkış ucuna ≥ 3 mm; yüzey eğimi ≤ 10° (radyal delik eğik yüzeyde eliptikleşir)
- Büküm iç yarıçapı / t ≥ 2; en dar anülüs ≥ 3 mm; liner çıkışı NGV kanalını 0–3 mm örtmeli
- Isıl uzama: liner ortalama metal sıcaklığı vs kasa (T3+30 K) → eksenel fark ≤ `geometry_source.axial_slip_allowance_mm`; sıcak radyal boşluk ≥ 1 mm
- Delik adetleri enjektör sayısının katı (periyodik sektör)
- Manuel liste: swirler/ferrule yüzer boşluğu, kaynak-delik mesafesi, destek pimleri, nozul hizası

## Yeni kural eklemek
1. `cad_rules.json`'a eşik + gerekçe ekle. 2. `check_all` içinde `add(...)` ile kontrol yaz. 3. `tests/test_combustor.py`'ye örnek ekle.
Eşikler şirket/imalatçı standardına göre değiştirilmelidir; değiştirdiğinde gerekçe alanını güncelle.
