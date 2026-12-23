# DEGISIKLIK_wp8 - kama_aralik'te ara sira gorulen bayt farkinin kaynagi (WP8 / R10)

## Sonuc
Fark gercek, **yaris kosulu degil ve polyMesher kodunda degil**: Gmsh 4.15 HXT tet iyilestiricisinde ilklenmemis bellek okumasi.
`hxt_edgeRemoval.c` (yeni tet: `date.values[t].creation = date.current`) ve `hxt_smoothing.c` kayit `{creation, check}`
ciftinin yalniz `creation` yarisini yazar; `HXTSPR.c: hxtSPR_opti` `lastCheck = date.values[badTet].check` okur ve
`verifyDates` (`creation >= lastCheck`) ile SPR denemesini yapar / atlar. `date.values` yalniz `[0, tetrahedra.num)` sifirlanir;
hic kullanilmamis tet yuvalarinin `check` alani realloc'lanmis yigin blogunun eski icerigidir. Icerik eski yigin isaretcilerinin alt
16 biti oldugundan ASLR'ye baglidir (bit 12-15 rastgele; ~1/16 olasilikla kucuk deger -> SPR denemesi yapilir -> 1 tet fazla).

## Kanit (kama_aralik, v33 `pm_v33`, PM_THREADS=1 OMP_NUM_THREADS=1, 3.4 s/kosu)
| deney | sonuc |
|---|---|
| varsayilan (ASLR acik), yuk yok | 2/40, 4/60, 1/70 farkli (~%3-7); fark = `tet=2972`, `hacim_farki=-6.66e-16`, polyMesh md5 f33727f6 (digeri 2262c43d) |
| `setarch -R` (ASLR kapali) | 0/60 + 0/120 farkli |
| `tetReproducible 1` (Mesh.Reproducible) | 2/60 farkli: duzeltmiyor (HXT'de tek is parcaciginda islevsiz) |
| `PM_GMSH_VERB=5` HXT izi | `Input mesh hash` farkli kosuda da AYNI (7a232ab548506794); ayrisma optimizasyonun 5. turunda (`Improving 53 -> 50`, 5357 -> 5358 tet) |
| `PM_CB_DUMP` boyut geri cagrisi sorgulari | iki kosuda bit bit ayni (cb hash) |
| valgrind memcheck | TET asamasinda tek `Conditional jump depends on uninitialised value` (libgmsh, GOMP_parallel icinde); kaynak: `date.values` malloc'u (rbx*4 bayt, quality.values'tan hemen sonra); valgrind kosusu kendisi de azinlik agini (2972) uretti |
| `MALLOC_PERTURB_` = 1 / 85 / 170 | 3/3 coğunluk agi (2262c43d); `=255` (ayrilan bellek 0) 3/3 azinlik agi (f33727f6): neden-sonuc dogrulandi |
Is parcacigi sayisindan (1/2) ve CPU yukunden bagimsiz; "yukte daha sik" gozlemi ASLR-sansi ile aciklanir (yuk altinda 30 kosuda yeni ikili
30/30 ayni; eski ikilide yuk testi ayrica yapilmadi).
Surec ici yaris/TSAN gerekmedi: v32.1 ve v33 ayni, polyMesher kodu girdisi (HXT giris ozeti) aynidir.

## Degisiklik (sinif A)
`polyMesher.cpp`: `struct HxtHeapFill` (memTrim'in yaninda) + `coreGenerate` lambdasinda `HxtHeapFill heapFill;` (tek `generate(3)` noktasi).
`generate(3)` suresince `mallopt(M_PERTURB, 1)`: ayrilan bellek 0xFE ile dolar, `check` buyuk olur -> tekrar SPR denemesi atlanir
(olagan icerikle ayni davranis); cikista kullanicinin `MALLOC_PERTURB_` degeri (yoksa 0) geri yazilir. Yalniz `__GLIBC__`; `PM_HEAPFILL=0` kapatir.
Dokuman: `docs/tet_asamasi.md` §8.

## Dogrulama (pm_new = bu dal, ref = /home/claude/pm_v33)
- kama_aralik nt=1: 40/40 ayni (iz acef77, tet=2971); nt=2: 20/20; 2 stress dongusu altinda nt=1: 30/30. (Eski ikilide ayni kosum ~%5 farkli.)
- `perf_karsilastir` REG-A (kutu_silindir, keskin_kama, kama_aralik, aralik_1x, basamak, boru; nt 1,2): **SONUC: fark yok** (12/12 OZDES).
- Ek: l_kanal, ince_plaka, kutu_tum_duvar, aralik_2x, kama_aralik_first, boru_first (nt 1,2): **fark yok** (12/12).
- Sure: fark yok (olcum gurultusu icinde; ornegin kama_aralik 1.83 s yeni / 2.23 s ref, kutu_silindir 2.60 / 2.57; makine paylasimli).
- Calistirilmadi: pytest, swirler_255k, kutu_300k (yalniz mallopt + Gmsh cagrisi sarmali; BL/kap/PLANAR kodu degismedi).

## Kalan riskler
- Windows (MinGW) yigini kapsanmaz: `mallopt` yok; HXT'nin ilklenmemis `check` alani orada da vardir. Kalici cozum Gmsh tarafinda (iki gecis
  `.check`'i de yazsin ya da `date.values` ayirmasi sifirlansin; ust akim hatasi olarak bildirilebilir) veya Windows icin ayri onlem
  (olcum yapilmadi). Windows'ta olagan icerigin (HeapAlloc) ne oldugu bilinmiyor: cikti linux "olagan" agiyla ayni olmayabilir.
- `tetThreads > 1` baska (bilinen) HXT belirsizligine sahiptir; bu degisiklik onu cozmez.
- 0xFE dolgusu "olagan" davranisla yalniz test edilen vakalarda bayt esit (18+ vaka x 2 is parcacigi); kupa ayri bir vakada eski olagan
  icerik kucuk bir deger idiyse cikti degisebilir (beklenmiyor; surum notunda belirtilmeli).
