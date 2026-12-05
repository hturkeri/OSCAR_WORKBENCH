# OSCAR Private — HPC küme başlatma (İP-8c2)

`oscar_private --comm tcp` ile her rank (ayrı süreç, ayrı düğüm olabilir) TCP ile tam bağlantılı bir iletişim ağına katılır.
Yalnız std + soketler; MPI kütüphanesi **kullanılmaz** (MPI sonradan `comm.hpp` arayüzüyle eklenebilir, bkz. en altta).

> **Önemli:** çözücü henüz **seri**dir. Küme kipinde rank 0 vakayı çözer, diğer rank'lar bitişi bekler. Bu yol
> iletişimi, kimlik doğrulamayı ve hata yayılımını dağıtık çözücüye hazırlar; `--ntasks` artırmak şimdilik hız kazandırmaz.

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
* `--comm-check`: tüm rank'ların bağlandığını, `allreduce`'un rank sıralı seri toplamla **bit düzeyinde** aynı olduğunu, broadcast ve 1 MiB halka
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

## Gelecekte MPI
`Comm` arayüzü (`comm.hpp`) yalnız `rank/size/send/recv/abort` ister; bir `MpiComm` (derleme zamanı `OSCAR_WITH_MPI`, varsayılan KAPALI) bu beş işlevi
`MPI_Isend/MPI_Recv` üzerine yazarak eklenebilir — toplu işlemler `Comm` içinde send/recv üzerine yazılı olduğundan değişmez. Bu iş paketinde eklenmedi.
