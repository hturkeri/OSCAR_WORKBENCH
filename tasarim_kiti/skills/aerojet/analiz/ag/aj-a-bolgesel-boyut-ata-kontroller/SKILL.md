---
name: aj-a-bolgesel-boyut-ata-kontroller
description: "Bölgesel boyut atama: Kontroller. Yanma odası bölge tablosundan (delik çapı, swirler geçidi, yarık yüksekliği, liner yüksekliği) polyMesher genel ve yerel ağ boyutlarını (minSize, maxSize, faceSize, boiBody, boi, narrowFaceCells) kuralla türetip cfg'ye yazar."
---

# Bölgesel boyut atama — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-bolgesel-boyut-ata-amac`, `aj-a-bolgesel-boyut-ata-kural-tablosu-boyu`, `aj-a-bolgesel-boyut-ata-prosedur`, `aj-a-bolgesel-boyut-ata-sik-yapilan-hatala`, `aj-a-bolgesel-boyut-ata-ornek-gercek-vaka`.

- En küçük delikte yüzey ağına bakıp doğrudan say: çap boyunca hücre sayısı hedef N'e ulaşıyor mu
  (`ui_screenshot` / `gui_snapshot` ya da yüzey sonucu).
- Komşu bölgeler arası boyut oranı 2'yi aşmamalı (ör. kanat 0.2 → gövde 0.3 → BOI 0.4 → BOI 0.8 → duvar 1).
- BOI gövdesi jetin nüfuz ettiği ve geri akışın oluştuğu hacmi sarıyor mu? BOI akış hacminin dışına taşabilir.
- `diff_cfg(eski, yeni)` → `surface_reusable` false ise yüzey ağı da yeniden üretilecek (süre artar).
- Tahmini hücre sayısı seviye aralığında mı (yüzey ağı eleman sayısından ya da önceki koşudan).

### Onay gerektiren adımlar
Hacim ağını başlatmak. Yüzey ağı ve doğrulama onaysız yapılabilir. Mevcut cfg'yi değiştirmeden önce
kullanıcıya `dry_run` farkını göster.
