---
name: aj-a-bolgesel-boyut-ata-kural-tablosu-boyu
description: "Bölgesel boyut atama: Kural tablosu (boyut = ölçü / N). Yanma odası bölge tablosundan (delik çapı, swirler geçidi, yarık yüksekliği, liner yüksekliği) polyMesher genel ve yerel ağ boyutlarını (minSize, maxSize, faceSize, boiBody, boi, narrowFaceCells) kuralla türetip cfg'ye yazar."
---

# Bölgesel boyut atama — Kural tablosu (boyut = ölçü / N)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-bolgesel-boyut-ata-amac`, `aj-a-bolgesel-boyut-ata-prosedur`, `aj-a-bolgesel-boyut-ata-kontroller`, `aj-a-bolgesel-boyut-ata-sik-yapilan-hatala`, `aj-a-bolgesel-boyut-ata-ornek-gercek-vaka`.

| Bölge | Ölçü (L) | cfg anahtarı | Boyut kuralı |
|---|---|---|---|
| Genel alt sınır | en küçük çözülecek özellik | `minSize` | ≤ en küçük yerel boyut; en küçük delik çapı / N_delik'ten büyük olamaz |
| Genel üst sınır | liner kanal yüksekliği H | `maxSize`, `maxCellSize` | H / N_H |
| Jet delikleri (birincil/ikincil/dilüsyon) | delik çapı d (sıradaki en küçük) | `faceSize wall_jets` | d / N_delik |
| Jet çekirdeği ve nüfuz bölgesi | delik çapı d | `boiBody volume <no>` ya da `boi` kutusu | d / N_delik ile 2 × bunun arası |
| Swirler kanatları | kanatlar arası geçit genişliği w | `faceSize wall_swirler_blade` | w / N_geçit |
| Swirler gövdesi / venturi | swirler çıkış çapı D_sw | `faceSize wall_swirler_body` | kanat boyutunun 1-1.5 katı |
| Kubbe + birincil bölge (geri akış) | D_sw | `boiBody volume <no>` | D_sw / N_sw; kanat boyutunun en çok 2 katı |
| Soğutma yarığı | yarık yüksekliği s | `narrowFaceCells`, gerekirse `faceSize wall_cooling` | s / N_yarık |
| Efüzyon delikleri | delik çapı d_e | çoğu zaman çözülmez (kaynak terimi/gözenekli sınır) | çözülecekse d_e / N_e |
| Liner cidarı, anülüs | H | `faceSize walls` | maxSize'ın 0.5-1 katı |
| Giriş / çıkış | H | `faceSize inlet`, `faceSize outlet` | maxSize'ın 0.5-1 katı |
| Periyodik yanlar | H | `faceSize periodic_1` (A yanı iki yanı da belirler) | maxSize'ın 0.5-1 katı |

Geçiş ayarları:

| Anahtar | Ne yapar | Tipik değer |
|---|---|---|
| `growthRate <g>` | hedef uzunluğun kaynaktan uzaklaştıkça büyümesi (hacim oranı değildir) | 1.1-1.2 |
| `faceSizing local` | boyut her CAD yüzünde konuma göre (eğrilik, yüz boyutu, dar yüz) | yanma odası için önerilir |
| `curvatureAngle <derece>` | eğri yüzde bir elemanın kat ettiği en büyük açı | 18 (varsayılan) |
| `narrowFaceCells <N>` | dar CAD yüzünün genişliği boyunca en az N hücre | 2 |
| `narrowFaceSpread <n>` | dar yüz boyutunun komşu yüzde n hücrede çevre boyutuna dönmesi | 3 |
| `volumeSizeScale <f>` | tet üreticisine verilen hacim hedef uzunluğunun çarpanı, (0,1]; hücre sayısını doğrudan artırır | 0.7-1 |
| `maxVolumeRatio <tau>` | komşu hücre hacim oranı sınırı | 10 |
| `boiBelowMinSize on` | BOI içinde boyutun `minSize` altına inmesine izin verir | gerekirse |
| `gapCells <N>` | karşılıklı duvarlar arasında en az N hücre; dar aralıkta BL ile kötü etkileşir, varsayılan değildir | 0 (kapalı) |
