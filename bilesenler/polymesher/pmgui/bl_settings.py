"""Boundary-layer settings of the GUI project state and the cfg lines written for them (no Qt: unit-testable).

State keys (``state["layers"]``), all persisted in the project file:
  enabled, n, growth, transition, firstHeight, thickness, zones   - existing keys (unchanged meaning)
  method            - kept for older GUI versions only; derived from ``mode`` (smooth-transition | uniform | aspect-ratio)
  layerMethod       - "first" (BL before the core tets, default) | "legacy" (layers added to the finished poly mesh)
  mode              - thickness mode: "transition" | "aspectRatio" | "firstHeight" | "lastRatio"
                      (lastRatio = Fluent last-ratio: h1 = firstHeight everywhere, last layer = transition x L_b,
                      growth per column; BL-first only)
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

LAYER_DEFAULTS = {"enabled": True, "method": "smooth-transition", "n": 4, "growth": 1.2, "transition": 0.272,
                  "firstHeight": 0.1, "thickness": "local", "zones": [],
                  "layerMethod": "first", "mode": "transition", "aspectRatio": 5.0, "keepFirstHeight": False,
                  "keepFirstMode": "grow", "offsetCorrection": False, "termination": "full", "blRecord": True}

MODES = ("transition", "aspectRatio", "firstHeight", "lastRatio")
KEEP_FIRST_MODES = ("grow", "on")
FIRST_ONLY_MODES = ("aspectRatio", "lastRatio")  # thickness modes of the BL-first generator only
METHODS = ("first", "legacy")
TERMINATIONS = ("full", "stair")
_MODE_TO_OLD = {"transition": "smooth-transition", "firstHeight": "uniform", "aspectRatio": "aspect-ratio",
                "lastRatio": "smooth-transition"}
_OLD_TO_MODE = {"smooth-transition": "transition", "uniform": "firstHeight", "aspect-ratio": "aspectRatio"}


def legacy_method_name(mode):
    """Value of the old ``method`` key for a thickness mode (read by older GUI versions)."""
    return _MODE_TO_OLD.get(mode, "smooth-transition")


def normalize_layers(loaded):
    """Full layer settings from a possibly old / partial dict: missing keys -> defaults; an old project without
    ``mode`` takes it from its ``method`` (smooth-transition -> transition, uniform -> firstHeight)."""
    out = dict(LAYER_DEFAULTS)
    out["zones"] = []
    loaded = dict(loaded or {})
    out.update(loaded)
    out.pop("junctionThinning", None)  # v31: automatic in the backend, no GUI setting any more
    if "mode" not in loaded:
        out["mode"] = _OLD_TO_MODE.get(loaded.get("method", "smooth-transition"), "transition")
    if out["mode"] not in MODES:
        out["mode"] = "transition"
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
    m = layers.get("layerMethod", "first")
    if m == "first" and has_periodics and layers.get("enabled", True):
        return "legacy", "periodik"
    return m, ""


def check_layers(layers, has_periodics):
    """Problems that make the backend refuse the layer settings (Turkish message) or "" when fine."""
    if not layers.get("enabled", True):
        return ""
    method, _ = effective_method(layers, has_periodics)
    if layers.get("mode") in FIRST_ONLY_MODES and method == "legacy":
        name = "En-boy oranı" if layers.get("mode") == "aspectRatio" else "Son katman oranı"
        if has_periodics:
            return (f"{name} modu periyodik sınırlarla kullanılamaz (periyodik çiftler eski yöntemi gerektirir, "
                    "orada bu mod yok). Geçiş oranı veya ilk yükseklik seçin.")
        if layers.get("mode") == "aspectRatio":
            return "En-boy oranı (aspect ratio) modu eski yöntemde yok: BL-önce yöntemini veya başka bir kalınlık modu seçin."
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
        if not layers.get("blRecord", True):
            out.append("blRecord off")
    out.append(f"layers n {int(layers['n'])} growth {layers['growth']:g} {thick} patches " + " ".join(zones))
    return out
