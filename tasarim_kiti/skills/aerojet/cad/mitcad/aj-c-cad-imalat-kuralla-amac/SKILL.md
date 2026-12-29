---
name: aj-c-cad-imalat-kuralla-amac
description: "CAD / imalat kuralları: Amaç. Yanma odası CAD/imalat tasarım kurallarını (en küçük cidar, delik çapı ve d/t, delikler arası köprü, delik–büküm ve uç mesafesi, eğik yüzeye delik, büküm yarıçapı, anülüs boşluğu, NGV örtme, ısıl uzama, sektör simetrisi) model üzerinde denetler ve ihlalleri hangi parame"
---

# CAD / imalat kuralları — Amaç

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-cad-imalat-kuralla-kurallar-ve-esikle`, `aj-c-cad-imalat-kuralla-adimlar`, `aj-c-cad-imalat-kuralla-denetimler`, `aj-c-cad-imalat-kuralla-sik-yapilan-hatala`, `aj-c-cad-imalat-kuralla-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Her geometri değişikliğinden sonra ve kaydetmeden önce modelin üretilebilir ve mekanik olarak makul olduğunu
doğrulamak. Kuralları kod denetler; sen çalıştırır, yorumlar ve düzeltme önerirsin. Oranları kafadan hesaplama.

### Girdiler
- Denetlenecek `.mitcad` (kaydedilmiş revizyon ya da çevrimdışı aracın yazdığı dosya).
- İster dosyası (ör. `requirements/aerojet_cc_r02.json`): malzemeler, T3, kayma payı.
- Eşikler: `combustor/data/cad_rules.json`. Kod: `combustor/mech/cad_rules.py` (`check_all`).
