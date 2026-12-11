#!/usr/bin/env bash
# OSCAR Private — MPI kipi, mpirun ile başlatma (İP-8m). Slurm dışı makine kümesi, salloc içinde ya da srun PMI desteği yoksa.
# Kullanım: bash hpc/mpirun_oscar_mpi.sh N [vaka.json]            (vaka yoksa yalnız --comm-check)
# Ortam:    OSCAR (vars. $HOME/oscar/oscar_private_mpi), HOSTFILE (Slurm dışı: "düğüm slots=K" satırları), MPIRUN (vars. mpirun)
set -eu
N="${1:?kullanım: mpirun_oscar_mpi.sh N [vaka.json]}"; CASE="${2:-}"
OSCAR="${OSCAR:-$HOME/oscar/oscar_private_mpi}"
MPIRUN="${MPIRUN:-mpirun}"
ARGS=(-n "$N")
if "$MPIRUN" --version 2>&1 | grep -q "Open MPI"; then
  # OpenMPI: UCX (InfiniBand) + çekirdeğe bağlama; ortam değişkenleri tüm düğümlere -x ile aktarılır
  export OMPI_MCA_pml="${OMPI_MCA_pml:-ucx}" OMPI_MCA_osc="${OMPI_MCA_osc:-ucx}" OMPI_MCA_btl="${OMPI_MCA_btl:-^openib}"
  ARGS+=(--bind-to core --map-by core -x OMPI_MCA_pml -x OMPI_MCA_osc -x OMPI_MCA_btl)
  [ -n "${UCX_NET_DEVICES:-}" ] && ARGS+=(-x UCX_NET_DEVICES)
  [ -n "${OSCAR_MPI_RECV_TIMEOUT:-}" ] && ARGS+=(-x OSCAR_MPI_RECV_TIMEOUT)
  [ -n "${HOSTFILE:-}" ] && ARGS+=(--hostfile "$HOSTFILE")
else
  # MPICH/Intel MPI (hydra): -f hostfile, ortam -genvall ile
  [ -n "${HOSTFILE:-}" ] && ARGS+=(-f "$HOSTFILE")
  ARGS+=(-genvall)
fi
"$MPIRUN" "${ARGS[@]}" "$OSCAR" --comm mpi --comm-check
[ -z "$CASE" ] || "$MPIRUN" "${ARGS[@]}" "$OSCAR" "$CASE" --comm mpi
