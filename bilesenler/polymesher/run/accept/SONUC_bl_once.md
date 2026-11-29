| test | denetim | girdi | beklenen | gerceklesen | tolerans | durum |
|---|---|---|---|---|---|---|
| kutu_tek_duvar_first | calistirma | run/accept/kutu_tek_duvar_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.3 s; RESULT: mesh valid, all quality limits met  (0.3s) | - | GEÇTİ |
| kutu_tek_duvar_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_tek_duvar_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_tek_duvar_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_tek_duvar_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_tek_duvar_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 1.64e-10 m^3 | 0 | GEÇTİ |
| kutu_tek_duvar_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.6e-05 / 1.6e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_tek_duvar_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.6e-05 m^3 | 1.6e-05 (bağıl 0.00e+00) | bağıl 1e-06 | GEÇTİ |
| kutu_tek_duvar_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:222, outlet:patch:222, alt_duvar:wall:284, diger_duvar:wall:1107 | - | GEÇTİ |
| kutu_tek_duvar_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_tek_duvar_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 284/284; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; tanınmayan nedenler {} | - | BİLGİ |
| kutu_tek_duvar_first | bl[alt_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.2/0.24/0.288 oran=1.2/1.2 T=0.728 (yol 0.728, normal 0.728, uç-uca 0.728); min izdüşüm 0.2 | - | BİLGİ |
| kutu_tek_duvar_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5094 pozitif değil | 0 | GEÇTİ |
| kutu_tek_duvar_first | bl[alt_duvar]_tanınan_oran | sıkı prizma | >= 0.9 | 1.000 | alt sınır 0.9 | GEÇTİ |
| kutu_tek_duvar_first | bl[alt_duvar]_h1_ideal | firstHeight 0.2 CAD | d1 = 0.2 mm | 0.2 mm (bağıl 0.000) | bağıl 0.05 | GEÇTİ |
| kutu_tek_duvar_first | bl[alt_duvar]_buyume_ideal | r=1.2 | oran medyanları 1.2 | 1.2000/1.2000 | mutlak 0.03 | GEÇTİ |
| kutu_tek_duvar_first | bl[alt_duvar]_T_ideal | N=3 | T = 0.728 mm | 0.728 mm (bağıl 0.000) | bağıl 0.05 | GEÇTİ |
| kutu_tek_duvar_first | bl_cekirdek_ortusme | 852 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| kutu_tek_duvar_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 284 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 64, 'en_yakin_yuz': 220, 'eslesmedi': 0} | - | GEÇTİ |
| kutu_tek_duvar_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300125 max=0.975296 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tek_duvar_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.550441 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tek_duvar_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.55044, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_tek_duvar_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_tek_duvar_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 422 | - | BİLGİ |
| kutu_tek_duvar_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_tek_duvar_tr_first | calistirma | run/accept/kutu_tek_duvar_tr_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| kutu_tek_duvar_tr_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_tek_duvar_tr_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_tek_duvar_tr_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_tek_duvar_tr_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_tek_duvar_tr_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 2.683e-10 m^3 | 0 | GEÇTİ |
| kutu_tek_duvar_tr_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.6e-05 / 1.6e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_tek_duvar_tr_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.6e-05 m^3 | 1.6e-05 (bağıl 0.00e+00) | bağıl 1e-06 | GEÇTİ |
| kutu_tek_duvar_tr_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:222, outlet:patch:222, alt_duvar:wall:284, diger_duvar:wall:1107 | - | GEÇTİ |
| kutu_tek_duvar_tr_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_tek_duvar_tr_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 284/284; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; tanınmayan nedenler {} | - | BİLGİ |
| kutu_tek_duvar_tr_first | bl[alt_duvar]_profil | transition 0.272, r=1.2 | ölçülen (medyan, mm) | d=0.36196/0.43435/0.52122 oran=1.2/1.2 T=1.3175 (yol 1.3175, normal 1.3175, uç-uca 1.3175); min izdüşüm 0.3025 | - | BİLGİ |
| kutu_tek_duvar_tr_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5094 pozitif değil | 0 | GEÇTİ |
| kutu_tek_duvar_tr_first | bl[alt_duvar]_tanınan_oran | sıkı prizma | >= 0.9 | 1.000 | alt sınır 0.9 | GEÇTİ |
| kutu_tek_duvar_tr_first | bl[alt_duvar]_buyume | transition, r=1.2 | oran medyanları 1.2 | 1.2000/1.2000 | mutlak 0.03 | GEÇTİ |
| kutu_tek_duvar_tr_first | bl_cekirdek_ortusme | 852 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| kutu_tek_duvar_tr_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 284 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 64, 'en_yakin_yuz': 220, 'eslesmedi': 0} | - | GEÇTİ |
| kutu_tek_duvar_tr_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300359 max=0.975296 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tek_duvar_tr_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.497118 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tek_duvar_tr_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.49712, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_tek_duvar_tr_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_tek_duvar_tr_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 431 | - | BİLGİ |
| kutu_tek_duvar_tr_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_tum_duvar_first | calistirma | run/accept/kutu_tum_duvar_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.3 s; RESULT: mesh valid, all quality limits met  (0.3s) | - | GEÇTİ |
| kutu_tum_duvar_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_tum_duvar_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_tum_duvar_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_tum_duvar_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_tum_duvar_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 1.435e-10 m^3 | 0 | GEÇTİ |
| kutu_tum_duvar_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.6e-05 / 1.6e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_tum_duvar_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.6e-05 m^3 | 1.6e-05 (bağıl 0.00e+00) | bağıl 1e-06 | GEÇTİ |
| kutu_tum_duvar_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:420, outlet:patch:420, duvar:wall:1139 | - | GEÇTİ |
| kutu_tum_duvar_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_tum_duvar_first | bl[duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 1139/1139; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 1139}; tanınmayan nedenler {} | - | BİLGİ |
| kutu_tum_duvar_first | bl[duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.19962/0.23954/0.28745 oran=1.2/1.2 T=0.72661 (yol 0.72661, normal 0.72042, uç-uca 0.72661); min izdüşüm 0.1414 | - | BİLGİ |
| kutu_tum_duvar_first | bl[duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 20430 pozitif değil | 0 | GEÇTİ |
| kutu_tum_duvar_first | bl[duvar]_h1_ideal | firstHeight 0.2 CAD | d1 = 0.2 mm | 0.19962 mm (bağıl 0.002) | bağıl 0.05 | GEÇTİ |
| kutu_tum_duvar_first | bl[duvar]_buyume_ideal | r=1.2 | oran medyanları 1.2 | 1.2000/1.2000 | mutlak 0.03 | GEÇTİ |
| kutu_tum_duvar_first | bl[duvar]_T_ideal | N=3 | T = 0.728 mm | 0.72661 mm (bağıl 0.002) | bağıl 0.05 | GEÇTİ |
| kutu_tum_duvar_first | bl_cekirdek_ortusme | 3000 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| kutu_tum_duvar_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 1051 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 168, 'en_yakin_yuz': 883, 'eslesmedi': 0} | - | GEÇTİ |
| kutu_tum_duvar_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300495 max=0.970191 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tum_duvar_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.344296 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tum_duvar_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.3443, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_tum_duvar_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_tum_duvar_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 985 | - | BİLGİ |
| kutu_tum_duvar_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_bl_yok_first | calistirma | run/accept/kutu_bl_yok_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| kutu_bl_yok_first | islem_sirasi | günlük [STAGE] satırları | BL skip / BL yok | BL kapalı; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:skip TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:skip POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_bl_yok_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_bl_yok_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_bl_yok_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_bl_yok_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 5.282e-10 m^3 | 0 | GEÇTİ |
| kutu_bl_yok_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.6e-05 / 1.6e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_bl_yok_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.6e-05 m^3 | 1.6e-05 (bağıl 0.00e+00) | bağıl 1e-06 | GEÇTİ |
| kutu_bl_yok_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:156, outlet:patch:156, duvar:wall:1139 | - | GEÇTİ |
| kutu_bl_yok_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_bl_yok_first | bl_kapali | BL kapalı | geçerli çekirdek mesh (yukarıdaki denetimler) | duvarlarda tesadüfi prizma sütunları (bilgi): duvar:0/1139 | - | BİLGİ |
| kutu_bl_yok_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.301724 max=0.991492 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_bl_yok_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.502659 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_bl_yok_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.50266, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_bl_yok_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_bl_yok_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 197 | - | BİLGİ |
| kutu_bl_yok_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| boru_first | calistirma | run/accept/boru_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| boru_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| boru_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| boru_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| boru_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| boru_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 3.212e-11 m^3 | 0 | GEÇTİ |
| boru_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 3.12507456e-06 / 3.12507456e-06 | bağıl 1e-09 | GEÇTİ |
| boru_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 3.14159265e-06 m^3 | 3.12507456e-06 (bağıl 5.26e-03) | bağıl 0.0096 | GEÇTİ |
| boru_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:269, outlet:patch:268, boru_duvar:wall:1119 | - | GEÇTİ |
| boru_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 7.11e-15 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| boru_first | bl[boru_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 1119/1119; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 1119}; tanınmayan nedenler {} | - | BİLGİ |
| boru_first | bl[boru_duvar]_profil | firstHeight 0.1, r=1.2 | ölçülen (medyan, mm) | d=0.099546/0.11946/0.14335 oran=1.2/1.2 T=0.36235 (yol 0.36235, normal 0.36151, uç-uca 0.36235); min izdüşüm 0.09807 | - | BİLGİ |
| boru_first | bl[boru_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 20142 pozitif değil | 0 | GEÇTİ |
| boru_first | bl[boru_duvar]_tanınan_oran | sıkı prizma | >= 0.9 | 1.000 | alt sınır 0.9 | GEÇTİ |
| boru_first | bl[boru_duvar]_h1_ideal | firstHeight 0.1 CAD | d1 = 0.1 mm | 0.099546 mm (bağıl 0.005) | bağıl 0.05 | GEÇTİ |
| boru_first | bl[boru_duvar]_buyume_ideal | r=1.2 | oran medyanları 1.2 | 1.2000/1.2000 | mutlak 0.03 | GEÇTİ |
| boru_first | bl[boru_duvar]_T_ideal | N=3 | T = 0.364 mm | 0.36235 mm (bağıl 0.005) | bağıl 0.05 | GEÇTİ |
| boru_first | bl_cekirdek_ortusme | 3000 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| boru_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 1119 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 58, 'en_yakin_yuz': 1061, 'eslesmedi': 0} | - | GEÇTİ |
| boru_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300365 max=0.956378 esik=0.1 esik_alti=0 | - | GEÇTİ |
| boru_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.545117 esik=0.1 esik_alti=0 | - | GEÇTİ |
| boru_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.54512, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| boru_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| boru_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 391 | - | BİLGİ |
| boru_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| boru_bl_yok_first | calistirma | run/accept/boru_bl_yok_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| boru_bl_yok_first | islem_sirasi | günlük [STAGE] satırları | BL skip / BL yok | BL kapalı; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:skip TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:skip POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| boru_bl_yok_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| boru_bl_yok_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| boru_bl_yok_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| boru_bl_yok_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 1.388e-10 m^3 | 0 | GEÇTİ |
| boru_bl_yok_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 3.12507456e-06 / 3.12507456e-06 | bağıl 1e-09 | GEÇTİ |
| boru_bl_yok_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 3.14159265e-06 m^3 | 3.12507456e-06 (bağıl 5.26e-03) | bağıl 0.0096 | GEÇTİ |
| boru_bl_yok_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:95, outlet:patch:94, boru_duvar:wall:1119 | - | GEÇTİ |
| boru_bl_yok_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 7.11e-15 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| boru_bl_yok_first | bl_kapali | BL kapalı | geçerli çekirdek mesh (yukarıdaki denetimler) | duvarlarda tesadüfi prizma sütunları (bilgi): boru_duvar:0/1119 | - | BİLGİ |
| boru_bl_yok_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300244 max=0.971461 esik=0.1 esik_alti=0 | - | GEÇTİ |
| boru_bl_yok_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.673305 esik=0.1 esik_alti=0 | - | GEÇTİ |
| boru_bl_yok_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.6733, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| boru_bl_yok_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| boru_bl_yok_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 215 | - | BİLGİ |
| boru_bl_yok_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_silindir_first | calistirma | run/accept/kutu_silindir_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 1.3 s; RESULT: mesh valid, all quality limits met  (1.3s) | - | GEÇTİ |
| kutu_silindir_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_silindir_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_silindir_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_silindir_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_silindir_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 2.761e-11 m^3 | 0 | GEÇTİ |
| kutu_silindir_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.50003511e-05 / 1.50003511e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_silindir_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.49946904e-05 m^3 | 1.50003511e-05 (bağıl 3.78e-04) | bağıl 0.0104167 | GEÇTİ |
| kutu_silindir_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:1029, outlet:patch:1029, walls:wall:4633 | - | GEÇTİ |
| kutu_silindir_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 6.93e-14 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_silindir_first | bl[walls]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 4633/4633; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 4633}; tanınmayan nedenler {} | - | BİLGİ |
| kutu_silindir_first | bl[walls]_profil | transition 0.272, r=1.2 | ölçülen (medyan, mm) | d=0.18783/0.2254/0.27047 oran=1.2/1.2 T=0.6837 (yol 0.6837, normal 0.6727, uç-uca 0.6837); min izdüşüm 0.02887 | - | BİLGİ |
| kutu_silindir_first | bl[walls]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 83358 pozitif değil | 0 | GEÇTİ |
| kutu_silindir_first | bl[walls]_buyume | transition, r=1.2 | oran medyanları 1.2 | 1.2000/1.2000 | mutlak 0.03 | GEÇTİ |
| kutu_silindir_first | bl_cekirdek_ortusme | 3000 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| kutu_silindir_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 4411 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 382, 'en_yakin_yuz': 4029, 'eslesmedi': 0} | - | GEÇTİ |
| kutu_silindir_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.26743 max=0.9794 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_silindir_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.200053 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_silindir_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.20005, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_silindir_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_silindir_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 3233 | - | BİLGİ |
| kutu_silindir_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_silindir_bl_yok_first | calistirma | run/accept/kutu_silindir_bl_yok_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.9 s; RESULT: mesh valid, all quality limits met  (0.8s) | - | GEÇTİ |
| kutu_silindir_bl_yok_first | islem_sirasi | günlük [STAGE] satırları | BL skip / BL yok | BL kapalı; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:skip TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:skip POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_silindir_bl_yok_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_silindir_bl_yok_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_silindir_bl_yok_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_silindir_bl_yok_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 7.437e-11 m^3 | 0 | GEÇTİ |
| kutu_silindir_bl_yok_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.50003511e-05 / 1.50003511e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_silindir_bl_yok_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.49946904e-05 m^3 | 1.50003511e-05 (bağıl 3.78e-04) | bağıl 0.0104167 | GEÇTİ |
| kutu_silindir_bl_yok_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:525, outlet:patch:525, walls:wall:4633 | - | GEÇTİ |
| kutu_silindir_bl_yok_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 6.93e-14 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_silindir_bl_yok_first | bl_kapali | BL kapalı | geçerli çekirdek mesh (yukarıdaki denetimler) | duvarlarda tesadüfi prizma sütunları (bilgi): walls:0/4633 | - | BİLGİ |
| kutu_silindir_bl_yok_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300034 max=0.996663 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_silindir_bl_yok_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.284883 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_silindir_bl_yok_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.28488, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_silindir_bl_yok_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_silindir_bl_yok_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 1737 | - | BİLGİ |
| kutu_silindir_bl_yok_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| aralik_1x_first | calistirma | run/accept/aralik_1x_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| aralik_1x_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 40, TET begin satır 41; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| aralik_1x_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| aralik_1x_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| aralik_1x_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| aralik_1x_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 6.359e-12 m^3 | 0 | GEÇTİ |
| aralik_1x_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 9.3184e-08 / 9.3184e-08 | bağıl 1e-09 | GEÇTİ |
| aralik_1x_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 9.3184e-08 m^3 | 9.3184e-08 (bağıl 2.84e-16) | bağıl 1e-06 | GEÇTİ |
| aralik_1x_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:167, outlet:patch:167, alt_duvar:wall:287, ust_duvar:wall:287, yan_duvar:wall:664 | - | GEÇTİ |
| aralik_1x_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 1.11e-16 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| aralik_1x_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 287/287; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 287}; tanınmayan nedenler {} | - | BİLGİ |
| aralik_1x_first | bl[alt_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.045025/0.05403/0.064833 oran=1.2/1.2 T=0.16389 (yol 0.16388, normal 0.16388, uç-uca 0.16388); min izdüşüm 0.01059 | - | BİLGİ |
| aralik_1x_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5148 pozitif değil | 0 | GEÇTİ |
| aralik_1x_first | bl[ust_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 287/287; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 287}; tanınmayan nedenler {} | - | BİLGİ |
| aralik_1x_first | bl[ust_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.045025/0.05403/0.064833 oran=1.2/1.2 T=0.16388 (yol 0.16388, normal 0.16388, uç-uca 0.16388); min izdüşüm 0.01426 | - | BİLGİ |
| aralik_1x_first | bl[ust_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5148 pozitif değil | 0 | GEÇTİ |
| aralik_1x_first | aralik_sigma | aralık g=0.728 mm (1 x T_istenen) | maks BL üstü (A) + maks BL üstü (B) <= g ve iki tarafın ortak hücresi yok | 0.2592 + 0.2097 = 0.469 mm; ortak hücre 0 | - | GEÇTİ |
| aralik_1x_first | aralik_sikistirma[alt_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil) | gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 287}; T medyanı 0.1639 mm; oran 0.225 | - | BİLGİ |
| aralik_1x_first | aralik_sikistirma[ust_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil) | gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 287}; T medyanı 0.1639 mm; oran 0.225 | - | BİLGİ |
| aralik_1x_first | bl_cekirdek_ortusme | 1722 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| aralik_1x_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 574 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 132, 'en_yakin_yuz': 442, 'eslesmedi': 0} | - | GEÇTİ |
| aralik_1x_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.254197 max=0.782374 esik=0.1 esik_alti=0 | - | GEÇTİ |
| aralik_1x_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.321892 esik=0.1 esik_alti=0 | - | GEÇTİ |
| aralik_1x_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.32189, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| aralik_1x_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| aralik_1x_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 401 | - | BİLGİ |
| aralik_1x_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| aralik_2x_first | calistirma | run/accept/aralik_2x_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| aralik_2x_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 41, TET begin satır 42; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| aralik_2x_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| aralik_2x_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| aralik_2x_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| aralik_2x_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 5.029e-12 m^3 | 0 | GEÇTİ |
| aralik_2x_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.86368e-07 / 1.86368e-07 | bağıl 1e-09 | GEÇTİ |
| aralik_2x_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.86368e-07 m^3 | 1.86368e-07 (bağıl 4.26e-16) | bağıl 1e-06 | GEÇTİ |
| aralik_2x_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:175, outlet:patch:175, alt_duvar:wall:284, ust_duvar:wall:284, yan_duvar:wall:650 | - | GEÇTİ |
| aralik_2x_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 2.22e-16 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| aralik_2x_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 284/284; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; tanınmayan nedenler {} | - | BİLGİ |
| aralik_2x_first | bl[alt_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.14505/0.17406/0.20887 oran=1.2/1.2 T=0.52798 (yol 0.52798, normal 0.52798, uç-uca 0.52798); min izdüşüm 0.09327 | - | BİLGİ |
| aralik_2x_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5094 pozitif değil | 0 | GEÇTİ |
| aralik_2x_first | bl[ust_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 284/284; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; tanınmayan nedenler {} | - | BİLGİ |
| aralik_2x_first | bl[ust_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.14517/0.17421/0.20901 oran=1.2/1.2 T=0.52844 (yol 0.52834, normal 0.52834, uç-uca 0.52834); min izdüşüm 0.04825 | - | BİLGİ |
| aralik_2x_first | bl[ust_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5094 pozitif değil | 0 | GEÇTİ |
| aralik_2x_first | aralik_sigma | aralık g=1.456 mm (2 x T_istenen) | maks BL üstü (A) + maks BL üstü (B) <= g ve iki tarafın ortak hücresi yok | 0.5849 + 0.6304 = 1.215 mm; ortak hücre 0 | - | GEÇTİ |
| aralik_2x_first | aralik_sikistirma[alt_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil) | gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; T medyanı 0.528 mm; oran 0.725 | - | BİLGİ |
| aralik_2x_first | aralik_sikistirma[ust_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil) | gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; T medyanı 0.5284 mm; oran 0.726 | - | BİLGİ |
| aralik_2x_first | bl_cekirdek_ortusme | 1704 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| aralik_2x_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 568 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 128, 'en_yakin_yuz': 440, 'eslesmedi': 0} | - | GEÇTİ |
| aralik_2x_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.223427 max=0.864702 esik=0.1 esik_alti=0 | - | GEÇTİ |
| aralik_2x_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.295255 esik=0.1 esik_alti=0 | - | GEÇTİ |
| aralik_2x_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.29526, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| aralik_2x_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| aralik_2x_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 461 | - | BİLGİ |
| aralik_2x_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| aralik_4x_first | calistirma | run/accept/aralik_4x_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| aralik_4x_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 38, TET begin satır 39; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| aralik_4x_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| aralik_4x_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| aralik_4x_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| aralik_4x_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 9.522e-12 m^3 | 0 | GEÇTİ |
| aralik_4x_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 3.72736e-07 / 3.72736e-07 | bağıl 1e-09 | GEÇTİ |
| aralik_4x_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 3.72736e-07 m^3 | 3.72736e-07 (bağıl 2.84e-16) | bağıl 1e-06 | GEÇTİ |
| aralik_4x_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:205, outlet:patch:205, alt_duvar:wall:284, ust_duvar:wall:287, yan_duvar:wall:746 | - | GEÇTİ |
| aralik_4x_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 4.44e-16 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| aralik_4x_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 284/284; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; tanınmayan nedenler {} | - | BİLGİ |
| aralik_4x_first | bl[alt_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.2/0.24/0.288 oran=1.2/1.2 T=0.728 (yol 0.728, normal 0.728, uç-uca 0.728); min izdüşüm 0.1698 | - | BİLGİ |
| aralik_4x_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5094 pozitif değil | 0 | GEÇTİ |
| aralik_4x_first | bl[ust_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 287/287; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 287}; tanınmayan nedenler {} | - | BİLGİ |
| aralik_4x_first | bl[ust_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.2/0.24/0.288 oran=1.2/1.2 T=0.728 (yol 0.728, normal 0.728, uç-uca 0.728); min izdüşüm 0.2 | - | BİLGİ |
| aralik_4x_first | bl[ust_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5148 pozitif değil | 0 | GEÇTİ |
| aralik_4x_first | aralik_sigma | aralık g=2.912 mm (4 x T_istenen) | maks BL üstü (A) + maks BL üstü (B) <= g ve iki tarafın ortak hücresi yok | 0.92 + 0.8524 = 1.772 mm; ortak hücre 0 | - | GEÇTİ |
| aralik_4x_first | aralik_sikistirma[alt_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil) | gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 284}; T medyanı 0.728 mm; oran 1 | - | BİLGİ |
| aralik_4x_first | aralik_sikistirma[ust_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil) | gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 287}; T medyanı 0.728 mm; oran 1 | - | BİLGİ |
| aralik_4x_first | bl_cekirdek_ortusme | 1713 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| aralik_4x_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 571 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 128, 'en_yakin_yuz': 443, 'eslesmedi': 0} | - | GEÇTİ |
| aralik_4x_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.25485 max=0.942447 esik=0.1 esik_alti=0 | - | GEÇTİ |
| aralik_4x_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.201134 esik=0.1 esik_alti=0 | - | GEÇTİ |
| aralik_4x_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.20113, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| aralik_4x_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| aralik_4x_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 515 | - | BİLGİ |
| aralik_4x_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kama_aralik_first | calistirma | run/accept/kama_aralik_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 2.5 s; RESULT: mesh valid, all quality limits met  (2.5s) | - | GEÇTİ |
| kama_aralik_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 40, TET begin satır 41; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kama_aralik_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kama_aralik_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kama_aralik_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kama_aralik_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 3.244e-13 m^3 | 0 | GEÇTİ |
| kama_aralik_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 2.6208e-07 / 2.6208e-07 | bağıl 1e-09 | GEÇTİ |
| kama_aralik_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 2.6208e-07 m^3 | 2.6208e-07 (bağıl 1.63e-12) | bağıl 1e-06 | GEÇTİ |
| kama_aralik_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:200, outlet:patch:77, alt_duvar:wall:353, ust_duvar:wall:362, yan_duvar:wall:841 | - | GEÇTİ |
| kama_aralik_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 5.32e-12 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kama_aralik_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 333/353; gerçekleşen N histogramı {'0': 20, '1': 0, '2': 0, '3': 333}; tanınmayan nedenler {'yuz_sayisi': 17, 'karsi_kapak_yok': 3} | - | BİLGİ |
| kama_aralik_first | bl[alt_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.17474/0.20874/0.24603 oran=1.2/1.2 T=0.63317 (yol 0.62321, normal 0.62321, uç-uca 0.62321); min izdüşüm 0.004209 | - | BİLGİ |
| kama_aralik_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5979 pozitif değil | 0 | GEÇTİ |
| kama_aralik_first | bl[ust_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 348/362; gerçekleşen N histogramı {'0': 14, '1': 0, '2': 0, '3': 348}; tanınmayan nedenler {'yuz_sayisi': 14} | - | BİLGİ |
| kama_aralik_first | bl[ust_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.16983/0.2038/0.23834 oran=1.2/1.2 T=0.61389 (yol 0.6118, normal 0.61173, uç-uca 0.61176); min izdüşüm 0.004677 | - | BİLGİ |
| kama_aralik_first | bl[ust_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 6243 pozitif değil | 0 | GEÇTİ |
| kama_aralik_first | aralik_sigma | kama g: 2.91 -> 0.364 mm | her x diliminde maks BL üstü (A)+(B) <= yerel min aralık; ortak hücre yok | en kötü dilim oranı 0.909; ortak hücre 0 | <= 1 | GEÇTİ |
| kama_aralik_first | aralik_sikistirma[alt_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır | gerçekleşen N histogramı {'0': 20, '1': 0, '2': 0, '3': 333}; ilk yükseklik dağılımı {'min': '0.0095', 'medyan': '0.175', 'maks': '0.2'} | - | BİLGİ |
| kama_aralik_first | aralik_sikistirma[ust_duvar] | T_istenen 0.728 mm | sıkıştırma/sonlandırma raporlanır | gerçekleşen N histogramı {'0': 14, '1': 0, '2': 0, '3': 348}; ilk yükseklik dağılımı {'min': '0.0105', 'medyan': '0.17', 'maks': '0.201'} | - | BİLGİ |
| kama_aralik_first | bl_cekirdek_ortusme | 2043 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| kama_aralik_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 715 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 153, 'en_yakin_yuz': 562, 'eslesmedi': 0} | - | GEÇTİ |
| kama_aralik_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.192377 max=0.939738 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kama_aralik_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.0162298 esik=0.1 esik_alti=65 | - | GEÇTİ |
| kama_aralik_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.01623, < 0.1: 65, geçersiz/NA 0/0 | - | KALDI (zorunlu değil) |
| kama_aralik_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kama_aralik_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 5 mesh checks: ***Error in face tets: 90 faces with low quality or negative volume decomposition tets. / ***Cells with small determinant (< 0.001) found, number of cells: 97 / ***Concave cells  | - | BİLGİ |
| kama_aralik_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| l_kanal_first | calistirma | run/accept/l_kanal_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.3 s; RESULT: mesh valid, all quality limits met  (0.3s) | - | GEÇTİ |
| l_kanal_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| l_kanal_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| l_kanal_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| l_kanal_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| l_kanal_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 4.556e-11 m^3 | 0 | GEÇTİ |
| l_kanal_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 5e-06 / 5e-06 | bağıl 1e-09 | GEÇTİ |
| l_kanal_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 5e-06 m^3 | 5e-06 (bağıl 1.69e-16) | bağıl 1e-06 | GEÇTİ |
| l_kanal_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:242, outlet:patch:242, duvar:wall:1319 | - | GEÇTİ |
| l_kanal_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| l_kanal_first | bl[duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 1319/1319; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 1319}; tanınmayan nedenler {} | - | BİLGİ |
| l_kanal_first | bl[duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.1993/0.23916/0.287 oran=1.2/1.2 T=0.72547 (yol 0.72547, normal 0.68234, uç-uca 0.72547); min izdüşüm 0.1155 | - | BİLGİ |
| l_kanal_first | bl[duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 23622 pozitif değil | 0 | GEÇTİ |
| l_kanal_first | bl_cekirdek_ortusme | 3000 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| l_kanal_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 1157 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 204, 'en_yakin_yuz': 953, 'eslesmedi': 0} | - | GEÇTİ |
| l_kanal_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300937 max=0.948798 esik=0.1 esik_alti=0 | - | GEÇTİ |
| l_kanal_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.236823 esik=0.1 esik_alti=0 | - | GEÇTİ |
| l_kanal_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.23682, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| l_kanal_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| l_kanal_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 1239 | - | BİLGİ |
| l_kanal_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| l_kanal_bl_yok_first | calistirma | run/accept/l_kanal_bl_yok_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| l_kanal_bl_yok_first | islem_sirasi | günlük [STAGE] satırları | BL skip / BL yok | BL kapalı; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:skip TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:skip POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| l_kanal_bl_yok_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| l_kanal_bl_yok_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| l_kanal_bl_yok_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| l_kanal_bl_yok_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 1.757e-10 m^3 | 0 | GEÇTİ |
| l_kanal_bl_yok_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 5e-06 / 5e-06 | bağıl 1e-09 | GEÇTİ |
| l_kanal_bl_yok_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 5e-06 m^3 | 5e-06 (bağıl 1.69e-16) | bağıl 1e-06 | GEÇTİ |
| l_kanal_bl_yok_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:74, outlet:patch:74, duvar:wall:1319 | - | GEÇTİ |
| l_kanal_bl_yok_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| l_kanal_bl_yok_first | bl_kapali | BL kapalı | geçerli çekirdek mesh (yukarıdaki denetimler) | duvarlarda tesadüfi prizma sütunları (bilgi): duvar:0/1319 | - | BİLGİ |
| l_kanal_bl_yok_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300547 max=0.987264 esik=0.1 esik_alti=0 | - | GEÇTİ |
| l_kanal_bl_yok_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.264865 esik=0.1 esik_alti=0 | - | GEÇTİ |
| l_kanal_bl_yok_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.26486, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| l_kanal_bl_yok_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| l_kanal_bl_yok_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 197 | - | BİLGİ |
| l_kanal_bl_yok_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| basamak_first | calistirma | run/accept/basamak_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| basamak_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| basamak_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| basamak_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| basamak_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| basamak_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 4.957e-11 m^3 | 0 | GEÇTİ |
| basamak_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 3.4e-06 / 3.4e-06 | bağıl 1e-09 | GEÇTİ |
| basamak_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 3.4e-06 m^3 | 3.4e-06 (bağıl 1.25e-16) | bağıl 1e-06 | GEÇTİ |
| basamak_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:196, outlet:patch:242, duvar:wall:1032 | - | GEÇTİ |
| basamak_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| basamak_first | bl[duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 1032/1032; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 1032}; tanınmayan nedenler {} | - | BİLGİ |
| basamak_first | bl[duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.19921/0.23905/0.28686 oran=1.2/1.2 T=0.72512 (yol 0.72512, normal 0.67328, uç-uca 0.72512); min izdüşüm 0.1042 | - | BİLGİ |
| basamak_first | bl[duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 18456 pozitif değil | 0 | GEÇTİ |
| basamak_first | bl_cekirdek_ortusme | 3000 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| basamak_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 894 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 176, 'en_yakin_yuz': 718, 'eslesmedi': 0} | - | GEÇTİ |
| basamak_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300689 max=0.950305 esik=0.1 esik_alti=0 | - | GEÇTİ |
| basamak_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.246702 esik=0.1 esik_alti=0 | - | GEÇTİ |
| basamak_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.2467, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| basamak_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| basamak_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 1037 | - | BİLGİ |
| basamak_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| ince_plaka_first | calistirma | run/accept/ince_plaka_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.3 s; RESULT: mesh valid, all quality limits met  (0.3s) | - | GEÇTİ |
| ince_plaka_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 41, TET begin satır 42; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| ince_plaka_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| ince_plaka_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| ince_plaka_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| ince_plaka_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 7.818e-12 m^3 | 0 | GEÇTİ |
| ince_plaka_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 2.976e-06 / 2.976e-06 | bağıl 1e-09 | GEÇTİ |
| ince_plaka_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 2.976e-06 m^3 | 2.976e-06 (bağıl 1.42e-16) | bağıl 1e-06 | GEÇTİ |
| ince_plaka_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:242, outlet:patch:242, kanal_duvar:wall:825, plaka:wall:128 | - | GEÇTİ |
| ince_plaka_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| ince_plaka_first | bl[kanal_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 825/825; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 825}; tanınmayan nedenler {} | - | BİLGİ |
| ince_plaka_first | bl[kanal_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.19926/0.23912/0.28694 oran=1.2/1.2 T=0.72532 (yol 0.72532, normal 0.67448, uç-uca 0.72532); min izdüşüm 0.03793 | - | BİLGİ |
| ince_plaka_first | bl[kanal_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 14736 pozitif değil | 0 | GEÇTİ |
| ince_plaka_first | bl[plaka]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 128/128; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 128}; tanınmayan nedenler {} | - | BİLGİ |
| ince_plaka_first | bl[plaka]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.19722/0.23667/0.284 oran=1.2/1.2 T=0.7179 (yol 0.7179, normal 0.5321, uç-uca 0.7179); min izdüşüm 0.06928 | - | BİLGİ |
| ince_plaka_first | bl[plaka]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 2250 pozitif değil | 0 | GEÇTİ |
| ince_plaka_first | bl_cekirdek_ortusme | 2859 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| ince_plaka_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 806 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 183, 'en_yakin_yuz': 623, 'eslesmedi': 0} | - | GEÇTİ |
| ince_plaka_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.301236 max=0.966843 esik=0.1 esik_alti=0 | - | GEÇTİ |
| ince_plaka_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.200813 esik=0.1 esik_alti=0 | - | GEÇTİ |
| ince_plaka_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.20081, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| ince_plaka_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| ince_plaka_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 1044 | - | BİLGİ |
| ince_plaka_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| keskin_kama_first | calistirma | run/accept/keskin_kama_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 1.4 s; RESULT: mesh valid, all quality limits met  (1.4s) | - | GEÇTİ |
| keskin_kama_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 40, TET begin satır 41; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| keskin_kama_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| keskin_kama_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| keskin_kama_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| keskin_kama_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 9.861e-13 m^3 | 0 | GEÇTİ |
| keskin_kama_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 4.40817452e-07 / 4.40817452e-07 | bağıl 1e-09 | GEÇTİ |
| keskin_kama_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 4.40817452e-07 m^3 | 4.40817452e-07 (bağıl 6.05e-13) | bağıl 1e-06 | GEÇTİ |
| keskin_kama_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:389, outlet:patch:390, alt_duvar:wall:288, ust_duvar:wall:300, arka_duvar:wall:175 | - | GEÇTİ |
| keskin_kama_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 2.64e-12 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| keskin_kama_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 240/288; gerçekleşen N histogramı {'0': 45, '1': 3, '2': 0, '3': 240}; tanınmayan nedenler {'yuz_sayisi': 40, 'karsi_kapak_yok': 8} | - | BİLGİ |
| keskin_kama_first | bl[alt_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.2/0.24/0.288 oran=1.2/1.2 T=0.728 (yol 0.728, normal 0.728, uç-uca 0.728); min izdüşüm 0.005697 | - | BİLGİ |
| keskin_kama_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 4311 pozitif değil | 0 | GEÇTİ |
| keskin_kama_first | bl[ust_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 254/300; gerçekleşen N histogramı {'0': 44, '1': 2, '2': 0, '3': 254}; tanınmayan nedenler {'yuz_sayisi': 35, 'karsi_kapak_yok': 11} | - | BİLGİ |
| keskin_kama_first | bl[ust_duvar]_profil | firstHeight 0.2, r=1.2 | ölçülen (medyan, mm) | d=0.2/0.24/0.288 oran=1.2/1.2 T=0.728 (yol 0.728, normal 0.72793, uç-uca 0.728); min izdüşüm 0.005441 | - | BİLGİ |
| keskin_kama_first | bl[ust_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 4560 pozitif değil | 0 | GEÇTİ |
| keskin_kama_first | bl_cekirdek_ortusme | 1497 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| keskin_kama_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 578 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 132, 'en_yakin_yuz': 446, 'eslesmedi': 0} | - | GEÇTİ |
| keskin_kama_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.15739 max=0.972628 esik=0.1 esik_alti=0 | - | GEÇTİ |
| keskin_kama_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.00685646 esik=0.1 esik_alti=66 | - | GEÇTİ |
| keskin_kama_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.0068565, < 0.1: 66, geçersiz/NA 0/0 | - | KALDI (zorunlu değil) |
| keskin_kama_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| keskin_kama_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 4 mesh checks: ***Error in face tets: 141 faces with low quality or negative volume decomposition tets. / ***Cells with small determinant (< 0.001) found, number of cells: 79 / ***Concave cells | - | BİLGİ |
| keskin_kama_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_tek_duvar_cm_first | calistirma | run/accept/kutu_tek_duvar_cm_first.cfg | çıkış kodu 0 ve polyMesh yazılmış | rc=0, mesh var, 0.2 s; RESULT: mesh valid, all quality limits met  (0.2s) | - | GEÇTİ |
| kutu_tek_duvar_cm_first | islem_sirasi | günlük [STAGE] satırları | BL end < TET begin | BL end satır 31, TET begin satır 32; SURFACE:begin SURFACE:end REGIONS:begin REGIONS:end BL:begin BL:end TET:begin TET:end TETREFINE:begin TETREFINE:end POLY:begin POLY:end BLJOIN:begin BLJOIN:end POLYQUALITY:begin POLYQUALITY:end CHECK:begin CHECK:end WRITE:begin WRITE:end | - | GEÇTİ |
| kutu_tek_duvar_cm_first | topoloji_validate_mesh | pmgui.meshio_poly.validate_mesh | hata yok (kapalı hücre, indis, patch kapsamı) | hata yok | 0 | GEÇTİ |
| kutu_tek_duvar_cm_first | yuz_yonu_tutarli | hücre başına yönlü kenar sayımı | her kenar her hücrede bir kez ileri bir kez geri | 0 tutarsız hücre | 0 | GEÇTİ |
| kutu_tek_duvar_cm_first | yinelenen_sahipsiz | yüz düğüm kümeleri, hücre referansları | yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre | yinelenen 0, sahipsiz 0, owner==neighbour 0 | 0 | GEÇTİ |
| kutu_tek_duvar_cm_first | hacim_pozitif | yelpaze üçgenleme ile hücre hacmi | bütün hacimler sonlu ve > 0 | 0 geçersiz; min 1.636e-10 m^3 | 0 | GEÇTİ |
| kutu_tek_duvar_cm_first | hacim_toplam_sinir | sum V_c vs sınırın çevrelediği hacim | eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik) | 1.6e-05 / 1.6e-05 | bağıl 1e-09 | GEÇTİ |
| kutu_tek_duvar_cm_first | hacim_cad | analitik CAD hacmi (manifest) x scale^3 | 1.6e-05 m^3 | 1.6e-05 (bağıl 2.12e-16) | bağıl 1e-06 | GEÇTİ |
| kutu_tek_duvar_cm_first | yama_etiketleri | cfg 'patch' satırları | her yama var, tipi doğru, yüz sayısı > 0 | tamam: inlet:patch:222, outlet:patch:222, alt_duvar:wall:286, diger_duvar:wall:1109 | - | GEÇTİ |
| kutu_tek_duvar_cm_first | yama_cad_yuzeyi | manifest geometrik yüklemleri | her yama yüzü kendi CAD yüzeyinde | tamam; maks uzaklık 0.00e+00 CAD birimi | 1e-06 x köşegen | GEÇTİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_N | N=3 | istenen 3 katman (ilk 3 hücresi tanınan yüz / toplam) | 286/286; gerçekleşen N histogramı {'0': 0, '1': 0, '2': 0, '3': 286}; tanınmayan nedenler {} | - | BİLGİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_profil | firstHeight 0.02, r=1.2 | ölçülen (medyan, mm) | d=0.2/0.24/0.288 oran=1.2/1.2 T=0.728 (yol 0.728, normal 0.728, uç-uca 0.728); min izdüşüm 0.2 | - | BİLGİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_izdusum_pozitif | t_i = dx_i . n_duvar | tanınan yüzlerde bütün t_i > 0 | 0 / 5130 pozitif değil | 0 | GEÇTİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_tanınan_oran | sıkı prizma | >= 0.9 | 1.000 | alt sınır 0.9 | GEÇTİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_h1_ideal | firstHeight 0.02 CAD | d1 = 0.2 mm | 0.2 mm (bağıl 0.000) | bağıl 0.05 | GEÇTİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_buyume_ideal | r=1.2 | oran medyanları 1.2 | 1.2000/1.2000 | mutlak 0.03 | GEÇTİ |
| kutu_tek_duvar_cm_first | bl[alt_duvar]_T_ideal | N=3 | T = 0.728 mm | 0.728 mm (bağıl 0.000) | bağıl 0.05 | GEÇTİ |
| kutu_tek_duvar_cm_first | bl_cekirdek_ortusme | 858 örnek nokta (BL üst arayüzünün iki yanı + katman içi) | her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok | 0 kötü nokta (0 hücre: 0, >1 hücre: 0, kesirli: 0) | 0 | GEÇTİ |
| kutu_tek_duvar_cm_first | bl_kaydi_sutun_karsilastirmasi | case/bl_kayit.json | kayıt okunur, sütunlar eşlenir | 286 sütun; eşleme {'kimlik': 0, 'dugum_cakismasi': 64, 'en_yakin_yuz': 222, 'eslesmedi': 0} | - | GEÇTİ |
| kutu_tek_duvar_cm_first | tet_kalite_raporu | günlük [TETQ] | tet kalite metriği + yönü ayrı raporlanmış | [TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=0.300127 max=0.992369 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tek_duvar_cm_first | poly_kalite_raporu | günlük [POLYQ] | poly kalite metriği ayrı raporlanmış | [POLYQ] metric=orthogonal_quality yon=high min=0.550668 esik=0.1 esik_alti=0 | - | GEÇTİ |
| kutu_tek_duvar_cm_first | orthogonal_quality | pmgui.quality fluent_orthogonal_quality (büyük = iyi) | < 0.1 hücre 0 (referans: min 0.2011593, 0 hücre) | min 0.55067, < 0.1: 0, geçersiz/NA 0/0 | - | GEÇTİ |
| kutu_tek_duvar_cm_first | checkMesh | checkMesh (seçeneksiz) | Mesh OK. | Mesh OK. | - | GEÇTİ |
| kutu_tek_duvar_cm_first | checkMesh_allGeometry | checkMesh -allGeometry -allTopology | özet (bilgi) | Failed 1 mesh checks: ***Concave cells (using face planes) found, number of cells: 419 | - | BİLGİ |
| kutu_tek_duvar_cm_first | tekrarlanabilirlik_kaydi | case/polyMesher_kayit.json | anahtarlar: girdi,cfg,birim,ayarlar,yontemler,asamalar,sonuc | tamam | - | GEÇTİ |
| kutu_tek_duvar_cm_first | birim_esdegerligi | eş: kutu_tek_duvar_first (scale farklı) | fiziksel olarak eşdeğer | hücre 2971 vs 2967 (0.001); hacim bağıl 2.1e-16; alt_duvar: d1 0.2/0.2 mm, T 0.728/0.728 mm | hücre 0.02, hacim 1e-06, BL 0.02 | GEÇTİ |
