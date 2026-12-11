#!/bin/bash
# OSCAR Private — Slurm iş betiği, MPI kipi (İP-8m). Gönderim:  sbatch hpc/slurm_oscar_mpi.sbatch /yol/vaka.json
# İkili MPI ile derlenmiş olmalı: (kümede, MPI modülü yüklüyken)  bash derle_mpi.sh $HOME/oscar/oscar_private_mpi
# Rank/size/taşıma MPI'dan gelir (sır dosyası / port GEREKMEZ). OpenMPI + InfiniBand: UCX (aşağıda).
# NOT: çözücü henüz SERİdir — rank 0 vakayı çözer, diğer rank'lar bekler (MPI kipinde boşta rank'lar uyuyarak bekler, CPU yakmaz).
#      Dağıtık çözücü gelene dek --ntasks büyütmek hız kazandırmaz; betik MPI yolunu doğrulamak ve hedef ölçeğe hazır olmak içindir.
# Hedef ölçek (dağıtık çözücüyle): 80–100 M polihedral hücre, 400–500 çekirdek, ≥128 GB düğümler. Örnek: 8 düğüm x 60 rank = 480.
#SBATCH --job-name=oscar-mpi
#SBATCH --nodes=8
#SBATCH --ntasks-per-node=60          # düğümdeki fiziksel çekirdek sayısına göre ayarlayın (SMT/hiper iş parçacığı sayılmaz)
#SBATCH --cpus-per-task=1
#SBATCH --exclusive
#SBATCH --mem=0                       # düğümün tüm belleği (≥128 GB)
#SBATCH --time=04:00:00
#SBATCH --output=oscar_mpi_%j.out
set -eu

OSCAR="${OSCAR:-$HOME/oscar/oscar_private_mpi}"      # derle_mpi.sh çıktısı
CASE="${1:?kullanım: sbatch slurm_oscar_mpi.sbatch vaka.json}"

# --- 1) Modüller: ikiliyi DERLEDİĞİNİZ MPI ile aynı olmalı (kümeye göre adlar değişir) ---
# module purge
# module load gcc/12 openmpi/4.1.6        # örn. ya da: module load mpi/openmpi-x86_64 / openmpi/5.0.3-ucx
# module list

# --- 2) OpenMPI + InfiniBand: UCX taşıması ---
export OMPI_MCA_pml=ucx                  # noktadan noktaya: UCX (IB verbs/RC/DC + paylaşımlı bellek)
export OMPI_MCA_osc=ucx
export OMPI_MCA_btl='^openib'           # OpenMPI 4.x: eski openib BTL'yi kapat (uyarı/çakışma olmasın); 5.x'te gereksiz
# export UCX_NET_DEVICES=mlx5_0:1        # birden çok HCA varsa: ucx_info -d | grep Device
# export UCX_TLS=rc,sm,self              # 500 rank'a dek rc uygundur; daha büyük işlerde dc (dc_x) bellek açısından ölçeklenir
# Tanı: ompi_info | grep -i ucx ; ucx_info -v ; UCX_LOG_LEVEL=info ile ilk koşu

# --- 3) MPI_Allreduce tekrarlanabilirliği (yalnız ileride "native" toplu işlem kipi için; çözücü şimdilik kullanmaz) ---
# HCOLL/SHARP ağ içi indirgeme sırayı değiştirebilir. Bit-tekrarlanabilir native kip gerekirse:
# export OMPI_MCA_coll_hcoll_enable=0
# export OMPI_MCA_coll_tuned_use_dynamic_rules=1 OMPI_MCA_coll_tuned_allreduce_algorithm=4   # sabit algoritma (ring)

# --- 4) Başlatıcı: srun --mpi=pmix (yoksa pmi2). OSCAR_SRUN_MPI ile zorlanabilir. ---
SRUN_MPI="${OSCAR_SRUN_MPI:-}"
if [ -z "$SRUN_MPI" ]; then
  if srun --mpi=list 2>&1 | grep -q pmix; then SRUN_MPI=pmix; else SRUN_MPI=pmi2; fi
fi
echo "srun --mpi=$SRUN_MPI, $SLURM_NTASKS rank, düğümler: $SLURM_JOB_NODELIST"
SRUN=(srun --mpi="$SRUN_MPI" --kill-on-bad-exit=1 --cpu-bind=cores)
# --kill-on-bad-exit=1: bir rank sıfırdan farklı kodla biterse Slurm tüm adımı sonlandırır. MPI'da "normal biten rank'tan
# recv -> Error" anlambilimi YOKTUR; isteğe bağlı güvenlik ağı (saniye; 0 = kapalı):
# export OSCAR_MPI_RECV_TIMEOUT=600

# 5) Önce iletişim denetimi: allreduce bit düzeyinde binomial ağaç referansıyla aynı (İP-8k1), broadcast, 1 MiB halka, RTT, MPI_Allreduce bulgusu
"${SRUN[@]}" "$OSCAR" --comm mpi --comm-check

# 6) Vaka (seri çözücü rank 0'da). Yalnız rank 0 stdout'a yazar (tanı için OSCAR_MPI_ALL_STDOUT=1)
"${SRUN[@]}" "$OSCAR" "$CASE" --comm mpi

# mpirun alternatifi (srun'un PMIx/PMI2 desteği yoksa; OpenMPI Slurm tahsisini kendisi tanır):
#   mpirun --bind-to core --map-by core -x OMPI_MCA_pml -x UCX_NET_DEVICES "$OSCAR" "$CASE" --comm mpi
