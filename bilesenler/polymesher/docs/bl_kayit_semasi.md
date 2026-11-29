# BL sonrası / tet öncesi ölçüm kaydı şeması ve günlük (log) işaretçileri

Durum: **öneri, sürüm 1** (agentB2). Backend (agentB1) bu kaydı ve işaretçileri yazarsa
`tools/bl_olcum.py --kayit` ve `tools/kabul_testi.py` bunları doğrudan okur. Şartname dayanağı:
BL_SARTNAME bölüm 14 ("BL tamamlandığında, tet üretiminden önce ölçüm kaydı al; ardından nihai poly mesh'te
aynı sütunları mümkünse kimlik eşlemesiyle yeniden ölç") ve bölüm 19 (sütun kimliğini koruyarak başlangıç/son
kalınlık ve yön karşılaştırması), bölüm 9 (işlem sırası günlükte görünsün; tekrarlanabilirlik kaydı).

## 1. BL kaydı (`bl_kayit`)

Ne zaman: BL prizma katmanları (sıkıştırma/sonlandırma dahil) bittikten sonra, çekirdek tet üretimi
başlamadan **önce**. Sonraki işlemler (tet, poly, BL/çekirdek birleşimi, kalite düzeltmesi) bu kaydı
değiştirmez.

Nereye: varsayılan `<foamCase>/bl_kayit.json` (veya cfg'de `blRecord <yol>`), ve günlükte bir satır
`[BLRECORD] <yol>`. İsteğe bağlı: aynı içerik CSV olarak (aşağıda).

### 1.1 JSON (tercih edilen)

```json
{
  "sema": "polyMesher.bl_kayit/1",
  "asama": "BL_SONRASI_TET_ONCESI",
  "birim": "CAD",                 // koordinatlar CAD birimiyle (cfg 'scale' uygulanmadan önce)
  "olcek": 0.001,                 // cfg 'scale': CAD birimi -> metre
  "girdi": {"geometri": "geometry.step", "sha256": "..."},
  "istek": {"n": 3, "r": 1.2, "mod": "aspectRatio",      // aspectRatio | firstHeight | transition
            "A1": 5.294117647058823, "h1": null, "transition": null},
  "yamalar": ["plenum_wall", "chamber_wall", "swirler_wall"],
  "sutunlar": {
    "yama":        [0, 0, 2],                 // M sütun: yamalar[] içindeki indis
    "dugum":       [17, 18, 911],             // yüzey (üçgen) ağı düğüm kimliği (kayıt içinde tekil)
    "n":           [3, 3, 2],                 // gerçekleşen katman sayısı k (0..N)
    "xyz":         [[[x0,y0,z0],[x1,y1,z1],[x2,y2,z2],[x3,y3,z3]], ...],
                                              // seviye 0 = duvar noktası, 1..k = katman üst noktaları;
                                              // k < N ise kalan seviyeler null
    "n_duvar":     [[nx,ny,nz], ...],         // akışkana doğru birim duvar normali (seviye 0'da kullanılan)
    "h_istenen":   [0.59, ...],               // istenen ilk yükseklik (CAD birimi), sıkıştırma öncesi
    "L_b":         [3.13, ...],               // aspectRatio modunda yerel taban ölçüsü (bölüm 15), yoksa null
    "durum":       ["tam", "sikistirildi", "sonlandirildi"],
                                              // tam | sikistirildi | sonlandirildi | pin | atlandi
    "neden":       [null, "dar_aralik", "karsit_normal"],   // serbest metin/kod, isteğe bağlı
    "son_yuz":     [null, null, null]         // isteğe bağlı: nihai mesh'te bu sütunun duvar yüzü (OpenFOAM yüz
                                              // indisi). Verilirse eşleme 'kimlik' sayılır (yüzde fark raporu açılır)
  }
}
```

Kurallar:
- `xyz[m]` uzunluğu `N+1`; `xyz[m][i]` (i ≤ n[m]) sonlu; i > n[m] için `null`.
- Bir sütun bir **duvar düğümüne** bağlıdır (üçgen yüzey ağının düğümü). Poly dönüşümünde bu düğümün dual
  çokgen yüzü nihai duvar yüzü olur; bu yüz biliniyorsa `son_yuz` yazılmalıdır.
- Koordinatlar CAD birimidir (`scale` uygulanmamış); ölçüm aracı `olcek` ile mm'ye çevirir.
- `durum` bölüm 3 / 11.5'teki "sıkıştırma / sonlandırma kaydı" içindir: başarısız katman başarı gibi yazılmaz.

### 1.2 CSV (alternatif, aynı bilgi)

`bl_kayit.csv`, bir satır = bir sütunun bir seviyesi:

```
# sema=polyMesher.bl_kayit/1 birim=CAD olcek=0.001 n=3 r=1.2 mod=aspectRatio A1=5.294117647058823
yama,dugum,seviye,x,y,z,nx,ny,nz,h_istenen,L_b,durum,son_yuz
plenum_wall,17,0,1.0,2.0,3.0,0,0,1,0.59,3.13,tam,
plenum_wall,17,1,1.0,2.0,3.59,,,,,,,
...
```
`#` ile başlayan ilk satır anahtar=değer başlığıdır. Normal / h_istenen / L_b / durum / son_yuz yalnız
seviye 0 satırında zorunludur.

### 1.3 Ölçüm aracının eşlemesi (`tools/bl_olcum.py --kayit bl_kayit.json`)

1. `son_yuz` verilmişse: **kimlik eşlemesi**. Kayıt sütunu ↔ o nihai duvar yüzü.
2. Aksi halde **geometrik eşleme**: kayıttaki duvar noktası (seviye 0) nihai mesh'teki bir duvar düğümüyle
   çakışıyorsa (tolerans 1e-6 × kutu köşegeni) o düğümün yolu; değilse noktayı içeren / en yakın duvar yüzünün
   kapak-merkezi yolu kullanılır. Bu durumda rapor "geometrik eşleme (kimlik değil)" der ve **yüzde hata
   üretmez**; yalnız mm cinsinden mutlak farklar ve dağılımlar verilir (bölüm 15 son cümle).
3. Karşılaştırılan büyüklükler (sütun başına): başlangıç / son ilk yükseklik, toplam yol uzunluğu, duvar
   normaline izdüşüm toplamı, uçtan uca uzaklık, ilk adım yönünün açısal değişimi (derece), gerçekleşen
   katman sayısı (kayıt `n` ↔ nihai tanınan katman).

## 2. Günlük (log) aşama işaretçileri

Kabul testi işlem sırasını yalnız bu satırlardan okur (bölüm 1, 9). Satır başında, tek satır:

```
[STAGE] <AD> begin
[STAGE] <AD> end <saniye>s [anahtar=deger ...]
[STAGE] <AD> skip <neden>
[STAGE] <AD> fail <neden>
```

`<AD>` (büyük harf, sabit):

| AD | Anlamı (BL_SARTNAME bölüm 1) |
|---|---|
| `SURFACE` | geçerli üçgensel yüzey ağı |
| `REGIONS` | bölge / duvar / yön belirleme |
| `BL` | BL prizma katmanları (çekirdek tetten ÖNCE) |
| `TET` | BL dışındaki çekirdekte başlangıç tet ağı |
| `TETREFINE` | tet inceltme / iyileştirme |
| `POLY` | tet → dual poly |
| `BLJOIN` | BL/çekirdek geçişleri |
| `POLYQUALITY` | poly kalite iyileştirmesi |
| `CHECK` | topoloji, hacim, kalite, etiket kontrolleri |
| `WRITE` | kaydetme / dışa aktarma |

Kabul kuralı (`tools/kabul_testi.py`, test "islem_sirasi"):
- BL istenmişse: `[STAGE] BL end` satırı `[STAGE] TET begin` satırından **önce** gelmeli; `BL fail` varsa
  sonraki aşamalar "tamamlandı" sayılmaz.
- BL kapalıysa: `[STAGE] BL skip ...` beklenir (yoksa uyarı).
- Hiç `[STAGE]` satırı yoksa sonuç **N/A: "günlükte aşama işaretçisi yok"** (eski backend). Bilgi olarak eski
  numaralı başlıklar (`[4] tetrahedral mesh`, `[6] boundary layers`) okunur ve gözlenen sıra yazılır.

Ek bilgi satırları (isteğe bağlı, varsa kabul tablosuna girer):

```
[BL] patch=<ad> n_istenen=3 n_min=0 n_max=3 h1_istenen=<CAD> T_istenen=<CAD> sikistirilan=<adet> sonlandirilan=<adet>
[TETQ] metric=<ad> yon=<low|high> min=<v> max=<v> esik=<v> esik_alti=<adet>
[POLYQ] metric=orthogonal_quality yon=high min=<v> esik=0.1 esik_alti=<adet>
[RECORD] <yol>        tekrarlanabilirlik kaydı (JSON)
[BLRECORD] <yol>      bölüm 1'deki BL kaydı
```
Mevcut `CAD volume <V>, mesh/CAD volume difference <d>` satırı CAD hacmi için okunmaya devam eder.

## 3. Tekrarlanabilirlik kaydı (`[RECORD]`, varsayılan `<foamCase>/polyMesher_kayit.json`)

Bölüm 9: "giriş dosyası özeti, birimler, ayarlar, aşama süreleri ve kullanılan yöntemler". Kabul testi şu
anahtarları arar (eksikse FAIL, dosya yoksa FAIL "kayıt yok"):

```json
{"sema": "polyMesher.kayit/1",
 "girdi": {"geometri": "...", "sha256": "..."}, "cfg": {"yol": "...", "sha256": "...", "metin": "..."},
 "birim": {"cad": "mm", "olcek": 0.001},
 "ayarlar": {...}, "yontemler": {"bl": "...", "tet": "...", "poly": "..."},
 "asamalar": [{"ad": "BL", "sure_s": 0.5, "durum": "tamam"}, ...],
 "sonuc": "tamam | basarisiz:<asama>"}
```
