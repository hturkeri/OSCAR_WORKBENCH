# coneNozzleInjection — steady FV / transient sprey

dt=1e-5 s, süre=0.01 s, parcelsPerSecond=2000000.
Her adım 20 parsel, 1000 adımda toplam 20000 parsel ve 1e-9 kg enjeksiyon.
injectionMethod disc, flowType constantVelocity.

Windows v2106 ortam terminalinde bu vaka klasöründe çalıştırın.

    blockMesh
    checkMesh
    decomposePar -force
    mpiexec -n 2 simpleSprayFGMFOAM -parallel

Ayrı vaka kopyalarıyla 1, 2 ve 4 işlemde karşılaştırın.
Kontrol betiği openfoam/tests/check_hybrid_injection.py içindedir.
Yerel FGM tablosu methanolSpray vakasındandır. Kaynak depodan kurulumda
constant/fgmTable ve tableMetadata.json dosyalarını aynı tablodan tamamlayın.

Uzun koşu günlüğünü kontrol etmek için depo kökünde çalıştırın.

    python openfoam/tests/check_hybrid_injection.py <log> --steps 1000 --end-time 0.01 --mass 1e-9

Paralel testte y yönünde bölme kullanılır. Disk merkezi y=0 üzerindedir;
parseller iki işlem bölgesinde oluşturulur. Dört işlem için numberOfSubdomains
4 ve simpleCoeffs/n (1 4 1) seçilir.

## Windows doğrulaması — 5 Kasım 2026

1, 2 ve 4 işlemli koşuların her biri 0.01 s zamanına ulaştı.
Her koşuda 1000 adımın tamamında 20 parsel, toplam 20000 parsel ve
1e-9 kg enjeksiyon doğrulandı. Enjekte edilen kütle, kalan sıvı ve
buharlaşan kütle toplamıyla 1e-17 kg toleransı içinde eşleşti.
İlk uzun denemede 549. adımda görülen 19 parsel hatası, kümülatif
sayımda kullanılan parsel sayısı toleransının düzeltilmesiyle giderildi.
Bu çalışma sayısal entegrasyon ve paralel ilerleme testidir.
