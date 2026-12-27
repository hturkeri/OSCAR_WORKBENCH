"""Boundary-layer settings of the GUI project state and the cfg lines written for them (no Qt: unit-testable).

State keys (``state["layers"]``), all persisted in the project file:
  enabled, n, growth, transition, firstHeight, thickness, zones   - existing keys (unchanged meaning)
  method            - kept for older GUI versions only; derived from ``mode`` (smooth-transition | uniform | aspect-ratio)
  layerMethod       - "first" (BL before the core tets, default) | "legacy" (layers added to the finished poly mesh)
  mode              - thickness mode: "transition" | "aspectRatio" | "firstHeight" | "firstHeightRel" | "lastRatio"
                      (lastRatio = Fluent last-ratio: h1 = firstHeight everywhere, last layer = transition x L_b,
                      growth per column; BL-first only.  firstHeightRel: h1 = firstHeightRel x median L_b of the
                      layer walls, ONE value for the whole surface; BL-first only)
  firstHeightRel    - ratio of the firstHeightRel mode (h1 = ratio x median cell size of the layer walls)
  constant          - layerConstant on: constant h1 and constant layer count N on every wall node (only the growth
                      rate of a column changes; no layer is dropped); needs firstHeight / firstHeightRel / lastRatio.
                      Default (2026-12-10): on, mode firstHeightRel; an older project without the key gets it on when its
                      mode has one first height.  Always written for the BL-first method ('layerConstant off' too)
  constLastRatio    - layerConstant lastRatio: last layer ~ ratio x L_b (per-column growth); 0: growth everywhere
                      (in lastRatio mode the mode's own ratio is used)
  constMaxGrowth    - layerConstant maxGrowth: upper bound of the per-column growth (0: none)
  constKeepSharp    - layerConstant sharpEdges keep: N layers at sharp concave edges too (compressed below h1); False
                      (default): the upper layers end there (stair).  Written only when True (older backends refuse it)
  aspectRatio       - A_1 of the aspect-ratio mode (h_1 = L_b / A_1)
  keepFirstHeight   - layerKeepFirstHeight on|off (True: keepFirstMode decides on | grow)
  keepFirstMode     - "grow" (Fluent-like: h1 kept, growth lowered, then upper layers dropped) | "on" (upper layers
                      squeezed); an old project with keepFirstHeight ticked and without the key keeps "on"
  offsetCorrection  - layerOffsetCorrection on|off
  termination       - layerTermination full|stair
  blRecord          - True: BL record written (backend default path), False: ``blRecord off``
  (junctionThinning - removed in v31: the backend thins / ends the layers at failing junctions automatically
                      (layerJunctionThinning auto); an old project's key is dropped on load, never written)

Backend keywords and defaults were checked against ``readConfig`` in polyMesher.cpp."""

LAYER_DEFAULTS = {"enabled": True, "method": "uniform", "n": 4, "growth": 1.2, "transition": 0.272,
                  "firstHeight": 0.1, "thickness": "local", "zones": [],
                  "layerMethod": "first", "mode": "firstHeightRel", "aspectRatio": 5.0, "keepFirstHeight": False,
                  "keepFirstMode": "grow", "offsetCorrection": False, "termination": "full", "blRecord": True,
                  "firstHeightRel": 0.05, "constant": True, "constLastRatio": 0.4, "constMaxGrowth": 1.5,
                  "constKeepSharp": False}

MODES = ("transition", "aspectRatio", "firstHeight", "firstHeightRel", "lastRatio")
CONSTANT_MODES = ("firstHeight", "firstHeightRel", "lastRatio")  # modes with one first height for the whole surface
KEEP_FIRST_MODES = ("grow", "on")
FIRST_ONLY_MODES = ("aspectRatio", "firstHeightRel", "lastRatio")  # thickness modes of the BL-first generator only
METHODS = ("first", "legacy")
TERMINATIONS = ("full", "stair")
_MODE_TO_OLD = {"transition": "smooth-transition", "firstHeight": "uniform", "aspectRatio": "aspect-ratio",
                "lastRatio": "smooth-transition", "firstHeightRel": "uniform"}
_OLD_TO_MODE = {"smooth-transition": "transition", "uniform": "firstHeight", "aspect-ratio": "aspectRatio"}


def legacy_method_name(mode):
    """Value of the old ``method`` key for a thickness mode (read by older GUI versions)."""
    return _MODE_TO_OLD.get(mode, "smooth-transition")


def normalize_layers(loaded):
    """Full layer settings from a possibly old / partial dict: missing keys -> defaults; an old project without
    ``mode`` takes it from its ``method`` (smooth-transition -> transition, uniform -> firstHeight)."""
    out = dict(LAYER_DEFAULTS)
    out["zones"] = []
    if not loaded:  # no saved layer settings: the defaults (constant h1 + N, firstHeightRel)
        return out
    loaded = dict(loaded)
    out.update(loaded)
    out.pop("junctionThinning", None)  # v31: automatic in the backend, no GUI setting any more
    if "mode" not in loaded:
        out["mode"] = _OLD_TO_MODE.get(loaded.get("method", "smooth-transition"), "transition")
    if out["mode"] not in MODES:
        out["mode"] = "transition"
    if "constant" not in loaded:  # older project: constant h1 + N wherever its mode has one first height (backend default)
        out["constant"] = out["mode"] in CONSTANT_MODES
    if out["layerMethod"] not in METHODS:
        out["layerMethod"] = "first"
    if "keepFirstMode" not in loaded and loaded.get("keepFirstHeight"):
        out["keepFirstMode"] = "on"  # a project saved with the box ticked before 'grow' existed keeps its meaning
    if out["keepFirstMode"] not in KEEP_FIRST_MODES:
        out["keepFirstMode"] = "grow"
    if out["termination"] not in TERMINATIONS:
        out["termination"] = "full"
    out["method"] = legacy_method_name(out["mode"])
    out["zones"] = list(out.get("zones") or [])
    return out


def effective_method(layers, has_periodics):
    """(method actually written, reason or ""). Periodic patches + layers are not supported by the BL-first method:
    the GUI then writes the legacy method explicitly (the backend would also fall back without a layerMethod line)."""
    # (v33.8) the BL-first generator builds periodic pairs as exact images: no forced legacy method any more
    return layers.get("layerMethod", "first"), ""


def check_layers(layers, has_periodics):
    """Problems that make the backend refuse the layer settings (Turkish message) or "" when fine."""
    if not layers.get("enabled", True):
        return ""
    method, _ = effective_method(layers, has_periodics)
    # layerConstant belongs to the BL-first generator; the legacy method (chosen, or forced by periodic pairs) ignores it
    if layers.get("constant", False) and method == "first" and layers.get("mode") not in CONSTANT_MODES:
        return ("Sabit katman sayısı tek bir ilk yükseklik ister: kalınlık modu olarak ilk yükseklik, "
                "hücre boyuna oran veya son katman oranını seçin ya da sabit katman sayısını kapatın.")
    if layers.get("mode") in FIRST_ONLY_MODES and method == "legacy":
        name = {"aspectRatio": "En-boy oranı", "firstHeightRel": "Hücre boyuna oran"}.get(layers.get("mode"), "Son katman oranı")
        if has_periodics:
            return (f"{name} modu eski yöntemde yok: periyodik sınırlarla da BL-önce yöntemini seçin "
                    "veya geçiş oranı / ilk yükseklik kullanın.")
        if layers.get("mode") == "aspectRatio":
            return "En-boy oranı (aspect ratio) modu eski yöntemde yok: BL-önce yöntemini veya başka bir kalınlık modu seçin."
        if layers.get("mode") == "firstHeightRel":
            return "Hücre boyuna oranla ilk yükseklik modu eski yöntemde yok: BL-önce yöntemini veya başka bir kalınlık modu seçin."
        return "Son katman oranı (last-ratio) modu eski yöntemde yok: BL-önce yöntemini veya başka bir kalınlık modu seçin."
    return ""


def _exact(x):
    """Shortest text that reads back as the same float (5.294117647058823 stays exact, 5.0 -> '5')."""
    r = repr(float(x))
    return r[:-2] if r.endswith(".0") else r


def _onoff(b):
    return "on" if b else "off"


def layer_cfg_lines(layers, zones, has_periodics=False):
    """cfg lines for the boundary layers. zones: the wall patches that get layers (already resolved). No lines when
    the layers are off or no wall is chosen (the backend then skips the BL stage)."""
    if not layers.get("enabled", True) or not zones:
        return []
    method, _ = effective_method(layers, has_periodics)
    mode = layers.get("mode", "transition")
    if mode == "firstHeight":
        thick = f"firstHeight {layers['firstHeight']:g}"
    elif mode == "firstHeightRel":
        thick = f"firstHeightRel {layers.get('firstHeightRel', 0.01):g}"
    elif mode == "aspectRatio":
        thick = f"aspectRatio {_exact(layers['aspectRatio'])}"
    elif mode == "lastRatio":
        thick = f"lastRatio {layers['firstHeight']:g} {layers['transition']:g}"
    else:
        thick = f"transition {layers['transition']:g}"
    out = [f"layerMethod {method}", f"layerThickness {layers.get('thickness', 'local')}"]
    if method == "first":  # these keywords belong to the BL-first generator (legacy ignores them)
        keep = layers.get("keepFirstMode", "on") if layers.get("keepFirstHeight", False) else "off"
        out += [f"layerKeepFirstHeight {keep}",
                f"layerOffsetCorrection {_onoff(layers.get('offsetCorrection', False))}",
                f"layerTermination {layers.get('termination', 'full')}"]
        if not layers.get("constant", False):
            out.append("layerConstant off")
        else:
            c = "layerConstant on"
            if mode != "lastRatio" and layers.get("constLastRatio", 0) > 0:
                c += f" lastRatio {layers['constLastRatio']:g}"
            if layers.get("constMaxGrowth", 0) > 0:
                c += f" maxGrowth {layers['constMaxGrowth']:g}"
            if layers.get("constKeepSharp", False):
                c += " sharpEdges keep"
            out.append(c)
        if not layers.get("blRecord", True):
            out.append("blRecord off")
    out.append(f"layers n {int(layers['n'])} growth {layers['growth']:g} {thick} patches " + " ".join(zones))
    return out
