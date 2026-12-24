"""Canlı alan kanalı: çözücünün belleğinden GUI'ye, dosyasız.

Çözücü tarafı `fgm/openfoam/src/oscarLive` (functionObject `oscarLiveFields`): seçilen alanları seçilen
yüzeylerde örnekler ve adlandırılmış paylaşımlı belleğe kopyalar (Windows: sayfa dosyası destekli eşleme,
Linux: /dev/shm). Bu modül o belleği okur; vaka klasöründeki sonuç dosyalarına hiç dokunmaz.

Bellek düzeni `oscarLiveShm.H` başlığında belgelidir. Kısaca:

* kontrol bloğu `OSCAR-live-<token>-ctl` (65536 bayt): durum, geçerli veri nesli, GUI isteği;
* her işlemci (rank) için veri bloğu `OSCAR-live-<token>-<runId>-r<rank>-g<nesil>`: JSON dizin, yüzey
  geometrisi (bir kez) ve alan değerleri (her yayında üzerine yazılır, seqlock ile korunur).

`LiveWriter` aynı düzeni Python'dan yazar (testler ve çözücüsüz deneme için).
"""
from __future__ import annotations

import json
import mmap
import os
import struct
import sys
from pathlib import Path
from dataclasses import dataclass, field

import numpy as np

CTL_SIZE = 65536
CTL_STATUS_OFFSET = 1024
CTL_STATUS_MAX = 3072
CTL_REQUEST_OFFSET = 4096
CTL_REQUEST_MAX = CTL_SIZE - CTL_REQUEST_OFFSET
DATA_HEADER = 128
CTL_MAGIC = b"OSCLCTL1"
DATA_MAGIC = b"OSCLDAT1"
STATE_RUNNING, STATE_ENDED = 1, 2
WINDOWS = sys.platform == "win32"
SHM_DIR = "/dev/shm"


class LiveUnavailable(OSError):
    """Bellek bloğu (henüz) yok."""


def ctl_name(token: str) -> str:
    return f"OSCAR-live-{token}-ctl"


def data_name(token: str, run_id: int, rank: int, gen: int) -> str:
    return f"OSCAR-live-{token}-{run_id}-r{rank}-g{gen}"


def _align8(n: int) -> int:
    return (n + 7) & ~7


# ---------------------------------------------------------------- platform: adlandırılmış bellek

def _win_exists(name: str) -> bool:
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    kernel.OpenFileMappingW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenFileMappingW(0x0006, False, "Local\\" + name)
    if not handle:
        return False
    kernel.CloseHandle(handle)
    return True


def open_segment(name: str, size: int | None = None):
    """Var olan bloğu aç. `size` verilmezse (Linux) tümü, Windows'ta verilmesi gerekir."""
    if WINDOWS:
        if not _win_exists(name):
            raise LiveUnavailable(f"paylaşımlı bellek yok: {name}")
        return mmap.mmap(-1, size or DATA_HEADER, tagname="Local\\" + name, access=mmap.ACCESS_WRITE)
    try:
        fd = os.open(os.path.join(SHM_DIR, name), os.O_RDWR)
    except OSError as exc:
        raise LiveUnavailable(f"paylaşımlı bellek yok: {name}") from exc
    try:
        total = os.fstat(fd).st_size
        if total == 0 or (size and size > total):
            raise LiveUnavailable(f"paylaşımlı bellek hazır değil: {name}")
        return mmap.mmap(fd, size or total)
    finally:
        os.close(fd)


def create_segment(name: str, size: int):
    """Blok oluştur (LiveWriter için)."""
    if WINDOWS:
        return mmap.mmap(-1, size, tagname="Local\\" + name, access=mmap.ACCESS_WRITE)
    fd = os.open(os.path.join(SHM_DIR, name), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        os.ftruncate(fd, size)
        return mmap.mmap(fd, size)
    finally:
        os.close(fd)


def unlink_segment(name: str) -> None:
    if not WINDOWS:
        try:
            os.unlink(os.path.join(SHM_DIR, name))
        except OSError:
            pass


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if WINDOWS:
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return bool(ok) and code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# ---------------------------------------------------------------- istek metni (OpenFOAM sözlüğü)

def _vec(v) -> str:
    return "(" + " ".join(repr(float(x)) for x in v) + ")"


def surface_items(spec: dict) -> dict:
    """Yüzey tanımı -> OpenFOAM sözlük girdileri (anahtar -> ham metin).

    {"type": "plane", "point": (x, y, z), "normal": (nx, ny, nz)}  ya da  {"type": "patch", "patches": [..]}
    """
    kind = spec.get("type", "plane")
    if kind == "plane":
        return {"type": "plane", "point": _vec(spec["point"]), "normal": _vec(spec["normal"])}
    if kind == "patch":
        return {"type": "patch", "patches": "(" + " ".join('"' + str(p) + '"' for p in spec.get("patches", [])) + ")"}
    raise ValueError(f"Bilinmeyen canlı yüzey türü: {kind}")


def surface_entry(spec: dict) -> str:
    return " ".join(f"{k} {v};" for k, v in surface_items(spec).items())


def surfaces_text(surfaces: dict) -> str:
    return " ".join(f"{name} {{ {surface_entry(spec)} }}" for name, spec in surfaces.items())


def format_request(interval: int | None = None, fields=None, surfaces: dict | None = None,
                   publish_now: bool = False) -> str:
    """Çözücüye gidecek istek. Verilmeyen anahtar çözücüde değişmez."""
    parts = []
    if interval is not None:
        parts.append(f"interval {max(1, int(interval))};")
    if fields is not None:
        parts.append("fields (" + " ".join(fields) + ");")
    if surfaces is not None:
        parts.append("surfaces { " + surfaces_text(surfaces) + " }")
    if publish_now:
        parts.append("publishNow true;")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------- veri

@dataclass
class LiveSurface:
    name: str
    points: np.ndarray                      # (N, 3) float32
    faces: np.ndarray                       # VTK düzeni: [n, i0, .., n, j0, ..] int32
    n_faces: int
    fields: dict = field(default_factory=dict)      # ad -> (n_faces,) ya da (n_faces, 3) float32


@dataclass
class LiveFrame:
    time_index: int
    time: float
    gen: int
    surfaces: dict                          # ad -> LiveSurface (işlemciler birleştirilmiş)
    geometry_changed: bool = True

    def field_names(self) -> list[str]:
        names: list[str] = []
        for s in self.surfaces.values():
            for n in s.fields:
                if n not in names:
                    names.append(n)
        return names


@dataclass
class LiveStatus:
    attached: bool = False
    state: int = 0
    ranks: int = 0
    run_id: int = 0
    gen: int = 0
    publish_count: int = 0
    time_index: int = 0
    time: float = 0.0
    interval: int = 0
    message: str = ""
    request_seq: int = 0
    ack_seq: int = 0

    @property
    def running(self) -> bool:
        return self.attached and self.state == STATE_RUNNING

    @property
    def pending(self) -> bool:
        return self.request_seq != self.ack_seq


def _read_rank(mapping) -> tuple[int, float, list[LiveSurface]] | None:
    """Bir işlemcinin bloğunu tutarlı oku (seqlock). Yazım sürüyorsa None."""
    if mapping[:8] != DATA_MAGIC:
        return None
    dir_off, dir_len, base = struct.unpack_from("<QQQ", mapping, 56)
    directory = json.loads(bytes(mapping[dir_off:dir_off + dir_len]).decode("utf-8"))
    for _attempt in range(4):
        seq1 = struct.unpack_from("<Q", mapping, 32)[0]
        if seq1 & 1:
            continue
        time_index, time = struct.unpack_from("<qd", mapping, 40)
        out = []
        for s in directory["surfaces"]:
            n_points, n_faces, n_ints = s["nPoints"], s["nFaces"], s["nFaceInts"]
            points = np.frombuffer(mapping, np.float32, 3 * n_points, base + s["points"]).reshape(-1, 3).copy()
            faces = np.frombuffer(mapping, np.int32, n_ints, base + s["faces"]).copy()
            surf = LiveSurface(s["name"], points, faces, n_faces)
            for f in s["fields"]:
                n_comp = f["nComp"]
                arr = np.frombuffer(mapping, np.float32, n_faces * n_comp, base + f["offset"]).copy()
                surf.fields[f["name"]] = arr if n_comp == 1 else arr.reshape(-1, n_comp)
            out.append(surf)
        if struct.unpack_from("<Q", mapping, 32)[0] == seq1:
            return time_index, time, out
    return None


def _offset_faces(faces: np.ndarray, shift: int) -> np.ndarray:
    """VTK yüz dizisindeki nokta indekslerini kaydır (sayaç hücreleri hariç)."""
    if shift == 0 or faces.size == 0:
        return faces
    out = faces + shift
    i = 0
    n = faces.size
    while i < n:                             # yalnız sayaç konumlarını geri al
        out[i] = faces[i]
        i += 1 + int(faces[i])
    return out


def merge_surfaces(per_rank: list[list[LiveSurface]]) -> dict:
    """İşlemci parçalarını tek yüzeyde birleştir (nokta kaynağı yapılmaz: işlemci sınırı süreksiz kalır)."""
    merged: dict[str, LiveSurface] = {}
    for surfaces in per_rank:
        for s in surfaces:
            m = merged.get(s.name)
            if m is None:
                merged[s.name] = LiveSurface(s.name, s.points, s.faces, s.n_faces, dict(s.fields))
                continue
            shift = len(m.points)
            m.points = np.concatenate([m.points, s.points])
            m.faces = np.concatenate([m.faces, _offset_faces(s.faces, shift)])
            m.n_faces += s.n_faces
            for name in list(m.fields):
                if name in s.fields:
                    m.fields[name] = np.concatenate([m.fields[name], s.fields[name]])
                else:
                    del m.fields[name]
    return merged


class LiveReader:
    """Koşan çözücünün canlı alan kanalına bağlanır. Çözücüyü hiç bekletmez."""

    def __init__(self, token: str):
        self.token = token
        self._ctl = None
        self._data: list = []
        self._data_key: tuple | None = None            # (run_id, gen)
        self._last_key: tuple | None = None            # (run_id, gen, publish_count)
        self._shown_gen: tuple | None = None

    # -- bağlantı
    def attach(self) -> bool:
        if self._ctl is not None:
            return True
        try:
            ctl = open_segment(ctl_name(self.token), CTL_SIZE)
        except LiveUnavailable:
            return False
        if ctl[:8] != CTL_MAGIC:
            ctl.close()
            return False
        self._ctl = ctl
        return True

    def close(self) -> None:
        self._drop_data()
        if self._ctl is not None:
            self._ctl.close()
            self._ctl = None
        self._last_key = None
        self._shown_gen = None

    def _drop_data(self) -> None:
        for m in self._data:
            try:
                m.close()
            except (BufferError, ValueError):
                pass
        self._data = []
        self._data_key = None

    # -- durum
    def status(self) -> LiveStatus:
        if not self.attach():
            return LiveStatus()
        c = self._ctl
        _ver, ranks, run_id, state = struct.unpack_from("<IIII", c, 8)
        req_seq, _req_len = struct.unpack_from("<QI", c, 24)
        ack, gen, count, t_index, t = struct.unpack_from("<QQQqd", c, 40)
        msg_len, interval = struct.unpack_from("<II", c, 80)
        msg = bytes(c[CTL_STATUS_OFFSET:CTL_STATUS_OFFSET + min(msg_len, CTL_STATUS_MAX)]).decode("utf-8", "replace")
        return LiveStatus(True, state, ranks, run_id, gen, count, t_index, t, interval, msg, req_seq, ack)

    def solver_alive(self) -> bool:
        st = self.status()
        return st.attached and pid_alive(st.run_id)

    def remove_stale(self) -> bool:
        """Çözücü kanalı kapatmadan öldüyse (çökme / zorla sonlandırma) kalan blokları sil.

        Windows'ta bloklar son tutamaç kapanınca kendiliğinden yok olur; Linux'ta /dev/shm (RAM) içinde kalır.
        Çözücü hâlâ yaşıyorsa ya da düzgün bittiyse dokunmaz. Dönen değer: temizlik yapıldı mı.
        """
        st = self.status()
        if not st.attached or st.state != STATE_RUNNING or pid_alive(st.run_id):
            return False
        self.close()
        if not WINDOWS:
            prefix = f"OSCAR-live-{self.token}-"
            try:
                names = [n for n in os.listdir(SHM_DIR) if n.startswith(prefix)]
            except OSError:
                names = []
            for name in names:
                if name == ctl_name(self.token) or name.startswith(f"{prefix}{st.run_id}-r"):
                    unlink_segment(name)
        return True

    # -- istek
    def request(self, interval: int | None = None, fields=None, surfaces: dict | None = None,
                publish_now: bool = True) -> int:
        """Alanları / yüzeyleri / aralığı koşu sırasında değiştir. Dönen değer istek sırasıdır."""
        if not self.attach():
            raise LiveUnavailable("çözücü canlı alan kanalı açık değil")
        text = format_request(interval, fields, surfaces, publish_now).encode("utf-8")
        if len(text) > CTL_REQUEST_MAX:
            raise ValueError("canlı alan isteği çok uzun")
        c = self._ctl
        seq = struct.unpack_from("<Q", c, 24)[0]
        c[CTL_REQUEST_OFFSET:CTL_REQUEST_OFFSET + len(text)] = text
        struct.pack_into("<I", c, 32, len(text))
        struct.pack_into("<Q", c, 24, seq + 1)          # en son: çözücü bunu görünce okur
        return seq + 1

    # -- okuma
    def poll(self, force: bool = False) -> LiveFrame | None:
        """Yeni yayın varsa çerçeveyi döndürür, yoksa None."""
        st = self.status()
        if not st.attached or st.gen == 0 or st.ranks < 1:
            return None
        key = (st.run_id, st.gen, st.publish_count)
        if not force and key == self._last_key:
            return None
        data_key = (st.run_id, st.gen)
        if self._data_key != data_key:
            self._drop_data()
            maps = []
            try:
                for rank in range(st.ranks):
                    name = data_name(self.token, st.run_id, rank, st.gen)
                    head = open_segment(name, DATA_HEADER)
                    total = struct.unpack_from("<Q", head, 24)[0]
                    ok = head[:8] == DATA_MAGIC and total >= DATA_HEADER
                    head.close()
                    if not ok:
                        raise LiveUnavailable(name)
                    maps.append(open_segment(name, total))
            except LiveUnavailable:
                for m in maps:
                    m.close()
                return None                              # nesil değişiyor: sonraki turda
            self._data, self._data_key = maps, data_key
        parts, stamps = [], set()
        for m in self._data:
            got = _read_rank(m)
            if got is None:
                return None                              # yazım sürüyor: sonraki turda
            stamps.add(got[0])
            parts.append(got[2])
            time_index, time = got[0], got[1]
        if len(stamps) != 1:
            return None                                  # işlemciler aynı adımda değil: sonraki turda
        frame = LiveFrame(time_index, time, st.gen, merge_surfaces(parts),
                          geometry_changed=self._shown_gen != data_key)
        self._last_key, self._shown_gen = key, data_key
        return frame


COMPONENTS = {"x": 0, "y": 1, "z": 2}

def save_frame(frame: "LiveFrame", path) -> None:
    """Son canlı kareyi (kesit geometrisi + alanlar) vakaya yaz: pencere yeniden açılınca aynen gösterilir."""
    arrays = {"_meta": np.array([frame.time_index, frame.time], dtype=np.float64)}
    names = []
    for i, (name, s) in enumerate(frame.surfaces.items()):
        names.append(name)
        arrays[f"s{i}_points"] = np.asarray(s.points, np.float32)
        arrays[f"s{i}_faces"] = np.asarray(s.faces, np.int32)
        arrays[f"s{i}_n"] = np.array([s.n_faces], np.int64)
        fields = list(s.fields)
        arrays[f"s{i}_fields"] = np.array(fields)
        for j, f in enumerate(fields):
            arrays[f"s{i}_f{j}"] = np.asarray(s.fields[f], np.float32)
    arrays["_names"] = np.array(names)
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp.npz")
    np.savez_compressed(tmp, **arrays)
    os.replace(tmp, path)


def load_frame(path) -> "LiveFrame | None":
    """save_frame ile yazılmış kareyi oku; dosya yok ya da bozuksa None."""
    try:
        with np.load(Path(path), allow_pickle=False) as z:
            meta = z["_meta"]
            surfaces = {}
            for i, name in enumerate(z["_names"].tolist()):
                fields = {f: z[f"s{i}_f{j}"] for j, f in enumerate(z[f"s{i}_fields"].tolist())}
                surfaces[name] = LiveSurface(name, z[f"s{i}_points"], z[f"s{i}_faces"],
                                             int(z[f"s{i}_n"][0]), fields)
    except (OSError, KeyError, ValueError):
        return None
    return LiveFrame(time_index=int(meta[0]), time=float(meta[1]), gen=-1, surfaces=surfaces,
                     geometry_changed=True)


LIVE_ALL = "*"          # display key: every published field side by side

# Normalized progress variable c = (C - C_u) / (C_b - C_u) in [0, 1]: the FGM solvers compute it in every cell
# at the local mixture fraction and variance (FGMCombustion) and keep it as a registered field.
PROGRESS_NORM = "cNorm"
FIELD_LABELS = {PROGRESS_NORM: "cNorm (normalized progress variable)"}
FIXED_RANGES = {PROGRESS_NORM: (0.0, 1.0)}


def publishable_fields(solution_fields: list[str]) -> list[str]:
    """Fields the solver can publish: the solution fields and, for FGM, the normalized progress variable."""
    out = list(solution_fields)
    if "C" in out and "Zmean" in out and PROGRESS_NORM not in out:
        out.insert(out.index("C") + 1, PROGRESS_NORM)
    return out


def color_range(key: str, arrays) -> tuple[float, float]:
    """Automatic colour range of a display key: fixed for bounded fields, otherwise the data range."""
    if key in FIXED_RANGES:
        return FIXED_RANGES[key]
    arrays = list(arrays)
    return min(float(np.nanmin(a)) for a in arrays), max(float(np.nanmax(a)) for a in arrays)


def display_keys(frame: LiveFrame) -> list[tuple[str, str]]:
    """Gösterilebilir büyüklükler: [(anahtar, etiket)]. Vektör alanı: büyüklük ve bileşenler."""
    out, seen = [], set()
    for s in frame.surfaces.values():
        for name, values in s.fields.items():
            if name in seen:
                continue
            seen.add(name)
            if values.ndim == 1:
                out.append((name, FIELD_LABELS.get(name, name)))
            else:
                out.append((name, f"{name} magnitude"))
                out += [(f"{name}:{c}", f"{name} {c}") for c in COMPONENTS]
    return out


def display_values(surface: LiveSurface, key: str) -> np.ndarray | None:
    """Yüzeyde gösterilecek skaler (yüz başına). "U" = vektör büyüklüğü, "U:x" = bileşen."""
    name, _, comp = key.partition(":")
    values = surface.fields.get(name)
    if values is None:
        return None
    if values.ndim == 1:
        return values
    if comp:
        return values[:, COMPONENTS[comp]]
    return np.sqrt((values.astype(np.float64) ** 2).sum(axis=1)).astype(np.float32)


def to_polydata(surface: LiveSurface):
    """LiveSurface -> pyvista.PolyData (alanlar hücre verisi)."""
    import pyvista as pv
    mesh = pv.PolyData(np.asarray(surface.points, dtype=np.float32),
                       faces=np.asarray(surface.faces, dtype=np.int64)) if surface.n_faces else pv.PolyData()
    for name, values in surface.fields.items():
        mesh.cell_data[name] = values
    return mesh


# ---------------------------------------------------------------- yazar (test / çözücüsüz deneme)

class LiveWriter:
    """Çözücü eklentisinin yazdığı düzeni Python'dan yazar. Gerçek koşuda kullanılmaz."""

    def __init__(self, token: str, ranks: int = 1, run_id: int | None = None, interval: int = 100):
        self.token, self.ranks = token, ranks
        self.run_id = os.getpid() if run_id is None else run_id
        self.gen = 0
        self.count = 0
        self._layout: list = []
        self._names: list[str] = []
        self._data: list = []
        self._ctl = create_segment(ctl_name(token), CTL_SIZE)
        self._ack = struct.unpack_from("<Q", self._ctl, 24)[0]
        self._ctl[:] = bytes(CTL_SIZE)
        self._ctl[:8] = CTL_MAGIC
        struct.pack_into("<III", self._ctl, 8, 1, ranks, self.run_id)
        struct.pack_into("<Q", self._ctl, 24, self._ack)
        struct.pack_into("<Q", self._ctl, 40, self._ack)
        struct.pack_into("<I", self._ctl, 84, interval)
        struct.pack_into("<I", self._ctl, 20, STATE_RUNNING)

    def set_geometry(self, per_rank: list[list[LiveSurface]]) -> None:
        """Yeni nesil: her işlemci için yüzey listesi (alan dizileri yerleşimi belirler)."""
        self._close_data()
        self.gen += 1
        self._layout = []
        for rank, surfaces in enumerate(per_rank):
            rel, entries, placed = 0, [], []
            for s in surfaces:
                p_off = rel
                rel += _align8(12 * len(s.points))
                f_off = rel
                rel += _align8(4 * len(s.faces))
                fields = []
                for name, values in s.fields.items():
                    n_comp = 1 if values.ndim == 1 else values.shape[1]
                    fields.append({"name": name, "nComp": n_comp, "offset": rel})
                    rel += _align8(4 * s.n_faces * n_comp)
                entries.append({"name": s.name, "nPoints": len(s.points), "nFaces": s.n_faces,
                                "nFaceInts": len(s.faces), "points": p_off, "faces": f_off, "fields": fields})
                placed.append((s, p_off, f_off, fields))
            directory = json.dumps({"surfaces": entries}).encode("utf-8")
            base = _align8(DATA_HEADER + len(directory))
            total = base + rel
            name = data_name(self.token, self.run_id, rank, self.gen)
            m = create_segment(name, total)
            m[:DATA_HEADER] = bytes(DATA_HEADER)
            m[:8] = DATA_MAGIC
            struct.pack_into("<IIQQ", m, 8, 1, rank, self.gen, total)
            struct.pack_into("<QQQ", m, 56, DATA_HEADER, len(directory), base)
            m[DATA_HEADER:DATA_HEADER + len(directory)] = directory
            for s, p_off, f_off, _fields in placed:
                pts = np.asarray(s.points, np.float32).tobytes()
                m[base + p_off:base + p_off + len(pts)] = pts
                conn = np.asarray(s.faces, np.int32).tobytes()
                m[base + f_off:base + f_off + len(conn)] = conn
            self._data.append(m)
            self._names.append(name)
            self._layout.append((base, placed))

    def publish(self, time_index: int, time: float, per_rank: list[list[LiveSurface]] | None = None,
                hold_odd: bool = False) -> None:
        """Alan değerlerini yaz. `hold_odd` seqlock'u tek bırakır (yarım yazım testi)."""
        for rank, m in enumerate(self._data):
            base, placed = self._layout[rank]
            seq = struct.unpack_from("<Q", m, 32)[0]
            odd = seq | 1
            struct.pack_into("<Q", m, 32, odd)
            for i, (s, _p, _f, fields) in enumerate(placed):
                src = per_rank[rank][i] if per_rank is not None else s
                for f in fields:
                    raw = np.asarray(src.fields[f["name"]], np.float32).tobytes()
                    m[base + f["offset"]:base + f["offset"] + len(raw)] = raw
            struct.pack_into("<qd", m, 40, time_index, time)
            if not hold_odd:
                struct.pack_into("<Q", m, 32, odd + 1)
        self.count += 1
        struct.pack_into("<qd", self._ctl, 64, time_index, time)
        struct.pack_into("<Q", self._ctl, 56, self.count)
        struct.pack_into("<Q", self._ctl, 48, self.gen)

    def take_request(self) -> str | None:
        """GUI isteği varsa metnini döndür ve onayla."""
        seq = struct.unpack_from("<Q", self._ctl, 24)[0]
        if seq == self._ack:
            return None
        n = struct.unpack_from("<I", self._ctl, 32)[0]
        text = bytes(self._ctl[CTL_REQUEST_OFFSET:CTL_REQUEST_OFFSET + n]).decode("utf-8")
        self._ack = seq
        struct.pack_into("<Q", self._ctl, 40, seq)
        return text

    def _close_data(self) -> None:
        for m, name in zip(self._data, self._names):
            m.close()
            unlink_segment(name)
        self._data, self._names = [], []

    def close(self, ended: bool = True) -> None:
        if self._ctl is None:
            return
        if ended:
            struct.pack_into("<I", self._ctl, 20, STATE_ENDED)
        self._close_data()
        self._ctl.close()
        self._ctl = None
        unlink_segment(ctl_name(self.token))
