#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Sums a MITCAD_RECOGNIZE_TRACE log by kind of call.

    trace_times.py <case>.log [more logs] [--top 15] [--phases] [--slow <ms>] [--slowest <n>]

The log is what `mitcad-recognize` prints with MITCAD_RECOGNIZE_TRACE=1
(`run_corpus.py --trace` keeps it as `<out>/<case>/<case>.log`): a line
`<ms> ms <tool> <arguments> -> <answer>` for every call of the MitCad
server, and `phase begins <name>` / `phase ends <name>` around each phase.
Calls are grouped as `add_feature <type>`, the command's name or
`query <name>`; the table tells how many there were and how long they took
together. The phases the converter prints at the end of each body are
repeated below it. With `--phases` the same table is printed for each
phase (the innermost a call is in), with `--slow <ms>` every call that
took longer, with its phase, and with `--slowest <n>` the n calls that
took longest, each with the phases it is in (the outer first), its line
in the log and whether it failed.
"""

import os
import re
import sys

CALL = re.compile(r"^\s*(\d+) ms (\S+) (.*)$")
PHASE = re.compile(r"^phase (begins|ends) (\S+)$")


def kind(tool, args):
    if tool == "model_query":
        m = re.search(r'"query":\{.*?"query":"(\w+)"', args)
        return "query " + (m.group(1) if m else "?")
    if tool != "model_command":
        return tool
    m = re.search(r'"cmd":"([\w.]+)"', args)
    cmd = m.group(1) if m else "?"
    if cmd != "add_feature":
        return cmd
    # The keys are in alphabetical order and a long definition is cut
    # before its "type": a sketch and a stored solid are known by a key.
    types = re.findall(r'"type":"(\w+)"', args)
    known = ("sketch", "construction_plane", "revolve", "extrude", "pipe", "combine", "fillet",
             "delete_face", "circular_pattern", "base", "remove_body")
    for t in reversed(types):
        if t in known:
            return "add_feature " + t
    if '"entities":' in args:
        return "add_feature sketch"
    if '"brep":' in args:
        return "add_feature base"
    return "add_feature " + (types[-1] if types else "?")


def table(sums, top, indent="  "):
    total = sum(t for _, t in sums.values())
    for k, (n, t) in sorted(sums.items(), key=lambda x: -x[1][1])[:top]:
        print(f"{indent}{t / 1000:9.2f} s {100 * t / max(total, 1):5.1f} % {n:7} x {t / max(n, 1):8.1f} ms  {k}")


def number(args, name):
    """Takes `name <whole number>` out of the arguments."""
    if name not in args:
        return None
    i = args.index(name)
    try:
        value = int(args[i + 1])
    except (IndexError, ValueError):
        sys.exit(f"{name} takes a whole number")
    del args[i:i + 2]
    return value


def main():
    args = sys.argv[1:]
    by_phase = "--phases" in args
    if by_phase:
        args.remove("--phases")
    top = number(args, "--top") or 15
    slow = number(args, "--slow")
    slowest = number(args, "--slowest")
    if "-h" in args or "--help" in args:
        print(__doc__.strip())
        return
    if not args:
        sys.exit(__doc__.strip())
    for path in args:
        sums, phases, inner, stack = {}, [], {}, []
        total = 0
        longest = []
        with open(path, errors="replace") as f:
            for at, line in enumerate(f, 1):
                m = CALL.match(line)
                p = None if m else PHASE.match(line)
                if m:
                    ms, tool, rest = int(m.group(1)), m.group(2), m.group(3)
                    k = kind(tool, rest.split(" -> ")[0])
                    n, t = sums.get(k, (0, 0))
                    sums[k] = (n + 1, t + ms)
                    own = inner.setdefault(stack[-1] if stack else "(none)", {})
                    n, t = own.get(k, (0, 0))
                    own[k] = (n + 1, t + ms)
                    total += ms
                    if slowest:
                        answer = rest.split(" -> ", 1)[-1]
                        failed = '"error":"' in answer[:800] or answer.startswith("error")
                        longest.append((ms, at, "/".join(stack) or "(none)", k, failed))
                    if slow is not None and ms >= slow:
                        print(f"  {ms:7} ms in {stack[-1] if stack else '(none)'}: {k}")
                elif p:
                    if p.group(1) == "begins":
                        stack.append(p.group(2))
                    elif stack:
                        stack.pop()
                elif re.match(r"^  [a-z.]+ +[\d.]+ s, +\d+ calls", line) or re.match(r"^\S.*: [\d.]+ s$", line):
                    phases.append(line.rstrip())
        print(f"{path}: {sum(n for n, _ in sums.values())} calls, {total / 1000:.1f} s in them")
        table(sums, top)
        if by_phase:
            for name, own in sorted(inner.items(), key=lambda x: -sum(t for _, t in x[1].values())):
                n, t = sum(n for n, _ in own.values()), sum(t for _, t in own.values())
                print(f"  {name}: {n} calls, {t / 1000:.1f} s")
                table(own, top, "    ")
        if slowest:
            print(f"  the {slowest} slowest calls:")
            for ms, at, where, k, failed in sorted(longest, reverse=True)[:slowest]:
                print(f"    {ms:7} ms line {at:6} in {where}: {k}{' (failed)' if failed else ''}")
        if phases:
            print("  phases (a phase holds those named after it):")
            for p in phases:
                print("  " + p)


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
    except BrokenPipeError:
        # Piped into `head`: the reader has what it wanted.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    except OSError as e:
        sys.exit(f"trace_times.py: {e}")
