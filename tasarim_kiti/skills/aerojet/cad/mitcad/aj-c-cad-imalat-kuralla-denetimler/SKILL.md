---
name: aj-c-cad-imalat-kuralla-denetimler
description: "CAD / imalat kuralları: Denetimler. Yanma odası CAD/imalat tasarım kurallarını (en küçük cidar, delik çapı ve d/t, delikler arası köprü, delik–büküm ve uç mesafesi, eğik yüzeye delik, büküm yarıçapı, anülüs boşluğu, NGV örtme, ısıl uzama, sektör simetrisi) model üzerinde denetler ve ihlalleri hangi "
---

# CAD / imalat kuralları — Denetimler

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-cad-imalat-kuralla-amac`, `aj-c-cad-imalat-kuralla-kurallar-ve-esikle`, `aj-c-cad-imalat-kuralla-adimlar`, `aj-c-cad-imalat-kuralla-sik-yapilan-hatala`, `aj-c-cad-imalat-kuralla-ornek-ornektir`.

- Her OL ve IL sırası için satır var mı (eksikse sıra yayınlanmamıştır).
- "hata" önemindeki ihlal varken revizyonu "kullanıma hazır" diye raporlama.
- Uyarıyı bilerek bırakıyorsan gerekçesini ve pratik etkisini yaz (ör. "d/t < 1: lazer delme gerekir").
- Isıl uzama satırları duvar sıcaklığı tahminine dayanır; 1D analiz sonucu değiştiyse yeniden çalıştır.

### Onay gerektiren adımlar
- `cad_rules.json` eşiklerini değiştirmek (kalibrasyon): kullanıcı onayı ve `gerekce` alanının güncellenmesi.
- Yeni kural eklemek kod değişikliğidir: JSON'a eşik, `check_all` içine `add(...)`, `tests/` altına test;
  sonra `python -m unittest discover -s tests`.
- Kuralı sağlamak için parametre değiştirmek: ilgili değişiklik skill'inin onay adımı.
