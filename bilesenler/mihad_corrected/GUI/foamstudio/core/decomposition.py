"""Domain decomposition and mesh renumbering settings (pure functions, no Qt).

Used by CaseWriter.write_system (system/decomposeParDict, system/renumberMeshDict), by the run
queue (decomposePar -> renumberMesh -parallel) and by designLoop (workbench/designloop).

Why graph decomposition: the cell-to-cell graph partitioners (scotch, metis) cut ~2.5-3x fewer
faces than 'simple (N 1 1)' on swirler meshes and never produce disconnected sub-domains; see
accel/status/WP1_2.md for the measurements.
"""
from __future__ import annotations

# OpenFOAM v2106 primitiveEntry::expandVariable supports ${name:-default}.
# Only field transfers get DBL_DECIMAL_DIG. Normal solver writes keep their
# original precision, even if a previous utility failed or the GUI was killed.
TRANSFER_PRECISION = "OSCAR_DECOMPOSE_PRECISION"


def transfer_write_precision(default: int = 8) -> str:
    """Value of writePrecision for GUI-generated or exported FGM cases."""
    return "${" + TRANSFER_PRECISION + ":-" + str(int(default)) + "}"


def transfer_environment(base: dict | None = None) -> dict:
    """Pass the result only to decomposePar and subsequent renumberMesh."""
    return {**(base or {}), TRANSFER_PRECISION: "17"}


# method name -> label shown in the GUI (decomposeParDict `method` keyword is the key itself)
DECOMPOSITION_METHODS = {
    "scotch": "Scotch (graph)",
    "metis": "METIS (graph)",
    "hierarchical": "Hierarchical (geometric)",
    "simple": "Simple (geometric slabs)",
}
DEFAULT_DECOMPOSITION = "scotch"

# renumber_method -> renumberMeshDict body ("none" -> no renumbering step)
RENUMBER_METHODS = {
    "none": "None (keep mesh order)",
    "RCM": "Reverse Cuthill-McKee",
    "CM": "Cuthill-McKee",
    "spring": "Spring (profile minimisation)",
}
DEFAULT_RENUMBER = "none"


def factor3(n: int) -> tuple[int, int, int]:
    """Most cubic integer factorisation (a >= b >= c, a*b*c == n) for hierarchical/simple."""
    best = (n, 1, 1)
    for c in range(1, int(round(n ** (1 / 3))) + 2):
        if n % c:
            continue
        m = n // c
        for b in range(c, int(m ** 0.5) + 1):
            if m % b == 0:
                cand = (m // b, b, c)
                if max(cand) - min(cand) < max(best) - min(best):
                    best = cand
    return best


def normalise_method(method: str | None) -> str:
    """Unknown/empty values fall back to the default (old project files have no field)."""
    m = (method or "").strip()
    return m if m in DECOMPOSITION_METHODS else DEFAULT_DECOMPOSITION


def decompose_par_dict(method: str | None, n_subdomains: int, weight_field: str = "") -> dict:
    """Body of system/decomposeParDict as an ordered dict for dictio.write_foam_file."""
    from .dictio import Raw
    method = normalise_method(method)
    n = max(2, int(n_subdomains))
    body: dict = {"numberOfSubdomains": n, "method": method}
    if weight_field:
        # v2106 decomposePar: top-level keyword, volScalarField read from the decomposed time
        body["weightField"] = weight_field
    if method == "simple":
        body["simpleCoeffs"] = {"n": Raw(f"({n} 1 1)"), "delta": Raw("0.001")}
    elif method == "hierarchical":
        a, b, c = factor3(n)
        body["hierarchicalCoeffs"] = {"n": Raw(f"({a} {b} {c})"), "delta": Raw("0.001"),
                                      "order": Raw("xyz")}
    return body


def renumber_mesh_dict(method: str | None) -> dict | None:
    """Body of system/renumberMeshDict, or None when no renumbering is requested."""
    from .dictio import Raw
    m = (method or DEFAULT_RENUMBER).strip()
    if m not in RENUMBER_METHODS or m == "none":
        return None
    body: dict = {"writeMaps": Raw("false")}
    if m in ("RCM", "CM"):
        body["method"] = "CuthillMcKee"
        body["CuthillMcKeeCoeffs"] = {"reverse": Raw("true" if m == "RCM" else "false")}
    elif m == "spring":
        body["method"] = "spring"
        body["springCoeffs"] = {"maxCo": Raw("0.1"), "maxIter": Raw("100"),
                                "freezeFraction": Raw("0.9")}
    return body
