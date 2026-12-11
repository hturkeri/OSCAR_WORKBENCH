"""OSCAR Private .vtu/.vtp (ham ekli VTK XML) okuyucu — yalnız numpy. Doğrulama betikleri için."""
import re

import numpy as np

_T = {"Float64": "<f8", "Float32": "<f4", "Int64": "<i8", "Int32": "<i4", "UInt8": "u1"}


def read(path):
    raw = open(path, "rb").read()
    i = raw.index(b"<AppendedData")
    j = raw.index(b"_", i) + 1
    head = raw[:i].decode("utf-8")
    out = {"cell": {}, "point": {}, "points": None}
    section = None
    for line in head.splitlines():
        if "<CellData" in line:
            section = "cell"
        elif "<PointData" in line:
            section = "point"
        elif "</CellData" in line or "</PointData" in line:
            section = None
        m = re.search(r'<DataArray type="(\w+)"(?: Name="([^"]*)")?(?: NumberOfComponents="(\d+)")? format="appended" '
                      r'offset="(\d+)"', line)
        if not m:
            continue
        typ, name, nc, off = m.group(1), m.group(2), int(m.group(3) or 1), int(m.group(4))
        p = j + off
        nb = int(np.frombuffer(raw[p:p + 8], "<u8")[0])
        a = np.frombuffer(raw[p + 8:p + 8 + nb], _T[typ])
        if nc > 1:
            a = a.reshape(-1, nc)
        if name == "Points":
            out["points"] = a
        elif section:
            out[section][name] = a
        else:
            out[name] = a
    return out


def cell_centres(v):
    """Hücre merkezleri (bağlantı noktalarının ortalaması: kutu ağında tam)."""
    pts, conn, off = v["points"], v["connectivity"], v["offsets"]
    start = np.concatenate([[0], off[:-1]])
    return np.array([pts[conn[s:e]].mean(axis=0) for s, e in zip(start, off)])
