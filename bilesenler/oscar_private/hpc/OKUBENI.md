# OSCAR Private — HPC küme başlatma (İP-8c2 TCP, İP-8m MPI)

İki küme kipi vardır; ikisi de aynı `Comm` arayüzünü (`src/parallel/communication/comm.hpp`) uygular ve toplu işlemler bit düzeyinde aynı sonucu verir:
* `--comm mpi` (İP-8m, kümede **BİRİNCİL**): kümenin kendi MPI kurulumu (OpenMPI + UCX/InfiniBand, Slurm `srun --mpi=pmix`).
  Yalnız isteğe bağlı MPI derlemesinde (`derle_mpi.sh`, `-DOSCAR_WITH_MPI`) vardır; varsayılan derleme MPI'sızdır. Bkz. "MPI kipi".
* `--comm tcp` (İP-8c2, yedek/taşınabilir): her rank (ayrı süreç, ayrı düğüm olabilir) TCP ile tam bağlantılı bir ağa katılır.
  Yalnız std + soketler; MPI kütüphanesi **kullanılmaz** (MPI'sız varsayılan ikilide de çalışır).

> **İP-8b7:** çözüm **dağıtıktır**. Küme kipinde (`--comm tcp` ve `--comm mpi`) her rank yalnız `<vaka kökü>/processor<rank>/` okur;
> önce tek düğümde `oscar_private vaka.json --decompose N` (N = `--ntasks`) gerekir, yoksa ya da `decomp.json` nParts ≠ N ise açık HATA
> (çıkış 1). Alanlar `processor<K>/<iterasyon>/` altına yazılır; tek parça için `oscar_private vaka.json --reconstruct`.

## Slurm (öncelikli)
```
$HOME/oscar/oscar_private --make-secret $HOME/.oscar_secret      # bir kez, gönderimden ÖNCE (izin 0600)
sbatch hpc/slurm_oscar.sbatch /yol/vaka.json
```
`srun` her rank'ı başlatır; `SLURM_PROCID` = rank, `SLURM_NTASKS` = rank sayısı, `SLURM_STEP_NODELIST` (yoksa `SLURM_JOB_NODELIST`)
düğüm listesi (`n[01-03]` gibi sıkıştırılmış biçim açılır). Rank 0 listedeki **ilk düğümde** master olarak dinler; diğerleri oraya
kayıt olur, uç nokta tablosu yayınlanır, her rank çifti arasında doğrudan TCP bağlantısı kurulur.
* Master portu: `--port P` ya da `OSCAR_PORT`; yoksa `20000 + SLURM_JOB_ID % 20000`. Diğer rank'lar rastgele (geçici) port açar:
  düğümler arası TCP'ye izin verilmelidir (kümelerde olağan).
* `--kill-on-bad-exit=1` önerilir; ayrıca bir rank ölünce kalan rank'lar kalp atışı/EOF ile <= ~5 sn'de iptal olur (çıkış kodu 5).
* Tek düğümde master `127.0.0.1` olur ve yalnız döngü arayüzüne bağlanılır; çok düğümde `0.0.0.0` ve `advertise = SLURMD_NODENAME`.

## PBS (ikincil; örnek betik)
`qsub -v CASE=/yol/vaka.json hpc/pbs_oscar.pbs` — `pbsdsh` ile her slot bir süreç; rank = `PBS_VNODENUM`, size = `PBS_NODEFILE` satır sayısı,
master = ilk satırın düğümü.

## Genel / elle (`--scheduler env`)
`OSCAR_RANK`, `OSCAR_SIZE`, `OSCAR_MASTER=host:port` ya da `--rank --size --master`. `--scheduler auto` (varsayılan) Slurm/PBS ortamını kendisi bulur.

## Sır dosyası (HMAC anahtarı)
`--secret-file F` ya da `OSCAR_SECRET_FILE`. Sır komut satırına/ortama düz yazılmaz (`ps` ile görünmesin). Dosya: en az 16 (önerilen 64) karakter;
`oscar_private --make-secret F` rastgele 64 hex üretir (0600; var olanı ezmez). Gevşek izinlerde (`g/o` okuyabilir) uyarı verilir.
Gerçek HMAC-SHA256 anahtarı = `HMAC-SHA256(sır, "OSCAR-TCP-v1|" + iş kimliği)` — aynı dosya farklı işlerde farklı anahtar üretir.
Her bağlantıda karşılıklı HMAC-SHA256 meydan okuma/yanıt yapılır; sır ağa düz gitmez.

## Doğrulama
* `--comm-check`: tüm rank'ların bağlandığını, `allreduce`'un binomial ağaç referansıyla (`Comm::referenceReduce`) **bit düzeyinde** aynı
  olduğunu (İP-8k1; karışık Sum/Max/Min ve `long long` dahil), broadcast ve 1 MiB halka
  iletisini, rank0<->1 gecikmesini ve düğüm adlarını sınar; `COMM-CHECK TAMAM` basar.
* `bash hpc/yerel_slurm_benzetimi.sh /yol/oscar_private` — Slurm olmadan 4 yerel rank ile aynı yol.
* `python3 tests/hpc_simulasyon.py /yol/oscar_private` — Slurm/PBS benzetimi, seri sonuçla bit düzeyinde aynı summary.json, hata durumları.
* `python3 tests/par_tcp_calistir.py` — ThreadWorld ile TCP bit düzeyinde eşdeğerlik (trafik, allreduce, halo, dağıtık Poisson PCG/PBiCGStab/GAMG),
  saldırı/bozuk paket (`attack`) ve küme yapılandırma (`hpc`) testleri.

## Ağ sertleştirmesi (İP-8c2)
* Kimlik doğrulama öncesi bağlantılar: toplam el sıkışma süresi `--handshake-timeout` (vars. 3 s; yavaş-damla dahil), eşzamanlı en çok
  `--max-preauth` (vars. 8) doğrulanmamış bağlantı — fazlası hemen kapatılır. Her el sıkışma ayrı iş parçacığında: boşta bağlantı meşru rank'ları geciktirmez.
* Kurulum bitince dinleme soketi kapatılır.
* İleti uzunluğu: DATA yükü <= `--max-msg-mb` (vars. 2048 MB), ABORT <= 64 KiB, HEARTBEAT/BYE yüksüz. Tampon gelen bayt kadar büyür
  (uzunluk alanına güvenip önceden ayırma yok); sınırı aşan başlık bağlantıyı koparır ve tüm rank'lar iptal olur. Gönderen de sınırı aşan iletiyi açık hatayla reddeder.
* Kapsam dışı: ağ dinleyen saldırgan kimliği doğrulanmış bağlantıya enjeksiyon yapamaz ama TLS yoktur (veri şifreli değildir); güvenilmeyen ağlarda VPN/özel küme ağı kullanın.

## MPI kipi (İP-8m) — kümede birincil yol

### Derleme (kümede, bir kez)
```
module load gcc openmpi            # kümeye göre; ikili ile çalışma zamanındaki MPI AYNI olmalı
bash derle_mpi.sh $HOME/oscar/oscar_private_mpi      # mpicxx -std=c++17 -O2 -Wall -Wextra -DOSCAR_WITH_MPI $(find src -name '*.cpp') (0 uyarı şart)
```
`MPICXX=...` ile sarmalayıcı seçilir (örn. `MPICXX=mpicxx.mpich`), `EXTRA_FLAGS="-march=native"` eklenebilir.
Varsayılan derlemeler (`derle.sh`, `derle_windows.sh`) değişmez: `comm_mpi.cpp` orada boş çeviri birimidir, ikili MPI'a bağlanmaz;
o ikilide `--comm mpi` açıklayıcı HATA + çıkış 2 verir.

### Çalıştırma
```
sbatch hpc/slurm_oscar_mpi.sbatch /yol/vaka.json          # srun --mpi=pmix (yoksa pmi2) --kill-on-bad-exit=1 --cpu-bind=cores
bash hpc/mpirun_oscar_mpi.sh 8 /yol/vaka.json             # mpirun alternatifi (salloc içinde ya da HOSTFILE ile)
srun --mpi=pmix -n 480 $HOME/oscar/oscar_private_mpi --comm mpi --comm-check   # elle
```
* Rank/size MPI'dan gelir; sır dosyası, port, `--scheduler` gerekmez (bu bayraklar MPI kipinde kullanım hatasıdır, çıkış 2).
* `srun --mpi=list` PMIx'i göstermiyorsa `--mpi=pmi2`; o da yoksa `mpirun` (OpenMPI Slurm tahsisini kendisi tanır).
* OpenMPI + InfiniBand: `OMPI_MCA_pml=ucx`, `OMPI_MCA_osc=ucx`, (4.x) `OMPI_MCA_btl=^openib`; birden çok HCA varsa
  `UCX_NET_DEVICES=mlx5_0:1`; `UCX_TLS=rc,sm,self` (çok büyük işlerde `dc`). Tanı: `ompi_info | grep -i ucx`, `ucx_info -d`.
* Yalnız rank 0 stdout'a yazar (diğerleri `/dev/null`; tanı için `OSCAR_MPI_ALL_STDOUT=1`). stderr tüm rank'larda açıktır (`[rank N]` önekli).
* `--comm-check`: TCP kipindeki denetimin aynısı (`COMM-CHECK TAMAM`) + `MPI-ALLREDUCE BULGUSU` satırı (aşağıda).
* `--reduce tree|mpi` (İP-8k1): `tree` (varsayılan) toplu işlemleri binomial ağaçla yapar — aynı P'de ThreadWorld/TCP ile **bit aynı**
  (docs/SOZLESME.md D1/D2). `--reduce mpi` yerel `MPI_Allreduce/MPI_Bcast/MPI_Gatherv` kullanır (Native politika): büyük P'de daha hızlı
  olabilir, ancak **bit-aynılık garantisi yoktur** (D4; sonuç kitaplığa, algoritma eşiklerine, HCOLL/SHARP'a, düğüm yerleşimine bağlı).
  Bu kipte `--comm-check` ağaçla farkı hata saymaz, `BİLGİ: Native politika ...` satırı basar; başlık satırında `toplu işlemler: YEREL MPI`
  görünür. Regresyon/doğrulama koşularında `--reduce mpi` KULLANMAYIN. Örnek: `srun --mpi=pmix oscar_private vaka.json --comm mpi --reduce mpi`.
* Seri bölümde (rank 0 çözerken) diğer rank'lar MPI_Improbe + artan uyku ile bekler: CPU yakmaz.

### Hata anlambilimi (TCP kipinden FARKLI)
* Bir rank'ta istisna -> `[rank N] HATA` + `MPI_Abort(MPI_COMM_WORLD, 1)`: **tüm iş** hemen sonlanır (diğer rank'lar `CommAborted`
  ile çözülmez, süreçleri öldürülür; çıkış kodu sıfırdan farklı).
* "Normal biten rank'tan recv -> Error" anlambilimi MPI'de **yoktur**: böyle bir recv asılı kalır. Güvenlik ağları:
  (1) program sonu her zaman toplu işlemle hizalanır (rank 0'ın çıkış kodu yayınlanır), (2) `srun --kill-on-bad-exit=1`,
  (3) isteğe bağlı `OSCAR_MPI_RECV_TIMEOUT=<s>`: aşılırsa Error -> MPI_Abort, (4) Slurm `--time`.
* Tüm MPI çağrıları `MPI_ERRORS_RETURN` ile dönüş kodu verir; sıfırdan farklı kod `Error("MPI <çağrı>: <MPI_Error_string>")` olur.

### Taşıma ayrıntıları (`src/parallel/communication/comm_mpi.hpp`)
* `send` tamponludur: sahipli kopya + `MPI_Isend` + istek havuzu (her çağrıda `MPI_Testsome`; 64 istek üstünde amortize).
  `MPI_Send` büyük iletide (rendezvous) bloklanacağı için "önce tüm gönderimler, sonra alımlar" deseni böylece kilitlenmez.
* `recv`: boyutu bilinmeyen ileti `MPI_Mprobe` + `MPI_Get_elements_x` + `MPI_Mrecv` (probe/alım arası yarış yok).
* Etiketler: MPI etiketi = OSCAR etiketi + 4 (ayrılmış -4..-1 -> 0..3; kullanıcı 7001–7213, 7301–7501 -> +4). `MPI_TAG_UB` okunur
  (OpenMPI 4.1: 2^31-1, MPICH 4.2: 2^28-1; standart en az 32767) ve aşan etiket Error'dur.
* `INT_MAX` baytı aşan ileti: türetilmiş tür (1 GiB'lık contiguous bloklar + kalan, tek struct tür, tek ileti).
* `MPI_Init_thread(MPI_THREAD_FUNNELED)`; kendi iletişimcisi (`MPI_Comm_dup`); MPI çağrıları yalnız ana iş parçacığından (aksi Error).
* Toplu işlemler (allreduce/broadcast/gather) varsayılan olarak comm.hpp'nin **binomial ağaç** send/recv yolundan geçer (İP-8k1; derinlik
  ⌈log2 P⌉, sabit birleştirme sırası): ThreadWorld/TCP ile **bit düzeyinde aynı**. `barrier()` doğrudan `MPI_Barrier`. Yerel MPI toplu
  işlemleri Comm kancalarını geçersiz kılar (`reduceImpl`/`reduceImplLL` -> `MPI_Allreduce`, `bcastImpl` -> `MPI_Bcast`, `gatherImpl` ->
  `MPI_Gather`+`MPI_Gatherv`) ve yalnız `--reduce mpi` (Native politika) ile kullanılır.
* **MPI_Allreduce bulgusu**: sabit P, aynı kitaplık/ayar ve aynı ileti boyutunda ayrı koşular arasında ve rank'lar arasında bit düzeyinde
  aynı çıktı (OpenMPI 4.1.6 ve MPICH 4.2.0, tek düğüm, P=2..8) — ancak OSCAR'ın binomial ağacıyla aynı olması GARANTİ DEĞİL (indirgeme ağacı farklı)
  ve sonuç P'ye, ileti boyutuna (algoritma eşikleri), `coll_tuned` kurallarına ve HCOLL/SHARP ağ içi indirgemeye bağlıdır. Bu yüzden
  çözücü varsayılan olarak taşınabilir ağaç yolunu kullanır (`--reduce tree`). Native kipte bit-tekrarlanabilirlik için `OMPI_MCA_coll_hcoll_enable=0` ve sabit
  `coll_tuned` algoritması önerilir (slurm_oscar_mpi.sbatch, bölüm 3).

### Doğrulama
* `python3 tests/par_mpi_calistir.py [--mpirun "srun --mpi=pmix"] [--np 2,4,8]` — MPI = ThreadWorld = TCP özet eşdeğerliği
  (trafik, allreduce, toplu işlemler, büyük ileti, halo, dağıtık Poisson PCG/PBiCGStab/GAMG), 64 MiB ve çok sayıda küçük ileti stresi,
  türetilmiş tür yolu, etiket/hata/FUNNELED, MPI_Allreduce bulgusu, abort/biten rank/stdout, `--decompose 4` + `--comm mpi` dağıtık
  çözüm (seriyle K2, `--np 4` ile BİT aynı summary.json). `--big2g`: gerçek > INT_MAX baytlık ileti (P=2, ~4.5 GB bellek).
