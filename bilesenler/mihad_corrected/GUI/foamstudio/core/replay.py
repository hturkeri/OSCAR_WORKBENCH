"""Replay of solver logs when FoamStudio (re)attaches to a running or finished job.

Qt free. The residual history and the report values (surfaceFieldValue, forces,
forceCoeffs) of the attached run are rebuilt from its log only; records of the
saved residual history beyond the run's start iteration are dropped first, so
a log read again from the start never produces duplicate points.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Callable, Iterable

from .logparse import SolverLogParser


def replay(lines: Iterable[str], parser: SolverLogParser,
           on_event: Callable[[tuple], None] | None = None, *, close: bool = False) -> list[tuple]:
    """Feed ``lines`` through ``parser``; pass every event to ``on_event`` and return them."""
    out: list[tuple] = []
    for ln in lines:
        for ev in parser.feed(ln):
            out.append(ev)
            if on_event is not None:
                on_event(ev)
    if close:
        for ev in parser.close():
            out.append(ev)
            if on_event is not None:
                on_event(ev)
    return out


def trim_history(history: list[dict], start_iteration: int) -> list[dict]:
    """Residual records of earlier runs only (iteration <= start_iteration)."""
    return [rec for rec in history if int(rec.get("i", 0)) <= int(start_iteration)]


def collect(lines: Iterable[str], start_iteration: int = 0, transient: bool = False):
    """Residual records and report values of a log, as the live window builds them.

    Returns ``(history, reports)``: ``history`` like ``foamstudio_residuals.json``
    entries, ``reports`` ``{fo_name: {iteration: value list}}``.
    """
    parser = SolverLogParser(start_iteration=start_iteration, transient=transient)
    history: list[dict] = []
    reports: dict[str, dict[int, list[float]]] = {}

    def on_event(ev):
        if ev[0] == "iteration":
            rec = ev[1]
            history.append({"i": rec.iteration, "t": rec.time, "r": dict(rec.residuals)})
        elif ev[0] == "report":
            reports.setdefault(ev[1].name, {})[parser.iteration] = list(ev[1].value)

    replay(lines, parser, on_event, close=True)
    return history, reports


class ReplayPump:
    """Hands out the items of a follower in time-boxed slices.

    ``follower`` is any object with ``poll() -> list`` (``detjob.LogFollower``,
    ``detjob.JobFollower``). A large backlog (a long log read from the start) is
    processed at most ``max_lines`` items or ``slice_ms`` milliseconds per call of
    :meth:`pump`, so the event loop stays responsive.
    """

    def __init__(self, follower, slice_ms: int = 30, max_lines: int = 5000):
        self.follower = follower
        self.slice_ms = slice_ms
        self.max_lines = max_lines
        self._pending: deque = deque()
        self.total = 0

    @property
    def backlog(self) -> int:
        return len(self._pending)

    def fill(self) -> int:
        """Poll the follower once (only when the backlog is empty)."""
        if self._pending:
            return 0
        items = self.follower.poll() or []
        self._pending.extend(items)
        return len(items)

    def pump(self, handler: Callable[[object], None]) -> int:
        """Process one slice; returns the number of items handled."""
        self.fill()
        n = 0
        t_end = time.perf_counter() + self.slice_ms / 1000.0
        while self._pending and n < self.max_lines:
            handler(self._pending.popleft())
            n += 1
            if (n & 63) == 0 and time.perf_counter() > t_end:
                break
        self.total += n
        return n

    def drain(self, handler: Callable[[object], None]) -> int:
        """Process everything available now (tests, shutdown)."""
        n = 0
        while True:
            k = self.pump(handler)
            n += k
            if k == 0 and not self._pending:
                return n
