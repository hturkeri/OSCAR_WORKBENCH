"""Live watching of detached backend runs (pmgui.detjob) in the polyMesher GUI.

The surface / volume runs of the GUI are started as detached detjob 'chain' jobs: the backend keeps running when the
GUI is closed and the GUI attaches to it again when it is reopened (or when a job is started by MiHAD / the MCP
server in a watched folder). This module holds the Qt glue without vtk so that it can be tested on its own:

- DetachedProc: stands in for the QProcess of MainWindow.run_backend (same signals and methods), fed from the job log;
- find_job / stage_in_use: the job of a work folder (DETJOB_WATCH first) and whether it still owns the stage folder;
- build_steps: detjob steps of one backend run;
- JobScanner: periodic look-up of jobs started later (jobFound(job, own)).
"""
import os
import time

from PyQt5 import QtCore

from pmgui import detjob

GUI_APP = "polymesher_gui"
LOG_NAME = "polyMesher_gui.log"  # tool log of the GUI's own detached runs (in the work folder)
WATCH_ENV = "DETJOB_WATCH"
OWNER_TEXT = {"mihad": "MiHAD işi", "polymesher_mcp": "MCP işi", "workbench_mcp": "MCP işi",
              GUI_APP: "polyMesher arayüzü işi"}


def _norm(p):
    return os.path.normcase(os.path.realpath(p)) if p else ""  # detjob stores the resolved anchor


def owner_app(job):
    o = getattr(job, "owner", None) or {}
    return o.get("app", "") if isinstance(o, dict) else ""


def is_own(job, workdir):
    """A job of this GUI: started by a polyMesher GUI for this work folder (its result is collected here)."""
    return owner_app(job) == GUI_APP and bool(workdir) and _norm(getattr(job, "anchor", "")) == _norm(workdir)


def owner_text(job):
    return OWNER_TEXT.get(owner_app(job), "dış iş")


def _wanted(job, workdir):
    """(job, own) when the GUI should attach to job, else None: running jobs of any owner; finished jobs only when
    they are this GUI's own and not collected yet."""
    if job is None:
        return None
    own = is_own(job, workdir)
    if job.active():
        return job, own
    if own and not job.collected:
        return job, own
    return None


def find_job(workdir, project_path=None):
    """(JobInfo, own) of the job the GUI should show for workdir, or (None, False). The job named by DETJOB_WATCH comes
    first (a watch window opened by MiHAD / MCP: also a finished job is returned once, for display); then the work
    folder and the project file's folder."""
    env = os.environ.get(WATCH_ENV, "").strip()
    env_job = None
    if env:
        try:
            env_job = detjob.get(env)
        except Exception:  # noqa: BLE001  (vanished / unreadable job folder: fall back to the folders)
            env_job = None
        if env_job is not None and env_job.active():
            return env_job, is_own(env_job, workdir)
    # a finished DETJOB_WATCH job must not hide the next run: MiHAD starts every run in a new job folder of the same
    # work folder (the job's anchor), so the folders are searched first and the finished job is shown only otherwise
    dirs = []
    anchor = getattr(env_job, "anchor", "") if env_job is not None else ""
    for d in (workdir, os.path.dirname(project_path) if project_path else "", anchor):
        if d and os.path.isdir(d) and _norm(d) not in [_norm(x) for x in dirs]:
            dirs.append(d)
    fallback = (env_job, is_own(env_job, workdir)) if env_job is not None else (None, False)
    if not dirs:
        return fallback
    try:
        job = detjob.find_active(*dirs, include_uncollected=True)
    except Exception:  # noqa: BLE001
        return fallback
    hit = _wanted(job, workdir)
    if hit is None and job is not None and not job.active():
        # the newest record is finished: a running job can still be in one of the other folders
        for d in dirs:
            try:
                hit = _wanted(detjob.find_active(d), workdir)
            except Exception:  # noqa: BLE001
                hit = None
            if hit:
                break
    return hit if hit else fallback


def stage_in_use(workdir):
    """True while an own job of workdir is running or its result is not collected yet: its outputs are in the stage
    folder, which must then not be cleaned (e.g. by the geometry import of a reopened project)."""
    if not workdir or not os.path.isdir(workdir):
        return False
    try:
        job = detjob.find_active(workdir, include_uncollected=True)
    except Exception:  # noqa: BLE001
        return False
    return bool(job is not None and is_own(job, workdir) and (job.active() or not job.collected))


def build_steps(backend, args, workdir, log_path, env=None):
    """detjob steps of one backend run: the backend with its arguments in workdir, output into log_path. env: the
    environment the backend should see (default: the GUI's own, inherited by the runner)."""
    env_set, env_unset = detjob.env_delta(env) if env is not None else ({}, [])
    return [detjob.Step(name=os.path.basename(backend) or "polyMesher", argv=[backend] + [str(a) for a in args],
                        cwd=workdir, log=log_path, role="main", log_mode="w", env_set=env_set, env_unset=env_unset)]


def exit_code(info):
    """QProcess-like exit code of a finished job."""
    rc = getattr(info, "rc", None)
    if isinstance(rc, int):
        return rc
    return 0 if getattr(info, "state", "") == "done" else -1


class DetachedProc(QtCore.QObject):
    """QProcess replacement for a detached job: the output comes from the job log (detjob.JobFollower polled by a
    timer), finished(code, JobInfo) is emitted once when the job has ended. kill() asks the job to stop (forced);
    detach() only stops watching - the job goes on."""
    readyReadStandardOutput = QtCore.pyqtSignal()
    finished = QtCore.pyqtSignal(int, object)
    stateChanged = QtCore.pyqtSignal(str)
    watchChanged = QtCore.pyqtSignal(dict)

    def __init__(self, job, parent=None, from_start=True, interval=200):
        super().__init__(parent)
        self.job = self.info = job
        self.job_state = getattr(job, "state", "")
        self.watch = dict(getattr(job, "watch", None) or {})
        self.step = None
        self.detached = False
        self.done = False
        self._buf = []
        self._follower = detjob.JobFollower(job.job_dir, from_start=from_start)
        self._timer = QtCore.QTimer(self, interval=interval)
        self._timer.timeout.connect(self.poll)
        self._timer.start()

    def poll(self):
        """Read new log lines and state changes; returns True when the job has finished."""
        if self.done or self.detached:
            return self.done
        try:
            events = self._follower.poll()
        except Exception:  # noqa: BLE001  (a record being replaced: next time)
            return False
        new, fin = False, None
        for ev in events:
            kind = ev[0]
            if kind == "line":
                self._buf.append(str(ev[2]).rstrip("\r\n"))
                new = True
            elif kind == "step":
                self.step = tuple(ev[1:])
            elif kind == "watch":
                self.watch.update(ev[1] or {})
                self.watchChanged.emit(dict(self.watch))
            elif kind == "state":
                self.job_state = ev[1]
                self.stateChanged.emit(ev[1])
            elif kind == "finished":
                fin = ev[1]
        if new:
            self.readyReadStandardOutput.emit()
        if fin is not None:
            self.done = True
            self._timer.stop()
            self.info = fin
            self.job_state = getattr(fin, "state", self.job_state)
            self.finished.emit(exit_code(fin), fin)
        return self.done

    # --- the QProcess methods MainWindow uses
    def readAllStandardOutput(self):
        lines, self._buf = self._buf, []
        return ("\n".join(lines) + "\n").encode("utf-8") if lines else b""

    def kill(self):
        """Forced stop of the job (process tree); finished() follows when the runner has written its exit record."""
        self.info = detjob.cancel(self.job, force=True, by=GUI_APP)

    def terminate(self):
        self.info = detjob.cancel(self.job, force=False, by=GUI_APP)

    def detach(self):
        """Stop watching; the job keeps running (no cancel request)."""
        self.detached = True
        self._timer.stop()

    def waitForFinished(self, msecs=30000):
        t0 = time.monotonic()
        while not self.poll():
            if self.detached or (msecs >= 0 and (time.monotonic() - t0) * 1000.0 >= msecs):
                return False
            time.sleep(0.05)
        return True

    def state(self):
        return QtCore.QProcess.NotRunning if (self.done or self.detached) else QtCore.QProcess.Running

    def processId(self):
        return int(getattr(self.info, "child_pid", 0) or getattr(self.info, "runner_pid", 0) or 0)


class JobScanner(QtCore.QObject):
    """Looks for a job to attach to every interval ms while the host is free: jobFound(JobInfo, own) once per job.
    locate() -> (workdir, project_path); is_free() -> bool (no backend run in the window)."""
    jobFound = QtCore.pyqtSignal(object, bool)

    def __init__(self, locate, is_free=None, parent=None, interval=1500):
        super().__init__(parent)
        self._locate, self._is_free = locate, is_free
        self._seen = set()
        self._timer = QtCore.QTimer(self, interval=interval)
        self._timer.timeout.connect(self.scan)

    def start(self):
        self._timer.start()

    def stop(self):
        self._timer.stop()

    def mark_seen(self, job_id):
        if job_id:
            self._seen.add(job_id)

    def seen(self, job_id):
        return job_id in self._seen

    def scan(self):
        """One look-up; returns the (job, own) reported, or None."""
        if self._is_free is not None and not self._is_free():
            return None
        try:
            wd, pp = self._locate()
            job, own = find_job(wd, pp)
        except Exception:  # noqa: BLE001
            return None
        if job is None or job.job_id in self._seen:
            return None
        self._seen.add(job.job_id)
        self.jobFound.emit(job, own)
        return job, own
