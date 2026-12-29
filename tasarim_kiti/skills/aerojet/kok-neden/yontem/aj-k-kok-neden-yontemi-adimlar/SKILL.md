---
name: aj-k-kok-neden-yontemi-adimlar
description: "Kök neden yöntemi: Adımlar. Bir ister sağlanmadığında belirtiden kök nedene giden ortak yöntemi (belirti → güvenilirlik kapısı → kanıt → en çok üç sıralı neden → tek değişkenli tasarım değişikliği → doğrulama ölçüsü) uygular ve hangi konu skill'ine geçileceğini söyler."
---

# Kök neden yöntemi — Adımlar

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-kok-neden-yontemi-ne-zaman-kullanili`, `aj-k-kok-neden-yontemi-temel-kurallar`, `aj-k-kok-neden-yontemi-cevap-bicimi`, `aj-k-kok-neden-yontemi-neden-etiketleri-1`, `aj-k-kok-neden-yontemi-sik-akil-yurutme-h`, `aj-k-kok-neden-yontemi-kisa-ornek-ogretic`.

### 1. Belirtiyi tanımla
Tek cümle: *hangi büyüklük, ölçülen değer, hedef, hangi kayıt*. Araç: `kayitlar` (kayıt var mı, tipi ne),
`ozet` ya da `tani_ozeti` (değer), `kurallar` (hedef). Kayıt tipine dikkat: soğuk koşuda OTDF, verim, alev yoktur.

### 2. Güvenilirlik kapısı (`sayisal-guvenilirlik` skill'i)
`tani_ozeti` içinde şu dört alanı oku:

| Alan | Geçer | Geçmezse etiket |
|---|---|---|
| `h13.oturmuş` (`basınç_oynaması_%`, `kütle_farkı_%`) | evet | `oturmamis` |
| `h16.kapanıyor`, `h16.çıkan/verilen` (yalnız reaktif) | evet | `kapanma` |
| `h09.güvenilir`, `h09.yakıt_kapanması` (yalnız reaktif) | evet, 0.9–1.1 | `kapanma` |
| `karsilastir` → `uyarilar` (iki kayıt karşılaştırılıyorsa) | boş | farkı tasarıma bağlama |

Kapı geçilmediyse **dur**: kök neden sayısaldır, tasarım değişikliği önerilmez.

### 3. Kanıt topla (konu skill'ini aç)

| Belirti | Skill | İlk araçlar |
|---|---|---|
| OTDF / RTDF / sıcak nokta | `cikis-profili-otdf` | `tani_ozeti`, `sicak_paket`, `cfd_kesitler` |
| Verim düşük, CO / UHC yüksek | `yanma-verimi-co` | `ozet` (h09, h12, h07, h08), `hava_dagilimi` |
| Alev tutunmuyor, tutuşma, LBO | `tutusma-ve-lbo` | `ozet` (h06, h05, h07, h12), `aerojet_ister_analiz` |
| Liner / kubbe sıcak | `liner-sicakligi` | `liner`, `ozet` (h15, h04), `ciz` |
| Basınç kaybı yüksek / düşük | `basinc-kaybi` | `ozet` (h02, h01), `aerojet_ister_analiz` |
| Swirler payı, PZ φ, hava dağılımı | `birincil-bolge-ve-hava-dagilimi` | `hava_dagilimi`, `tani_ozeti` |
| Jet nüfuzu, C_d, karışım | `karisim-ve-jet-nufuzu` | `tani_ozeti` (delik_siralari), `ozet` (h10) |

### 4. Balık kılçığı ile aday listesi çıkar, sonra ele
Yanma odasına uyarlanmış altı kılçık; her birinden en fazla bir aday al:

| Kılçık | Sorulacak soru | Bakılacak yer |
|---|---|---|
| Sayısal | Çözüm oturmuş ve korunumlu mu? | h13, h16 |
| Hava dağılımı | Hava doğru yere, doğru miktarda gidiyor mu? | h01, h14, `hava_dagilimi` |
| Jet / karışım | Jetler yeterince içeri giriyor ve boşluk bırakmıyor mu? | h10, `sicak_paket` |
| Swirler / kubbe akışı | Geri akış yerinde mi, jet kubbeyi süpürüyor mu? | h03, h04, h05, h11 |
| Yakıt / yanma | Yakıt buharlaşıyor, doğru φ'de ve yeterli sürede yanıyor mu? | h06, h07, h08, h12, h09 |
| Isıl / soğutma | Duvar hangi gazı görüyor, soğuk taraf yeterli mi? | h15, h17 |

Eleme: bir adayı destekleyen sayı yoksa listeden çıkar ya da "kanıtsız" diye işaretle. Kalanları kanıt gücüne göre sırala.

### 5. Beş neden (5N) ile kök nedene in
İlk "neden" belirtidir, son "neden" **bir tasarım ölçüsüne ya da sayısal ayara** bağlanmalıdır. Her basamak bir
araç alanına dayanır; dayanamıyorsa zincir orada biter ve "ek ölçüm gerekir" yazılır.

### 6. Tek değişkenli tasarım değişikliği öner
- Değişen ölçü(ler), yön, beklenen etki, yan etki. Beklenen etkinin büyüklüğünü araçla destekle:
  `hava_dagilimi` (`hedef_pz_hava`, `hedef_swirl` → `tasarim`), `aerojet_ister_analiz`, `aerojet_revizyon`, `delik_kaydir`.
- `aerojet_revizyon` ve `delik_kaydir` dosya yazar: **öğrenci onayından sonra** çağır, yeni revizyon numarası ver.
- 1D sonucu tahmindir; "CFD ile doğrulanmalı" diye yaz.

### 7. Doğrulama ölçüsünü yaz
Bir sonraki turda hangi araç alanı hangi aralığa girmeli, hangi yan etki alanı bozulmamalı. Yeni tur gelince
`karsilastir` ile önceki–sonraki farkını oku.
