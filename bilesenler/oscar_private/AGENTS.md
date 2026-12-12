# OSCAR Private — ajan talimatı

Bu dizin OSCAR Private'tır (bağımlılıksız C++17 sonlu hacim çözücü). Kod yazmadan, dosya eklemeden ya da taşımadan önce:

1. `docs/KAYNAK_DUZENI.md` (kaynak düzeni: kategoriler, katman yönü, "yeni dosya nereye?" karar ağacı) ve
   `.claude/skills/oscar-private-kaynak-duzeni/SKILL.md` (depo kökünde) okunur.
2. Fiziksel model `src/models/`, numerik yöntem `src/discretisation/` ya da `src/linearAlgebra/`, çözüm algoritması
   `src/solvers/`, paralel kod `src/parallel/`, G/Ç `src/io/`, giriş noktası `src/apps/` altına yazılır.
3. Bitirmeden önce `python3 -B tests/kaynak_duzeni.py` 0 hata vermeli (CI aynı denetimi her PR'da yapar).
   PR açmadan önce `oscar-kaynak-duzeni-denetcisi` alt ajanıyla diff incelenir.
4. Derleme `bash derle.sh <dizin dışı yol>` (0 uyarı); davranışsız değişiklikte `tests/regresyon.py` +
   `tests/bit_karsilastir.py` ile taban ikiliye karşı bit düzeyinde aynılık doğrulanır.
