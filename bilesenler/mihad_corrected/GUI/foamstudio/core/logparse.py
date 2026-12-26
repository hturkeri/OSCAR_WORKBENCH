"""Incremental parser for OpenFOAM solver output.

Turns the raw solver log into Fluent-like iteration records (initial
residual of every equation per iteration), report values from function
objects and error / completion events.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

RES_RE = re.compile(r"^\s*(?:[\w:]+:\s+)?Solving for (\w+), Initial residual = ([-+.\deE]+), "
                    r"Final residual = ([-+.\deE]+), No Iterations (\d+)")
TIME_RE = re.compile(r"^Time = ([-+.\deE]+)s?\s*$")
PIMPLE_RE = re.compile(r"^PIMPLE: [Ii]teration (\d+)")
COURANT_RE = re.compile(r"^Courant Number mean: ([-+.\deE]+) max: ([-+.\deE]+)")
DELTAT_RE = re.compile(r"^deltaT = ([-+.\deE]+)")
EXEC_RE = re.compile(r"^ExecutionTime = ([-+.\deE]+) s\s+ClockTime = ([-+.\deE]+) s")
CONT_RE = re.compile(r"^time step continuity errors : sum local = ([-+.\deE]+), "
                     r"global = ([-+.\deE]+)")
CONV_RE = re.compile(r"(?:SIMPLE|PIMPLE)?\s*solution converged in (\d+) iterations", re.I)
# runTimeControl "convergenceTrigger" (residuals met, averaging phase starts; casewriter)
# (1, or 100 = every region of a CHT case; other numbers are single regions)
TRIG_RE = re.compile(r"^\s+Setting trigger (?:1|100)\s*$")
FO_HEAD_RE = re.compile(r"^(surfaceFieldValue|volFieldValue|forces|forceCoeffs|fieldMinMax)"
                        r" (\S+) (?:write|execute):?")
FO_VAL_RE = re.compile(r"^\s+(\w+)\((.*)\) (?:of|for) (\S+) = (.+?)\s*$")
FORCE_TOTAL_RE = re.compile(r"^\s+Total\s*:\s*\(([^)]*)\)")

# OpenFOAM field -> Fluent residual label
RESIDUAL_LABELS = {
    "p": "continuity", "p_rgh": "continuity", "pd": "continuity",
    "Ux": "x-velocity", "Uy": "y-velocity", "Uz": "z-velocity",
    "h": "energy", "e": "energy", "T": "energy",
    "k": "k", "epsilon": "epsilon", "omega": "omega", "nuTilda": "nut",
    "G": "p1", "alpha.water": "vf-water",
    **{f"wsggG{i}": "p1" for i in range(4)},       # gases of wsggP1, the largest one is shown
    # FGM (Fluent partially premixed labels)
    "ha": "energy", "Zmean": "fmean", "Zvar": "fvar", "C": "premixc",
}
LABEL_ORDER = ["continuity", "x-velocity", "y-velocity", "z-velocity", "energy",
               "k", "epsilon", "omega", "nut", "p1", "fmean", "fvar", "premixc"]
IGNORE_FIELDS = {"rho", "rhoU", "rhoE", "Phi", "pcorr", "cellDisplacement",
                 # function object fgmSoot: solved after the iteration has been closed
                 "Ysoot", "nSoot"}


@dataclass
class IterationRecord:
    iteration: int
    time: float
    residuals: dict[str, float] = field(default_factory=dict)
    courant: float | None = None
    delta_t: float | None = None
    clock: float | None = None


@dataclass
class ReportValue:
    name: str          # function object name
    op: str            # areaAverage, sum, Total force ...
    region: str
    field: str
    value: list[float]


class SolverLogParser:
    """Feed lines one at a time; collect events with :meth:`feed`."""

    def __init__(self, start_iteration: int = 0, transient: bool = False):
        self.iteration = start_iteration
        self.transient = transient
        self.current: IterationRecord | None = None
        self.time = 0.0
        self.time_step = 0
        self.last_clock = None
        self.fatal_lines: list[str] | None = None
        self.fatal_message: str | None = None
        self.finished = False
        self.converged_at: int | None = None
        self._fo_name: str | None = None
        self._fo_type: str | None = None
        self._in_force_sum = False
        self._fo_area = False
        self.warnings: list[str] = []
        self._courant = None
        self._dt = None

    # ------------------------------------------------------------------ #
    def _start_iteration(self, events):
        self._flush(events)
        self.iteration += 1
        self.current = IterationRecord(self.iteration, self.time)

    def _flush(self, events):
        if self.current is not None and self.current.residuals:
            self.current.courant = self._courant
            self.current.delta_t = self._dt
            events.append(("iteration", self.current))
        self.current = None

    def feed(self, line: str) -> list[tuple]:
        events: list[tuple] = []
        s = line.rstrip("\r\n")

        # ---- fatal errors ------------------------------------------------
        if self.fatal_lines is not None:
            if "FOAM exiting" in s or "FOAM aborting" in s:
                self.fatal_message = "\n".join(l for l in self.fatal_lines if l.strip()).strip()
                events.append(("fatal", self.fatal_message))
                self.fatal_lines = None
            else:
                self.fatal_lines.append(s)
            return events
        if "FOAM FATAL" in s:
            self.fatal_lines = [s.strip().lstrip("-> ")]
            return events
        if s.startswith("--> FOAM Warning") or s.startswith("--> FOAM Warning"):
            self.warnings.append(s)

        # ---- iteration structure ------------------------------------------
        m = TIME_RE.match(s)
        if m:
            self.time = float(m.group(1))
            self.time_step += 1
            self._start_iteration(events)
            return events
        m = PIMPLE_RE.match(s)
        if m:
            if int(m.group(1)) > 1:
                self._start_iteration(events)
            return events
        m = RES_RE.match(s)
        if m:
            fname = m.group(1)
            if fname in IGNORE_FIELDS:
                return events
            if self.current is None:
                self.iteration += 1
                self.current = IterationRecord(self.iteration, self.time)
            label = RESIDUAL_LABELS.get(fname, fname)
            if label not in self.current.residuals:
                self.current.residuals[label] = float(m.group(2))
            elif fname.startswith("wsggG"):
                self.current.residuals[label] = max(self.current.residuals[label],
                                                    float(m.group(2)))
            return events
        m = COURANT_RE.match(s)
        if m:
            self._courant = float(m.group(2))
            return events
        m = DELTAT_RE.match(s)
        if m:
            self._dt = float(m.group(1))
            return events
        m = EXEC_RE.match(s)
        if m:
            if self.current is not None:
                self.current.clock = float(m.group(2))
            self._flush(events)
            return events
        m = CONV_RE.search(s)
        if m:
            self.converged_at = self.iteration
            events.append(("converged", self.iteration))
            return events
        if TRIG_RE.match(s):
            self.converged_at = self.iteration
            events.append(("converged", self.iteration))
            return events
        if s.strip() == "End":
            self._flush(events)
            self.finished = True
            events.append(("end",))
            return events

        # ---- function object output ---------------------------------------
        m = FO_HEAD_RE.match(s)
        if m:
            self._fo_type, self._fo_name = m.group(1), m.group(2)
            self._in_force_sum = False
            self._fo_area = False
            return events
        if self._fo_name:
            if s.lstrip().startswith("total area"):     # first write only: the values follow a blank line
                self._fo_area = True
                return events
            if not s.strip() and self._fo_area:
                self._fo_area = False
                return events
            if not s.strip():
                self._fo_name = None
                self._in_force_sum = False
                return events
            if self._fo_type in ("forces", "forceCoeffs"):
                if "Sum of forces" in s:
                    self._in_force_sum = True
                    return events
                if "Sum of moments" in s:
                    self._in_force_sum = False
                    return events
                if self._in_force_sum:
                    m = FORCE_TOTAL_RE.match(s)
                    if m:
                        vals = [float(x) for x in m.group(1).split()]
                        events.append(("report", ReportValue(self._fo_name, "force", "", "F", vals)))
                        self._in_force_sum = False
                return events
            m = FO_VAL_RE.match(s)
            if m:
                raw = m.group(4).strip()
                vm = re.match(r"\(([^)]*)\)", raw)
                try:
                    vals = [float(x) for x in (vm.group(1).split() if vm else [raw.split()[0]])]
                except ValueError:
                    return events
                events.append(("report", ReportValue(self._fo_name, m.group(1), m.group(2),
                                                     m.group(3), vals)))
        return events

    def close(self) -> list[tuple]:
        events: list[tuple] = []
        if self.fatal_lines is not None:
            self.fatal_message = "\n".join(l for l in self.fatal_lines if l.strip()).strip()
            events.append(("fatal", self.fatal_message))
            self.fatal_lines = None
        self._flush(events)
        return events


# ---------------------------------------------------------------------- #
# Fluent-like console table
# ---------------------------------------------------------------------- #
def ordered_labels(labels) -> list[str]:
    labels = list(labels)
    known = [l for l in LABEL_ORDER if l in labels]
    return known + sorted(l for l in labels if l not in LABEL_ORDER)


TIME_HEADER = f"{'time/iter':>17}"


def table_header(labels: list[str]) -> str:
    cols = "".join(f"{l:>12}" for l in labels)
    return f"  iter{cols}{TIME_HEADER}"


def table_row(rec: IterationRecord, labels: list[str], secs_per_iter: float | None,
              remaining: int | None) -> str:
    cols = "".join(f"{rec.residuals[l]:12.4e}" if l in rec.residuals else f"{'':12}"
                   for l in labels)
    if secs_per_iter is None:
        tail = ""
    else:
        if remaining is not None and remaining >= 0:
            eta = int(secs_per_iter * remaining)
            h, r = divmod(eta, 3600)
            mi, se = divmod(r, 60)
            tail = f"{h:d}:{mi:02d}:{se:02d} {remaining:5d}"
        else:
            tail = f"{secs_per_iter:.3f}s"
        tail = f"{tail:>{len(TIME_HEADER)}}"
    return f"{rec.iteration:6d}{cols}{tail}"
