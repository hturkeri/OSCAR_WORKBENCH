# Hesaplar: tanım, formül, betik

Bu dosya `hesap/hesaplar_yaz.py` ile kodun başlıklarından üretilir. Ortak okuyucu: `hesap/aero_oku.py`.

## h01 · `hesap/h01_debi_dagilimi.py`

Hava debisi dağılımı.

```text
Alev tüpü üç yüzeyle kapatılır (aero_oku._bolge); her açıklıktan geçen debi çözücünün kendi yüz debilerinin (phi) toplamıdır:
    m_i = Σ phi_f          pay_i = m_i / m_giriş
Delik alanı A = |Σ S_f| (deliğin orta kesiti), çap D = sqrt(4A/π).
Akış katsayısı  C_d = m_i / (A · sqrt(2 ρ Δp)),  Δp = halka tarafındaki toplam basınç − aynı x'te alev tüpündeki ortalama statik basınç.
Bölgeler: birincil x<30, ikincil 30–47,5, seyreltme 47,5–65, son x>65 mm (sıcak liner yüzünde).
```

## h02 · `hesap/h02_basinc_kaybi.py`

Basınç kaybı.

```text
Statik: 100·(p_giriş − p_çıkış)/p_giriş ; p'ler yama alan ortalaması (önceki raporlardaki tanım).
Toplam: 100·(pt_giriş − pt_çıkış)/pt_giriş ; pt = p + ρU²/2, debi ağırlıklı (yama komşusu hücrelerden).
Liner: alev tüpünün iki yanı arasındaki fark, x = 20–45 mm.  Seri varsa son 200 iterasyonun ortalaması ve oynaması da verilir.
```

## h03 · `hesap/h03_swirl_sayisi.py`

Swirl sayısı ve swirler akış açısı. Kesit: x = x0 düzlemini izleyen ağ yüzleri, swirler ekseninden rs < 9,9 mm.

```text
İntegraller çözücünün yüz debileriyle alınır (ρu_x dA = phi), bu yüzden kesit debisi swirler debisine eşit çıkar.
S (momentum)     = ∫ρ u_x u_t r dA / (R ∫ρ u_x² dA)         R = kesitteki en büyük akış yarıçapı
S (basınçlı)     = ∫ρ u_x u_t r dA / (R ∫(ρ u_x² + p − p_çevre) dA) ; p_çevre = kesitin dış kenarındaki basınç
Akış açısı       = atan(∫ṁ|u_t| / ∫ṁ u_x)
S (geometrik)    = 2/3 · (1 − z³)/(1 − z²) · tan θ,  z = r_göbek/r_uç   (kanat açısından; CFD'ye bağlı değildir)
İşaret yalnız dönüş yönüdür; burada mutlak değer verilir.
```

## h04 · `hesap/h04_kubbe_yapisma.py`

Swirler jetinin kubbeye (dome) yapışması. İki ayrı ölçü:

```text
1) YAPIŞIK YAY % (projede kullanılan tanım, soguk10.py): kubbe duvarından eksen yönünde 0,5 ve 1,0 mm uzakta, swirler ekseninden
   r = 13,5–19 mm'de 12 yarıçap × 120 açı (3° aralık). Duvara paralel dışa hız s = cosα·u_r + sinα·u_x, yarıçap boyunca ortalama;
   ortalaması > 0 olan açıların yüzdesi yapışık yaydır. Sektör açısı 22°'yi geçen noktalar sayılmaz.
   Duvar: Tur 10–11'de x = 2,57 + (r − 13,01)·tan10°; öteki turlarda aynı ölçü için duvar yeri ağın duvar yüzlerinden bulunur.
2) AKIŞIN KUBBEYE YAPIŞAN YÜZDESİ (bu klasörde eklenen tanım): swirler ekseni çevresinde rs = 16 mm silindirinden dışa geçen kütle debisinin,
   kubbe duvarından en çok 4 mm uzakta geçen payı:  100·Σ_{h<4mm} max(ρu_r,0) / Σ_{h<25mm} max(ρu_r,0)
   100 = dışa giden akışın tamamı kubbeyi izliyor. Swirler havasına oranı da ayrıca verilir (sürüklenen gaz yüzünden 100'ü geçebilir).
```

## h05 · `hesap/h05_geri_akis.py`

Geri akış (merkez geri dolaşım bölgesi, CRZ).

```text
Eksen: swirler ekseninde (x = 1,5–60 mm, 0,5 mm aralık) u_x < 0 olan aralık ve en küçük u_x.
Kesit: x = x0 düzleminde (|x − x0| < 0,5 mm hücreleri) geri debi = Σ_{u_x<0} ρ|u_x|V / ΣV · A,  net = Σ phi (yüz debisi) ; oran = geri/net.
  Önceki hava.py / geri_akis.py tanımıdır. karisim.py'nin geri debisi basamaklı yüzeyden alınır; dönen akış basamaktan girip çıktığı için ondan büyüktür.
Hacim: u_x < 0 olan hacim payı.
Swirler kanalı: x = −2…−6 mm'de, rs < r_uç + 0,9 mm içinde geri giden debi (alevin kanala girme tehlikesi).
```

## h06 · `hesap/h06_alev_tutunma.py`

Alev var mı, tutunuyor mu? (yalnız yakıtlı koşular)

```text
Ölçüler: en yüksek sıcaklık; x dilimlerinde hacim ortalaması sıcaklık (28,5 < r < 67,5 mm, önceki alev.py tanımı) ve > 1500 K hacim payı;
C kaynağının ağırlık merkezi (alevin eksenel yeri).
Karar kuralı (bu klasörde seçilen eşikler, hepsi aşağıda sabit):
  SÖNDÜ       : en yüksek sıcaklık < 1000 K
  KUBBEYE YAKIN YANIYOR : x = 10–30 mm'de hacmin en az %30'u > 1500 K
  AŞAĞI KAYMIŞ: x = 30–50 mm'de hacmin en az %30'u > 1500 K, ama x = 10–30 mm'de %30'un altında
  ZAYIF       : bunların dışında, sıcak hücre var
Karar tek kayda bakar; "kalıcı mı?" sorusu için iki kayıt arasındaki değişim (zaman_degisimi.py) gerekir.
```

## h07 · `hesap/h07_karisim.py`

Yakıt-hava karışımı (yalnız yakıtlı koşular).

```text
phi = Z/(1−Z)·14,92 (Z = Zmean, buhar yakıtın karışım oranı). Pencere: Z = 0,025–0,14 (phi ≈ 0,38–2,43), önceki karisim.py tanımı:
altı yakıtça fakir, üstü yanamayacak kadar zengin sayılır.
UYARI: Yakıt dengesi (h16) kapanmıyorsa Z ve phi olduğundan büyüktür.
Buharlaşma = ZSource·V. Karışmamışlık (yerel) = Zvar/(Z(1−Z)), yakıt ağırlıklı ortalama. Kesit karışmamışlığı = std(Z)/ort(Z), debi ağırlıklı, x = 100 mm.
```

## h08 · `hesap/h08_sprey.py`

Sprey (çözücü günlüğündeki sprayCloud bloklarından, vakanın zamanındaki son blok).

```text
Parsel kaybı = duvara yapışan/çıkan + çıkıştan kaçan parsellerin kütlesi / verilen kütle.
```

## h09 · `hesap/h09_cikis.py`

Oda çıkışı (x ≈ 110 mm yaması). Bütün ortalamalar debi ağırlıklıdır.

```text
T4 = Σṁ T/Σṁ ;  desen katsayısı PF = (T_maks − T4)/(T4 − T3) ;  profil katsayısı = (yarıçap bandı ortalaması en büyük − T4)/(T4 − T3), 10 bant.
Mach = U/sqrt(γRT), γ = 1,33 (sıcak) ya da 1,4 (soğuk), R = 287 J/kgK (kabul).
EI_CO = 1000·Y_CO/yakıt kütle oranı [g/kg yakıt].  Yanma verimi = 1 − (Y_CO·10,1 + Y_C12H26·44,1)/(Z·44,1)  (alt ısıl değerler MJ/kg; öteki yarı ürünler sayılmaz, bu yüzden üst sınırdır).
Yakıt kapanması = çıkıştaki toplam yakıt (Zmean akısı)/verilen yakıt. 1'den %10'dan fazla uzaksa 'güvenilir' = false: PF, EI_CO ve verim kullanılmamalıdır (bkz. h16).
```

## h10 · `hesap/h10_jet_nufuzu.py`

Delik jetleri: momentum akısı oranı ve nüfuz.

```text
J = (ρU²)_jet/(ρU²)_ana akış ; jet: delikteki debi ortalaması; ana akış: deliğin 3 mm önündeki kesitte eksenel net debi ve alan ortalaması yoğunluk.
Holdeman C = (S/H)·sqrt(J), S = delik aralığı (jet ucu yarıçapında), H = kanal yüksekliği (r_dış − 29).
En iyi karışım (Holdeman): karşılıklı sıralar C ≈ 1,25, tek taraf C ≈ 2,5, kaydırılmış karşılıklı C ≈ 5.
Nüfuz tahmini Y_maks = 1,15·D·sqrt(J)·sin90° (Lefebvre).  Ölçülen nüfuz: delik ekseninin düzleminde radyal hızın çıkıştaki değerin %20'sine düştüğü derinlik.
```

## h11 · `hesap/h11_simetri_duzgunluk.py`

Swirler çıkış düzgünlüğü ve vorteks simetrisi.

```text
Düzgünlük γ = 1 − Σ|u − ū|A/(2ūΣA), x = −2 mm, u_x (rs < R). CoV = 45° dilimlerdeki debinin std/ort'u.
Ayna farkı: swirler ekseni düzleminde (z = 0) üst ve alt yarının farkı, 1,5 < x < 19, rs < 18,9 mm:
  100·rms|(u_x,u_r)_üst − (u_x,u_r)_alt| / rms|ortalama|   (önceki ayna.py tanımı; o betik 0,05 mm ızgara ve üç açı ortalaması, bu 0,5 mm en yakın hücre kullanır)
Sıfır = tam simetrik.
```

## h12 · `hesap/h12_sureler_yukleme.py`

Kalış süresi, yükleme, ısı yoğunluğu, türbülans.

```text
Kalış süresi τ = Σ ρV / ṁ (bölgedeki kütle / bölgeden geçen debi).
Yükleme θ = ṁ_hava/(V·p^1,8) [kg/(s·m³·atm^1,8)] (Lefebvre yükleme parametresinin sıcaklık çarpanı olmayan biçimi).
Isı yoğunluğu = ṁ_yakıt·44,1 MJ/kg/(V·p) [MW/(m³·atm)] (yakıtın tamamı yandı varsayımı; alev sönmüşse yazılmaz).
Türbülans şiddeti Tu = sqrt(2k/3)/|U| yerine kesit hızına bölünür: sqrt(2k/3)/U_ort. Karışma süresi = k/ε (kütle ortalamalı ortanca).
Damköhler = karışma süresi/kimyasal süre, kimyasal süre = ρ·C/ω_C, ω_C'nin en büyüğünün %1'inden büyük olduğu hücrelerde hacim ortancası.
```

## h13 · `hesap/h13_ag_yakinsama.py`

Ağ ve yakınsama: hücre sayısı, y+ (son kayıt, yama ortalaması), kütle dengesi, son 100 iterasyonun ilk kalıntı ortalaması,

```text
giriş basıncının son 200 iterasyondaki oynaması (std/kayıp).  "oturmuş" = oynama ≤ %2 ve |giriş+yakıt−çıkış| ≤ %0,5 (bu klasörde seçilen eşikler).
```

## h14 · `hesap/h14_hava_kaynagi.py`

Alev tüpündeki havanın kaynağı (hangi açıklıktan girdi?). Yüz debileriyle taşınım denklemi, difüzyonsuz (önceki hava.py yöntemi):

```text
    c_P·Σṁ_giren = Σ ṁ_giren·c_komşu ;  giriş açıklığında c = 1
Her açıklık grubu için çözülür (GMRES). Sonuç: x dilimlerinde kütle yüzdesi. Toplam %100'e kapanmalı (denetim).
```

## h15 · `hesap/h15_duvar_gazi.py`

Duvara komşu ilk hücredeki gaz sıcaklığı (yalnız yakıtlı koşular), alan ağırlıklı. METAL SICAKLIĞI DEĞİLDİR: duvarlar çözümde adyabatiktir,

```text
metal sıcaklığı için katı ısı iletimi (CHT) gerekir. Yalnız "hangi yüzey sıcak gaz görüyor" sorusuna yanıt verir.
```

## h16 · `hesap/h16_yakit_dengesi.py`

Yakıt dengesi (yalnız yakıtlı koşular), g/s:

```text
  verilen     = enjektör debisi (sprayCloudProperties)
  buharlaşan  = Σ ZSource·V  (gaza kütle olarak geçen yakıt; günlükteki "FGM spray transfer" ile aynı olmalı)
  çıkan       = çıkış yamasında Σ phi·Zmean ;  çıkan_kütle = çıkış debisi − hava debisi (süreklilik denkleminden)
Oturmuş ve korunumlu bir çözümde çıkan = buharlaşan olur. fark = çıkan − buharlaşan.
  fark > 0 : ya biriken eski yakıt boşalıyordur (zamanla azalır) ya da Z denklemi yakıt üretiyordur.
x kesitlerindeki net Z akısı, buharlaşmanın bittiği yerden sonra artıyorsa üretim oradadır.
Kütle dengesi kapanıp Z dengesi kapanmıyorsa sorun yalnız Z denklemindedir. Proje bulgusu (24.12.2026, alev işi): Z taşınımındaki `bounded` şeması.
```

## h17 · `hesap/h17_liner_sicakligi.py`

Liner ve kubbe METAL sıcaklığı: korelasyonlarla ısı dengesi + metalde iki boyutlu iletim (yalnız yakıtlı koşular).

```text
CFD'nin duvarı adyabatiktir, metal çözülmez. Burada sıcak yüzdeki her duvar yüzü bir metal parçasıdır (1 mm sac) ve her parçada
    C1 + R1 + (komşu metalden iletim) = C2 + R2 + (delik kenarı)        [W]
denge sağlanana kadar metal sıcaklığı aranır.
  C1 = h1 (T_ad − Tw,sıcak)       T_ad = duvara komşu ilk hücrenin gaz sıcaklığı (duvar adyabatik olduğu için adyabatik duvar sıcaklığıdır;
                                  duvar yanında akan soğuk havanın etkisi bunun içindedir, ayrıca film korelasyonu kullanılmaz)
  C2 = h2 (Tw,soğuk − Ta)         Ta = T3 + halkada o noktaya kadar alınan ısı/(debi·cp)
  h1 ve h2 dört yolla hesaplanabilir (h1_yontem, h2_yontem), çünkü en büyük belirsizlik buradadır:
    'kayma' (temel): h = ρ cp u*/T+(y+), Kader (1981) sıcaklık duvar yasası, y = 2 mm; u* CFD'nin duvar kaymasından
    'boru'         : h = 0,020 k/D^0,2 (ρU/μ)^0,8 (Lefebvre); ρU duvardan 2 mm uzaktaki CFD değeri, D = 2 x kanal ya da halka yüksekliği
    'ortalama'     : aynı bağıntı, sıcak yanda ρU = net debi/kesit (Lefebvre'nin özgün biçimi)
    'k'            : Kader yasası, u* = Cμ^¼ √k (k: duvardan 2 mm uzaktaki türbülans enerjisi). Genellikle en yüksek h'yi verir
  R1 = 0,5 σ (1+εw) εg Tg^1,5 (Tg^2,5 − Tw^2,5) ;  εg = 1 − exp(−290 p L (q lb)^0,5 Tg^−1,5)   (Lefebvre; p kPa, lb m)
       L = 336/H² (H: yakıttaki hidrojen, kütlece %) ; lb = 1,2 x kanal yüksekliği (dış), 1,0 x (iç ve kubbe) ; q = kesitteki yakıt/hava
       Tg = kesitte (±5 mm) hacimce <T⁴>^¼
  R2 = σ (Tw⁴ − T3⁴)/(1/εw + 1/εc − 1) ; dış gövde T3 sıcaklığında
  Delik kenarı = h_d t (kenar uzunluğu)(Tw − T3) ; h_d = 0,664 k/t Re_t^0,5 Pr^⅓ (sac kalınlığı boyunca laminer levha; ayrılma ve
       deliğe yaklaşan havanın hızlanması sayılmaz, bu yüzden delik çevresi gerçekte daha soğuk olabilir)
Kaplama (isteğe bağlı, yalnız dış ve iç linerin sıcak yüzü; kubbe kaplamasız): metal + bağ kaplaması + YSZ seri ısı dirençleridir, C1 + R1 = (Tyüzey − Tmetal) / (Σ kalınlık/k).
       Kaplama 1 mm metalin üstüne eklenir. YSZ yüzeyinin ışınım yutması ve yayması NASA TP-1190 (1978) bağıntısıyla kalınlığa ve sıcaklığa bağlıdır.
       Kaplamanın içinde yanal iletim, deliklerin kaplamayla daralması ve kaplamanın akışa etkisi sayılmaz; delik kenarı çıplak metaldir.
       turlar.json kaydında "h17": {"ysz_mm": 0.4, "bag_mm": 0.1} ile açılır; kayıttaki "h17" sözlüğü VARSAYIM'ın üstüne yazılır.
Yöntem, NASA TN (1973, NTRS 19730007232) ile aynı kurgudadır; orada hesap ölçülenden yaklaşık %7–8 yüksek çıkmış, birleşik hata payı ~%16 verilmiştir
(10–27 atm). Burada basınç 3,7 atm, yani o aralığın dışındadır. Malzeme, yayıcılık ve is miktarı BİLİNMİYOR: VARSAYIM sözlüğüne bakın.
"duyarlılık" bölümü her varsayımı tek tek değiştirip sonucu yeniden verir. Göbek/enjektör, kanatlar ve x > 86 mm hesaba katılmaz.
```

## Tahminler · `hesap/tahminler.py`

```text
tahminler.py: CFD'den gelmeyen, elle yapılmış ön tasarım TAHMİNLERİ. Sonuç değildir.
1) φ (yalnız swirler havası) = yakıt/hava / f_st.   f_st: hesaplarda 1/14,92 = 0,0670 (n-dodekan).
2) Alan oranı: C_d ve Δp dağılımı sabit → debi ∝ alan;  pay' = pay·k/(1 + pay·(k − 1)),  k = A'/A.
   (Bütün delikleri içeren biçimi: orijinal/tur7_11/kopma/alan_orani.py.)
3) Kanat arası alan yalnız halka alanıyla: k = (r_uç'² − r_g²)/(r_uç² − r_g²); kanat kalınlığı ve açı değişmez kabul edilir.
```

## Hesaplanabilir, ama burada henüz yok

| Hesap | Ne gerekiyor |
|---|---|
| Tur 3 | 1000. iterasyon kaydı yok, koşu 508. iterasyonda kalmış; öteki turlarla karşılaştırılamaz |
| Kanal içi ayrıntılı ters akış profili | `orijinal/tur7_11/kopma/kanal` betikleri var; h05 yalnız geri debiyi verir |
| Zaman ortalaması (salınan akış için) | Birkaç yüz iterasyon boyunca art arda kayıt. Tur 1–6 için eskileri `orijinal/swirler/olcum` içinde |
| Zayıf söndürme sınırı (LBO) | Yakıtı adım adım azaltan ek reaktif koşular |
| Eşit olmayan komşu swirler etkisi | İki sektörlü (90°) model |

## Bu modelle hesaplanamaz

| Hesap | Neden |
|---|---|
| NOx | Kullanılan kimyasal mekanizmada azot oksit yok |
| İs | İs modeli yok |
| Kesin kubbe ve liner metal sıcaklığı | Duvarlar adyabatik; katıyla birlikte ısı çözümü (CHT) gerekir. h17 korelasyonlarla tahmin verir, h15 yalnız duvara komşu gazı verir |
| Akustik, alev titreşimi | Çözüm zamandan bağımsız (RANS); LES ya da URANS gerekir |
| Damla parçalanması ve gerçek damla dağılımı | Sprey tek boy 30 mikron damla olarak veriliyor, parçalanma modeli kapalı |
