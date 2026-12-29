# Aerojet: tur tur hesap sonuçları

`hesap/tablo.py` tarafından `sonuclar/*.json` dosyalarından üretilir. Excel için `sonuclar.csv`. Tanımlar `HESAPLAR.md` içinde.

**Okumadan önce**

- **Koşullar aynı değil.** Tur 8 ve öncesi 22 g/s, 300 K, 101 325 Pa; Tur 9 ve sonrası 85 g/s, 470 K, 370 000 Pa (45° sektör). Paylar ve yüzdeler karşılaştırılabilir, g/s ve m/s değerleri doğrudan karşılaştırılamaz.
- **Yakıt dengesi Tur 7–11 reaktif koşularının hiçbirinde kapanmıyor.** Tur 8, 9 ve 11'de çıkıştan, buharlaşandan fazla yakıt geçiyor. φ, zengin hacim ve sıcaklık değerleri bu yüzden kesin değildir; çıkış verimi, CO ve PF "geçersiz" yazılmıştır. Alev işinin bulgusuna göre neden, Z denklemindeki `bounded` ayarıdır.
- **Tek kayıt.** Her sütun tek iterasyondur. Akış salındığı için geri akış ve vorteks farkı kayıttan kayda değişir.
- **Tur 11 it1657** sürmekte olan koşunun ara kaydıdır.
- "Karar" satırı h06'daki eşiklere göredir ve tek kaydı anlatır; alevin kalıcı olduğunu göstermez.
- Üst/alt vorteks farkı ortalama hıza bölünür; ortalama küçükse (Tur 7) %100'ü aşar.
- **Liner metali (h17) bir tahmindir**, CFD sonucu değildir: malzeme, yüzey yayıcılığı ve is miktarı varsayımdır, ısı taşınım yöntemine göre en sıcak nokta yüzlerce K değişir (`duyarlılık`, `sonuclar/*.json`). Şimdilik Tur 12 (it1200, it2000, ortalama) Tur 13 (ortalama) ve Tur 14 (ortalama: it. 2000–2304, yalnız 305 iterasyon; it1100: oturmamış ön kayıt) için hesaplandı; adında TBC olan kayıtlar aynı akışla 0,4 mm YSZ + 0,1 mm bağ kaplamalı liner içindir (kubbe kaplamasız); bu kayıtlarda öteki hesaplar çalıştırılmadı. Karşılaştırma için "ortalama" kayıtlarını kullan: Tur 12 it. 3378–5000, Tur 13 it. 2000–4000 ortalaması; it1200 ve it2000 oturmamış anlık kayıtlardır.
