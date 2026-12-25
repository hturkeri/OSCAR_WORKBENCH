# poly_motor: polihedral motor deneyleri

Üretim kodundan ayrıdır; hiçbir üretim derlemesi bu klasörü okumaz. Silmek deneyi bütünüyle geri alır.

- `belgeler/`: A mimari, B gather ve önbellek, C dual merkez ve birleştirme, D sınır tabakası / şişirme / geometri, E süre ve Gmsh, literatür, entegrasyon planı
- `yama/`: ana kaynağın kopyasına sırayla uygulanan yamalar (01–04)
- `prototip/`: başlıklar ve bağımsız araçlar
- `araclar/`: `derle_deney.sh` (yamalı motor), `derle_araclar.sh` (araçlar), `kosu.py` (ölçüm), `metrik.py`
- `sonuclar/`: ham ölçümler

| Ortam değişkeni | Etki | Varsayılan |
|---|---|---|
| `PM_AYRISIM=eski/paralel/onbellek` | kalite ölçümü | onbellek |
| `PM_ONBELLEK_DENETLE=1` | önbelleği eski ölçümle bit bit karşılaştırır | kapalı |
| `PM_GATHER=atomik/seri/ayrik/kova/oto` | satır toplama yöntemi | atomik |
| `PM_DUAL_ADAPT=1` (2: bütün tetler) | uyarlamalı dual merkez, ağı değiştirir | kapalı |
| `PM_FINISH_KISMI=1` | kalite bitişinde kısmi kabul, ağı değiştirebilir | kapalı |
