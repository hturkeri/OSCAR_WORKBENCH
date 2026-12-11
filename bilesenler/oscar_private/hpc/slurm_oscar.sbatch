#!/bin/bash
# OSCAR Private — Slurm iş betiği (İP-8c2). Gönderim:  sbatch hpc/slurm_oscar.sbatch /yol/vaka.json
# Her rank'ı srun başlatır; rank/size/düğüm listesi Slurm ortamından (SLURM_PROCID, SLURM_NTASKS, SLURM_STEP_NODELIST) okunur.
# NOT: çözücü henüz SERİdir — rank 0 vakayı çözer, diğer rank'lar bekler. Dağıtık çözücü gelene dek --ntasks büyütmek hız kazandırmaz;
# betik iletişim/küme yolunu doğrulamak ve dağıtık çözücüye hazır olmak içindir.
#SBATCH --job-name=oscar
#SBATCH --nodes=2
#SBATCH --ntasks-per-node=4
#SBATCH --cpus-per-task=1
#SBATCH --time=01:00:00
#SBATCH --output=oscar_%j.out
set -eu

OSCAR="${OSCAR:-$HOME/oscar/oscar_private}"          # Linux ikilisi (bash derle.sh ile)
CASE="${1:?kullanım: sbatch slurm_oscar.sbatch vaka.json}"
export OSCAR_SECRET_FILE="${OSCAR_SECRET_FILE:-$HOME/.oscar_secret}"
# Sır dosyası bir kez, İŞ GÖNDERMEDEN ÖNCE üretilmeli (paylaşılan ev dizini; izin 0600):
#   $OSCAR --make-secret $HOME/.oscar_secret
[ -r "$OSCAR_SECRET_FILE" ] || { echo "HATA: sır dosyası yok: $OSCAR_SECRET_FILE  ($OSCAR --make-secret ...)" >&2; exit 2; }

# İsteğe bağlı: master portu (varsayılan 20000 + SLURM_JOB_ID % 20000). Güvenlik duvarı kısıtlıysa sabitleyin.
# export OSCAR_PORT=24000

# 1) Önce iletişim denetimi: tüm rank'lar bağlanır, allreduce/broadcast/halka/gecikme sınanır
srun --kill-on-bad-exit=1 "$OSCAR" --comm tcp --comm-check

# 2) Vaka (seri çözücü rank 0'da). --kill-on-bad-exit: bir rank ölürse Slurm tüm adımı sonlandırır
srun --kill-on-bad-exit=1 "$OSCAR" "$CASE" --comm tcp
