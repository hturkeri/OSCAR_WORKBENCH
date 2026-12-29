---
name: aj-d-revizyon-kaydetme-ornek-ornektir
description: "Revizyon kaydetme ve STEP dışa aktarma: Örnek (örnektir). Değiştirilmiş yanma odası modelini orijinalin üzerine yazmadan yeni revizyon .mitcad olarak kaydeder ve CFD akış hacmi (CC gövdesi) ile donanım gövdelerini adlandırılmış yüzlerle STEP olarak dışa aktarır; kullanıcı onayından sonra kullan."
---

# Revizyon kaydetme ve STEP dışa aktarma — Örnek (örnektir)

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-revizyon-kaydetme-amac`, `aj-d-revizyon-kaydetme-adlandirma`, `aj-d-revizyon-kaydetme-adimlar`, `aj-d-revizyon-kaydetme-yuz-adlandirma-adl`, `aj-d-revizyon-kaydetme-sik-yapilan-hatala`.

```
Onay özeti:
  Değişiklik: OL4_d 5.8 mm → 6.2 mm
  Kaydedilecek: models/AeroJET-CC-R04.mitcad (yeni; R02'ye dokunulmaz)
  STEP: AeroJET-CC-R04_akis_sektor.step (CC), AeroJET-CC-R04_donanim.step (FT, SW, SW_Shroud, Ferrule)
  Kurallar: hata yok, 1 uyarı (raporlandı)
Kullanıcı: onay
→ document_save {"path": "models/AeroJET-CC-R04.mitcad"}
→ model_export {"path": "AeroJET-CC-R04_akis_sektor.step", "format": "step", "bodies": ["F62.b0"]}
→ model_export {"path": "AeroJET-CC-R04_donanim.step", "format": "step", "bodies": ["F2.b0", "F50.b0", "F59.b0", "F60.b0"]}
```
