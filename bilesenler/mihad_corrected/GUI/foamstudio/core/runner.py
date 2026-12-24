"""Asynchronous execution of OpenFOAM applications.

Two modes share the same signals: a QProcess queue (short jobs, the default)
and detached jobs (``submit_detached`` / ``attach``) run by the detjob runner,
which keep running when FoamStudio is closed and can be watched again later.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal, QTimer

from .echofilter import EchoFilter
from .foamenv import FoamInstallation, to_native_path


@dataclass
class FoamJob:
    app: str
    args: list[str] = field(default_factory=list)
    log_name: str | None = None          # e.g. "log.simpleFoam"
    title: str = ""
    on_done: Callable[[int], None] | None = None
    add_case_arg: bool = True
    allow_fail: bool = False
    program: str | None = None           # external program (e.g. Python for the FGM engine)
    env: dict | None = None              # extra environment for an external program
    cwd: str | None = None
    inherit_environment: bool = True   # MPI gets the complete, cleaned OpenFOAM environment


class FoamRunner(QObject):
    line = Signal(str)                 # every output line
    job_started = Signal(str)          # application name
    job_finished = Signal(str, int)    # application name, exit code
    queue_finished = Signal(bool)      # True when all jobs succeeded
    busy_changed = Signal(bool)
    # detached jobs only
    note = Signal(str)                 # event log line of an external (engine) job
    watch_changed = Signal(dict)       # runner/engine "watch" record (phase, log, solver, ...)
    state_changed = Signal(str)        # detjob state (running, stopping, ...)
    replay_finished = Signal()         # backlog of an attached job has been read

    STOP_FILE = "foamstudio.stop"      # = casewriter.STOP_FILE (abort function object)
    POLL_MS = 200
    # Graceful stop of an own solver step: after this the runner kills the process tree. Generous on purpose:
    # the QProcess mode waited without limit (a large case may need minutes to write); a second Interrupt kills.
    STOP_GRACE_S = 1800.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.inst: FoamInstallation | None = None
        self.case: Path | None = None
        self.proc: QProcess | None = None
        self.queue: list[FoamJob] = []
        self.current: FoamJob | None = None
        self._buf = ""
        self._log = None
        self._ok = True
        self.start_time = 0.0
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(500)
        self._flush_timer.timeout.connect(self._flush_log)
        # detached mode
        self.det_job = None                 # detjob.JobInfo while attached
        self.det_own = False
        self.last_detached = None           # JobInfo of the last finished attached job
        self.watch: dict = {}
        self._det_jobs: list[FoamJob] | None = None
        self._det_argv: list[list[str]] = []
        self._det_step = -1
        self._det_failed = False
        self._det_collect_by: str | None = None
        self._pump = None
        self._tool_follower = None          # solver log of an external engine job
        self._tool_log: str | None = None
        self._echo = EchoFilter()           # engine log: drops its copy of the solver output
        self._replaying = False
        self._in_poll = False
        self._step_handlers: dict[str, Callable[[int], None]] = {}
        self._det_timer = QTimer(self)
        self._det_timer.setInterval(self.POLL_MS)
        self._det_timer.timeout.connect(self._det_poll)

    # ------------------------------------------------------------------ #
    def configure(self, inst: FoamInstallation | None, case: Path | None):
        self.inst = inst
        self.case = Path(case) if case else None

    @property
    def busy(self) -> bool:
        return self.proc is not None or self.det_job is not None

    @property
    def detached(self) -> bool:
        """True while a detached job is attached (own or external)."""
        return self.det_job is not None

    @property
    def replaying(self) -> bool:
        """True while the backlog of an attached job is being read."""
        return self.det_job is not None and self._replaying

    def submit(self, jobs: list[FoamJob] | FoamJob):
        if isinstance(jobs, FoamJob):
            jobs = [jobs]
        self.queue.extend(jobs)
        if not self.busy:
            self._ok = True
            self.busy_changed.emit(True)
            self._next()

    def clear_queue(self):
        self.queue.clear()

    # ------------------------------------------------------------------ #
    def _next(self):
        if not self.queue:
            self.busy_changed.emit(False)
            self.queue_finished.emit(self._ok)
            return
        job = self.queue.pop(0)
        if self.inst is None and not job.program:
            self.line.emit("Error: no OpenFOAM installation configured (File > Preferences).")
            self._ok = False
            self.queue.clear()
            self.busy_changed.emit(False)
            self.queue_finished.emit(False)
            return
        if job.program:
            self._start_external(job)
            return
        if not self.inst.has_app(job.app):
            self.line.emit(f"Error: application '{job.app}' not found in {self.inst.bin_dir}")
            self._ok = False
            self.queue.clear()
            self.busy_changed.emit(False)
            self.queue_finished.emit(False)
            return
        args = list(job.args)
        if job.add_case_arg and self.case is not None:
            args = args + ["-case", to_native_path(self.case)]
        program, pargs = self.inst.command(job.app, args)

        proc = QProcess(self)
        env = QProcessEnvironment()
        for k, v in {**self.inst.environment(), **(job.env or {})}.items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        if self.case is not None and self.case.is_dir():
            proc.setWorkingDirectory(str(self.case))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._finished)
        proc.errorOccurred.connect(self._error)
        self.proc = proc
        self.current = job
        self._buf = ""
        if job.log_name and self.case is not None:
            try:
                self._log = open(self.case / job.log_name, "w", encoding="utf-8", newline="\n")
            except OSError:
                self._log = None
        self.start_time = time.time()
        self.job_started.emit(job.app)
        cmd_txt = " ".join([job.app] + [a if " " not in a else f'"{a}"' for a in args])
        self.line.emit(f"> {cmd_txt}")
        proc.start(program, pargs)
        self._flush_timer.start()

    def _start_external(self, job: FoamJob):
        """Start a non-OpenFOAM program (FGM table generator) with live output."""
        import os
        proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment() if job.inherit_environment else QProcessEnvironment()
        for k, v in (job.env or {}).items():
            env.insert(k, v)
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")
        proc.setProcessEnvironment(env)
        wd = job.cwd or (str(self.case) if self.case is not None and self.case.is_dir() else None)
        if wd:
            proc.setWorkingDirectory(wd)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._finished)
        proc.errorOccurred.connect(self._error)
        self.proc = proc
        self.current = job
        self._buf = ""
        self._log = None
        if job.log_name:
            target = Path(job.log_name)
            if not target.is_absolute() and self.case is not None:
                target = self.case / target
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                self._log = open(target, "w", encoding="utf-8", newline="\n")
            except OSError:
                self._log = None
        self.start_time = time.time()
        self.job_started.emit(job.app)
        shown = [os.path.basename(job.program)] + [a if " " not in a else f'"{a}"'
                                                    for a in job.args]
        self.line.emit("> " + " ".join(shown))
        proc.start(job.program, list(job.args))
        self._flush_timer.start()

    def _read(self):
        if self.proc is None:
            return
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        if not data:
            return
        if self._log:
            self._log.write(data.replace("\r\n", "\n"))
        self._buf += data
        *lines, self._buf = self._buf.split("\n")
        for ln in lines:
            self.line.emit(ln.rstrip("\r"))

    def _flush_log(self):
        if self._log:
            try:
                self._log.flush()
            except (OSError, ValueError):
                pass

    def _error(self, err):
        if err == QProcess.FailedToStart and self.current is not None:
            if self.current.program:
                self.line.emit(f"Error: failed to start {self.current.program}. Check the FGM "
                               "Python interpreter in File > Preferences.")
            else:
                self.line.emit(f"Error: failed to start {self.current.app}. Check the OpenFOAM "
                               "folder and that the DLLs are next to the executables.")
            # 'finished' is not emitted when the process never started
            QTimer.singleShot(0, lambda: self._finished(-2, QProcess.CrashExit)
                              if self.proc is not None and
                              self.proc.state() == QProcess.NotRunning else None)

    def _finished(self, code: int, status):
        self._read()
        if self._buf:
            self.line.emit(self._buf.rstrip("\r"))
            self._buf = ""
        self._flush_timer.stop()
        if self._log:
            self._log.close()
            self._log = None
        job = self.current
        if status == QProcess.CrashExit and code == 0:
            code = -1
        self.proc.deleteLater()
        self.proc = None
        self.current = None
        if job is not None:
            self.job_finished.emit(job.app, code)
            if job.on_done:
                try:
                    job.on_done(code)
                except Exception as exc:  # noqa: BLE001 - report but keep running
                    self.line.emit(f"Internal error in completion handler: {exc}")
            if code != 0 and not job.allow_fail:
                self._ok = False
                self.queue.clear()
        self._next()

    # ------------------------------------------------------------------ #
    def kill(self):
        self.queue.clear()
        if self.proc is not None:
            self.proc.kill()
        elif self.det_job is not None:
            from . import detjob
            try:
                detjob.cancel(self.det_job, force=True, by="foamstudio")
            except Exception as exc:  # noqa: BLE001
                self.line.emit(f"Error: could not stop the job: {exc}")

    def request_stop(self) -> bool:
        """Graceful stop of a detached job (foamstudio.stop, then the process tree)."""
        if self.det_job is None:
            return False
        from . import detjob
        try:
            detjob.cancel(self.det_job, force=False, by="foamstudio")
        except Exception as exc:  # noqa: BLE001
            self.line.emit(f"Error: could not stop the job: {exc}")
            return False
        return True

    def elapsed(self) -> float:
        return time.time() - self.start_time if self.busy else 0.0

    # ================================================================== #
    # Detached jobs (detjob)
    # ================================================================== #
    def set_step_handler(self, role_or_app: str, fn: Callable[[int], None] | None):
        """Completion handler of a step of an attached job (by application name or role)."""
        if fn is None:
            self._step_handlers.pop(role_or_app, None)
        else:
            self._step_handlers[role_or_app] = fn

    def _job_step(self, job: FoamJob, detjob, role: str, solver: str | None):
        """FoamJob -> detjob.Step with the program/arguments the QProcess mode would use."""
        case = self.case
        if job.program:
            env = dict(os.environ) if job.inherit_environment else {}
            env.update(job.env or {})
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"
            argv = [job.program, *job.args]
            cwd = job.cwd or (str(case) if case is not None and case.is_dir() else None)
            shown = [os.path.basename(job.program)] + [a if " " not in a else f'"{a}"' for a in job.args]
        else:
            args = list(job.args)
            if job.add_case_arg and case is not None:
                args = args + ["-case", to_native_path(case)]
            program, pargs = self.inst.command(job.app, args)
            env = self.inst.environment()
            env.update(job.env or {})               # e.g. debug mode (core/debugmode.env_for)
            argv = [program, *pargs]
            cwd = job.cwd or (str(case) if case is not None and case.is_dir() else None)
            shown = [job.app] + [a if " " not in a else f'"{a}"' for a in args]
        env_set, env_unset = detjob.env_delta(env)
        log = None
        if job.log_name:
            target = Path(job.log_name)
            if not target.is_absolute() and case is not None:
                target = case / target
            log = str(target)
        is_solver = role == "main"
        return detjob.Step(
            name=job.app, argv=[str(a) for a in argv], cwd=cwd or str(case), log=log, role=role,
            log_mode="w", env_set=env_set, env_unset=list(env_unset),
            allow_fail=job.allow_fail,
            stop_file=str(case / self.STOP_FILE) if is_solver and case is not None else None,
            grace_s=self.STOP_GRACE_S if is_solver else 0.0), shown

    def submit_detached(self, jobs: list[FoamJob] | FoamJob, meta: dict | None = None,
                        title: str | None = None):
        """Run *jobs* as one detached chain anchored at the case folder.

        The solver step (``meta["solver"]``, else the last job) is the main step
        with ``foamstudio.stop`` as its graceful stop file; earlier steps are
        ``pre``, later ones ``post``. Returns the ``detjob.JobInfo`` or ``None``
        when the jobs could not be started (reported on ``line``). Raises
        ``detjob.JobBusy`` when the case already has an active job.
        """
        from . import detjob
        if isinstance(jobs, FoamJob):
            jobs = [jobs]
        jobs = list(jobs)
        if self.busy:
            raise RuntimeError("runner is busy")
        if self.case is None:
            raise ValueError("no case configured")
        meta = dict(meta or {})
        problem = None
        for job in jobs:
            if job.program:
                continue
            if self.inst is None:
                problem = "Error: no OpenFOAM installation configured (File > Preferences)."
            elif not self.inst.has_app(job.app):
                problem = f"Error: application '{job.app}' not found in {self.inst.bin_dir}"
            if problem:
                break
        if problem or not jobs:
            self.busy_changed.emit(True)
            if problem:
                self.line.emit(problem)
            self.busy_changed.emit(False)
            self.queue_finished.emit(False)
            return None
        solver = meta.get("solver")
        main = next((i for i, j in enumerate(jobs) if solver and j.app == solver), len(jobs) - 1)
        steps, shown = [], []
        for i, job in enumerate(jobs):
            role = "main" if i == main else ("pre" if i < main else "post")
            st, sh = self._job_step(job, detjob, role, solver)
            steps.append(st)
            shown.append(sh)
        meta.setdefault("steps", [j.app for j in jobs])
        info = detjob.start_chain(
            str(self.case), steps, tool="openfoam",
            title=title or f"{jobs[main].app} - {self.case.name}",
            owner={"app": "foamstudio", "pid": os.getpid()}, meta=meta)
        self.attach(info, from_start=True, jobs=jobs, collect_by="foamstudio", replay=False)
        self._det_argv = shown
        return info

    def attach(self, job, from_start: bool = True, *, jobs: list[FoamJob] | None = None,
               collect_by: str | None = None, replay: bool | None = None):
        """Follow a detached job (``JobInfo`` or job folder) with the QProcess-mode signals.

        ``jobs``: FoamJobs of the steps (own fresh submission) whose ``on_done``
        run at step ends; otherwise handlers from :meth:`set_step_handler`.
        ``collect_by``: when the job finishes the result is marked collected
        (``collected.json``) after the handlers ran, so it is processed once.
        """
        from . import detjob
        from .replay import ReplayPump
        if self.busy:
            raise RuntimeError("runner is busy")
        if not hasattr(job, "job_dir"):
            job = detjob.get(job)
        self.det_job = job
        self.det_own = bool(collect_by)
        self.watch = dict(job.watch or {})
        self._det_jobs = list(jobs) if jobs else None
        self._det_argv = []
        self._det_step = -1
        self._det_failed = False
        self._det_collect_by = collect_by
        self._tool_follower = None
        self._tool_log = None
        self._echo = EchoFilter()
        self._ok = True
        self._replaying = bool(from_start) if replay is None else bool(replay)
        self._pump = ReplayPump(detjob.JobFollower(job.job_dir, from_start=from_start),
                                slice_ms=30, max_lines=5000)
        self.start_time = job.started_ts or job.created_ts or time.time()
        self.busy_changed.emit(True)
        self._det_timer.start()
        return job

    def detach(self):
        """Stop following the attached job; the job itself keeps running."""
        if self.det_job is None:
            return
        self._det_reset()
        self.busy_changed.emit(False)

    def _det_reset(self):
        self._det_timer.stop()
        self.det_job = None
        self.det_own = False
        if self.proc is None:
            self.current = None
        self._det_jobs = None
        self._pump = None
        self._tool_follower = None
        self._tool_log = None
        self._replaying = False
        self._det_step = -1

    def poll_detached(self):
        """One poll of the attached job (also driven by the 200 ms timer)."""
        self._det_poll()

    def _det_poll(self):
        if self._in_poll or self._pump is None:
            return
        self._in_poll = True
        try:
            pump = self._pump
            pump.pump(self._det_event)
            more = False                    # a long solver log takes several polls
            tool = self._tool_follower
            if self._pump is pump and tool is not None:
                pos = tool.position
                for ln in tool.poll():
                    if self._pump is not pump:
                        break
                    self._echo.solver(ln)
                    self.line.emit(ln)
                more = tool.position - pos > tool.max_bytes // 2
                if self._pump is pump and not more:
                    self._emit_notes()
            if (self._pump is pump and self._replaying and pump.backlog == 0 and not more):
                self._replaying = False
                self.replay_finished.emit()
        finally:
            self._in_poll = False

    def _emit_notes(self, everything: bool = False):
        for text in self._echo.release(everything):
            self.note.emit(text)

    def _external(self) -> bool:
        return self.det_job is not None and getattr(self.det_job, "kind", "chain") == "engine"

    def _det_event(self, ev):
        if self._pump is None:          # finished/detached inside this poll
            return
        kind = ev[0]
        if kind == "line":
            text = ev[-1]
            if self._external() and self._tool_follower is not None:
                self._echo.note(text)
            elif self._external():
                self.note.emit(text)
            else:
                self.line.emit(text)
        elif kind == "step":
            idx, name, role = ev[1], ev[2], ev[3]
            if idx == self._det_step:
                return
            if self._det_step >= 0:
                self._det_finish_step(0)
            self._det_step = idx
            job = None
            if self._det_jobs is not None and 0 <= idx < len(self._det_jobs):
                job = self._det_jobs[idx]
            self.current = job or FoamJob(name, title=role)
            self.job_started.emit(name)
            shown = self._det_argv[idx] if 0 <= idx < len(self._det_argv) else self._step_argv(idx, name)
            self.line.emit("> " + " ".join(shown))
        elif kind == "watch":
            self.watch = dict(ev[1] or {})
            if self._external():
                self._external_watch(self.watch)
            self.watch_changed.emit(dict(self.watch))
        elif kind == "state":
            self.state_changed.emit(ev[1])
        elif kind == "finished":
            self._det_finished(ev[1])

    def _step_argv(self, idx: int, name: str) -> list[str]:
        try:
            steps = json.loads((Path(self.det_job.job_dir) / "job.json").read_text(encoding="utf-8"))["steps"]
            argv = [str(a) for a in steps[idx]["argv"]]
            return [name] + [a if " " not in a else f'"{a}"' for a in argv[1:]]
        except Exception:  # noqa: BLE001 - only cosmetic
            return [name]

    def _external_watch(self, w: dict):
        """External engine job: follow the solver log once the engine publishes it."""
        from . import detjob
        phase = w.get("phase")
        log = w.get("log")
        if self._tool_follower is not None and (phase != "solver" or log != self._tool_log):
            for ln in self._tool_follower.poll():       # rest of the previous solver log first
                self._echo.solver(ln)
                self.line.emit(ln)
            self._emit_notes(everything=True)
            if log != self._tool_log:
                self._tool_follower = None
                self._tool_log = None
        if phase == "solver" and log and log != self._tool_log and not getattr(
                detjob.JobFollower, "FOLLOWS_WATCH_LOG", False):
            self._tool_log = log
            self._tool_follower = detjob.LogFollower(log, from_start=True)
        app = w.get("solver") if phase == "solver" else phase
        if app and (self.current is None or self.current.app != app):
            if self.current is not None:
                self.job_finished.emit(self.current.app, 0)
            self.current = FoamJob(str(app), title=str(phase or ""))
            self.job_started.emit(str(app))

    def _det_finish_step(self, code: int):
        job = self.current
        self.current = None
        if job is None:
            return
        self.job_finished.emit(job.app, code)
        handler = job.on_done if self._det_jobs is not None else (
            self._step_handlers.get(job.app) or self._step_handlers.get(job.title))
        if handler:
            try:
                handler(code)
            except Exception as exc:  # noqa: BLE001 - report but keep running
                self.line.emit(f"Internal error in completion handler: {exc}")
        if code != 0 and not job.allow_fail and self._det_jobs is not None:
            self._det_failed = True

    def _det_finished(self, info):
        from . import detjob
        self._det_timer.stop()
        # lines of the solver log written after the last poll
        if self._tool_follower is not None:
            for ln in self._tool_follower.poll():
                self._echo.solver(ln)
                self.line.emit(ln)
            self._emit_notes(everything=True)
        self.det_job = None          # like the QProcess mode: not busy inside the last handler
        state = info.state
        if info.rc is not None:
            code = int(info.rc)
        else:
            code = 0 if state in ("done", "cancelled") else -1
        if state == "done" and code != 0 and self.current is not None and self.current.allow_fail:
            pass
        elif state in ("error", "lost") and code == 0:
            code = -1
        if state == "lost":
            self.line.emit(f"Error: the job runner was lost ({info.reason or 'no exit record'}).")
        elif state == "error" and info.reason and self._det_step < 0:
            self.line.emit(f"Error: {info.reason}")
        self._det_finish_step(code)
        ok = state == "done" and not self._det_failed
        collect = self._det_collect_by
        self._det_reset()
        if collect:
            try:
                detjob.mark_collected(info, collect)
            except Exception:  # noqa: BLE001
                pass
        self.last_detached = info
        self.busy_changed.emit(False)
        self.queue_finished.emit(ok)
