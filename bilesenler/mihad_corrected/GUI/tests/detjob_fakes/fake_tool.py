"""Emit deterministic v2106-style logs for the detached runner tests only."""
import argparse
from pathlib import Path
import time


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--util", choices=["decomposePar"])
    mode.add_argument("--solver", action="store_true")
    parser.add_argument("-case", type=Path)
    parser.add_argument("--iters", type=int, default=1)
    parser.add_argument("--delay", type=float, default=0)
    parser.add_argument("--ignore-stop", action="store_true")
    args = parser.parse_args()

    if args.util:
        print(args.util, flush=True)
        time.sleep(args.delay)
        return
    if args.case is None or not args.case.is_dir():
        parser.error("--solver requires an existing -case directory")

    stop = args.case / "foamstudio.stop"
    for step in range(1, args.iters + 1):
        print(f"Time = {step}")
        print("smoothSolver: Solving for Ux, Initial residual = 0.01, "
              "Final residual = 1e-06, No Iterations 2")
        print(f"ExecutionTime = {step} s  ClockTime = {step} s", flush=True)
        time.sleep(args.delay)
        if not args.ignore_stop and stop.is_file():
            print("foamstudioStop requested", flush=True)
            break
    print("End", flush=True)


if __name__ == "__main__":
    main()
