# Dogrulama kayitlari (ham cikti)

## Bayt ozdesligi (butun yeni ozellikler kapali; polyMesher_ref ile, OpenFOAM polyMesh + Fluent msh)
kutu: same (28242 hucre) | sec: same (8100) | new3ar: same (101955) | new4: same (123862)

## OpenMP belirlenimcilik (seri / OpenMP 1,2,4 is parcacigi; polyMesh sha256 ilk 16)
(kutu, sec: faceSizing local, gapCells 4, narrowFaceCells 1, featureEdges wall, surfaceImprove on; sw = new3ar: ayni, gapCells 5)
sw serial: 80937636d95e8415 RESULT: mesh valid, all quality limits met  (20.5s) nCells:109592
sw omp1: 80937636d95e8415 RESULT: mesh valid, all quality limits met  (20.4s) nCells:109592
sw omp2: 80937636d95e8415 RESULT: mesh valid, all quality limits met  (16.7s) nCells:109592
sw omp4: 80937636d95e8415 RESULT: mesh valid, all quality limits met  (17.4s) nCells:109592
kutu serial/omp1/omp2/omp4: 10b97cf03ee592a3 (27750 hucre) - dordu ayni
sec serial/omp1/omp2/omp4: 8ee2c2b4f0cb2b4c (5176 hucre) - dordu ayni

## Yapilandirma matrisi (new3ar + onerilen takim: faceSizing local, gapCells 5, narrowFaceCells 1, featureEdges wall, surfaceImprove on)
nolayers: RESULT: mesh valid, all quality limits met  (12.1s) nCells:41808 | 8 SURF lines |     surface: 43194 triangles, 21561 nodes, 64791 edges; 1 
boi: RESULT: mesh valid, all quality limits met  (22.9s) nCells:111169 | 11 SURF lines |     surface: 42992 triangles, 21460 nodes, 64488 edges; 1 cl
facesize: RESULT: mesh valid, all quality limits met  (26.8s) nCells:135726 | 11 SURF lines |     surface: 55224 triangles, 27576 nodes, 82836 edges; 
maxcell: RESULT: mesh valid, all quality limits met  (22.1s) nCells:109423 | 11 SURF lines |     surface: 43194 triangles, 21561 nodes, 64791 edges; 1
new4: RESULT: mesh valid, all quality limits met  (28.3s) nCells:132965 | 11 SURF lines |     surface: 43194 triangles, 21561 nodes, 64791 edges; 1 cl
kutu: RESULT: mesh valid, all quality limits met  (2.8s) nCells:27750 | 9 SURF lines |     surface: 10362 triangles, 5181 nodes, 15543 edges; 1 clo
sec: RESULT: mesh valid, all quality limits met  (0.5s) nCells:5176 | 9 SURF lines |     surface: 2482 triangles, 1241 nodes, 3723 edges; 1 close
sec_legacy: RESULT: mesh valid, all quality limits met  (0.5s) nCells:5176 | 9 SURF lines |     surface: 2482 triangles, 1241 nodes, 3723 edges; 1 clo
auto_curv_gap: RESULT: mesh valid, all quality limits met  (24.5s) nCells:130997 | 6 SURF lines |     surface: 53004 triangles, 26466 nodes, 79506 edg
uniform_curv: RESULT: mesh valid, all quality limits met  (89.7s) nCells:388543 | 3 SURF lines |     surface: 151356 triangles, 75642 nodes, 227034 ed
graded_gap: RESULT: mesh valid, all quality limits met  (58.5s) nCells:114905 | 4 SURF lines |     surface: 49762 triangles, 24845 nodes, 74643 edges;
local_noCurv: RESULT: mesh valid, all quality limits met  (16.4s) nCells:79977 | 4 SURF lines |     surface: 31686 triangles, 15807 nodes, 47529 edges
legacy (layers transition 0.272, layerMethod legacy): RESULT: mesh valid, all quality limits met nCells:115815
not: 'layers ... aspectRatio' + layerMethod legacy backend tarafindan reddedilir (yeni degil)

## Yuz ici buyume duyarliligi (faceSizing local, baska kaynak yok)
surfaceGrowth off : 9928 ucgen, MESH INVALID (a3)
surfaceGrowth 1.4 : 16088 ucgen, 41509 hucre, MESH INVALID
surfaceGrowth 1.2 : 22550 ucgen, 57311 hucre, valid
surfaceGrowth 1.1 : 34480 ucgen, 85794 hucre, valid
