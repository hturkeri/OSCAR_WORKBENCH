# OSCAR Private ↔ OpenFOAM hız karşılaştırması

Faz 0 taban çizgisi: aynı makinede, aynı ağda, eşleştirilmiş ayarlarla OSCAR Private ve OpenFOAM `simpleFoam`
yakınsama süresi, iterasyon başına süre, tepe bellek ve sonuç farkı. Regresyona ve CI'ya GİRMEZ (dakikalar–saatler
sürer); çözücü hızını etkileyen değişikliklerden sonra elle koşulur.

OpenFOAM yalnız **harici program** olarak çalıştırılır (`simpleFoam`, `decomposePar`, `reconstructPar`, `mpirun`).
Betikler yalnız metin girdi dosyaları (vaka sözlükleri) yazar ve günlükleri okur; OpenFOAM kaynağı kullanılmaz.

## Gereksinimler

* Derlenmiş OSCAR Private (`bash derle.sh /tmp/opb/oscar_private`).
* OpenFOAM (ESI). Ubuntu 24.04'te: `sudo apt-get install openfoam` (v1912, ortam dosyası
  `/usr/share/openfoam/etc/bashrc`). Başka kurulum için `--of-bashrc <bashrc>`.
  Not: Ubuntu paketinde scotch kütüphanesi boş; paralel ayrıştırma hiyerarşik bölmeyle yapılır.
* Python 3 + numpy.

## Kullanım

```
# orta boy vakalar, aynı kalıntı eşiğine kadar, seri ve 4 çekirdek (~1.5 saat, 4 çekirdekli makine)
python3 -B tools/hiz_karsilastirma/hiz_karsilastir.py /tmp/opb/oscar_private --cikti ~/op_hiz \
        --vaka kavite50,basamak_kw_x4,basamak_ke_x4,kanal3b_kw,kanal3b_ke --np 1,4

# 1M hücre: 40 iterasyonda iterasyon başına süre (ilk 5 iterasyon ortalamaya girmez)
python3 -B tools/hiz_karsilastirma/hiz_karsilastir.py /tmp/opb/oscar_private --cikti ~/op_hiz \
        --vaka kavite100,kanal3b_kw_1m,kanal3b_ke_1m --np 1,4 --kip iter --iter 40 --isinma 5

# yalnız OpenFOAM, SIMPLEC (iterasyon sayısı kaldıracı)
python3 -B tools/hiz_karsilastirma/hiz_karsilastir.py /tmp/opb/oscar_private --cikti ~/op_hiz \
        --vaka kavite50 --np 4 --cozucu openfoam --of-simplec --etiket simplec

# tablo + sonuç farkı
python3 -B tools/hiz_karsilastirma/karsilastir.py ~/op_hiz --md rapor.md --json rapor.json
```

İş parçacığı havuzu olan bir OSCAR dalında: `--oscar-ek "--threads 4"`.

## Vakalar

| ad | ağ | model |
|---|---|---|
| `kavite50`, `kavite100` | 3B kapak sürümlü kavite, Re = 100, 50³ / 100³ | laminer |
| `basamak_kw`, `basamak_ke` (+ `_x4`) | 2B geri basamak, Driver-Seegmiller, duvar fonksiyonu ağı, 6 440 (x4: 97 493) hücre | k-ω SST / k-ε |
| `kanal3b_kw`, `kanal3b_ke` (+ `_1m`) | 3B kare kanal 3 m × 0.1 m × 0.1 m, 120×32×32 (1m: 240×64×64) | k-ω SST / k-ε |

İki çözücü aynı `polyMesh` dosyasını okur (kutu ağları OSCAR `--write-mesh` ile, basamak `tests/dogrulama_ke.py`
üreteciyle yazılır), bu yüzden sonuçlar hücre hücre karşılaştırılabilir. Eşleştirme tablosu `hiz_karsilastir.py`
başlık belgesindedir.

## Sonuçlar (2026-12-12, 4 çekirdekli bulut, OSCAR PR 25 dalı 81ccd5e9, OpenFOAM v1912)

Bkz. `sonuclar_2026-12-12.md` (bu dizinde) ve Faz 0 raporu.
