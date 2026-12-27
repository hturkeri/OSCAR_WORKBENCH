# FGM termal eşleşmesi

OpenCFD v2412'nin `turbulentTemperatureCoupledBaffleMixed` ve `mixedEnergy`
sınır koşullarından türetilmiştir; özgün GPL başlıkları kaynaklarda korunur.

- `compressible::fgmCoupledTemperature`: mapped gaz–katı sıcaklık eşleşmesi;
  FGM gazı için entalpi operatörünün sekant iletkenliğini kullanır.
- `fgmCoupledEnthalpy`: gaz arayüzünde tablodan tam h(Twall) dönüşümü;
  mapped Robin katsayısı korunur.

Gazdaki `ha` ve iki bölgedeki `T` birlikte yapılandırılmalıdır. Katının h
alanını `solidThermo` oluşturur. Kütle/tür geçişi içermeyen arayüzler içindir.
Ayrıntılar ve doğrulanmış caseler: [CHT_README.md](../../CHT_README.md).


Radyasyon: `qr` ve `qrNbr` isteğe bağlıdır (varsayılan `none`). P1 gaz tarafında `qr qr; qrNbr none;`, opak katı tarafında `qr none; qrNbr qr;` kullanılır. Her iki bölge radyasyon çözüyorsa ikisi de `qr qr; qrNbr qr;` kullanır. Arayüz sıcaklığına `(qr + qrNbr)/(KDelta + KDeltaNbr)` katkısı eklenir. Radyasyonlu bağlantı aynı MPI dünyasındaki bölgeleri gerektirir. Ayrıntılar: [CHT_RADIATION.md](../../CHT_RADIATION.md).
