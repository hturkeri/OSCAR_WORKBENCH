---
name: oscar-private-kaynak-duzeni
description: OSCAR Private (bilesenler/oscar_private/src) kodunda dosya ekleme, taşıma, yeni model / sınır koşulu / şema / çözücü yazma ya da include ekleme öncesi okunur; kodu doğru kategoriye (models, discretisation, linearAlgebra, solvers, parallel, io, mesh, core, apps) koyar ve kaynak düzeni denetimini geçirir.
---

# OSCAR Private kaynak düzeni

OSCAR Private `src/` ağacı OpenFOAM benzeri kategorilere ayrılmıştır. Kural: `bilesenler/oscar_private/docs/KAYNAK_DUZENI.md`
(insan okur) + `bilesenler/oscar_private/docs/kaynak_duzeni.json` (makine okur). Denetleyici:
`python3 -B bilesenler/oscar_private/tests/kaynak_duzeni.py` (CI'da her PR'da koşar; ihlal PR'ı düşürür).

## Her geliştirmede

1. **Yazmadan önce yer seç.** `KAYNAK_DUZENI.md` → "Yeni dosya nereye?" karar ağacını izle. Özet:
   fiziksel model → `models/<olgu>/<model>/`; sınır koşulu → `discretisation/boundaryConditions/<alan>/`;
   ayrıklaştırma şeması → `discretisation/<tür>Schemes/`; lineer çözücü/önkoşullayıcı → `linearAlgebra/`;
   basınç-hız algoritması/denklem montajı → `solvers/<algoritma>/`; ağ yapısı → `mesh/`, ağ dosya biçimi → `io/mesh/`;
   iletişim/bölümleme/paralel bağlam → `parallel/{communication,decomposition,context}/`; vaka okuma → `io/case/`;
   sonuç yazma → `io/output/`; giriş noktası/araç → `apps/`; std dışı bağımlılığı olmayan genel yardımcı → `core/`.
2. **Mevcut dosyaya ekliyorsan** eklediğin kodun kategorisi dosyanınkiyle aynı mı bak. Örn. `solvers/simple/` içine
   yeni bir türbülans/termofizik denklemi yazma; modeli `models/` altında sınıf olarak yaz, çözücü onu çağırsın.
3. **`#include` yolunu `src/` köküne göre yaz** (`"mesh/mesh.hpp"`, `"../"` yok). Hedef kategori, kaynak kategorinin
   `bagimlilik` listesinde değilse bu bir katman ihlalidir: bağımlılığı tersine çevir (arayüz, geri çağrı, veriyi
   parametreyle geçir) ya da kodu doğru kategoriye taşı. `gecici_istisnalar`'a yeni çift **ekleme**; zorunluysa
   gerekçeyi PR açıklamasına yaz ve kullanıcıya sor.
4. **Adla seçilen model** `OSCAR_REGISTER_MODEL` ile kaydedilir ve kayıt yeri denetlenir (`model_kayit_yerleri`).
   Yeni bir kayıt tabanı (ör. `ThermoModel`) ekliyorsan kayıt yerini `kaynak_duzeni.json`'a ekle.
5. **Yeni kategori** gerekiyorsa (ör. `models/combustion`, `models` altında olduğu için gerekmez; ama `postProcessing/`
   gibi üst düzey yeni dizin gerekir): `kaynak_duzeni.json`'a açıklama + bağımlılık listesiyle, `KAYNAK_DUZENI.md`
   tablosuna ve karar ağacına ekle. Kullanıcıya bildir.
6. **Taşıma yapıyorsan** `git mv` kullan; include'ları, `tests/*.sh|py`, `docs/*.md`, `hpc/` içindeki `src/<yol>`
   anmalarını güncelle (denetleyici bayat yolları D7 ile yakalar). Taşıma davranışsızdır: derle (0 uyarı) ve
   `tests/regresyon.py` + `tests/bit_karsilastir.py` ile taban ikiliye karşı **bit düzeyinde aynı** olduğunu doğrula.
7. **Bitirmeden önce** denetleyiciyi koş; `0 hata` olmalı. Bir geçici istisna kalktıysa (U1 uyarısı) listeden sil.
   1500 satırı aşan dosya (U2) için bölmeyi öner.

## İhlal geldiğinde (kanca, CI ya da denetleyici)

| Kod | Anlamı | Düzeltme |
|---|---|---|
| D1 | `src/` kökünde dosya | uygun kategori dizinine `git mv` |
| D2 | sınıflandırılmamış dizin | doğru kategoriye taşı ya da kategoriyi kurala ekle (madde 5) |
| D3 | `.cpp/.hpp` dışı dosya | `src/` dışına (docs/, tests/) taşı |
| D4 | include yolu src köküne göre değil / dosya yok | yolu `"kategori/.../dosya.hpp"` yap |
| D5 | katman ihlali | bağımlılığı tersine çevir ya da kodu taşı (madde 3) |
| D6 | model kaydı yanlış yerde | modeli kayıt dizinine taşı |
| D7 | belge/betikte bayat `src/` yolu | yolu güncelle |

Anlam düzeyinde inceleme (betiğin göremediği: yanlış dosyaya eklenmiş fizik kodu, çözücüde gömülü model sabitleri,
kopyalanmış şema kodu) için `oscar-kaynak-duzeni-denetcisi` alt ajanını diff ile çağır.
