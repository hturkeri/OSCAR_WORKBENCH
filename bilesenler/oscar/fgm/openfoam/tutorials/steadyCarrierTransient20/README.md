# Steady taşıyıcı, transient sprey — v2106

Gaz ddt şeması steadyState, fiziksel zaman adımı 1e-5 s.
Enjeksiyon süresi 1e-4 s, toplam 200 parsel, her adım 20 parsel.
Toplam enjekte edilen kütle 1e-11 kg. Bir parselin temsil ettiği fiziksel
damlacık sayısı nParticle ile hesaplanır.

Yerel metanol tablosu daha önce doğrulanan methanolSpray vakasından alınmıştır.
Kaynak depodan kurarken constant/fgmTable ve tableMetadata.json dosyalarını
aynı metanol tablosundan tamamlayın.

Windows v2106 ortam terminalinden bu vaka klasöründe sırayla çalıştırın.

    blockMesh
    checkMesh
    decomposePar -force
    mpiexec -n 2 simpleSprayFGMFOAM -parallel

Tek işlemli karşılaştırma için simpleSprayFGMFOAM kullanılır.
Her işlem sayısı için ayrı vaka kopyası kullanın.
Son zaman 0.0001, toplam eklenen parsel 200 ve toplam enjekte edilen
kütle 1e-11 kg olmalıdır. Bu kısa test enjeksiyon ve MPI ilerlemesini sınar.
