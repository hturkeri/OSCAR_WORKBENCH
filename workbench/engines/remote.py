"""HPC kümesinde SSH ile çalıştırma (paramiko). Qt'siz.

Akış (`run_on_hpc`):
  1. SSH bağlantısı (parola ya da anahtar; sunucu anahtarı ilk bağlantıda kaydedilir, sonra değişirse bağlantı REDDEDİLİR)
  2. kümede hücreye özgü dizin temizlenir, yerel girdiler tek .tar.gz olarak yüklenip açılır
  3. `wb_run.sh` iş betiği yazılır; zamanlayıcı yoksa `setsid nohup` ile arka planda, Slurm'da `sbatch`, PBS'te `qsub`
  4. betiğin çıktısı (`wb_run.log`) SFTP ile artımlı okunup satır satır günlüğe aktarılır; bitiş `wb_exit` dosyasıyla
     anlaşılır (SSH koparsa iş kümede sürer, yeniden bağlanılır). İptal: süreç grubu öldürülür / scancel / qdel
  5. sonuçlar kümede .tar.gz yapılıp indirilir ve yerel dizine açılır

Betik gövdeleri (`body`) bash'tir; motorlar (polyMesher, OSCAR) kendi komutlarını verir.
"""
from __future__ import annotations

import io
import os
import posixpath
import re
import shlex
import tarfile
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from workbench.core import hpc

from .base import RC_CANCELLED, EngineCancelled, EngineError, safe_name

RC_REMOTE_LOST = -2          # iş, çıkış kodu yazmadan bitti (zamanlayıcı iptali, süre aşımı, düğüm hatası)
RUN_SCRIPT = "wb_run.sh"
RUN_LOG = "wb_run.log"
EXIT_FILE = "wb_exit"
SCHED_OUT = "wb_sched.out"


class RemoteError(EngineError):
    """SSH / küme hatası (kullanıcıya gösterilir)."""


def _paramiko():
    try:
        import paramiko  # type: ignore
    except ImportError as exc:
        raise RemoteError("HPC (SSH) çalıştırma için 'paramiko' paketi gerekli: install_windows.bat'ı yeniden "
                          "çalıştırın ya da 'python -m pip install paramiko keyring' komutunu verin.") from exc
    return paramiko


def known_hosts_path() -> Path:
    from workbench.core.settings import default_config_path
    return default_config_path().parent / "known_hosts"


def q(s) -> str:
    return shlex.quote(str(s))


# --------------------------------------------------------------------------------------------- iş betiği
def scheduler_directives(profile: hpc.HpcProfile, scheduler: str, nprocs: int, job_name: str,
                         mpi: bool = True) -> list[str]:
    """Zamanlayıcı başlık satırları. mpi=False: tek süreç, nprocs iş parçacığı (OpenMP)."""
    n = max(1, int(nprocs))
    nodes = max(1, int(profile.nodes or 1))
    name = safe_name(job_name)[:60] or "wb"
    out: list[str] = []
    if scheduler == "slurm":
        out += [f"#SBATCH -J {name}", f"#SBATCH -o {SCHED_OUT}"]
        if mpi:
            out += [f"#SBATCH -N {nodes}", f"#SBATCH -n {n}"]
        else:
            out += ["#SBATCH -N 1", "#SBATCH -n 1", f"#SBATCH -c {n}"]
        if profile.walltime.strip():
            out.append(f"#SBATCH -t {profile.walltime.strip()}")
        if profile.queue.strip():
            out.append(f"#SBATCH -p {profile.queue.strip()}")
        if profile.account.strip():
            out.append(f"#SBATCH -A {profile.account.strip()}")
    elif scheduler == "pbs":
        out += [f"#PBS -N {name}", f"#PBS -o {SCHED_OUT}", "#PBS -j oe"]
        if mpi:
            per = -(-n // nodes)
            out.append(f"#PBS -l select={nodes}:ncpus={per}:mpiprocs={per}")
        else:
            out.append(f"#PBS -l select=1:ncpus={n}")
        if profile.walltime.strip():
            out.append(f"#PBS -l walltime={profile.walltime.strip()}")
        if profile.queue.strip():
            out.append(f"#PBS -q {profile.queue.strip()}")
        if profile.account.strip():
            out.append(f"#PBS -A {profile.account.strip()}")
    if scheduler in ("slurm", "pbs"):
        out += [l.rstrip() for l in (profile.extra_directives or "").splitlines() if l.strip()]
    return out


def job_script(profile: hpc.HpcProfile, scheduler: str, remote_dir: str, body: str, *, nprocs: int,
               job_name: str, mpi: bool = True, omp_threads: int | None = None) -> str:
    """`wb_run.sh`: başlık + cd + (alt kabukta) ortam hazırlığı ve gövde; çıktı wb_run.log'a, çıkış kodu wb_exit'e."""
    lines = ["#!/bin/bash"] + scheduler_directives(profile, scheduler, nprocs, job_name, mpi=mpi)
    lines += [f"cd {q(remote_dir)} || exit 97", f"rm -f {EXIT_FILE}", "("]
    lines += ["  " + l for l in (profile.env_setup or "").splitlines() if l.strip()]
    if omp_threads is not None:
        lines.append(f"  export OMP_NUM_THREADS={int(omp_threads)}" if omp_threads > 0 else "  unset OMP_NUM_THREADS")
    lines += ["  set -o pipefail", f"  echo \"[WB] iş başladı: $(hostname) $(date '+%F %T')\""]
    lines += ["  " + l for l in body.splitlines()]
    lines += [f") > {RUN_LOG} 2>&1", "rc=$?", f"echo $rc > {EXIT_FILE}.tmp && mv -f {EXIT_FILE}.tmp {EXIT_FILE}",
              "exit $rc", ""]
    return "\n".join(lines)


def mpi_launch(profile: hpc.HpcProfile, nprocs: int, cmd: str) -> str:
    """`<mpirun> -np N <cmd>` (srun'da `-n N`)."""
    launcher = (profile.mpirun or "mpirun").strip()
    flag = "-n" if posixpath.basename(launcher.split()[0]) == "srun" else "-np"
    return f"{launcher} {flag} {int(nprocs)} {cmd}"


# --------------------------------------------------------------------------------------------- bağlantı
@dataclass
class Job:
    kind: str           # "direct" | "slurm" | "pbs"
    ident: str          # pid ya da iş numarası
    remote_dir: str


class HpcConnection:
    def __init__(self, profile: hpc.HpcProfile, password: str | None = None, log: Callable[[str], None] | None = None,
                 known_hosts: str | os.PathLike | None = None):
        self.profile = profile
        self.password = password
        self.log = log or (lambda s: None)
        self.known_hosts = Path(known_hosts) if known_hosts else known_hosts_path()
        self.client = None
        self._sftp = None
        self._home: str | None = None

    # -- bağlan
    def connect(self) -> "HpcConnection":
        pk = _paramiko()
        p = self.profile
        errs = p.validate()
        if errs:
            raise RemoteError("HPC profili eksik: " + " ".join(errs))
        cli = pk.SSHClient()
        try:
            cli.load_system_host_keys()
        except (OSError, pk.SSHException):
            pass
        try:
            if self.known_hosts.is_file():
                cli.load_host_keys(str(self.known_hosts))
        except (OSError, pk.SSHException):
            pass
        cli.set_missing_host_key_policy(_TofuPolicy(self.known_hosts, self.log, pk))
        kw = dict(hostname=p.host.strip(), port=int(p.port), username=p.user.strip(), timeout=float(p.connect_timeout),
                  banner_timeout=float(p.connect_timeout), auth_timeout=float(p.connect_timeout))
        if p.auth == "key":
            kw.update(key_filename=os.path.expanduser(p.key_path) if p.key_path.strip() else None,
                      look_for_keys=not p.key_path.strip(), allow_agent=True,
                      passphrase=self.password or None)
        else:
            if not self.password:
                raise RemoteError(f"{p.label()} için parola yok: hücreye sağ tık ▸ Çalıştırma Konumu… penceresinde "
                                  "parolayı girin.")
            kw.update(password=self.password, look_for_keys=False, allow_agent=False)
        try:
            cli.connect(**kw)
        except pk.BadHostKeyException as exc:
            raise RemoteError(f"{p.host} sunucu anahtarı DEĞİŞMİŞ (araya girme saldırısı olabilir). Küme yöneticinize "
                              f"danışın; anahtar gerçekten değiştiyse {self.known_hosts} dosyasından ilgili satırı silin."
                              ) from exc
        except pk.AuthenticationException as exc:
            raise RemoteError(f"{p.label()}: kimlik doğrulama başarısız (kullanıcı adı / parola / anahtar).") from exc
        except (pk.SSHException, OSError, EOFError) as exc:
            raise RemoteError(f"{p.label()} bağlantısı kurulamadı: {exc}") from exc
        tr = cli.get_transport()
        if tr is not None:
            tr.set_keepalive(30)
        self.client = cli
        self._sftp = None
        return self

    def close(self) -> None:
        for o in (self._sftp, self.client):
            try:
                if o is not None:
                    o.close()
            except Exception:  # noqa: BLE001
                pass
        self._sftp = None
        self.client = None

    def __enter__(self):
        return self.connect() if self.client is None else self

    def __exit__(self, *exc):
        self.close()

    def alive(self) -> bool:
        tr = self.client.get_transport() if self.client is not None else None
        return bool(tr and tr.is_active())

    @property
    def sftp(self):
        if self._sftp is None:
            self._sftp = self.client.open_sftp()
        return self._sftp

    # -- komut
    def exec(self, cmd: str, timeout: float = 120.0) -> tuple[int, str, str]:
        """Kısa komut (login kabuğu değil): (çıkış kodu, stdout, stderr)."""
        _stdin, out, err = self.client.exec_command(cmd, timeout=timeout)
        o = out.read().decode("utf-8", "replace")
        e = err.read().decode("utf-8", "replace")
        return out.channel.recv_exit_status(), o, e

    def check(self, cmd: str, what: str, timeout: float = 600.0) -> str:
        rc, o, e = self.exec(cmd, timeout=timeout)
        if rc != 0:
            raise RemoteError(f"{what} başarısız (kod {rc}): {(e or o).strip()[-400:]}")
        return o

    @property
    def home(self) -> str:
        if self._home is None:
            rc, o, _e = self.exec("printf %s \"$HOME\"", timeout=30)
            self._home = o.strip() if rc == 0 and o.strip() else "."
        return self._home

    def abspath(self, p: str) -> str:
        p = (p or "").strip() or "~/mtag_workbench"
        if p == "~" or p.startswith("~/"):
            p = self.home + p[1:]
        elif not p.startswith("/"):
            p = posixpath.join(self.home, p)
        return posixpath.normpath(p)

    def detect_scheduler(self) -> str:
        rc, o, _e = self.exec("bash -lc 'command -v sbatch; command -v qsub' 2>/dev/null", timeout=30)
        names = [posixpath.basename(l.strip()) for l in o.splitlines() if l.strip()]
        if "sbatch" in names:
            return "slurm"
        if "qsub" in names:
            return "pbs"
        return "none"

    def scheduler(self) -> str:
        s = self.profile.scheduler
        if s == "auto":
            s = self.detect_scheduler()
            self.log(f"İş zamanlayıcı: {hpc.SCHEDULER_TEXT.get(s, s)} (otomatik algılandı)")
        return s

    def describe_host(self) -> str:
        """Bağlantı sınaması: işletim sistemi, çekirdek sayısı, zamanlayıcı, mpirun."""
        cmd = ("bash -lc 'uname -srm; echo cpu: $(nproc 2>/dev/null); "
               "for t in sbatch qsub mpirun srun; do printf \"%s: \" $t; command -v $t || echo yok; done' 2>&1")
        _rc, o, _e = self.exec(cmd, timeout=60)
        return o.strip()

    # -- dosyalar
    def prepare_dir(self, remote_dir: str) -> str:
        rd = self.abspath(remote_dir)
        root = self.abspath(self.profile.remote_root)
        if not (rd + "/").startswith(root.rstrip("/") + "/") or rd.rstrip("/") == root.rstrip("/"):
            raise RemoteError(f"Uzak dizin çalışma kökünün dışında: {rd} (kök {root})")
        self.check(f"rm -rf {q(rd)} && mkdir -p {q(rd)}", "Uzak dizin hazırlama", timeout=600)
        return rd

    def write_text(self, remote_path: str, text: str, mode: int = 0o755) -> None:
        with self.sftp.open(remote_path, "w") as f:
            f.write(text.replace("\r\n", "\n").encode("utf-8"))
        try:
            self.sftp.chmod(remote_path, mode)
        except OSError:
            pass

    def exists(self, remote_path: str) -> bool:
        try:
            self.sftp.stat(remote_path)
            return True
        except (OSError, IOError):
            return False

    def read_text(self, remote_path: str) -> str | None:
        try:
            with self.sftp.open(remote_path, "r") as f:
                return f.read().decode("utf-8", "replace")
        except (OSError, IOError):
            return None

    def upload(self, local_root: Path, items: Iterable[str], remote_dir: str, cancel: threading.Event | None = None
               ) -> None:
        local_root = Path(local_root)
        items = [i for i in items if (local_root / i).exists()]
        if not items:
            return
        with tempfile.TemporaryDirectory(prefix="wb_up_") as td:
            arc = Path(td) / "wb_in.tgz"
            with tarfile.open(arc, "w:gz", compresslevel=3) as tf:
                for i in items:
                    tf.add(str(local_root / i), arcname=i.replace("\\", "/"))
            _check_cancel(cancel)
            size = arc.stat().st_size
            self.log(f"Kümeye yükleniyor: {', '.join(items)} ({_mb(size)})")
            self._put(arc, posixpath.join(remote_dir, "wb_in.tgz"), size, cancel)
        self.check(f"cd {q(remote_dir)} && tar xzf wb_in.tgz && rm -f wb_in.tgz", "Kümede arşiv açma")

    def download(self, remote_dir: str, items: Iterable[str], local_root: Path, exclude: Iterable[str] = (),
                 cancel: threading.Event | None = None, required: bool = True) -> list[str]:
        """Uzak dizindeki öğeleri (varsa) indirip local_root'a açar; indirilen öğelerin listesi."""
        items = list(items)
        rc, o, _e = self.exec(f"cd {q(remote_dir)} && for i in {' '.join(q(i) for i in items)}; do "
                              "[ -e \"$i\" ] && echo \"$i\"; done", timeout=60)
        present = [l.strip() for l in o.splitlines() if l.strip()]
        if not present:
            if required:
                raise RemoteError("Kümede indirilecek sonuç yok: " + ", ".join(items))
            return []
        ex = " ".join(f"--exclude={q(e)}" for e in exclude)
        rpath = remote_dir.rstrip("/") + ".wb_out.tgz"      # dizinin DIŞINDA (tar "." kendini okumasın)
        self.check(f"cd {q(remote_dir)} && tar czf {q(rpath)} {ex} {' '.join(q(i) for i in present)}",
                   "Kümede sonuç arşivleme", timeout=3600)
        size = self.sftp.stat(rpath).st_size
        self.log(f"Sonuçlar indiriliyor: {', '.join(present)} ({_mb(size)})")
        local_root = Path(local_root)
        local_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="wb_down_", dir=str(local_root)) as td:
            arc = Path(td) / "wb_out.tgz"
            self._get(rpath, arc, size, cancel)
            with tarfile.open(arc, "r:gz") as tf:
                _safe_extract(tf, local_root)
        self.exec(f"rm -f {q(rpath)}", timeout=60)
        return present

    def _put(self, local: Path, remote: str, size: int, cancel) -> None:
        cb = _Progress(self.log, "yükleme", size, cancel)
        self.sftp.put(str(local), remote, callback=cb)

    def _get(self, remote: str, local: Path, size: int, cancel) -> None:
        cb = _Progress(self.log, "indirme", size, cancel)
        self.sftp.get(remote, str(local), callback=cb)

    # -- iş
    def submit(self, remote_dir: str, scheduler: str) -> Job:
        script = posixpath.join(remote_dir, RUN_SCRIPT)
        if scheduler == "slurm":
            o = self.check(f"cd {q(remote_dir)} && bash -lc {q('sbatch ' + RUN_SCRIPT)}", "sbatch", timeout=120)
            m = re.search(r"(\d+)", o)
            if not m:
                raise RemoteError(f"sbatch iş numarası okunamadı: {o.strip()[:200]}")
            return Job("slurm", m.group(1), remote_dir)
        if scheduler == "pbs":
            o = self.check(f"cd {q(remote_dir)} && bash -lc {q('qsub ' + RUN_SCRIPT)}", "qsub", timeout=120)
            ident = o.strip().splitlines()[-1].strip() if o.strip() else ""
            if not ident:
                raise RemoteError("qsub iş numarası döndürmedi")
            return Job("pbs", ident, remote_dir)
        o = self.check(f"cd {q(remote_dir)} && (setsid nohup bash {q(script)} > /dev/null 2>&1 < /dev/null & echo $!)",
                       "İşi başlatma", timeout=60)
        pid = o.strip().splitlines()[-1].strip() if o.strip() else ""
        if not pid.isdigit():
            raise RemoteError(f"Süreç numarası okunamadı: {o.strip()[:200]}")
        return Job("direct", pid, remote_dir)

    def job_active(self, job: Job) -> bool | None:
        """İş sürüyor mu (kuyrukta ya da çalışıyor)? Bilinmiyorsa None."""
        if job.kind == "direct":
            rc, _o, _e = self.exec(f"kill -0 {int(job.ident)} 2>/dev/null", timeout=30)
            return rc == 0
        if job.kind == "slurm":
            rc, o, _e = self.exec(f"bash -lc {q(f'squeue -h -j {job.ident} -o %T')} 2>/dev/null", timeout=60)
            if rc != 0 and not o.strip():
                return False
            st = o.strip().upper()
            return bool(st) and st not in ("COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "NODE_FAIL", "OUT_OF_MEMORY")
        if job.kind == "pbs":
            rc, o, _e = self.exec(f"bash -lc {q(f'qstat {job.ident}')} 2>/dev/null", timeout=60)
            if rc != 0:
                return False
            return not re.search(r"\s[FC]\s", o)
        return None

    def job_state_text(self, job: Job) -> str:
        if job.kind == "slurm":
            _rc, o, _e = self.exec(f"bash -lc {q(f'squeue -h -j {job.ident} -o %T')} 2>/dev/null", timeout=60)
            return o.strip()
        if job.kind == "pbs":
            _rc, o, _e = self.exec(f"bash -lc {q(f'qstat {job.ident}')} 2>/dev/null | tail -1", timeout=60)
            parts = o.split()
            return parts[-2] if len(parts) >= 2 else ""
        return "RUNNING"

    def kill(self, job: Job) -> None:
        if job.kind == "direct":
            self.exec(f"kill -TERM -- -{int(job.ident)} 2>/dev/null; sleep 2; kill -KILL -- -{int(job.ident)} 2>/dev/null",
                      timeout=60)
        elif job.kind == "slurm":
            self.exec(f"bash -lc {q(f'scancel {job.ident}')}", timeout=60)
        elif job.kind == "pbs":
            self.exec(f"bash -lc {q(f'qdel {job.ident}')}", timeout=60)


class _TofuPolicy:
    """İlk bağlantıda sunucu anahtarını kaydet (parmak izini günlüğe yaz); sonraki bağlantılarda paramiko karşılaştırır
    ve anahtar değişmişse BadHostKeyException verir."""

    def __init__(self, path: Path, log, pk):
        self.path = Path(path)
        self.log = log
        self.pk = pk

    def missing_host_key(self, client, hostname, key):
        client.get_host_keys().add(hostname, key.get_name(), key)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            hk = self.pk.HostKeys()
            if self.path.is_file():
                hk.load(str(self.path))
            hk.add(hostname, key.get_name(), key)
            hk.save(str(self.path))
        except (OSError, IOError, self.pk.SSHException):
            pass
        import base64
        import hashlib
        fp = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
        self.log(f"NOT: {hostname} sunucu anahtarı ilk kez görüldü ve kaydedildi ({key.get_name()} SHA256:{fp}).")


class _Progress:
    def __init__(self, log, what: str, total: int, cancel):
        self.log, self.what, self.total, self.cancel = log, what, max(1, int(total)), cancel
        self.next = 0.25

    def __call__(self, done: int, _total: int) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise EngineCancelled()
        f = done / self.total
        if f >= self.next and f < 1.0:
            self.log(f"  {self.what}: % {int(f * 100)} ({_mb(done)} / {_mb(self.total)})")
            while self.next <= f:
                self.next += 0.25


def _mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{n / 1024:.0f} kB"


def _check_cancel(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise EngineCancelled()


def _safe_extract(tf: tarfile.TarFile, dest: Path) -> None:
    """Arşivi dest altına açar; dışarı çıkan yol, bağlantı ve aygıt dosyalarını reddeder."""
    dest = Path(dest).resolve()
    members = []
    for m in tf.getmembers():
        if not (m.isfile() or m.isdir()):
            continue
        target = (dest / m.name).resolve()
        if target != dest and dest not in target.parents:
            raise RemoteError(f"Güvensiz arşiv öğesi: {m.name}")
        members.append(m)
    try:
        tf.extractall(dest, members=members, filter="data")
    except TypeError:       # Python < 3.12 (filter yok); öğeler yukarıda denetlendi
        tf.extractall(dest, members=members)


# --------------------------------------------------------------------------------------------- izleme
class LogTail:
    """Uzak günlük dosyasını artımlı okur; tamamlanmış satırları verir."""

    def __init__(self, conn: HpcConnection, path: str):
        self.conn, self.path = conn, path
        self.offset = 0
        self.buf = b""

    def poll(self) -> list[str]:
        try:
            with self.conn.sftp.open(self.path, "rb") as f:
                f.seek(self.offset)
                data = f.read()
        except (OSError, IOError):
            return []
        if not data:
            return []
        self.offset += len(data)
        self.buf += data
        *lines, self.buf = self.buf.split(b"\n")
        return [l.rstrip(b"\r").decode("utf-8", "replace") for l in lines]

    def flush(self) -> list[str]:
        out = self.poll()
        if self.buf:
            out.append(self.buf.rstrip(b"\r").decode("utf-8", "replace"))
            self.buf = b""
        return out


def monitor(conn: HpcConnection, job: Job, sink: Callable[[str], None], cancel: threading.Event | None,
            log: Callable[[str], None], poll: float = 2.0, reconnect: Callable[[], HpcConnection] | None = None,
            max_reconnect: int = 20) -> int:
    """İş bitene kadar wb_run.log'u izler; çıkış kodu (iptal: RC_CANCELLED, kayıp: RC_REMOTE_LOST)."""
    rd = job.remote_dir
    tail = LogTail(conn, posixpath.join(rd, RUN_LOG))
    last_state, gone_polls, failures = "", 0, 0
    poll = max(0.2, float(poll))
    while True:
        t_end = time.monotonic() + poll
        while time.monotonic() < t_end:
            if cancel is not None and cancel.is_set():
                log("İptal: kümedeki iş durduruluyor…")
                try:
                    conn.kill(job)
                except Exception as exc:  # noqa: BLE001
                    log(f"UYARI: iş durdurulamadı ({exc}); kümede elle durdurun ({job.kind} {job.ident}).")
                return RC_CANCELLED
            time.sleep(0.1)
        try:
            for line in tail.poll():
                sink(line)
            if conn.exists(posixpath.join(rd, EXIT_FILE)):
                for line in tail.flush():
                    sink(line)
                txt = (conn.read_text(posixpath.join(rd, EXIT_FILE)) or "").strip()
                try:
                    return int(txt)
                except ValueError:
                    return RC_REMOTE_LOST
            active = conn.job_active(job)
            if job.kind != "direct":
                st = conn.job_state_text(job)
                if st and st != last_state:
                    log(f"Küme işi {job.ident}: {st}")
                    last_state = st
            if active is False:
                gone_polls += 1
                if gone_polls >= 3:              # dosya sistemi gecikmesi için iki tur daha bekle
                    for line in tail.flush():
                        sink(line)
                    so = conn.read_text(posixpath.join(rd, SCHED_OUT))
                    if so and so.strip():
                        log("Zamanlayıcı çıktısı (son satırlar):")
                        for line in so.strip().splitlines()[-15:]:
                            log("  " + line)
                    return RC_REMOTE_LOST
            else:
                gone_polls = 0
            failures = 0
        except EngineCancelled:
            raise
        except Exception as exc:  # noqa: BLE001  - SSH koptu: iş kümede sürer, yeniden bağlan
            failures += 1
            if reconnect is None or failures > max_reconnect:
                raise RemoteError(f"Küme bağlantısı koptu: {exc}. İş kümede sürüyor olabilir ({job.kind} {job.ident}, "
                                  f"{rd}).") from exc
            log(f"UYARI: küme bağlantısı koptu ({exc}); yeniden bağlanılıyor ({failures}/{max_reconnect})…")
            time.sleep(min(30.0, 2.0 * failures))
            try:
                conn.close()
                conn = reconnect()
                off, buf = tail.offset, tail.buf
                tail = LogTail(conn, posixpath.join(rd, RUN_LOG))
                tail.offset, tail.buf = off, buf
            except Exception as exc2:  # noqa: BLE001
                log(f"  yeniden bağlanılamadı: {exc2}")


# --------------------------------------------------------------------------------------------- üst düzey
def remote_subdir(ctx, kind: str) -> str:
    """Hücreye özgü uzak alt dizin: <proje>/<tür>_<hücre dizini>."""
    proj = getattr(ctx.project, "path", None) or getattr(ctx.project, "name", None) or "proje"
    pname = safe_name(Path(str(proj)).stem) or "proje"
    parts = [p for p in Path(ctx.workdir).parts[-2:]]
    return f"{pname}/{safe_name(kind)}_{safe_name('_'.join(parts))}"


def connect_for(settings, log) -> tuple[hpc.HpcProfile, Callable[[], HpcConnection]]:
    prof = hpc.load_profile(settings)
    errs = prof.validate()
    if errs:
        raise RemoteError("HPC bağlantısı tanımlı değil: " + " ".join(errs) +
                          " (hücreye sağ tık ▸ Çalıştırma Konumu…)")
    pw = hpc.get_password(prof.host, prof.user)

    def make() -> HpcConnection:
        return HpcConnection(prof, password=pw, log=log).connect()
    return prof, make


def run_on_hpc(ctx, *, kind: str, local_dir: Path, upload: list[str], body: str, download: list[str],
               nprocs: int, sink: Callable[[str], None], mpi: bool = True, omp_threads: int | None = None,
               exclude_download: Iterable[str] = (), download_on_failure: Iterable[str] = ()) -> int:
    """Girdileri yükle, betiği çalıştır, izle, sonuçları indir. Dönüş: işin çıkış kodu."""
    prof, make = connect_for(ctx.settings, ctx.log)
    ctx.log(f"HPC: {prof.label()} bağlanılıyor…")
    conn = make()
    try:
        rd = conn.prepare_dir(posixpath.join(conn.abspath(prof.remote_root), remote_subdir(ctx, kind)))
        ctx.log(f"Kümedeki çalışma dizini: {rd}")
        conn.upload(Path(local_dir), upload, rd, ctx.cancel)
        _check_cancel(ctx.cancel)
        sched = conn.scheduler()
        name = f"wb_{kind}"
        conn.write_text(posixpath.join(rd, RUN_SCRIPT),
                        job_script(prof, sched, rd, body, nprocs=nprocs, job_name=name, mpi=mpi,
                                   omp_threads=omp_threads))
        job = conn.submit(rd, sched)
        ctx.log(f"İş gönderildi: {hpc.SCHEDULER_TEXT.get(sched, sched)}, {job.kind} {job.ident}")
        rc = monitor(conn, job, sink, ctx.cancel, ctx.log, poll=prof.poll_seconds, reconnect=make)
        conn = _live(conn, make)
        if rc == RC_CANCELLED:
            return rc
        if rc == 0:
            conn.download(rd, download, Path(local_dir), exclude=exclude_download, cancel=ctx.cancel)
            if not prof.keep_remote:
                conn.exec(f"rm -rf {q(rd)}", timeout=600)
        else:
            if rc == RC_REMOTE_LOST:
                ctx.log("HATA: küme işi çıkış kodu yazmadan bitti (zamanlayıcı iptali, süre aşımı ya da düğüm hatası).")
            items = list(download_on_failure)
            if items:
                try:
                    conn.download(rd, items, Path(local_dir), cancel=ctx.cancel, required=False)
                except Exception as exc:  # noqa: BLE001
                    ctx.log(f"UYARI: günlükler indirilemedi ({exc})")
        return rc
    finally:
        conn.close()


def _live(conn: HpcConnection, make) -> HpcConnection:
    if conn.alive():
        return conn
    conn.close()
    return make()


def test_connection(profile: hpc.HpcProfile, password: str | None, log=None) -> str:
    """Bağlantı sınaması (arayüz): uzak makine özeti ya da RemoteError."""
    with HpcConnection(profile, password=password, log=log).connect() as c:
        info = c.describe_host()
        root = c.abspath(profile.remote_root)
        c.check(f"mkdir -p {q(root)} && test -w {q(root)}", "Çalışma kökü oluşturma")
        return f"{info}\nçalışma kökü: {root} (yazılabilir)"
