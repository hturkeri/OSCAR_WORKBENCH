"""Fluent CFF face/node volume mesh -> OpenFOAM ASCII polyMesh.

No Fluent runtime is required. Source files and existing polyMesh are never modified.
Only conformal 3-D volume topology is accepted; unsupported couplings fail closed.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass

import h5py
import numpy as np


class MeshError(ValueError):
    pass


def integer(obj, key, default=None):
    value = obj.attrs.get(key, default)
    if value is None:
        raise MeshError(f"Missing attribute {obj.name}:{key}")
    return int(np.asarray(value).reshape(-1)[0])


def string(value):
    value = np.asarray(value).reshape(-1)[0]
    return value.decode('utf-8').rstrip('\0') if isinstance(value, bytes) else str(value)


def sections(group):
    return sorted(group.values(), key=lambda x: integer(x, 'minId'))


def interval(obj):
    lo, hi = integer(obj, 'minId'), integer(obj, 'maxId')
    if lo < 1 or hi < lo:
        raise MeshError(f"Invalid ID range in {obj.name}: {lo}..{hi}")
    return lo, hi


def ranges(group, total, offset=0):
    result, cursor = [], offset + 1
    for section in sections(group):
        lo, hi = interval(section)
        if lo != cursor:
            raise MeshError(f"Gap/overlap in {group.name} at ID {cursor}")
        result.append((section, lo-offset-1, hi-offset))
        cursor = hi + 1
    if cursor != offset + total + 1:
        raise MeshError(f"Incomplete {group.name}: expected {total} entries")
    return result


def vector(group, total, offset, allow_missing=False):
    out = np.zeros(total, dtype=np.int64)
    covered = np.zeros(total, dtype=bool)
    for section in sections(group):
        lo, hi = interval(section)
        a, b = lo-offset-1, hi-offset
        data = np.asarray(section, dtype=np.int64).reshape(-1)
        if a < 0 or b > total or len(data) != b-a or np.any(covered[a:b]):
            raise MeshError(f"Invalid or overlapping connectivity section {section.name}")
        out[a:b], covered[a:b] = data, True
    if not allow_missing and not np.all(covered):
        raise MeshError(f"Missing connectivity in {group.name}")
    return out


def safe_name(name, zone_id, used):
    base = re.sub(r'[^A-Za-z0-9_]', '_', name).strip('_') or f'zone_{zone_id}'
    if base[0].isdigit():
        base = 'zone_' + base
    result = base if base not in used else f'{base}_{zone_id}'
    while result in used:
        result += '_'
    used.add(result)
    return result


def zones(group, count, offset):
    n = len(group['id'])
    raw = [string(v) for v in group['name'][...].reshape(-1)]
    names = raw[0].split(';') if len(raw) == 1 else raw
    if len(names) == n+1 and names[-1] == '':
        names.pop()
    if len(names) != n:
        raise MeshError(f"Zone name count mismatch: {group.name}")
    result, seen, used = [], np.zeros(count, dtype=bool), set()
    for i, name in enumerate(names):
        z = {key: int(group[key][i]) for key in
             ('id', 'minId', 'maxId', 'zoneType', 'childZoneId', 'shadowZoneId', 'cellType', 'faceType')
             if key in group}
        z.update(original_name=name, name=safe_name(name, z['id'], used))
        a, b = z['minId']-offset-1, z['maxId']-offset
        if a < 0 or b > count or b < a or np.any(seen[a:b]):
            raise MeshError(f"Invalid/overlapping zone {name}")
        seen[a:b] = True
        z.update(start=a, stop=b)
        if z.get('childZoneId', 0) != 0:
            raise MeshError(f"Refinement parent/child zone is unsupported: {name}")
        result.append(z)
    if not np.all(seen):
        raise MeshError(f"Zone ranges do not cover {group.name}")
    return result


@dataclass
class Mesh:
    points: np.ndarray
    counts: np.ndarray
    offsets: np.ndarray
    nodes: np.ndarray
    c0: np.ndarray
    c1: np.ndarray
    cell_count: int
    face_zones: list
    cell_zones: list
    units: str
    scale: float
    source_point_count: int
    shadow: np.ndarray
    periodic_settings: dict


UNIT_SCALE = {'m': 1., 'mm': .001, 'cm': .01, 'km': 1000.,
              'in': .0254, 'inch': .0254, 'ft': .3048, 'um': 1e-6}


def read_mesh(path, scale=None):
    with h5py.File(path, 'r') as f:
        if 'meshes' not in f or len(f['meshes']) != 1:
            raise MeshError('Expected exactly one CFF mesh')
        m = next(iter(f['meshes'].values()))
        if integer(m, 'dimension') != 3:
            raise MeshError('Only 3-D volume meshes are supported (2-D requires extrusion)')
        nc, nf, npnt = (integer(m, k+'Count') for k in ('cell', 'face', 'node'))
        if nc <= 0:
            raise MeshError('Surface-only mesh: no volume cells. Generate a volume mesh in Fluent first.')
        co, fo, no = (integer(m, k+'Offset', 0) for k in ('cell', 'face', 'node'))
        for entity in ('cells', 'faces'):
            if entity not in m:
                raise MeshError(f'Missing {entity}')
            unexpected = set(m[entity]) - ({'zoneTopology', 'ctype', 'partition'} if entity == 'cells'
                                        else {'zoneTopology', 'nodes', 'c0', 'c1', 'shadow'})
            if unexpected:
                raise MeshError(f'Unsupported {entity} topology datasets: {sorted(unexpected)}')
        units = string(m.attrs.get('units', 'm')).strip().lower()
        if scale is None:
            if units not in UNIT_SCALE:
                raise MeshError(f'Unknown units {units!r}; specify --scale explicitly')
            scale = UNIT_SCALE[units]
        if not math.isfinite(scale) or scale <= 0:
            raise MeshError('Scale must be finite and positive')
        pts = np.empty((npnt, 3), dtype=np.float64)
        for s, a, b in ranges(m['nodes/coords'], npnt, no):
            if s.shape != (b-a, 3):
                raise MeshError(f'Unexpected coordinate shape {s.name}: {s.shape}')
            pts[a:b] = s[...]
        pts *= scale
        if not np.isfinite(pts).all():
            raise MeshError('Non-finite node coordinates')
        counts = np.empty(nf, dtype=np.int64)
        node_parts = []
        for s, a, b in ranges(m['faces/nodes'], nf, fo):
            ns = np.asarray(s['nnodes'], dtype=np.int64).reshape(-1)
            nd = np.asarray(s['nodes'], dtype=np.int64).reshape(-1)
            if len(ns) != b-a or np.any(ns < 3) or int(ns.sum()) != len(nd):
                raise MeshError(f'Invalid polygon connectivity {s.name}')
            counts[a:b] = ns
            node_parts.append(nd - no - 1)
        nodes = np.concatenate(node_parts)
        if np.any(nodes < 0) or np.any(nodes >= npnt):
            raise MeshError('Face references an undefined node')
        offsets = np.r_[0, np.cumsum(counts)]
        c0 = vector(m['faces/c0'], nf, fo)
        c1 = vector(m['faces/c1'], nf, fo, allow_missing=True) if 'c1' in m['faces'] else np.zeros(nf, dtype=np.int64)
        for c in (c0, c1):
            present = c != 0
            c[present] -= co
            if np.any(c[present] < 1) or np.any(c[present] > nc):
                raise MeshError('Face references an undefined cell')
        fz = zones(m['faces/zoneTopology'], nf, fo)
        cz = zones(m['cells/zoneTopology'], nc, co)
        shadow = np.full(nf, -1, dtype=np.int64)
        if 'shadow' in m['faces']:
            raw = vector(m['faces/shadow'], nf, fo, allow_missing=True)
            present = raw != 0
            shadow[present] = raw[present]-fo-1
            if np.any(shadow[present] < 0) or np.any(shadow[present] >= nf):
                raise MeshError('Periodic shadow references an undefined face')
        settings = {}
        if 'settings/Thread Variables' in f:
            text = string(f['settings/Thread Variables'][...])
            blocks = list(re.finditer(r'\(39\s+\(\s*(\d+)\s+[^\s)]+\s+', text))
            for i, block in enumerate(blocks):
                body = text[block.end():blocks[i+1].start() if i+1 < len(blocks) else len(text)]
                settings[int(block[1])] = dict(re.findall(
                    r'\((angular\?|ai|aj|ak|x-origin|y-origin|z-origin|p-jump)\s*\.\s*([^\s)]+)', body))
    return Mesh(pts, counts, offsets, nodes, c0, c1, nc, fz, cz, units, scale, npnt, shadow, settings)


def outward_vertices(mesh, face):
    ids = mesh.nodes[mesh.offsets[face]:mesh.offsets[face+1]]
    return mesh.points[ids[::-1] if mesh.c0[face] else ids]


def rigid_fit(p, q):
    pc, qc = p.mean(axis=0), q.mean(axis=0)
    u, _, vt = np.linalg.svd((p-pc).T @ (q-qc))
    r = vt.T @ u.T
    if np.linalg.det(r) < 0:
        vt[-1] *= -1
        r = vt.T @ u.T
    return r, qc-r@pc


def fit_periodic(mesh, a, b, settings):
    """Verify every paired polygon, including opposing winding and vertex anchors."""
    pa = [outward_vertices(mesh, int(i)) for i in a]
    pb = [outward_vertices(mesh, int(i)) for i in b]
    if any(len(p) != len(q) for p, q in zip(pa, pb)):
        raise MeshError('Periodic paired faces have different vertex counts')
    p = np.array([v.mean(axis=0) for v in pa])
    q = np.array([v.mean(axis=0) for v in pb])
    # Absolute tolerance is tied to patch size, with a floating-point floor.
    size = max(float(np.linalg.norm(np.ptp(np.concatenate(pa), axis=0))), 1e-30)
    tol = max(size*1e-7, float(np.max(np.abs(mesh.points)))*1e-13, 1e-14)
    angular = settings.get('angular?') == '#t'
    origin = np.array([float(settings.get(k, 0)) for k in ('x-origin','y-origin','z-origin')])*mesh.scale
    axis = np.array([float(settings.get(k, 0)) for k in ('ai','aj','ak')])
    if angular and np.linalg.norm(axis) == 0:
        raise MeshError('Periodic rotation has a zero axis')
    if angular:
        axis /= np.linalg.norm(axis)
    if abs(float(settings.get('p-jump', 0))) > 0:
        raise MeshError('Nonzero Fluent periodic pressure jump needs a jump boundary, not plain cyclic')

    def verify(r, t):
        if np.max(np.linalg.norm(p@r.T+t-q, axis=1)) > tol:
            return None
        if angular and (np.linalg.norm(r@axis-axis) > 1e-7 or
                        np.linalg.norm(r@origin+t-origin) > tol):
            return None
        rotations = []
        for x, y in zip(pa, pb):
            x = x@r.T+t
            candidates = np.flatnonzero(np.linalg.norm(y-x[0], axis=1) <= tol)
            found = next((int(j) for j in candidates
                          if np.max(np.linalg.norm(x-y[(j-np.arange(len(y))) % len(y)],axis=1)) <= tol), None)
            if found is None:
                return None
            rotations.append(found)
        return rotations

    translation = q.mean(axis=0)-p.mean(axis=0)
    rotations = verify(np.eye(3), translation) if not angular else None
    if rotations is not None:
        return {'transform':'translational', 'separationVector':translation.tolist()}, rotations
    candidates = []
    if np.linalg.matrix_rank(p-p.mean(axis=0), tol=tol) >= 2:
        candidates.append(rigid_fit(p, q))
    # Rank-deficient/single-face patches require the polygon vertices as well.
    else:
        for j in range(len(pa[0])):
            target = pb[0][(j-np.arange(len(pb[0]))) % len(pb[0])]
            candidates.append(rigid_fit(np.vstack((p,pa[0])), np.vstack((q,target))))
    valid = []
    for r, t in candidates:
        shifts = verify(r, t)
        if shifts is None:
            continue
        if any(np.linalg.norm(r-prev[0]) < 1e-8 and np.linalg.norm(t-prev[1]) <= tol for prev in valid):
            continue
        valid.append((r,t,shifts))
    if len(valid) != 1:
        raise MeshError('Periodic geometry has no unique rigid match; verify shadow mapping and rotation axis/centre')
    r, t, rotations = valid[0]
    _, _, vt = np.linalg.svd(np.eye(3)-r)
    direction = vt[-1]
    direction /= np.linalg.norm(direction)
    centre = np.linalg.lstsq(np.eye(3)-r, t, rcond=1e-10)[0]
    if np.linalg.norm((np.eye(3)-r)@centre-t) > tol:
        raise MeshError('Helical/screw periodicity cannot be represented by an OpenFOAM cyclic rotation')
    if angular:
        direction, centre = axis, origin
    angle = math.degrees(math.acos(float(np.clip((np.trace(r)-1)/2, -1, 1))))
    if angle < 1e-6:
        raise MeshError('Degenerate periodic rotation')
    return {'transform':'rotational','rotationAxis':direction.tolist(),
            'rotationCentre':centre.tolist(), 'rotationAngleDegrees':angle}, rotations


def periodic_pairs(mesh):
    zone_by_id = {z['id']:z for z in mesh.face_zones}
    pair_ids, rotations, entries = {}, np.zeros(len(mesh.counts), dtype=np.int64), {}
    done = set()
    for z in mesh.face_zones:
        if z.get('zoneType') not in (8, 12) or z['id'] in done:
            continue
        other = zone_by_id.get(z.get('shadowZoneId'))
        if other is None or other['id']==z['id'] or other.get('shadowZoneId') != z['id'] or \
           {z['zoneType'],other.get('zoneType')} != {8,12}:
            raise MeshError(f"Invalid periodic patch coupling: {z['name']}")
        # Use the Fluent periodic (12) as the primary side, independent of zone storage order.
        if z['zoneType'] == 8:
            z, other = other, z
        a = np.arange(z['start'],z['stop'])
        target = np.arange(other['start'],other['stop'])
        if len(a)==0 or len(a)!=len(target):
            raise MeshError('Periodic patches must have equal nonzero face counts for cyclic')
        if np.any((mesh.c0[np.r_[a,target]]==0)==(mesh.c1[np.r_[a,target]]==0)):
            raise MeshError('Periodic faces must each have exactly one adjacent cell')
        b = mesh.shadow[a].copy()
        # Some CFF writers store only one side; invert the available correspondence.
        back = mesh.shadow[target]
        for face, partner in zip(target, back):
            if partner != -1:
                if partner < a[0] or partner > a[-1]:
                    raise MeshError('Periodic shadow refers outside its paired zone')
                k = partner-a[0]
                if b[k] not in (-1,face):
                    raise MeshError('Inconsistent reciprocal periodic shadow mapping')
                b[k] = face
        if not np.array_equal(np.sort(b),target):
            raise MeshError('Missing or non-bijective periodic face shadow mapping')
        settings = mesh.periodic_settings.get(z['id'],{})
        attrs, shifts = fit_periodic(mesh,a,b,settings)
        pair_ids[z['id']], pair_ids[other['id']] = a,b
        rotations[b] = shifts
        entries[z['id']] = dict(attrs,neighbourPatch=other['name'],matchTolerance=1e-6)
        opposite = dict(attrs,neighbourPatch=z['name'],matchTolerance=1e-6)
        if attrs['transform']=='translational':
            opposite['separationVector'] = (-np.array(attrs['separationVector'])).tolist()
        entries[other['id']] = opposite
        done.update((z['id'],other['id']))
    return pair_ids, rotations, entries


def prepare(mesh):
    c0, c1 = mesh.c0, mesh.c1
    active = (c0 != 0) | (c1 != 0)
    interior = (c0 != 0) & (c1 != 0)
    if np.any(interior & (c0 == c1)):
        raise MeshError('Face has identical owner and neighbour')
    patches, boundary_order, ignored = [], [], []
    periodic_order, vertex_rotations, cyclic_entries = periodic_pairs(mesh)
    # Fluent types: 2 interior, 3 wall, 7 symmetry; other ordinary flow
    # boundaries become generic patches. Couplings cannot be represented by that.
    ordinary = {3: 'wall', 4: 'patch', 5: 'patch', 7: 'symmetryPlane',
                9: 'patch', 10: 'patch', 20: 'patch', 36: 'patch'}
    for z in mesh.face_zones:
        a, b = z['start'], z['stop']
        ids = np.arange(a, b, dtype=np.int64)
        selected = ids[active[a:b]]
        if len(selected) == 0:
            ignored.append(z['original_name'])
            continue
        typ = z.get('zoneType')
        if z.get('faceType', 0) not in (0, 3, 4, 5):
            raise MeshError(f"Unsupported face element type: {z['original_name']}")
        if typ in (8,12):
            ids = periodic_order[z['id']]
            patches.append(dict(z, type='cyclic', nFaces=len(ids), **cyclic_entries[z['id']]))
            boundary_order.append(ids)
            continue
        if z.get('shadowZoneId', 0) or typ in (14, 24, 31):
            raise MeshError(f"Periodic/interface/shadow zone requires explicit coupling: {z['original_name']}")
        if typ == 2:
            if not np.all(interior[selected]):
                raise MeshError(f"Interior zone has a boundary face: {z['original_name']}")
        elif typ in ordinary:
            if np.any(interior[selected]):
                raise MeshError(f"Two-sided boundary/baffle requires splitting: {z['original_name']}")
            patches.append(dict(z, type=ordinary[typ], nFaces=len(selected)))
            boundary_order.append(selected)
        else:
            raise MeshError(f"Unsupported active Fluent boundary type {typ}: {z['original_name']}")
    inside = np.flatnonzero(interior)
    owner_all = np.where(c0 == 0, c1, np.where(c1 == 0, c0, np.minimum(c0, c1))) - 1
    neighbour_all = np.maximum(c0, c1)-1
    inside = inside[np.lexsort((inside, neighbour_all[inside], owner_all[inside]))]
    order = np.concatenate([inside] + boundary_order)
    if len(order) != int(active.sum()):
        raise MeshError('Not all active faces were assigned')
    # Fluent's right-handed face normal points towards C0; OpenFOAM's points
    # out of owner. Reverse exactly when owner is C0, including boundary faces.
    flip = owner_all[order] == c0[order]-1
    counts = mesh.counts[order]
    offsets = np.r_[0, np.cumsum(counts)]
    indices = np.repeat(mesh.offsets[order], counts)
    local = np.arange(int(counts.sum())) - np.repeat(offsets[:-1], counts)
    local = (local + np.repeat(vertex_rotations[order], counts)) % np.repeat(counts, counts)
    indices += np.where(np.repeat(flip, counts), np.repeat(counts-1, counts)-local, local)
    nodes = mesh.nodes[indices]
    used, nodes = np.unique(nodes, return_inverse=True)
    pts = mesh.points[used]
    owners, neighbours = owner_all[order], neighbour_all[inside]
    incidence = np.bincount(np.r_[owners, neighbours], minlength=mesh.cell_count)
    if np.any(incidence < 4):
        raise MeshError('At least one cell has fewer than four faces or is unreferenced')
    start = len(inside)
    for patch in patches:
        patch['startFace'] = start
        start += patch['nFaces']
    return pts, counts, offsets, nodes, owners, neighbours, patches, order, flip, ignored


def geometry_check(points, counts, offsets, nodes, owners, neighbours, nc):
    """Check closure and positive signed volumes using oriented face triangles."""
    ni = len(neighbours)
    # Keep temporary arrays bounded for multi-million-face meshes.
    volumes = np.zeros(nc)
    closure = np.zeros((nc, 3))
    area_sum = np.zeros(nc)
    origin = points.mean(axis=0)
    for first in range(0, len(counts), 50000):
        last = min(first+50000, len(counts))
        start, end = offsets[first], offsets[last]
        local_offsets = offsets[first:last+1]-start
        ns = counts[first:last]
        p = points[nodes[start:end]] - origin
        nxt = np.arange(1, len(p)+1)
        nxt[local_offsets[1:]-1] = local_offsets[:-1]
        centre = np.add.reduceat(p, local_offsets[:-1])/ns[:, None]
        centre_rep = np.repeat(centre, ns, axis=0)
        cross = np.cross(p-centre_rep, p[nxt]-centre_rep)*.5
        areas = np.add.reduceat(cross, local_offsets[:-1])
        flux = np.add.reduceat(np.einsum('ij,ij->i', cross, centre_rep), local_offsets[:-1])/3
        magnitudes = np.linalg.norm(areas, axis=1)
        if np.any(magnitudes <= 0) or not np.isfinite(flux).all():
            raise MeshError('Degenerate or non-finite face geometry')
        oo = owners[first:last]
        np.add.at(volumes, oo, flux)
        np.add.at(closure, oo, areas)
        np.add.at(area_sum, oo, magnitudes)
        internal_end = min(last, ni)
        if first < internal_end:
            n = internal_end-first
            nn = neighbours[first:internal_end]
            np.add.at(volumes, nn, -flux[:n])
            np.add.at(closure, nn, -areas[:n])
            np.add.at(area_sum, nn, magnitudes[:n])
    error = np.linalg.norm(closure, axis=1)/area_sum
    if np.any(volumes <= 0) or not np.isfinite(volumes).all():
        raise MeshError(f'Non-positive cell volumes: {int(np.sum(volumes <= 0))}')
    if np.max(error) > 1e-7:
        raise MeshError(f'Cell faces do not close; maximum relative closure error {error.max():.4g}')
    return dict(min_cell_volume_m3=float(volumes.min()), total_volume_m3=float(volumes.sum()),
                max_relative_closure_error=float(error.max()))


def header(name, cls):
    return ('FoamFile\n{\n    version 2.0;\n    format ascii;\n'
            f'    class {cls};\n    location "constant/polyMesh";\n    object {name};\n}}\n\n')


def write_list(path, name, cls, values, note=None):
    with (path/name).open('w', encoding='ascii', newline='\n') as out:
        metadata = header(name, cls)
        if note is not None:
            metadata = metadata.replace('    object ', f'    note "{note}";\n    object ')
        out.write(metadata + f'{len(values)}\n(\n')
        for value in values:
            out.write(str(value)+'\n')
        out.write(')\n')


def convert(source, case, scale=None):
    source, case = Path(source).resolve(), Path(case).resolve()
    destination = case/'constant/polyMesh'
    if destination.exists():
        raise MeshError(f'Refusing to replace existing mesh: {destination}')
    mesh = read_mesh(source, scale)
    points, counts, offsets, nodes, owners, neighbours, patches, order, flip, ignored = prepare(mesh)
    quality = geometry_check(points, counts, offsets, nodes, owners, neighbours, mesh.cell_count)
    report = dict(source=str(source), points=len(points), faces=len(counts), cells=mesh.cell_count,
                  internal_faces=len(neighbours), source_units=mesh.units, scale_to_metres=mesh.scale,
                  discarded_unused_points=mesh.source_point_count-len(points), ignored_face_zones=ignored,
                  patches=patches, cell_zones=mesh.cell_zones, **quality)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.polyMesh-', dir=destination.parent))
    try:
        with (staging/'points').open('w', encoding='ascii', newline='\n') as out:
            out.write(header('points', 'vectorField') + f'{len(points)}\n(\n')
            np.savetxt(out, points, fmt='(%.17g %.17g %.17g)')
            out.write(')\n')
        with (staging/'faces').open('w', encoding='ascii', newline='\n') as out:
            out.write(header('faces', 'faceList') + f'{len(counts)}\n(\n')
            for i, n in enumerate(counts):
                out.write(f'{n}('+' '.join(map(str, nodes[offsets[i]:offsets[i+1]]))+')\n')
            out.write(')\n')
        write_list(staging, 'owner', 'labelList', owners,
                   f'nPoints: {len(points)} nCells: {mesh.cell_count} '
                   f'nFaces: {len(counts)} nInternalFaces: {len(neighbours)}')
        write_list(staging, 'neighbour', 'labelList', neighbours)
        with (staging/'boundary').open('w', encoding='ascii', newline='\n') as out:
            out.write(header('boundary', 'polyBoundaryMesh') + f'{len(patches)}\n(\n')
            for p in patches:
                out.write(f"{p['name']}\n{{\n    type {p['type']};\n")
                if p['type'] == 'cyclic':
                    for key in ('neighbourPatch','transform','separationVector','rotationAxis','rotationCentre','matchTolerance'):
                        if key in p:
                            value = p[key]
                            if isinstance(value,list):
                                value = '('+' '.join(f'{x:.17g}' for x in value)+')'
                            out.write(f'    {key} {value};\n')
                out.write(f"    nFaces {p['nFaces']};\n    startFace {p['startFace']};\n}}\n")
            out.write(')\n')
        with (staging/'cellZones').open('w', encoding='ascii', newline='\n') as out:
            out.write(header('cellZones', 'regIOobject')+f'{len(mesh.cell_zones)}\n(\n')
            for z in mesh.cell_zones:
                ids = range(z['start'], z['stop'])
                out.write(f"{z['name']}\n{{\n type cellZone;\n cellLabels List<label>\n{len(ids)}\n(\n")
                out.write('\n'.join(map(str, ids))+'\n);\n}\n')
            out.write(')\n')
        with (staging/'faceZones').open('w', encoding='ascii', newline='\n') as out:
            retained = [(z, np.flatnonzero((order >= z['start']) & (order < z['stop'])))
                        for z in mesh.face_zones]
            retained = [(z, ids) for z, ids in retained if len(ids)]
            out.write(header('faceZones', 'regIOobject')+f'{len(retained)}\n(\n')
            for z, ids in retained:
                out.write(f"{z['name']}\n{{\n type faceZone;\n faceLabels List<label>\n{len(ids)}\n(\n")
                out.write('\n'.join(map(str, ids))+f'\n);\n flipMap List<bool>\n{len(ids)}\n(\n')
                out.write('\n'.join('1' if x else '0' for x in flip[ids])+'\n);\n}\n')
            out.write(')\n')
        (staging/'conversion.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        # Atomic publication on the same filesystem. Never remove an existing mesh.
        staging.rename(destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mesh', type=Path, help='Fluent .msh.h5 or .cas.h5')
    parser.add_argument('--case', '-case', type=Path, default=Path('.'), help='Output OpenFOAM case')
    parser.add_argument('--scale', '-scale', type=float, help='Coordinate multiplier; default: CFF units -> metres')
    args = parser.parse_args(argv)
    try:
        report = convert(args.mesh, args.case, args.scale)
    except (MeshError, OSError, KeyError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
