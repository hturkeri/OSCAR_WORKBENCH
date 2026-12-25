#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Sums a MITCAD_RECOGNIZE_TRACE log by kind of call.

    trace_times.py <case>.log [more logs] [--top 15]

The log is what `mitcad-recognize` prints with MITCAD_RECOGNIZE_TRACE=1
(`run_corpus.py --trace` keeps it as `<out>/<case>/<case>.log`): a line
`<ms> ms <tool> <arguments> -> <answer>` for every call of the MitCad
server. Calls are grouped as `add_feature <type>`, the command's name or
`query <name>`; the table tells how many there were and how long they took
together. The phases the converter prints at the end of each body are
repeated below it.
"""

import re
import sys

CALL = re.compile(r"^\s*(\d+) ms (\S+) (.*)$")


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


def main():
    args = sys.argv[1:]
    top = 15
    if "--top" in args:
        i = args.index("--top")
        top = int(args[i + 1])
        del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    for path in args:
        sums, phases = {}, []
        total = 0
        with open(path, errors="replace") as f:
            for line in f:
                m = CALL.match(line)
                if m:
                    ms, tool, rest = int(m.group(1)), m.group(2), m.group(3)
                    k = kind(tool, rest.split(" -> ")[0])
                    n, t = sums.get(k, (0, 0))
                    sums[k] = (n + 1, t + ms)
                    total += ms
                elif re.match(r"^  [a-z.]+ +[\d.]+ s, +\d+ calls", line) or re.match(r"^\S.*: [\d.]+ s$", line):
                    phases.append(line.rstrip())
        print(f"{path}: {sum(n for n, _ in sums.values())} calls, {total / 1000:.1f} s in them")
        for k, (n, t) in sorted(sums.items(), key=lambda x: -x[1][1])[:top]:
            print(f"  {t / 1000:9.2f} s {100 * t / max(total, 1):5.1f} % {n:7} x {t / max(n, 1):8.1f} ms  {k}")
        if phases:
            print("  phases (a phase holds those named after it):")
            for p in phases:
                print("  " + p)


if __name__ == "__main__":
    main()
