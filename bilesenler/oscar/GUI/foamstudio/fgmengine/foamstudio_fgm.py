"""FoamStudio <-> FGM engine helper (runs in the Python that has Cantera).

Sub-commands
------------
check                         print engine / Cantera information
species  --mechanism M        list the species of a Cantera mechanism
stream   --mechanism M --fuel F --oxidizer O
                              stoichiometric mixture fraction of the two streams
prepare  --pdf DIR --constant DIR [--liquid NAME]
                              copy a Favre PDF table into a case (fgmTable, table.npz,
                              tableMetadata.json) and write fgmCarrierThermo (required for
                              spray, written for every case when the table allows it)

The last line written to stdout starts with ``FOAMSTUDIO_RESULT`` followed by
a JSON object; FoamStudio parses it.  The FGM engine folder (this folder, or a
user's fgm-studio checkout given with --engine) has to contain fgm.py,
pdf_table.py and openfoam/tools/prepare_table.py.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _result(obj):
    print("FOAMSTUDIO_RESULT " + json.dumps(obj, ensure_ascii=False), flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--engine", default=str(Path(__file__).resolve().parent))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sp = sub.add_parser("species")
    sp.add_argument("--mechanism", required=True)
    ck = sub.add_parser("convert-chemkin")
    ck.add_argument("--chemistry", required=True)
    ck.add_argument("--thermo", default="")
    ck.add_argument("--transport", default="")
    ck.add_argument("--output", required=True)
    ck.add_argument("--overwrite", action="store_true")
    st = sub.add_parser("stream")
    st.add_argument("--mechanism", required=True)
    st.add_argument("--fuel", required=True)
    st.add_argument("--oxidizer", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("--pdf", required=True)
    pr.add_argument("--constant", required=True)
    pr.add_argument("--liquid", default="")
    pr.add_argument("--carrier", action="store_true", help="write fgmCarrierThermo (spray)")
    pr.add_argument("--mechanism", default="")
    a = ap.parse_args(argv)
    engine = Path(a.engine).resolve()
    sys.path.insert(0, str(engine))
    if sys.stdout:
        try:
            sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
        except (AttributeError, ValueError):
            pass

    import cantera as ct
    if a.cmd == "check":
        import numpy
        import scipy
        ok = all((engine / f).is_file() for f in ("fgm.py", "pdf_table.py",
                                                  "openfoam/tools/prepare_table.py"))
        _result({"python": sys.executable, "cantera": ct.__version__, "numpy": numpy.__version__,
                 "scipy": scipy.__version__, "engine": str(engine), "engine_ok": ok})
        return 0
    if a.cmd == "convert-chemkin":
        from chemkin_yaml import convert_yaml
        output = Path(a.output)
        _result(convert_yaml(output.parent, output.name, a.chemistry,
                             a.thermo, a.transport, a.overwrite))
        return 0
    if a.cmd == "species":
        gas = ct.Solution(a.mechanism)
        _result({"species": gas.species_names, "reactions": gas.n_reactions,
                 "elements": gas.element_names})
        return 0
    if a.cmd == "stream":
        gas = ct.Solution(a.mechanism)
        gas.TP = 300.0, ct.one_atm
        gas.set_equivalence_ratio(1.0, a.fuel, a.oxidizer)
        zst = float(gas.mixture_fraction(a.fuel, a.oxidizer))
        _result({"Z_st": zst})
        return 0
    if a.cmd == "prepare":
        from openfoam.tools.prepare_table import prepare as prepare_table
        constant = Path(a.constant)
        constant.mkdir(parents=True, exist_ok=True)
        print(f"Preparing FGM table {a.pdf} -> {constant}", flush=True)
        axes, names, values, meta = prepare_table(Path(a.pdf), constant, a.mechanism or None)
        out = {"shape": list(values.shape), "columns": len(names),
               "pressure": meta["source_metadata"]["config"]["pressure"]}
        from openfoam.tools.prepare_spray_thermo import prepare as prepare_carrier
        required = bool(a.liquid or a.carrier)
        print(f"Writing spray carrier thermo (liquid {a.liquid or '-'}) ...", flush=True)
        try:
            # Always written so the same constant/ serves every FGM solver (spray and CHT spray).
            prepare_carrier(constant, liquid_name=a.liquid or None, mechanism=a.mechanism or None)
        except Exception as error:
            if required:
                raise
            for stale in ("fgmCarrierThermo", "fgmCarrierThermo.json"):
                (constant / stale).unlink(missing_ok=True)
            print(f"WARNING: spray carrier thermo not written (only spray solvers need it): "
                  f"{error}", flush=True)
            required = None
        if required is not None:
            import re
            txt = (constant / "fgmCarrierThermo").read_text(encoding="utf-8")
            m = re.search(r"compatibleVapors\s*\(([^)]*)\)", txt)
            out["compatible_vapors"] = m.group(1).split() if m else []
            out["liquid_ok"] = (not a.liquid) or a.liquid in out["compatible_vapors"]
            if not out["liquid_ok"]:
                print(f"WARNING: liquid {a.liquid} is not compatible with the table streams. "
                      f"Compatible vapours: {' '.join(out['compatible_vapors'])}", flush=True)
        _result(out)
        print("FGM table prepared.", flush=True)
        return 0
    return 2


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
