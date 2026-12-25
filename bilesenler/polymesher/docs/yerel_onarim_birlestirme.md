# AUTO-BL yerel onarım: çökmüş hücreyi komşusuyla birleştirme (aşama 2c)

Kaynak: `pm_cellmerge.hpp` (`pcm::run`), `polyMesher.cpp` `autoBlLocalRepair` (aşama 2c) ve `mergeMeshCells`; birim testi
`tests/cpp/cellmerge_tests.cpp`. Ölçümler 4 çekirdekli makinede, MiMesh ile, tam koşulardan.

## Neden

Nokta aramasının bıraktığı bir ile üç geçersiz yüz her vakada çökmüş bir çekirdek hücreye aitti: iki yüzü ve üç noktası
olan (hacmi sıfır) bir hücre ya da komşularından bin kat küçük bir kıymık. Böyle bir hücreyi hiçbir nokta hareketi
düzeltmez. Daha çok halka, gevşetilmiş kısıt ve periyodik serbest bırakma da denendi, sonuç değişmedi.

## Ne yapar

Yalnız ağ hâlâ **geçersizse** çalışır. Geçersiz yüz içeren her küme için çevresinin küçük bir kopyasında, en çok bozuk
yüzü olan çekirdek hücre bir komşusuyla birleştirilir (aradaki yüz kalkar), birleşen hücrenin çevresinde nokta araması
yeniden koşar. Bozuk yüz bırakmayan ilk deneme alınır. Sonuç bütün ağda ölçülür ve öteki aşamalarla aynı kuralla
(`plr::keepRepair`) tutulur ya da geri alınır.

- Katman hücresi hiçbir zaman birleştirilmez: **katman sayısı değişmez**.
- Birleşim tek ve basit kapalı bir yüzey değilse ya da bir nokta yüzsüz kalacaksa denenmez.
- Sıra sabittir: sonuç iş parçacığı sayısına bağlı değildir.
- Günlük satırı: `[AUTO-BL] local repair, cell-merge stage: ...`. `PM_LR_NOMERGE=1` aşamayı kapatır.

## Ölçüm

| vaka | önce | sonra | birleşen hücre |
|---|---|---|---|
| Tur 12, MiMesh | geçersiz, 1 yüz | geçerli, sınır dışı hücre 0 | 1 |
| Tur 10, MiMesh | geçersiz, 4 yüz, sınır dışı 11 hücre | geçerli, sınır dışı hücre 0 | 2 |
| sık jet ağı (`jet_ag.cfg`), MiMesh | geçersiz, 3 yüz, 4'ten az yüzlü 2 hücre | geçerli, sınır dışı hücre 0 | 2 |

"Önce" sütunu, aynı koşuda bu aşamadan hemen önceki durumdur. checkMesh içbükey hücre uyarıları (ör. Tur 12'de 86.455)
bu aşamadan bağımsızdır ve sürer.

Tur 10 ayrıca yüzey aşamasında duruyordu (`tri2d: sinir noktasi eklenemedi: yuz 73`): dikiş iki kenardan oluşunca döngü
bir dikişte başlıyor, tarafı da yine dikiş olan sonraki kenara bakarak seçiyordu. Döngü artık dikiş olmayan bir kenardan
başlatılıyor (`mimesh/mm_surfmesh.hpp`); ilk iki kenarı dikiş olmayan döngülerde hiçbir şey değişmez.
