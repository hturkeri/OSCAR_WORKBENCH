# Aşama C: uyarlamalı dual merkez ve kalite kısıtlı hücre birleştirme

## C1. Uyarlamalı dual merkez (`prototip/dny_dualmerkez.hpp`, `dny_yildiz.hpp`, `yama/03_dual_merkez.patch`)

Dual hücrenin köşesi bir tetin temsil noktasıdır. Tette geometrik merkez (köşe ortalaması) ile hacim merkezi aynı noktadır; bağımsız iki aday değildirler.
Adaylar: hacim merkezi; çevrel merkeze doğru 0,25 / 0,5 / 0,75 / 1 kesir (nokta tetin içinde kalır, en küçük barisentrik pay 0,02); iç teğet merkezi.

```
onarım döngüsünden sonra, topoloji sabitken, 2 geçiş:
  iş = zayıf hücreye değen tetler (içbükey, açı > 40° ya da çarpıklık > 1,2)
  sabit karma sırası; sabit boylu yığınlar
  yığın içinde paralel ve salt okunur: her aday için yalnız etkilenen yıldızı ölç
  sıra ile uygula; okuduğu hücre bu yığında değişmişse öneri sonraki yığına kalır
kabul: negatif hacim/piramit, tet, içbükey, açı > 70°, çarpıklık > 4 sayaçlarının hiçbiri artmaz,
       yerel en büyük açı ve çarpıklık kötüleşmez (30° ve 1,5 altı serbest), amaç en az binde 1 azalır
aksi halde nokta olduğu gibi kalır (geri alma)
```

Dual aşamasının hemen sonunda kutu_bl'de içbükey hücre 709 → 38, en büyük açı 69,0 → 44,9° (ilk ayar). Sonraki onarım aşamaları ağı yeniden işlediği için son ağdaki fark daha küçüktür.

Son ağ (checkMesh v1912 ile aynı tanımlı ölçüm):

| Vaka | İçbükey | En büyük açı | Açı %99 | En küçük OQ | checkMesh |
|---|---|---|---|---|---|
| kup | 0 → 0 | 29,6 → 32,7° | 15,3 → 15,1° | 0,714 → 0,782 | OK → OK |
| kutu_bl | 0 → 0 | 58,8 → 55,0° | 40,5 → 40,4° | 0,454 → **0,343** | OK → OK |
| boru_bl | 0 → 0 | 55,3 → 46,9° | 27,2 → 26,6° | 0,357 → 0,499 | OK → OK |
| aralik_bl | 0 → 0 | 58,7 → 52,4° | 42,3 → 41,4° | 0,477 → 0,506 | OK → OK |
| **plaka_bl** | **0 → 849** | 63,4 → 62,0° | 45,2 → 45,2° | 0,314 → 0,182 | **OK → kaldı** |
| basamak_bl | 0 → 0 | 60,2 → 58,5° | 44,6 → 44,6° | 0,336 → 0,420 | OK → OK |
| kama_bl | 271 → 263 | 64,8 → 65,1° | 52,2 → 51,2° | 0,065 → 0,065 | kaldı → kaldı |
| sektor_bl | 1.096 → 928 | 63,6 → 62,1° | 43,7 → 43,2° | 0,251 → 0,252 | kaldı → kaldı |
| aerojet_kaba | 4.544 → 2.583 | 72,87 → 72,89° | 27,2 → 24,4° | 0,036 → 0,046 | kaldı → kaldı |
| aerojet (büyük) | 29.027 → 10.731 | 65,10 → 64,87° | 22,6 → 18,8° | 0,141 → 0,154 | kaldı → kaldı |
| kutu_300k | 0 → 0 | 55,0 → 55,0° | 26,5 → 26,2° | 0,388 → 0,460 | OK → OK |

plaka_bl'nin nedeni: QUALITY finish 2 hücreyi düzeltemedi ve ya hep ya hiç kuralı 849 hücrelik düzeltmeyi geri aldı.
`yama/04_kismi_kabul.patch` (`PM_FINISH_KISMI=1`) kısmi kabule izin verir: 849 → 2 içbükey, tet hatası kalmaz, en büyük açı 68,9° olur. checkMesh yine OK değildir.

Gizlenmemesi gereken kötüleşme: büyük aerojet ağında checkMesh tet hatası 13 → 14 yüz, küçük hacim oranı 4 → 11 yüz. Komşu hacim oranı da %99'da 9,54 → 10,48, en büyükte 271,5 → 277,3 oldu. Yerel ölçüt hacim oranını izlemiyor; üretimden önce eklenmeli. Bu haliyle kabul kapısını geçmez.

Büyük swirler ağında bedel: seçim 29 s, toplam 41–42 → 69,5 s, tepe bellek 1,44 → 2,10 GB (ağın ikinci kopyası). Tek koşu.
1, 2, 4 ve 8 iş parçacığında ağ aynı (kutu_bl, sektor_bl).

Karar: varsayılan olmamalı. Kalite motorunun çalışmadığı periyodik ağlarda isteğe bağlı anahtar olarak değerli.
Var olan `PM_DUAL_PROJECT=1` seçeneği de ölçüldü: ortalama açıyı çoğu küçük vakada düşürdü (boru 5,09 → 3,16°), ama kutu_300k'da en büyük açıyı 55,0 → 61,7°, aerojet_kaba'da 72,9 → 76,3° yaptı. Reddedildi.

## C2. Kalite kısıtlı hücre birleştirme (`prototip/aglomera.cpp`)

```
puan(a, b) = yuvarlaklık + sınırlara uzaklık + ortak alan payı
ret: katman ya da duvar hücresi, yüz > 30, hacim > 2,5 x komşu ortancası, açı > 65°, çarpıklık > 3,5,
     negatif piramit, kapalı olmayan yüzey (kenar 2 kez, Euler 2), boşta nokta, yeni içbükey hücre
açgözlü: numara sırasıyla en iyi komşu | kuyruk: en iyi çift önce, sürüm numarasıyla tembel geçersizleme
```

- İçbükeylik yasağıyla kup, kutu_bl ve basamak_bl'de iki yöntem de **0 birleşme** buldu.
- Yasak kaldırılınca kutu_bl'de kuyruk 9.218 birleşme (8,4 s), açgözlü 9.527 birleşme (1,2 s) yaptı. Bedeli kuyrukta: 8.731 içbükey hücre, en büyük açı 58,8 → 64,9°, en küçük OQ 0,454 → 0,001; checkMesh'te 274 tet hatası ve 170 düşük ağırlık.
- Yalnız minik hücreler (hacmi komşu ortancasının 0,2 katından küçük): aerojet_kaba'da 4 birleşme; tet hatası 158 → 161.

Teknik neden: genel konumda iki dışbükey çokyüzlünün birleşimi, ortak yüzün çevresindeki iki yüzlü açıların hepsi 180°'nin altında kalmadıkça içbükeydir. Dual hücreler neredeyse eş boyutlu olduğu için bu koşul tutmaz.
Karar: ret. Hücre sayısını azaltmanın yolu tet boyut alanıdır. Çökmüş tek hücreler için üretimdeki `pm_cellmerge.hpp` yeterlidir.
Kuyruk süresi derleme sürerken ölçüldü, yalnız büyüklük mertebesi olarak okunmalı.
