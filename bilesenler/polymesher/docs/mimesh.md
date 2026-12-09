# MiMesh: polyMesher'ın özgün ağ çekirdeği

polyMesher iki ağ çekirdeğiyle çalışacak şekilde kuruludur. Seçim cfg'deki `mesher` anahtarıyla yapılır:

| `mesher` | Ne yapar | Durum |
| --- | --- | --- |
| `gmsh` (varsayılan) | CAD içe aktarma, yüzey ağı ve çekirdek tet Gmsh 4.15'te | Bugünkü davranış, bayt bayt aynı |
| `mimesh` | Özgün çekirdek MiMesh | Faz 1: geometri çekirdeği hazır, ağ üretimi yok; seçilirse açık bir hatayla durur |

Gmsh seçeneği kaldırılmayacak: MiMesh hazır olduğunda da `mesher gmsh` çalışmaya devam eder.

Plan ve gerekçe: [Gmsh'siz özgün mesher planı](https://claude.ai/artifact/UYHod2Ls5pEEwvfakh4fZ1).

## Çekirdek katmanı (Faz 0)

polyMesher'ın Gmsh'e yaptığı her çağrı `pm::kern` arayüzlerinden geçer. Kaynakta doğrudan `gmsh::` çağrısı kalmamıştır.

| Arayüz | Erişim | Kapsam |
| --- | --- | --- |
| `Session` | `pm::kern::session()` | başlatma/kapatma, seçenekler, günlük, model yönetimi, `merge` / `write` |
| `Geom` | `pm::kern::geom()` | STEP içe aktarma, topoloji (varlık, sınır, komşuluk), izdüşüm, parametre, eğrilik, kütle |
| `MeshStore` | `pm::kern::store()` | düğüm ve eleman deposu (aşamalar arası veri), periyodik düğüm eşleri |
| `Mesher` | `pm::kern::mesher()` | boyut geri çağrısı ve alanları, gömme, periyodik kısıt, `generate(1/2/3)` |

Dosyalar:

- `pm_kernel.hpp`: dört arayüz. Gmsh başlığını içermez; imzalar gmsh.h 4.15.2'dekilerle aynıdır (varsayılan değerler dahil).
- `pm_kernel_gmsh.hpp`: Gmsh uygulaması; her yöntem aynı adlı Gmsh işlevine birebir iletir.
- `pm_kernel_select.hpp`: etkin çekirdeğin seçimi (`mesher` anahtarı) ve `session()`, `geom()`, `store()`, `mesher()`.
- `tools/kernel_uret.py`: ilk iki dosyanın üreticisi. Yeni bir Gmsh işlevi gerekirse önce bu betiğin `M` tablosuna eklenir:
  `python3 tools/kernel_uret.py <gmsh-sdk>/include/gmsh.h .`

Çalışma günlüğünde `[MESHER] cekirdek: gmsh` satırı, `polyMesher_kayit.json` ayarlarında `"mesher"` alanı yer alır.

## Faz 0 doğrulaması (2026-12-09)

`tests/a0_regresyon.sh` ile `run/accept` altındaki 58 vaka (swirler hariç; geometrisi depoda yok) ve `ornek/sektor`,
eski (v33.6) ve yeni ikiliyle koşuldu: 290 çıktı dosyasının SHA-256'sı birebir aynı, bütün vakalar `rc=0`. Taban ikilisinin
1 ve 4 iş parçacığında da aynı çıktıyı verdiği ayrıca doğrulandı. `-Wall -Wextra` uyarı sayısı değişmedi (7).

## Faz 1: geometri çekirdeği (OCCT)

`mimesh/mm_geom.hpp`, `pm::kern::Geom` arayüzünü OpenCASCADE (OCCT) ile uygular. Yalnız OCCT'ye bağlanır
(LGPL-2.1 + OCCT istisnası); Gmsh başlığı ve kodu kullanılmaz. Gmsh ile aynı sonucu vermesi gereken davranışlar Gmsh'in
belgelenmiş API'sinden ve çıktılarının karşılaştırılmasından kuruldu.

- STEP (XCAF ile, adlarla birlikte) ve BREP okuma. Varlık numaraları Gmsh seçeneğindekilerle aynıdır: `--list`
  çıktısındaki yüz numaraları ve cfg'lerin patch tanımları iki çekirdekte de geçerlidir.
- Topoloji: varlıklar, yönlü / birleşik / özyinelemeli sınır, komşuluklar, silme.
- Geometri: kütle, ağırlık merkezi, sınır kutusu, tür adı, izdüşüm, parametre, parametreden konum, eğrilik, asal eğrilikler.
- MiMesh'e özgü: STEP'te ad taşıyan yüzlerin adları (`stepFaceNames()`); Gmsh bunları okumaz.
- Henüz yok: `addPoint` / `fragment` (periyodik köşe işleme, Faz 5) ve IGES. Çağrılırsa açık hatayla durur.

Doğrulama: `mimesh/tools/mimesh_geom_karsilastir.py`, her modeli Gmsh 4.15.2 ve MiMesh ile açıp karşılaştırır
(topoloji tam eşit, sayılar göreli 1e-9, eğrilik 1e-6). CI'daki `mimesh-geom` işi bunu 21 modelde koşar:
`run/accept` (14), `ornek` (3), persistCAD örnekleri (enjektör, 5 hacim ve 129 yüz dahil 4 model). 2026-12-09 sonucu:
21 / 21 eşit. Endüstriyel modellerde 209 izdüşümde Gmsh yerel bir en yakın noktada kalırken MiMesh gerçek en yakın
noktayı buldu; karşılaştırma bunu MiMesh'in noktası Gmsh'inkinden uzak değilse kabul eder.

Derleme ve karşılaştırma (Linux):

```
sudo apt-get install libocct-data-exchange-dev libocct-modeling-algorithms-dev libocct-foundation-dev \
    libocct-modeling-data-dev libocct-ocaf-dev libocct-visualization-dev
pip install gmsh==4.15.2
bash mimesh/derle.sh /tmp/mm_geom_dump
python3 mimesh/tools/mimesh_geom_karsilastir.py /tmp/mm_geom_dump run/accept/*.step ornek/*.step
```

MiMesh henüz polyMesher ikilisine bağlanmadı: ağ üretimi (Faz 2) gelene kadar `mesher mimesh` açık bir hatayla durur ve
polyMesher'ın Windows derlemesi OCCT gerektirmez.

## Sonraki fazlar

1. Faz 2: `Mesher::generate(1/2)` için özgün yüzey ağı. Bu fazla birlikte MiMesh polyMesher'a bağlanır ve `mesher mimesh`
   ilk kez çalışır (yüzey MiMesh, tet geçici olarak Gmsh).
2. Faz 3-4: `Mesher::generate(3)` için özgün tet çekirdeği ve iyileştirme.
3. Faz 5: periyodik eşleme (`fragment`), `MeshStore`'un özgün uygulaması ve Gmsh'siz kurulum seçeneği.
