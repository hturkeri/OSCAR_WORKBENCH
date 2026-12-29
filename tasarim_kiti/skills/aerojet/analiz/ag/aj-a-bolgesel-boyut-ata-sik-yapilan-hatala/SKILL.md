---
name: aj-a-bolgesel-boyut-ata-sik-yapilan-hatala
description: "Bölgesel boyut atama: Sık yapılan hatalar. Yanma odası bölge tablosundan (delik çapı, swirler geçidi, yarık yüksekliği, liner yüksekliği) polyMesher genel ve yerel ağ boyutlarını (minSize, maxSize, faceSize, boiBody, boi, narrowFaceCells) kuralla türetip cfg'ye yazar."
---

# Bölgesel boyut atama — Sık yapılan hatalar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-bolgesel-boyut-ata-amac`, `aj-a-bolgesel-boyut-ata-kural-tablosu-boyu`, `aj-a-bolgesel-boyut-ata-prosedur`, `aj-a-bolgesel-boyut-ata-kontroller`, `aj-a-bolgesel-boyut-ata-ornek-gercek-vaka`.

- `minSize`'ı en küçük delik çapına yakın bırakmak: delik çokgen olur, Cd ve jet nüfuzu bozulur.
- Yalnız yüz boyutu verip hacmi unutmak: jet çekirdeği ve geri akış bölgesi `growthRate` ile hızla kabalaşır;
  hacim için BOI gerekir.
- Periyodik B yanına ayrı boyut vermek: A yanının ağı B'ye kopyalanır, iki yana aynı boyut uygulanır.
- `gapCells` ile dar anülüsü inceltmeye çalışmak: BL ile çakışıp zorunlu hata verebilir.
- `growthRate` ile BL `growth`'u karıştırmak: biri hedef uzunluk büyümesi, diğeri katman kalınlığı oranıdır.
