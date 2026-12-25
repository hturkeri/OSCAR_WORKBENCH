# Yakıtın hep tam yanması: neden ve üç seçenek

Üç ayar da varsayılan olarak **kapalıdır**. Kapalıyken tablo ve çözüm değişmez.

## Neden

Tablo integrali `c` ve `eta` için delta PDF kullanır: hücredeki gazın tamamı aynı ölçüde
yanmış sayılır. Yakıt kalmaması iki eksikten gelir:

1. **Karışım sınırı yok.** Yanmamış gaz kimyasal hızla tüketilir. NIST metanol sprey
   alevinde (kaynak ağırlıklı ortanca) tablonun hızı `omega/(rho (C_b-C))` 1,2e4 1/s,
   türbülansın karıştırma hızı `epsilon/k` ise 16 1/s'dir.
2. **Kaynak ısı kaybını görmüyor.** `source_enthalpy_policy adiabatic-volumetric-frozen`
   adyabatik alevin `omega_C` değerini bütün `eta` düzeylerine kopyalar.

## Seçenekler

| Yer | Anahtar | Anlam |
|---|---|---|
| `constant/fgmProperties` | `mixingRateConstant A;` | `omega_C = k (C_b-C)` içinde `k <= rho A epsilon/k_t`. Eddy-dissipation modelinin (Magnussen-Hjertager) olağan değeri 4. 0 = kapalı. `k_t = 0` olan hücre sınırlanmaz. |
| `fgm.py` ayarı | `heat_loss_source true` | Her karışımda alev artan ısı kaybıyla, sönene dek yeniden çözülür; `omega_C(c, eta<0)` bu alevlerden gelir. Yalnız `strained-premixed`. `defect_number` en az 8, öneri 16. |
| `constant/fgmProperties` | `evaporationEnthalpy L;` | [J/kg]. Sıvı yakıtın buharlaşma ısısı `Z L` kadar entalpi eksiği yaratır. Kaynak `ha + Z L` ile okunur; T, rho ve bileşim değişmez. 0 = kapalı. Yalnız sprey ve ısı kayıplı tabloyla anlamlıdır. |

Isı kayıplı alevde entalpi `h(T,Y) = h_u - f (h_u - h(T_min,Y))`, `f = -eta`. Sönme düzeyi
`counterflow_k` gerinim hızına bağlıdır. Sönmenin ötesinde kaynak sıfırdır ve hiçbir düzeyde
adyabatik değeri aşmaz. `eta > 0` tarafı adyabatik değerde kalır.

Arayüz: Models > Species, Flamelet ve Premix sekmeleri.

Uygulama `src/FGMCombustion/FGMProgressSource.H` içindedir (yalnız başlık dosyası). DLL'ler
aynı kalır; beş çözücü yeniden derlenmelidir. Eski çözücü anahtarları
sessizce yok sayar; arayüz hesap başlarken bunu denetler ve uyarır.

