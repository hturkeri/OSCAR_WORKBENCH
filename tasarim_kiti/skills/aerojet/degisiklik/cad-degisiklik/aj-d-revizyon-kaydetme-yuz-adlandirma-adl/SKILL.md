---
name: aj-d-revizyon-kaydetme-yuz-adlandirma-adl
description: "Revizyon kaydetme ve STEP dışa aktarma: Yüz adlandırma (adlar eksikse). Değiştirilmiş yanma odası modelini orijinalin üzerine yazmadan yeni revizyon .mitcad olarak kaydeder ve CFD akış hacmi (CC gövdesi) ile donanım gövdelerini adlandırılmış yüzlerle STEP olarak dışa aktarır; kullanıcı onayından son"
---

# Revizyon kaydetme ve STEP dışa aktarma — Yüz adlandırma (adlar eksikse)

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-revizyon-kaydetme-amac`, `aj-d-revizyon-kaydetme-adlandirma`, `aj-d-revizyon-kaydetme-adimlar`, `aj-d-revizyon-kaydetme-sik-yapilan-hatala`, `aj-d-revizyon-kaydetme-ornek-ornektir`.

`named_faces` boşsa STEP'te yama adı olmaz ve ağda tek duvar yaması çıkar. R02 dosyasında adlandırılmış yüz yoktur.
1. Yüzlerin topolojik adlarını oku: `model_query {"query": {"query": "faces", "body": "<CC uid>"}}`
   (alanlar için `model_reference {"query": "faces"}`).
2. **Onayla** adlandır:
   `model_command {"command": [{"cmd": "name_faces", "uid": "<CC uid>", "faces": ["<yüz adı>"], "name": "inlet"}, ...]}`.
3. `named_faces` sorgusunu yinele: hepsi `Ok`. `Partial` / `Lost` görürsen yeniden adlandır.
4. Adlar yeniden hesapta kaybolabilir: her parametre değişikliğinden sonra bu sorguyu yinele.
Not: yüz adlarının STEP'e yazılması MitCad sürümüne bağlıdır (0.81 yazmaz); dışa aktarımdan sonra ağ aracının
yamaları gördüğünü doğrula.

### Birimler
- STEP mm yazılır. Belge birimi `document` sorgusundaki `units.length`'tir.
- `path` göreli ise ilk izinli klasöre göredir; `..` reddedilir.

### Denetimler
- Kaynak dosyanın (R02) değişmediği: `python -m combustor mitcad-info models/AeroJET-CC-R02.mitcad` eski değerleri verir.
- Yeni dosya yeniden okunabiliyor: `python -m combustor mitcad-info models/AeroJET-CC-R04.mitcad`.
- Akış STEP'inde tek gövde (`CC`) var; donanım STEP'inde `ANN`/`CC` yok.
- Sektör yüzleri (`periodic_a`, `periodic_b`) iki ayrı ad taşıyor.

### Onay gerektiren adımlar
- `document_save` (her zaman), `model_export` (her zaman), `name_faces`, `overwrite: true` (ayrıca ve açıkça).
- Yolsuz `document_save` belgenin **kendi yoluna** yazar: belge hâlâ orijinal dosyaysa bu orijinalin üzerine
  yazmak demektir. Yolsuz kaydetme yapma.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
