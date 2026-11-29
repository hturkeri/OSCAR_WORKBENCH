"""Verify the steadyCarrierTransient20 MPI regression log."""
import argparse
import json
import math
import re
from pathlib import Path

def check(log, steps_expected=10, final_time=1e-4, injected_mass=1e-11):
    text = Path(log).read_text(errors="replace")
    assert re.search(r"^End\s*$", text, re.M) and "FOAM FATAL" not in text
    steps = re.findall(r"^Time = ([^\n]+)", text, re.M)
    added = [int(n) for n in re.findall(r"Added (\d+) new parcels", text)]
    mass = [float(n) for n in re.findall(r"mass introduced\s*=\s*([\deE.+-]+)", text)]
    assert len(steps) == steps_expected, steps
    assert added == [20] * steps_expected, [(i+1, n) for i, n in enumerate(added) if n != 20]
    assert math.isclose(float(steps[-1]), final_time, rel_tol=1e-10)
    assert math.isclose(mass[-1], injected_mass, rel_tol=1e-8), mass
    return dict(steps=len(steps), deltaT=1e-5, parcels_per_step=added,
                total_parcels=sum(added), injected_mass_kg=mass[-1],
                final_time=float(steps[-1]), completed=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log")
    parser.add_argument("--output")
    parser.add_argument("--steps", type=int, default=10)
    parser.add_argument("--end-time", type=float, default=1e-4)
    parser.add_argument("--mass", type=float, default=1e-11)
    args = parser.parse_args()
    result = json.dumps(check(args.log, args.steps, args.end_time, args.mass), indent=2)
    if args.output:
        Path(args.output).write_text(result + "\n")
    print(result)
