"""Separates an engine's own messages from its copy of the solver output.

Qt free. MiHAD Workbench writes a thinned copy of the solver output (every 10th
iteration) to the job log. A window watching that job also reads the full solver
log, so the copied lines would land raw between the rows of the iteration table.
Job log lines are held until the same line is seen in the solver log (dropped) or
until it is clear that they are messages of the engine itself (returned).
"""
from __future__ import annotations

import time
from collections import Counter, deque

HOLD_S = 2.0            # both logs are flushed about every 0.2 s
RECENT = 100_000        # solver lines remembered


class EchoFilter:
    def __init__(self, hold_s: float = HOLD_S, recent: int = RECENT, clock=time.monotonic):
        self.hold_s = hold_s
        self.recent = recent
        self._clock = clock
        self._order: deque[str] = deque()
        self._seen: Counter = Counter()
        self._held: deque[tuple[float, str]] = deque()

    def solver(self, line: str) -> None:
        """A line of the solver log."""
        s = line.rstrip()
        self._order.append(s)
        self._seen[s] += 1
        if len(self._order) > self.recent:
            old = self._order.popleft()
            self._seen[old] -= 1
            if not self._seen[old]:
                del self._seen[old]

    def note(self, text: str) -> None:
        """A line of the job log."""
        self._held.append((self._clock(), text))

    def release(self, everything: bool = False) -> list[str]:
        """Engine messages that can be shown now, in order; copies of solver lines are dropped.

        A message is certain once a later "Time = " line of the job log was found in the
        solver log, or after ``hold_s``; ``everything`` does not wait (end of the solver phase).
        """
        if not self._held:
            return []
        now = self._clock()
        settled = 0
        for i, (_, text) in enumerate(self._held):
            if text.startswith("Time = ") and text.rstrip() in self._seen:
                settled = i
        out: list[str] = []
        keep: deque[tuple[float, str]] = deque()
        for i, (t, text) in enumerate(self._held):
            s = text.rstrip()
            if not s or s in self._seen:
                continue
            if everything or i < settled or now - t >= self.hold_s:
                out.append(text)
            else:
                keep.append((t, text))
        self._held = keep
        return out
