# OSCAR Private kaynak düzeni

`src/` ağacı OpenFOAM'un `src/` düzenine benzer biçimde **sorumluluğa göre kategorilere** ayrılır. Her `.cpp/.hpp`
bir kategori dizininde durur, kategoriler arası `#include` yalnız aşağıdaki katman yönünde akar. Kural makine okunur
olarak `docs/kaynak_duzeni.json`'dadır ve her PR'da `tests/kaynak_duzeni.py` ile denetlenir (CI: `OSCAR Private /
Kaynak düzeni`). Bu belge kuralın insan okur halidir; ikisi birlikte değişir.

## Kategoriler

| Kategori | Tür | İçerik | Bugünkü dosyalar |
|---|---|---|---|
| `core/` | temel | Vec3/scalar tipleri, JSON, `ModelRegistry`, `ThreadPool`, `forRange`. Yalnız C++ std'ye bağlı. | `core.hpp`, `json.*`, `ModelRegistry.hpp`, `ThreadPool.*`, `forRange.hpp` |
| `mesh/` | ağ | polihedral ağ veri yapısı, topoloji/geometri, hücre->yüz adresleme, kalite | `mesh.*`, `MeshTopology.hpp`, `MeshGeometry.hpp`, `CellFaceAddressing.hpp` |
| `linearAlgebra/` | numerik yöntem | LDU matris, Krylov çözücüler, AMG | `linsolve.*`, `amg.*` |
| `discretisation/` | numerik yöntem | sonlu hacim ayrıklaştırma: alanlar, sınır koşulları; ileride `gradSchemes/`, `convectionSchemes/`, `interpolation/` | `fields/CellField.hpp`, `boundaryConditions/**` |
| `models/` | fiziksel model | `models/turbulence/` (RANS modelleri, duvar işlemleri); ileride `models/thermophysics/`, `models/combustion/` (FGM), `models/radiation/`, `models/spray/` | `turbulence/**` |
| `solvers/` | çözüm algoritması | basınç-hız eşleme ve denklem montajı; `solvers/simple/` = SIMPLE/SIMPLEC. İleride `solvers/pimple/`, `solvers/coupled/` | `simple/solver*.cpp`, `solver.hpp`, `solver_internal.hpp` |
| `parallel/communication/` | paralel | `Comm` arayüzü ve arka uçları (iş parçacığı, TCP, MPI), başlatıcı, küme zamanlayıcıları | `comm*.{hpp,cpp}`, `launcher.*`, `cluster.*` |
| `parallel/decomposition/` | paralel | bölümleme (RCB/grafik), alan ayrıştırma + halo, bölgeli ön ayrıştırma | `partition.*`, `decomp.*`, `decomp_regions.*` |
| `parallel/context/` | paralel | rank başına çözüm bağlamı (`ParContext`) | `parctx.*` |
| `io/mesh/` | G/Ç | ağ dosya biçimleri (polyMesh) | `polymesh_io.*` |
| `io/case/` | G/Ç | vaka sözlüğü (JSON şeması) okuma/doğrulama | `case.*` |
| `io/output/` | G/Ç | VTK, özet JSON, OpenFOAM biçimli alanlar, iterasyon raporları | `output.*`, `foam_output.*`, `foam_reports.*` |
| `apps/` | uygulama | giriş noktaları ve yardımcı araçlar | `oscarPrivate/main.cpp`, `utilities/decompose/decomp_tool.*`, `utilities/reconstruct/reconstruct.*` |

## Katman yönü (kim kimi `#include` edebilir)

```
core
 ├─ mesh ─ io/mesh ─ parallel/decomposition
 ├─ parallel/communication ─┘        │
 ├─ linearAlgebra (core, communication)
 ├─ io/case (core, mesh)
 ├─ parallel/context (… + linearAlgebra + decomposition)
 ├─ discretisation (core, mesh, io/case)
 ├─ models (core, mesh, discretisation, linearAlgebra, io/case)
 ├─ solvers (hepsi, apps ve io/output hariç)
 ├─ io/output (solvers dahil hepsi, apps hariç)
 └─ apps (her şey)
```

Kesin liste `docs/kaynak_duzeni.json` → `kategoriler.<ad>.bagimlilik`. Aynı kategori içi `#include` serbesttir.
En önemli iki kural: **fiziksel modeller çözücüyü görmez** (model, çözücüye dar bir arayüzle bağlanır; böylece yeni
algoritma eski modelleri değiştirmeden kullanır) ve **numerik çekirdek (linearAlgebra, discretisation) fiziği görmez**.

### Geçici istisnalar (bilinen borç)

Taşıma davranışsız yapıldığı için bugünkü koddaki 15 kural dışı kenar `gecici_istisnalar`'da **dosya çifti** olarak,
nedeni ve planıyla yazılıdır (çoğu: türbülans modelleri `Solver`'a doğrudan erişiyor; `case` model adlarını kayıttan
doğruluyor; `linsolve.cpp` `ProcPatch` uyarlayıcısı). Kurallar:

* Listeye **yeni çift eklenmez**. Yeni kod kural dışı bir kenar gerektiriyorsa önce arayüz çıkarılır.
  İstisnasız olmuyorsa PR açıklamasında gerekçe yazılır ve kullanıcı onayı alınır.
* Bir kenar kalkınca denetleyici "artık gerekmiyor" uyarısı verir; çift listeden silinir.

## Yeni dosya nereye? (karar ağacı)

1. Bir **fiziksel olguyu** modelliyor mu (türbülans, termofizik özellik, yanma/FGM, ışınım, sprey, duvar işlemi)?
   → `models/<olgu>/<modelAdı>/`. Adla seçiliyorsa `OSCAR_REGISTER_MODEL` ile kaydedilir (kayıt yeri denetlenir).
2. Bir **sınır koşulu** mu? → `discretisation/boundaryConditions/<alan>/` (`velocity`, `pressure`, `temperature`,
   `turbulence`, ...). Yeni alan türü için yeni alt dizin.
3. Bir **ayrıklaştırma şeması** mı (gradyan, taşınım, interpolasyon, laplasyen, zaman şeması)? → `discretisation/<tür>Schemes/`.
4. **Lineer sistem** çözümü / önkoşullayıcı / matris biçimi mi? → `linearAlgebra/`.
5. **Basınç-hız eşleme / denklem montajı / iterasyon döngüsü** mü? → `solvers/<algoritma>/`.
6. **Ağ veri yapısı** ya da ağ geometrisi mi? → `mesh/`. Ağ **dosya biçimi** mi? → `io/mesh/`.
7. **İletişim, bölümleme, ayrıştırma, paralel bağlam** mı? → `parallel/{communication,decomposition,context}/`.
8. **Girdi okuma** (vaka sözlüğü) mi? → `io/case/`. **Sonuç yazma** mı? → `io/output/`.
9. **Komut satırı girişi** ya da tek başına çalışan araç mı? → `apps/`.
10. Hiçbiri değilse ve gerçekten genel bir yardımcıysa (std'den başka bağımlılığı yok) → `core/`.
    Değilse **yeni kategori** gerekir: `docs/kaynak_duzeni.json`'a (açıklama + bağımlılık) ve bu belgeye eklenir;
    denetleyici bilinmeyen dizini reddeder.

Ek kurallar: `src/` kökünde dosya yok; `#include "..."` yolları `src/` köküne göre yazılır (`"mesh/mesh.hpp"`, `"../"`
yok); 1500 satırı geçen dosya uyarı alır (bölmeyi düşünün); betik/belgelerdeki `src/<yol>` anmaları var olan dosyayı
göstermeli (taşımadan sonra bayat yol kalmaz).

## Denetim

```bash
python3 -B tests/kaynak_duzeni.py            # 0: uygun, 1: ihlal (ayrıntı ve düzeltme önerisi yazılır)
python3 -B tests/kaynak_duzeni.py --grafik   # kategori -> kategori include sayıları
```

* CI: `.github/workflows/oscar-private.yml` → `duzen` işi, her PR'da (birkaç saniye).
* Claude Code: `.claude/settings.json` kancası `src/` altındaki her düzenlemeden sonra denetleyiciyi koşar, ihlali
  hemen bildirir; `.claude/skills/oscar-private-kaynak-duzeni` nereye koyacağını anlatır;
  `.claude/agents/oscar-kaynak-duzeni-denetcisi` diff'i anlamca (yanlış dosyaya eklenmiş fizik kodu gibi betiğin
  göremediği durumlar) inceleyip düzenleme ister.
* `tests/denetim.sh` de denetleyiciyi çağırır.
