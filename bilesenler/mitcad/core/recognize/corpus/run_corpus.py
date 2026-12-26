#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Runs corpus cases through mitcad-recognize and grades what comes back.

    run_corpus.py --out <dir> [--corpus <dir>] [--bin <mitcad-recognize>] [--cli <mitcad-cli>]
                  [--only <case>[,<case>...]] [--class <letter>[,<letter>...]]
                  [--timeout <s>] [--jobs <n>] [--edit] [--trace]
                  [--compare <old grades.json>] [--regrade]
                  [--seconds <s>] [--body-seconds <s>] [--planners <n>]

Per case, in `<out>/<case>/`: the design (`.mitcad`), the converter's report
(`.report.json`), its output (`.log`), the saved design's timeline and
bodies (`.info.json`) and parameters (`.params.json`). In `<out>`:
`GRADES.md` and `grades.json`.

Grades:
  A  every body parametric, no plain leftover solid, no sketch with free
     degrees of freedom, volume difference below 1e-4, and every feature
     of tier "exact" or "section"
  B  every body made of features, but with plain leftover solids, a sketch
     that is not fully dimensioned, a difference up to 1 %, a row that is
     only near its lump (tier "approximate": a loft through sections) or
     a row of a stored solid (tier "frozen": only its count is a parameter)

The column "tier" is the worst tier among the case's features, in the order
exact, section, undimensioned, approximate, frozen.
  C  some body stayed as imported
  F  the converter crashed or ran out of time, or the saved design does not
     open or has a failed feature

Plain Python 3, no packages. See README.md beside this file.
"""

import argparse
import concurrent.futures
import json
import math
import os
import pathlib
import re
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ORDER = "ABCF"
# Tiers of a feature in the report, best first. "exact": drawn with named
# values; "section": its profile is a cut of the lump, held as curves;
# "undimensioned": a sketch the solver took no dimensions for;
# "approximate": drawn, near the lump within the trial's miss; "frozen": a
# stored solid. Only the first two are an A.
TIERS = ["exact", "section", "undimensioned", "approximate", "frozen"]

# Keys of the truth's `params` that are counts of copies. The generator's
# names are free; these are the ones it uses for "how many".
COUNT_KEY = re.compile(
    r"^(n|n_.*|.*_n|.*_n_.*|rows|.*_rows|teeth|ribs|gussets|fingers|waves|tabs|studs|holes|"
    r"pedestals|pin_fins|rings|grooves|injectors|struts|vanes|bolts_per_side|cross_holes)$"
)
# Keys that are diameters.
DIAMETER_KEY = re.compile(r"^(d|d_.*|.*_d|.*_d_.*)$")
# A parameter named by a bare index of its sketch: `Seal_X3`, `Seal_R2`,
# `Liner_W1`, `Liner_T1`, `Flange_Round1`, and a name that was taken and
# went on to `_2`. It says where a point is, not what it is of.
ANONYMOUS = re.compile(r"_(X|R|W|T|H|Round)\d+$|_\d+$")
# The names MitCad gives to values nobody named (`d12`): no user parameters.
UNNAMED = re.compile(r"^d\d+$")


def anonymous(params):
    """(parameters named by a bare index of a sketch, the other user
    parameters)."""
    names = [p.get("name", "") for p in params
             if p.get("kind", "user") == "user" and not UNNAMED.match(p.get("name", ""))]
    anon = sum(1 for n in names if ANONYMOUS.search(n))
    return [anon, len(names) - anon]


def count_products(params):
    """Counts that are products of two count parameters of one row: a field
    (`_N` round the axis by `_Row_N` along it), a grid (`_N1` by `_N2`), a
    pattern of a pattern (`_Ring_N` by `_N`), and each of them over the
    sectors of the turn where the body is one (`_Sector_Angle`)."""
    value = {p["name"]: p["value"] for p in params if is_number(p.get("value")) and p.get("name")}
    out = set()
    for name, n in value.items():
        if not name.endswith("_N"):
            continue
        stem = name[:-2]
        for other in (stem + "_Row_N", stem + "_Ring_N"):
            if other in value:
                out.add(round(n * value[other]))
    for name, n in value.items():
        if name.endswith("_N1") and name[:-1] + "2" in value:
            out.add(round(n * value[name[:-1] + "2"]))
    return out


def sector_share(name, params):
    """The share of the turn the body of a feature or parameter is a sector
    of: its `<Body>_Sector_Angle` over 360 degrees; None for a whole ring."""
    best = None
    for p in params:
        pn = p.get("name", "")
        if pn.endswith("_Sector_Angle") and is_number(p.get("value")):
            prefix = pn[: -len("Sector_Angle")]
            if name.startswith(prefix) and (best is None or len(prefix) > best[0]):
                # An angle's value is in radians.
                degrees = p["value"] * 57.29577951308232
                best = (len(prefix), abs(degrees) / 360.0)
    return best[1] if best and 0 < best[1] < 1 - 1e-9 else None


def run(cmd, cwd, limit, env=None):
    """Exit code (None on timeout), output, seconds. Kills the whole process
    group on timeout: the converter has a mitcad-cli child."""
    start = time.time()
    p = subprocess.Popen(
        cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", start_new_session=True,
    )
    try:
        out, _ = p.communicate(timeout=limit)
        return p.returncode, out, time.time() - start
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, _ = p.communicate()
        return None, out, time.time() - start


def leaves(params, prefix=""):
    """(key, value) of every value of the truth's params, nested ones too."""
    for key, value in params.items():
        if isinstance(value, dict):
            yield from leaves(value, key + ".")
        elif isinstance(value, list) and all(isinstance(x, dict) for x in value):
            for x in value:
                yield from leaves(x, key + ".")
        else:
            yield key, value


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def close(a, b, rel=1e-4):
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-9)


def truth_check(truth, report, params):
    """What of the truth's counts and diameters the result holds. A count is
    found when a count parameter (`_N`, `_Count`) or a feature of the report
    has it; a diameter when a length parameter is it or half of it (a
    radius), or a feature of the report has it. Says nothing about whether
    the right feature carries the value."""
    counts, lengths = set(), []
    for p in params:
        if not is_number(p.get("value")):
            continue
        if re.search(r"_(N[12]?|Count)$", p.get("name", "")):
            counts.add(round(p["value"]))
        if p.get("unit") == "mm":
            lengths.append(p["value"])
    # A count of the truth may be a product of two count parameters, and in
    # a sector the share of it that is in the sector.
    products = count_products(params)
    counts |= products
    for b in report.get("bodies", []):
        if b.get("copies", 1) > 1:
            counts.add(b["copies"])
        # Features of one kind and diameter in a body are as many holes of
        # that kind: two single holes are "2 holes".
        alike, part = {}, {}
        for f in b.get("features", []):
            counts.add(f.get("count"))
            share = sector_share(f.get("name", ""), params)
            if share and is_number(f.get("count")):
                counts.add(round(f["count"] * share))
            if f.get("diameter") is not None:
                lengths.append(f["diameter"])
            if is_number(f.get("count")):
                key = (f.get("kind"), round(f["diameter"], 6) if f.get("diameter") is not None else None)
                alike[key] = alike.get(key, 0) + f["count"]
                if share:
                    part[key] = part.get(key, 0) + f["count"] * share
        counts |= set(alike.values()) | {round(v) for v in part.values()}
    n = [0, 0]
    d = [0, 0]
    missing = []
    for key, value in leaves(truth.get("params", {})):
        last = key.split(".")[-1]
        if isinstance(value, int) and not isinstance(value, bool) and COUNT_KEY.match(last):
            n[1] += 1
            if value in counts:
                n[0] += 1
            else:
                missing.append(f"{key}={value}")
        elif is_number(value) and DIAMETER_KEY.match(last):
            d[1] += 1
            if any(close(x, value) or close(2 * x, value) for x in lengths):
                d[0] += 1
            else:
                missing.append(f"{key}={value}")
    return {"counts": n, "diameters": d, "missing": missing}


def design(cli, made, folder, script, name, limit):
    """Runs a script on the saved design; its timeline, bodies and parameters."""
    sj = folder / f"{name}.script.json"
    qj = folder / f"{name}.query.json"
    pj = folder / f"{name}.params.json"
    sj.write_text(json.dumps(script))
    qj.write_text('{"query": "parameters"}')
    if pj.exists():
        pj.unlink()
    code, out, _ = run([cli, "run", str(sj), "--open", str(made), "--json", "--query", str(qj), str(pj)],
                       folder, limit)
    info, params = None, []
    start = out.find("{")
    if start >= 0:
        try:
            info = json.JSONDecoder().raw_decode(out[start:])[0]
        except ValueError:
            info = None
    if pj.exists():
        try:
            params = json.loads(pj.read_text())
            if isinstance(params, dict):
                params = params.get("parameters", [])
        except ValueError:
            params = []
    (folder / f"{name}.info.json").write_text(json.dumps(info, indent=1) if info else out)
    return code, info, params, out


def failed_features(info):
    return [f.get("name", f.get("uid", "?")) for f in info["timeline"]["features"]
            if f.get("status") not in ("ok", None) or f.get("error")]


def total_volume(info):
    return sum(b.get("volume") or 0.0 for b in info["bodies"])


def one_case(o, name):
    step = o.corpus / f"{name}.step"
    truth = json.loads((o.corpus / f"{name}.json").read_text())
    folder = o.out / name
    folder.mkdir(parents=True, exist_ok=True)
    made = folder / f"{name}.mitcad"
    rep = folder / f"{name}.report.json"
    log = folder / f"{name}.log"
    row = {
        "case": name, "class": truth["class"], "class_name": truth.get("class_name", ""),
        "bodies": len(truth["bodies"]), "parametric": 0, "mixed": 0, "plain": 0,
        "difference": None, "features": 0, "parameters": 0, "loose": 0, "undimensioned": 0,
        "notes": 0, "seconds": None, "grade": "F", "why": "", "truth": None, "import_volume": None,
        "edit": None, "kinds": "", "frozen": 0, "approximate": 0, "tier": "", "anonymous": None,
    }
    if not o.regrade:
        for f in (made, rep):
            if f.exists():
                f.unlink()
        env = dict(os.environ)
        if o.trace:
            env["MITCAD_RECOGNIZE_TRACE"] = "1"
        else:
            env.pop("MITCAD_RECOGNIZE_TRACE", None)
        code, out, seconds = run(
            [o.bin, str(step), "--cli", o.cli, "--out", str(made), "--report", str(rep)] + o.extra,
            folder, o.timeout, env)
        log.write_text(out + f"\n[run_corpus] exit {code}, {seconds:.1f} s\n")
        (folder / f"{name}.run.json").write_text(json.dumps({"exit": code, "seconds": seconds}))
    try:
        ran = json.loads((folder / f"{name}.run.json").read_text())
    except (OSError, ValueError):
        row["why"] = "not run"
        return row
    code, row["seconds"] = ran["exit"], round(ran["seconds"], 1)
    out = log.read_text() if log.exists() else ""
    if code is None:
        row["why"] = f"timeout after {o.timeout} s"
        return row
    if code != 0 or not rep.exists():
        last = [l for l in out.splitlines() if l.strip() and not l.startswith("[run_corpus]")]
        row["why"] = f"exit {code}: " + (last[-1][:200] if last else "no output")
        return row
    report = json.loads(rep.read_text())
    bodies = report.get("bodies", [])
    for b in bodies:
        key = {"parametric": "parametric", "mixed": "mixed"}.get(b.get("result"), "plain")
        row[key] += b.get("copies", 1)
    made_bodies = [b for b in bodies if b.get("result") != "plain"]
    if made_bodies:
        row["difference"] = max(b.get("difference", 0.0) for b in made_bodies)
    row["features"] = sum(len(b.get("features", [])) for b in bodies)
    row["parameters"] = report.get("parameters", 0)
    row["loose"] = sum(len(b.get("loose", [])) for b in bodies)
    row["notes"] = sum(len(b.get("notes", [])) for b in bodies)
    kinds = {}
    for b in bodies:
        for f in b.get("features", []):
            kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
    row["kinds"] = ", ".join(f"{k} {n}" for k, n in sorted(kinds.items()))
    # Rows whose seed is a stored solid: the count is a parameter, the shape
    # is not.
    row["frozen"] = sum(1 for b in bodies for f in b.get("features", []) if f.get("tier") == "frozen")
    row["approximate"] = sum(1 for b in bodies for f in b.get("features", []) if f.get("tier") == "approximate")
    tiers = [f.get("tier") or "exact" for b in bodies for f in b.get("features", [])]
    row["tier"] = max(tiers, key=lambda t: TIERS.index(t) if t in TIERS else len(TIERS), default="exact")
    reasons = [f'{b.get("source_name") or b.get("source")}: {b["reason"]}' for b in bodies if b.get("reason")]
    # The kernel's volume of the imported body against the truth's adaptive
    # integration: where this is large the converter's own volume checks are
    # as wrong.
    worst = 0.0
    for want in truth["bodies"]:
        for b in bodies:
            if b.get("source_name") == want["name"] and b.get("volume"):
                worst = max(worst, abs(b["volume"] - want["volume_mm3"]) / want["volume_mm3"])
    row["import_volume"] = worst
    code, info, params, text = design(o.cli, made, folder, [], name, o.timeout)
    if code != 0 or not info:
        row["why"] = "the saved design does not open: " + text.strip()[-200:]
        return row
    bad = failed_features(info)
    row["undimensioned"] = sum(1 for f in info["timeline"]["features"]
                               if f.get("type") == "sketch" and (f.get("dof") or 0) > 0)
    row["truth"] = truth_check(truth, report, params)
    row["anonymous"] = anonymous(params)
    if bad:
        row["why"] = "failed features in the saved design: " + ", ".join(bad[:5])
        return row
    if not bodies:
        row["why"] = "the report has no bodies"
        return row
    if row["plain"]:
        row["grade"] = "C"
        row["why"] = "; ".join(reasons)[:300]
    elif (row["mixed"] or row["loose"] or row["undimensioned"] or row["frozen"] or row["approximate"]
          or row["tier"] not in ("exact", "section")
          or (row["difference"] or 0.0) >= 1e-4):
        row["grade"] = "B"
        why = []
        if row["frozen"]:
            why.append(f'{row["frozen"]} rows of a stored solid (only the count is a parameter)')
        if row["approximate"]:
            why.append(f'{row["approximate"]} rows only near their lumps (tier approximate)')
        elif not row["frozen"] and row["tier"] not in ("exact", "section", "undimensioned"):
            why.append(f'tier {row["tier"]}')
        if row["loose"]:
            why.append(f'{row["loose"]} plain leftover solids')
        if row["undimensioned"]:
            why.append(f'{row["undimensioned"]} sketches not fully dimensioned')
        if (row["difference"] or 0.0) >= 1e-4:
            why.append(f'difference {row["difference"]:.1e}')
        row["why"] = "; ".join(why)
    else:
        row["grade"] = "A"
    if o.edit:
        row["edit"] = edits(o, made, folder, name, info, params, truth)
    return row


def hole_worth(d, ri, ro):
    """The volume a round hole of diameter `d` along a radius takes from a
    turned wall between the radii `ri` and `ro`: the integral over the
    hole's disc of the wall's thickness along the hole's line."""
    a, n, total = 0.5 * d, 20000, 0.0
    for k in range(n):
        # Midpoints in the angle of the chord: the root at the rim is smooth.
        t = (k + 0.5) / n * math.pi
        y = a * math.cos(t)
        w = a * math.sin(t)
        total += 2.0 * w * ((ro * ro - y * y) ** 0.5 - (ri * ri - y * y) ** 0.5) * w
    return total * math.pi / n


def expected_step(truth, name, parameter):
    """What one more of a row adds to the volume (negative: takes), where
    the truth tells it: (case, end of the parameter's name) -> the worth of
    one feature from the truth's own values. None where it does not."""
    p = truth.get("params", {})
    if name == "sector_45_liner_half_holes":
        for row, stem in (("row1", "Hole1"), ("row2", "Hole2")):
            if f"_{stem}_N" in parameter:
                return -hole_worth(p[row]["d"], p["ri"], p["ri"] + p["wall"])
    return None


def edits(o, made, folder, name, info, params, truth=None):
    """Up to `--edits` count parameters, each set one higher: does the
    design still rebuild, and does the volume move? A count that follows
    from a count per sector (`_N` beside `_N_Sector`) is edited there: the
    volume must move, and by as much again for one more (`even`: every
    place added is one feature's worth, within 1e-3 of it), and where the
    truth tells what one feature is worth, by that."""
    before = total_volume(info)
    out = []
    names = {p.get("name", "") for p in params}
    counts = []
    for p in params:
        pn = p.get("name", "")
        if not is_number(p.get("value")):
            continue
        if re.search(r"_N[12]?$", pn) and pn + "_Sector" not in names:
            counts.append(p)
        elif pn.endswith("_N_Sector") or re.search(r"_Count\d*$", pn):
            counts.append(p)
    for p in counts[:o.edits]:
        per = p["name"].endswith("_N_Sector")
        e = {"parameter": p["name"], "to": round(p["value"]) + 1, "rebuilds": False, "volume_changed": False,
             "why": "", "sector": sector_share(p["name"], params) is not None and not per}
        volumes = []
        for more in ((1, 2) if per else (1,)):
            to = round(p["value"]) + more
            script = [{"cmd": "set_parameter", "name": p["name"], "expression": str(to)}]
            tag = f"{name}.edit.{p['name']}" + ("" if more == 1 else f".{more}")
            code, edited, _, text = design(o.cli, made, folder, script, tag, o.timeout)
            if code != 0 or not edited:
                e["why"] = e["why"] or f"to {to}: " + text.strip()[-200:]
                break
            bad = failed_features(edited)
            if bad:
                e["why"] = e["why"] or f"to {to} failed: " + ", ".join(bad[:5])
                break
            volumes.append(total_volume(edited))
        if volumes:
            e["rebuilds"] = True
            after = volumes[0]
            e["volume_changed"] = abs(after - before) > 1e-9 * max(before, 1.0)
            e["volume_before"], e["volume_after"] = before, after
            e["step"] = after - before
        if per and e["rebuilds"]:
            # One more is the test; a second more only tells whether the
            # places are worth the same (it may meet its neighbours).
            if len(volumes) == 2 and e["volume_changed"]:
                e["step2"] = volumes[1] - volumes[0]
                e["even"] = abs(e["step2"] - e["step"]) <= 1e-3 * abs(e["step"])
            want = expected_step(truth or {}, name, p["name"])
            if want is not None and e["volume_changed"]:
                e["expected"] = want
                if abs(e["step"] - want) > 1e-3 * abs(want):
                    e["volume_changed"] = False
                    e["why"] = f'one more moves the volume by {e["step"]:.6g}, one feature is {want:.6g}'
        out.append(e)
    return out


def fmt_diff(d):
    return "" if d is None else f"{d:.1e}"


def fmt_truth(t):
    if not t:
        return ""
    parts = []
    if t["counts"][1]:
        parts.append(f'N {t["counts"][0]}/{t["counts"][1]}')
    if t["diameters"][1]:
        parts.append(f'D {t["diameters"][0]}/{t["diameters"][1]}')
    return ", ".join(parts)


def fmt_edit(e):
    if e is None:
        return ""
    if not e:
        return "no _N"
    good = sum(1 for x in e if x["rebuilds"] and x["volume_changed"])
    # In a sector a count one higher can rebuild and leave the volume as it
    # was (the places move, as many lie in the sector): no failure, told
    # apart from one.
    still = sum(1 for x in e if x["rebuilds"] and not x["volume_changed"] and x.get("sector"))
    even = sum(1 for x in e if x.get("even") and x["volume_changed"])
    return f"{good}/{len(e)}" + (f" +{still} sector" if still else "") + (f" ={even}" if even else "")


def fmt_anon(a):
    return "" if not a else f"{a[0]}:{a[1]}"


def class_summary(rows):
    classes = {}
    for r in rows:
        c = classes.setdefault(r["class"], {"name": r["class_name"], "A": 0, "B": 0, "C": 0, "F": 0,
                                            "seconds": 0.0})
        c[r["grade"]] += 1
        c["seconds"] += r["seconds"] or 0.0
    return classes


def write_tables(o, rows, wall):
    rows = sorted(rows, key=lambda r: (r["class"], r["case"]))
    (o.out / "grades.json").write_text(json.dumps({r["case"]: r for r in rows}, indent=1) + "\n")
    lines = ["# Corpus grades", ""]
    total = {g: sum(1 for r in rows if r["grade"] == g) for g in ORDER}
    spent = sum(r["seconds"] or 0.0 for r in rows)
    lines.append(f'{len(rows)} cases: ' + ", ".join(f"{total[g]} {g}" for g in ORDER)
                 + f'; {spent:.0f} s of conversion'
                 + (f', {wall:.0f} s wall clock with {o.jobs} jobs' if wall else '')
                 + f'; timeout {o.timeout} s.')
    lines += ["",
              "Columns: bodies of the truth; P / M / X = bodies parametric / with plain leftovers "
              "(mixed) / stayed as imported; diff = worst volume difference the converter measured; "
              "feat, par = features in the report and user parameters in the design; loose = plain "
              "leftover solids; undim = sketches with free degrees of freedom; truth = counts (N) and "
              "diameters (D) of the truth found among the parameters and features; vol = the kernel's "
              "volume of the imported body against the truth's (the integration error the converter's "
              "own checks work with); edit = count parameters that took N+1 with a rebuild and a "
              "changed volume, of those tried (`+k sector`: k more rebuilt in a sector without a change of "
              "volume, which is no failure there for a whole ring's count; `=k`: k counts per sector whose every "
              "added place moved the volume by as much, one feature's worth); anon = parameters named by a bare index of a sketch "
              "(`_X<n>`, `_R<n>`, `_W<n>`, `_T<n>`, `_Round<n>`, `_<n>`) : the other user parameters; tier = the worst tier among the features (exact, section, "
              "undimensioned, approximate, frozen): an A needs exact or section.",
              "",
              "| case | class | bodies | P | M | X | diff | feat | par | loose | undim | notes | truth | vol | edit | anon | tier | s | grade | why |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---|---|---:|:-:|---|"]
    for r in rows:
        vol = "" if r["import_volume"] is None else f'{r["import_volume"]:.0e}'
        secs = "" if r["seconds"] is None else f'{r["seconds"]:.1f}'
        why = (r["why"] or "").replace("|", "/").replace("\n", " ")
        lines.append(
            f'| {r["case"]} | {r["class"]} | {r["bodies"]} | {r["parametric"]} | {r["mixed"]} | {r["plain"]} '
            f'| {fmt_diff(r["difference"])} | {r["features"]} | {r["parameters"]} | {r["loose"]} '
            f'| {r["undimensioned"]} | {r["notes"]} | {fmt_truth(r["truth"])} | {vol} | {fmt_edit(r["edit"])} '
            f'| {fmt_anon(r.get("anonymous"))} | {r.get("tier", "")} | {secs} | {r["grade"]} | {why} |')
    lines += ["", "## Per class", "", "| class | cases | A | B | C | F | s |", "|---|---:|---:|---:|---:|---:|---:|"]
    for letter, c in sorted(class_summary(rows).items()):
        n = c["A"] + c["B"] + c["C"] + c["F"]
        lines.append(f'| {letter}. {c["name"]} | {n} | {c["A"]} | {c["B"]} | {c["C"]} | {c["F"]} | {c["seconds"]:.0f} |')
    (o.out / "GRADES.md").write_text("\n".join(lines) + "\n")
    return rows


def compare(rows, old_path):
    """Prints what changed against an older grades.json; the number of cases
    whose grade went down."""
    old = json.loads(pathlib.Path(old_path).read_text())
    down = 0
    print(f"\nAgainst {old_path}:")
    same = 0
    for r in rows:
        was = old.get(r["case"])
        if was is None:
            print(f'  new   {r["case"]}: {r["grade"]}')
            continue
        changes = []
        if was["grade"] != r["grade"]:
            worse = ORDER.index(r["grade"]) > ORDER.index(was["grade"])
            down += worse
            changes.append(f'grade {was["grade"]} -> {r["grade"]} ({"DOWN" if worse else "up"})')
        for key in ("parametric", "mixed", "plain", "features", "parameters", "loose", "undimensioned"):
            if was.get(key) != r.get(key):
                changes.append(f'{key} {was.get(key)} -> {r.get(key)}')
        if was.get("anonymous") is not None and fmt_anon(was.get("anonymous")) != fmt_anon(r.get("anonymous")):
            changes.append(f'anon {fmt_anon(was.get("anonymous"))} -> {fmt_anon(r.get("anonymous"))}')
        if fmt_truth(was.get("truth")) != fmt_truth(r.get("truth")):
            changes.append(f'truth {fmt_truth(was.get("truth")) or "-"} -> {fmt_truth(r.get("truth")) or "-"}')
        a, b = was.get("difference"), r.get("difference")
        if fmt_diff(a) != fmt_diff(b):
            changes.append(f'difference {fmt_diff(a) or "-"} -> {fmt_diff(b) or "-"}')
        if fmt_edit(was.get("edit")) != fmt_edit(r.get("edit")) and was.get("edit") is not None \
                and r.get("edit") is not None:
            changes.append(f'edit {fmt_edit(was.get("edit"))} -> {fmt_edit(r.get("edit"))}')
        s0, s1 = was.get("seconds") or 0.0, r.get("seconds") or 0.0
        if s1 > 1.3 * s0 + 2.0:
            changes.append(f'slower {s0:.1f} -> {s1:.1f} s')
        elif s0 > 1.3 * s1 + 2.0:
            changes.append(f'faster {s0:.1f} -> {s1:.1f} s')
        if changes:
            print(f'  {r["case"]}: ' + "; ".join(changes))
        else:
            same += 1
    print(f"  {same} cases unchanged, {down} went down")
    return down


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--out", required=True, type=pathlib.Path)
    a.add_argument("--corpus", default="/home/user/corpus", type=pathlib.Path)
    a.add_argument("--bin", default="/home/user/mcbuild/cargo-target/release/mitcad-recognize",
                   help="the mitcad-recognize binary (the real one, not a wrapper that adds --cli)")
    a.add_argument("--cli", default="/home/user/mcbuild/bin/mitcad-cli")
    a.add_argument("--only", default="", help="case names, comma separated")
    a.add_argument("--class", dest="classes", default="", help="class letters, comma separated")
    a.add_argument("--timeout", type=float, default=300.0, help="seconds per case (default 300)")
    a.add_argument("--jobs", type=int, default=2, help="cases at a time (default 2)")
    a.add_argument("--edit", action="store_true", help="set count parameters to N+1 and rebuild")
    a.add_argument("--edits", type=int, default=3, help="how many count parameters --edit tries (default 3)")
    a.add_argument("--trace", action="store_true", help="MITCAD_RECOGNIZE_TRACE=1: every call with its time in the log")
    a.add_argument("--compare", help="an older grades.json: print what went up or down; exit 1 if a grade went down")
    a.add_argument("--regrade", action="store_true", help="do not convert; grade what is in --out")
    a.add_argument("--seconds", type=float, default=0.0,
                   help="the converter's --seconds: the time a conversion may take before it ends its bodies "
                        "with what it has (default: none, only --timeout kills)")
    a.add_argument("--body-seconds", type=float, default=0.0, help="the converter's --body-seconds")
    a.add_argument("--planners", type=int, default=1,
                   help="the converter's --jobs: servers that plan the bodies of a case side by side")
    o = a.parse_args()
    o.extra = []
    if o.seconds > 0:
        o.extra += ["--seconds", str(o.seconds)]
    if o.body_seconds > 0:
        o.extra += ["--body-seconds", str(o.body_seconds)]
    if o.planners > 1:
        o.extra += ["--jobs", str(o.planners)]
    o.out = o.out.resolve()
    o.corpus = o.corpus.resolve()
    o.out.mkdir(parents=True, exist_ok=True)
    only = [x for x in o.only.split(",") if x]
    classes = [x.upper() for x in o.classes.split(",") if x]
    names = []
    for step in sorted(o.corpus.glob("*.step")):
        truth_file = step.with_suffix(".json")
        if not truth_file.exists() or (only and step.stem not in only):
            continue
        if classes and json.loads(truth_file.read_text())["class"] not in classes:
            continue
        names.append(step.stem)
    missing = [x for x in only if x not in names]
    if missing:
        sys.exit(f"no such case: {', '.join(missing)}")
    start = time.time()
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, o.jobs)) as pool:
        for row in pool.map(lambda n: one_case(o, n), names):
            rows.append(row)
            d = fmt_diff(row["difference"])
            print(f'{row["grade"]} {row["case"]:44} {row["seconds"] or 0:7.1f} s  '
                  f'P{row["parametric"]} M{row["mixed"]} X{row["plain"]}  feat {row["features"]:2} '
                  f'par {row["parameters"]:3} diff {d:8} {fmt_truth(row["truth"])}'
                  f'{"  edit " + fmt_edit(row["edit"]) if row["edit"] is not None else ""}'
                  f'{"  anon " + fmt_anon(row["anonymous"]) if row.get("anonymous") else ""}'
                  f'{"  " + row["why"][:110] if row["why"] else ""}', flush=True)
    wall = 0.0 if o.regrade else time.time() - start
    rows = write_tables(o, rows, wall)
    print("\nclass                              cases   A   B   C   F       s")
    for letter, c in sorted(class_summary(rows).items()):
        n = c["A"] + c["B"] + c["C"] + c["F"]
        print(f'{letter}. {c["name"]:30} {n:5} {c["A"]:3} {c["B"]:3} {c["C"]:3} {c["F"]:3} {c["seconds"]:7.0f}')
    total = {g: sum(1 for r in rows if r["grade"] == g) for g in ORDER}
    print(f'total {len(rows)}: ' + ", ".join(f"{total[g]} {g}" for g in ORDER)
          + f'; {sum(r["seconds"] or 0.0 for r in rows):.0f} s converting, {wall:.0f} s wall clock')
    print(f'tables: {o.out / "GRADES.md"}, {o.out / "grades.json"}')
    down = compare(rows, o.compare) if o.compare else 0
    sys.exit(1 if down else 0)


if __name__ == "__main__":
    main()
