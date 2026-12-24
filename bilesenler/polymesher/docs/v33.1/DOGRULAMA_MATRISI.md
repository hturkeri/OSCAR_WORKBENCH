# v33.1 dogrulama matrisi (WP7)
Ikili: rel/v33.1 Linux (g++ -O2 -fopenmp), referans /home/claude/pm_v33. Kosu dizinleri /home/claude/gen5/wp7/ (kanit yollari).

| Vaka | Ayar | Beklenen | Gerceklesen | Kanit |
|---|---|---|---|---|
| REG-A 9 vaka x nt 1,2 | varsayilan | v33 ile bayt esit | 18/18 OZDES, SONUC: fark yok | regA.txt |
| accept *_first, *_ar, *_bl_yok | varsayilan | bayt esit | 86/86 OZDES (6 swirler_* geometrisiz kod=1 her iki ikilide) | kabul_varyant.txt |
| kutu_300k (nt 2) | varsayilan | bayt esit | fark yok (21.3 s) | kutu_300k.txt |
| swirler_255k (nt 2) | varsayilan | bayt esit | fark yok (25.2 s) | swirler_255k.txt |
| mikro_kose BL / BL'siz (mevcut, first) | varsayilan | gecerli; nt1 = nt2 | 8/8 mesh valid; polyMesh nt1==nt2 bayt esit (v33: MESH INVALID) | mk_mevcut, mk_first, mk_v33 |
| gen5 w3 BL tetThreads 1 | pmsurf | valid, limits met, gecis <= 2, dik ucgen 0, ret 0 | mesh valid, all limits met; 2 gecis; 591 s; dik_ucgen_kalan 0; dual kaydi yok; TOPOCHECK gecti | w3_t1 |
| gen5 w3 tetThreads 20 x2 | pmsurf | ikisi gecerli | ikisi all quality limits met (594 s, 512 s) | w3_t20a, w3_t20b |
| gen5 w5 tetThreads 1 | yuzey STEP'ten | gecerli; v33'e gore gecis az | mesh valid, some cells exceed limits (80.89, 5 yuz > 70) - v33 AYNI; 2 ag kurulumu (v33: 3); 440 s (v33: 791 s) | w5_t1, w5_t1_v33 |
| gen5 w3 katmansiz | tetThreads 1 | gecerli | mesh valid, limits met, 84 s | nobl_t1 |
| gen5 w3 onFail | tetThreads 1 | 3 gecis, gecerli | AUTO-SURF -> AUTO-BL, 3 gecis, valid limits met, 1027 s | w3_onfail |
| gen5 w3 katmansiz off | tetThreads 1 | neg hacim / <4 yuz / cift yuz 0 | 3 kural 0 (9 bolme reddedildi); MESH INVALID (ters piramit 27, > 70: 28 yuz) | nobl_off |
| yuzey taramasi faceSize 2..8 (13) | REGIONS'ta dur | dik ucgen 0, left 0 | 13/13 temiz, WARNING yok | tara_v331.txt, tara/v331 |
| birim testleri + pytest | - | gecer | 13/13 C++ paket; pytest 310 gecti, 4 hata (run/kutu.cfg, run/sec.cfg yok) | ut.txt, pytest.txt |
| MinGW GCC 13 | - | uyarisiz | uyarisiz; exe calistirilmadi (Wine yok) | derleme_mingw.log |
