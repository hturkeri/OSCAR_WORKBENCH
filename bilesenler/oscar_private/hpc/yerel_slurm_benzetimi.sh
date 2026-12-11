#!/usr/bin/env bash
# Slurm olmadan, tek makinede 4 rank'lık küme yolunu sınar (Slurm ortam değişkenleri benzetilir).
# Kullanım: bash hpc/yerel_slurm_benzetimi.sh /yol/oscar_private [vaka.json]
set -eu
OSCAR="${1:?kullanım: yerel_slurm_benzetimi.sh oscar_private [vaka.json]}"; CASE="${2:-}"
N=4; W="$(mktemp -d)"; S="$W/sir"; PORT=$((24000 + $$ % 3000))
"$OSCAR" --make-secret "$S" >/dev/null
pids=()
for r in $(seq 0 $((N-1))); do
  SLURM_PROCID=$r SLURM_NTASKS=$N SLURM_JOB_NODELIST=localhost SLURM_JOB_ID=1 \
    "$OSCAR" ${CASE:+"$CASE"} --comm tcp --comm-check --secret-file "$S" --port "$PORT" & pids+=($!)
done
rc=0; for p in "${pids[@]}"; do wait "$p" || rc=$?; done
rm -rf "$W"; exit $rc
