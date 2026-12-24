"""Çok bölgeli (CHT) ağ için bölge önerisi: her CAD katısı akışkan mı, katı mı; adı ne olsun (Qt'siz ve VTK'siz;
pencere ve MCP sunucusu ortak kullanır; numpy yalnız contacts içinde).

Kanıt sırası: (1) giriş / çıkış yüzü taşıyan katı akışkandır; (2) CAD adındaki sözcük (gaz, fluid, metal, duvar ...);
(3) bilinen akışkana değen katı metaldir; (4) kalan gruplarda şekil: boştaki yüzleri düz olan (giriş / çıkış gibi), daha
kalın, komşusunu saran ya da büyük hacim.  Sonuç öneridir: nedeni ve emin olunup olunmadığı birlikte döner."""
import re

_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
_FLUID = frozenset("""fluid fluids fluide akiskan akis akisi gas gases gaz gazi hava havasi air flow flowpath water su suyu yakit yakiti fuel
    coolant sogutucu steam buhar oil yag plenum passage freestream farfield enclosure""".split())
_SOLID = frozenset("""metal metali metals steel celik aluminum aluminium aluminyum copper bakir inconel hastelloy titanium titanyum
    haynes seramik ceramic wall walls duvar duvari cidar sac liner gomlek gomlegi dome kubbe swirler swirleri vane blade kanat kanadi
    kanatcik fin casing housing muhafaza plate plaka levha pipe boru tube insulation yalitim nozzle nozul injector enjektor flange flans
    heatsink""".split())
_SOLID_WEAK = frozenset(("solid", "kati"))  # the default body name of many CAD programs: counts only beside a named fluid
FLUID_FACES = ("inlet", "outlet", "giris", "cikis", "inflow", "outflow")


def _words(name):
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name).translate(_FOLD))
    return [w for w in re.split(r"[^a-z]+", t.lower()) if w]


def _parts(name):
    """The name levels, own name first ('Shapes/assembly/part'); OpenCASCADE's filler names are left out."""
    return [p.strip() for p in reversed(str(name or "").split("/")) if p.strip() and "STEP translator" not in p and p.strip() != "Shapes"]


def name_type(name):
    """('fluid' | 'solid' | 'weak' | '', word, both kinds present) of one name; the last telling word decides
    ('hava kanalı duvarı' is a wall)."""
    kind, word, seen = "", "", set()
    for w in _words(name):
        k = "fluid" if w in _FLUID else "solid" if w in _SOLID else "weak" if w in _SOLID_WEAK else ""
        if k and not (k == "weak" and kind):
            kind, word = k, w
            seen.add("solid" if k == "weak" else k)
    return kind, word, len(seen) > 1


def contacts_from_faces(faces, facevol):
    """Contacts from the face table only (no triangles): faces shared by two solids and pairs of equal faces (same area and
    centre).  Partly overlapping faces are not seen.  faces: {id: {type, area, com}}; facevol: {id: [solids]}."""
    area, touch, free, flat = {}, {}, {}, {}
    ids = sorted((f for f in faces if facevol.get(f)), key=lambda f: faces[f]["area"])
    mate = {f: [v for v in facevol[f]] for f in ids}
    for i, f in enumerate(ids):
        a = faces[f]["area"]
        for g in ids[i + 1:]:
            if faces[g]["area"] > a * 1.005:
                break
            if set(facevol[f]) != set(facevol[g]) and max(abs(x - y) for x, y in zip(faces[f]["com"], faces[g]["com"])) < 2e-3 * a ** 0.5:
                mate[f] += facevol[g]
                mate[g] += facevol[f]
    for f in ids:
        a = faces[f]["area"]
        for v in facevol[f]:
            area[v] = area.get(v, 0.0) + a
            others = set(mate[f]) - {v}
            for o in others:
                t = touch.setdefault(v, {})
                t[o] = t.get(o, 0.0) + a
            if not others:
                free[v] = free.get(v, 0.0) + a
                flat[v] = flat.get(v, 0.0) + (a if str(faces[f]["type"]).lower().startswith("plane") else 0.0)
    return {v: {"area": a, "touch": {o: x / a for o, x in touch.get(v, {}).items()} if a > 0 else {},
                "free": free.get(v, 0.0) / a if a > 0 else 0.0,
                "freeFlat": flat.get(v, 0.0) / free[v] if free.get(v) else 0.0} for v, a in area.items()}


def contacts(pts, tris, face, faces, facevol, ids, n=600):
    """The same measured on the CAD display triangles, partly overlapping faces included: how much of each solid's surface
    lies on another solid.  pts, tris, face: points, triangles and CAD face per triangle; ids: the meshed solids."""
    import numpy as np
    pts, tris, face = np.asarray(pts, float), np.asarray(tris), np.asarray(face)
    order = np.argsort(face, kind="stable")
    tags, first = np.unique(face[order], return_index=True)
    rows = dict(zip(tags.tolist(), np.split(order, first[1:])))
    A, U, V = (pts[tris[:, k]] for k in range(3))
    U, V = U - A, V - A
    N = np.cross(U, V)
    area = np.linalg.norm(N, axis=1) / 2
    of = {v: [f for f in rows if v in facevol.get(f, ())] for v in ids}
    box = {f: (pts[tris[r]].min((0, 1)), pts[tris[r]].max((0, 1))) for f, r in rows.items()}
    S = {}
    for v, fs in of.items():
        r = np.concatenate([rows[f] for f in fs]) if fs else np.zeros(0, int)
        r = r[area[r] > 0]
        if not len(r):
            continue
        # points at equal area steps: the same ones in every run
        g = np.arange(n)
        t = r[np.searchsorted(np.cumsum(area[r]) / area[r].sum(), (g + 0.5) / n).clip(max=len(r) - 1)]
        r1, r2 = np.sqrt((g * 0.7548776662466927 + 0.5) % 1.0), (g * 0.5698402909980532 + 0.5) % 1.0
        S[v] = {"q": A[t] + (r1 * (1 - r2))[:, None] * U[t] + (r1 * r2)[:, None] * V[t], "n": N[t] / (2 * area[t])[:, None],
                "flat": np.array([str(faces[f]["type"]).lower().startswith("plane") for f in face[t].tolist()]),
                "area": float(area[r].sum()), "size": float(np.linalg.norm(
                    np.max([box[f][1] for f in fs], 0) - np.min([box[f][0] for f in fs], 0)))}
    out = {}
    for v, a in S.items():
        hit, touch = np.zeros(n, bool), {}
        for o, b in S.items():
            if o == v:
                continue
            tol, on = 2e-3 * min(a["size"], b["size"]), np.zeros(n, bool)
            for f in of[o]:
                lo, hi = box[f]
                i = np.flatnonzero(~on & ((a["q"] > lo - tol) & (a["q"] < hi + tol)).all(1))
                r = rows[f][area[rows[f]] > 0]
                for part in np.array_split(i, len(i) * len(r) // 2000000 + 1) if len(i) and len(r) else ():
                    d = a["q"][part][:, None] - A[r][None]
                    nn = N[r] / (4 * area[r] ** 2)[:, None]  # barycentric coordinates of the projection on every triangle
                    c1 = np.einsum("ijk,jk->ij", d, np.cross(V[r], nn))
                    c2 = np.einsum("ijk,jk->ij", d, np.cross(nn, U[r]))
                    dist = np.abs(np.einsum("ijk,jk->ij", d, N[r])) / (2 * area[r])
                    par = np.abs(a["n"][part] @ (N[r] / (2 * area[r])[:, None]).T) > 0.7
                    on[part] |= ((c1 > -0.02) & (c2 > -0.02) & (c1 + c2 < 1.02) & (dist < tol) & par).any(1)
            if on.any():
                touch[o] = float(on.mean())
                hit |= on
        out[v] = {"area": a["area"], "touch": touch, "free": float((~hit).mean()),
                  "freeFlat": float(a["flat"][~hit].mean()) if not hit.all() else 0.0}
    return out


def read_cad_vtk(path):
    """(points, triangles, CAD face of every triangle) of the cad.vtk that polyMesher --tessellate writes."""
    import numpy as np
    out = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            p = line.split()
            if p[:1] == ["POINTS"]:
                out["pts"] = np.loadtxt(fh, max_rows=int(p[1]), ndmin=2)
            elif p[:1] == ["POLYGONS"]:
                out["tris"] = np.loadtxt(fh, max_rows=int(p[1]), ndmin=2, dtype=int)[:, 1:]
            elif p[:2] == ["SCALARS", "face"]:
                next(fh)
                out["face"] = np.loadtxt(fh, max_rows=len(out["tris"]), dtype=int, ndmin=1)
                break
    return out["pts"], out["tris"], out["face"]


def touching(contact):
    """{solid: set of the solids it touches} (symmetric; a contact below 0.1 % of the surface is an accident)."""
    out = {v: set() for v in contact}
    for v, c in contact.items():
        for o, share in c["touch"].items():
            if share > 1e-3 and o in out:
                out[v].add(o)
                out[o].add(v)
    return out


def _shape_score(v, group, vol, contact, near):
    """How much the shape of solid v says 'fluid' within a group of touching solids, with the reasons."""
    c, s, why = contact[v], 0.0, []
    mates = [o for o in near[v] if o in group]
    if mates and c["free"] > 0 and c["freeFlat"] > 0.98 and any(contact[o]["free"] > 0 and contact[o]["freeFlat"] < 0.98 for o in mates):
        s += 2
        why.append("boştaki yüzleri düz (giriş / çıkış gibi), kalanı öbür katıya değiyor")
    thick = {o: 2 * vol[o] / contact[o]["area"] for o in group if contact[o]["area"] > 0}
    if mates and v in thick and all(thick[v] > 2 * thick.get(o, 0) for o in mates):
        s += 1
        why.append("değdiği katı daha ince cidarlı")
    if any(contact[o]["free"] < 0.02 for o in mates) and c["free"] >= 0.02:
        s += 1
        why.append("içindeki katıyı bütünüyle sarıyor")
    if vol[v] >= max(vol[o] for o in group):
        s += 0.5
        why.append("gruptaki en büyük hacim")
    return s, why


def suggest(volumes, names, facevol, zones=(), labels=None, contact=None):
    """[{volume, name, type, sure, why}] for every solid.  volumes: [(id, volume)]; names: {id: CAD name}; facevol: {face:
    [solids]}; zones: [{type, faces}] of the project; labels: {face: STEP face name}; contact: contacts_from_faces or the
    measured one of pmgui.cht.  Touching fluids get one region name (the mesher needs them in one region)."""
    vol = dict(volumes)
    contact = {v: (contact or {}).get(v) or {"area": 0.0, "touch": {}, "free": 0.0, "freeFlat": 0.0} for v in vol}
    near = touching(contact)
    io = {f for z in zones for f in z["faces"] if z["type"] in ("inlet", "outlet")}
    io |= {f for f, t in (labels or {}).items() if any(w.startswith(FLUID_FACES) for w in _words(t))}
    has_io = {v for f in io for v in facevol.get(f, ()) if len(facevol.get(f, ())) == 1}
    named = {}
    for v in vol:
        for k, p in enumerate(_parts(names.get(v))):
            kind, word, both = name_type(p)
            if kind:
                named[v] = (kind, word, both, k)
                break
    any_fluid = has_io or any(n[0] == "fluid" for n in named.values())
    typ, sure, why = {}, {}, {}

    def put(v, t, ok, text):
        typ[v], sure[v], why[v] = t, ok, text

    for v in vol:
        n = named.get(v)
        if n and n[0] == "weak":
            n = ("solid", *n[1:]) if any_fluid else None
        if v in has_io:
            clash = n and n[0] == "solid"
            put(v, "fluid", not clash, "giriş / çıkış yüzü taşıyor" + (f", ama adında '{n[1]}' geçiyor" if clash else ""))
        elif n:
            put(v, n[0], not n[2], (f"adında '{n[1]}' geçiyor" if n[3] == 0 else f"montaj adında '{n[1]}' geçiyor")
                + (" (adda hem akışkan hem katı sözcüğü var)" if n[2] else ""))
    for v in vol:
        if v not in typ:
            fl = sorted(o for o in near[v] if typ.get(o) == "fluid")
            if fl:
                put(v, "solid", True, f"akışkan olan {fl[0]} numaralı katıya değiyor")
    def behind(v):
        """A solid that touches no fluid: the gas on the other side of a thin wall, else metal."""
        wall = [o for o in near[v] if typ.get(o) == "solid" and vol[o] / contact[o]["area"] * 2 < vol[v] / contact[v]["area"]]
        if wall:
            put(v, "fluid", False, f"ince cidarlı {wall[0]} numaralı katının öbür tarafında")
        else:
            put(v, "solid", False, "akışkana değil, katıya değiyor")

    todo = [v for v in vol if v not in typ]
    while todo:
        group, stack = set(), [todo[0]]  # solids connected by contact
        while stack:
            v = stack.pop()
            if v not in group:
                group.add(v)
                stack += near[v]
        open_ = [v for v in todo if v in group]
        if len(group) == 1:
            put(open_[0], "solid" if any(t == "fluid" for t in typ.values()) else "fluid", False, "adı bir şey söylemiyor ve öbür katılara değmiyor")
        elif any(typ.get(v) == "fluid" for v in group):  # behind another solid
            for v in open_:
                behind(v)
        else:
            score = {v: _shape_score(v, group, vol, contact, near) for v in open_}
            best = max(open_, key=lambda v: (score[v][0], vol[v], -v))
            rest = [score[v][0] for v in open_ if v != best]
            if len(open_) < len(group) and not rest:
                put(best, "fluid", True, "değdiği katılar metal")
            else:
                ok = score[best][0] >= 2 and (not rest or score[best][0] - max(rest) >= 1.5)
                put(best, "fluid", ok, "şeklinden: " + (", ".join(score[best][1]) or "ayırt edici bir özellik yok"))
            for v in open_:
                if v != best:
                    if best in near[v]:
                        put(v, "solid", sure[best], f"akışkan sayılan {best} numaralı katıya değiyor")
            for v in open_:
                if v not in typ:
                    behind(v)
        todo = [v for v in vol if v not in typ]
    out, used, joined = [], set(), {}
    for v in vol:
        if v in joined:
            r = dict(joined[v], volume=v, why=why[v] + f"; {joined[v]['volume']} numaralı akışkana değdiği için aynı bölgede", sure=sure[v])
            out.append(r)
            continue
        own = next((p for p in _parts(names.get(v))), "")
        base = _region_name(own) or ("akiskan" if typ[v] == "fluid" else "kati") + f"_{v}"
        name, k = base, 2
        while name in used:
            name, k = f"{base}_{k}", k + 1
        used.add(name)
        r = {"volume": v, "name": name, "type": typ[v], "sure": sure[v], "why": why[v]}
        out.append(r)
        if typ[v] == "fluid":
            stack = [v]
            while stack:
                for o in near[stack.pop()]:
                    if o != v and typ[o] == "fluid" and o not in joined:
                        joined[o] = r
                        stack.append(o)
    return out


def _region_name(text):
    t = re.sub(r"[^A-Za-z0-9_]+", "_", str(text).translate(_FOLD)).strip("_")
    if t and not t[0].isalpha():
        t = "bolge_" + t
    return t + "_" if t in ("polyMesh", "region0") else t


def hint(volumes, contact):
    """Text proposing the multi-region mesh ('' = no reason to): several solids, some of them touching."""
    near = touching({v: contact[v] for v, _ in volumes if v in contact})
    n = sum(bool(x) for x in near.values())
    if n < 2:
        return ""
    return (f"{len(volumes)} katının {n} tanesi birbirine değiyor. Metal ile gazı birlikte ağlamak istiyorsanız çok bölgeli (CHT) ağ "
            "kullanın; polyMesher hangi katının akışkan olduğunu önerir.")
