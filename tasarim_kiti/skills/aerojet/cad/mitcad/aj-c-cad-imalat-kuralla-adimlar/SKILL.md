---
name: aj-c-cad-imalat-kuralla-adimlar
description: "CAD / imalat kuralları: Adımlar. Yanma odası CAD/imalat tasarım kurallarını (en küçük cidar, delik çapı ve d/t, delikler arası köprü, delik–büküm ve uç mesafesi, eğik yüzeye delik, büküm yarıçapı, anülüs boşluğu, NGV örtme, ısıl uzama, sektör simetrisi) model üzerinde denetler ve ihlalleri hangi par"
---

# CAD / imalat kuralları — Adımlar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-cad-imalat-kuralla-amac`, `aj-c-cad-imalat-kuralla-kurallar-ve-esikle`, `aj-c-cad-imalat-kuralla-denetimler`, `aj-c-cad-imalat-kuralla-sik-yapilan-hatala`, `aj-c-cad-imalat-kuralla-ornek-ornektir`.

1. Değişiklik canlı MitCad'de yapıldıysa önce `timeline` temiz olmalı; denetim dosyadan çalıştığı için model
   yeni revizyon adıyla kaydedilmiş olmalı (kaydetme onayı: `revizyon-kaydetme-step-disa-aktarma`).
2. Kuralları çalıştır:
   `python -m combustor analyze requirements/aerojet_cc_r02.json --mitcad models/<rev>.mitcad -o runs/<ad>`
3. Çıktıda "CAD / imalat kuralları" bölümünü ve `kontroller` içinde `kategori=cad` satırlarını oku: ad, değer,
   eşik, sonuç, önem.
4. Tur tabanlı CFD akışında STEP'ten ölçülen zorunlu kurallar için: `kural_denetle {"tur": "<N>"}` (kubbe
   kalınlığı, birincil delik uzaklık oranı, köşe açısı, göbek yarıçapı). 0 dönmezse ağa geçme.
5. MitCad'in kendi denetimi (okur): `model_query {"query": {"query": "design_review", "scope": "all", "print": false}}`.
   Bulguları ve çalışamayan denetimleri ayrı raporla.
6. Tek bir ölçüyü doğrudan ölçmek gerekirse: `model_query {"query": {"query": "measure", "a": ..., "b": ...}}`
   (seçim biçimi için `model_reference {"query": "measure"}`).
7. Sağlama: `python -m combustor audit runs/<ad>`.
8. Raporu yaz: önce hatalar, sonra uyarılar; her ihlal için düzelten parametre ve yön (büyüt/küçült/kaydır).
   Sayısal yeni değeri sen uydurma: `sweep`/`tune` ya da ilgili değişiklik skill'i ile dene, yeniden denetle.

### Birimler
- Uzunluk mm, açı derece, oranlar birimsiz, sıcaklık K. `_N` 360° adedi.
- Eşik dosyasındaki `_mm` soneki mm, `_deg` derece, `_K` Kelvin demektir.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
