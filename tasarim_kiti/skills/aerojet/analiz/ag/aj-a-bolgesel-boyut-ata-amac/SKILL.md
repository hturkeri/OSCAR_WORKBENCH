---
name: aj-a-bolgesel-boyut-ata-amac
description: "Bölgesel boyut atama: Amaç. Yanma odası bölge tablosundan (delik çapı, swirler geçidi, yarık yüksekliği, liner yüksekliği) polyMesher genel ve yerel ağ boyutlarını (minSize, maxSize, faceSize, boiBody, boi, narrowFaceCells) kuralla türetip cfg'ye yazar."
---

# Bölgesel boyut atama — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-bolgesel-boyut-ata-kural-tablosu-boyu`, `aj-a-bolgesel-boyut-ata-prosedur`, `aj-a-bolgesel-boyut-ata-kontroller`, `aj-a-bolgesel-boyut-ata-sik-yapilan-hatala`, `aj-a-bolgesel-boyut-ata-ornek-gercek-vaka`.

Her akış özelliğini "özellik boyunca N hücre" kuralıyla çözmek: jet boğazı, swirler geçidi, soğutma yarığı ve
geri akış bölgesi ince; anülüs ve çıkış kaba. N değerleri ağ seviyesine bağlıdır
(`coarse-medium-fine-seviyeleri`); bu skill kuralı ve cfg karşılığını verir.

### Girdiler
- `geometri-ve-bolge-tanima` çıktısı: yamalar, BOI gövdeleri, karakteristik ölçüler (mm).
- Ağ seviyesi (coarse | medium | fine) ve o seviyenin N değerleri.
- Mevcut cfg (varsa) ya da `create_cfg` ile yeni cfg.
