"""Asynchronous execution of OpenFOAM applications (QProcess based)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal, QTimer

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


class FoamRunner(QObject):
    line = Signal(str)                 # every output line
    job_started = Signal(str)          # application name
    job_finished = Signal(str, int)    # application name, exit code
    queue_finished = Signal(bool)      # True when all jobs succeeded
    busy_changed = Signal(bool)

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

    # ------------------------------------------------------------------ #
    def configure(self, inst: FoamInstallation | None, case: Path | None):
        self.inst = inst
        self.case = Path(case) if case else None

    @property
    def busy(self) -> bool:
        return self.proc is not None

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
        for k, v in self.inst.environment().items():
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
        env = QProcessEnvironment.systemEnvironment()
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

    def elapsed(self) -> float:
        return time.time() - self.start_time if self.busy else 0.0
