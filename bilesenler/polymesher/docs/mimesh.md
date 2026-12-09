# MiMesh: polyMesher'ın özgün ağ çekirdeği

polyMesher iki ağ çekirdeğiyle çalışacak şekilde kuruludur. Seçim cfg'deki `mesher` anahtarıyla yapılır:

| `mesher` | Ne yapar | Durum |
| --- | --- | --- |
| `gmsh` (varsayılan) | CAD içe aktarma, yüzey ağı ve çekirdek tet Gmsh 4.15'te | Bugünkü davranış, bayt bayt aynı |
| `mimesh` | Özgün çekirdek MiMesh | Faz 0: yalnız arayüzler hazır, seçilirse açık bir hatayla durur |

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

## Sonraki fazlar

1. Faz 1: `Geom` için OCCT uygulaması (STEP adlı yüzleri doğrudan okur).
2. Faz 2: `Mesher::generate(1/2)` için özgün yüzey ağı.
3. Faz 3-4: `Mesher::generate(3)` için özgün tet çekirdeği ve iyileştirme.
4. Faz 5: periyodik eşleme ve `MeshStore`'un özgün uygulaması.
