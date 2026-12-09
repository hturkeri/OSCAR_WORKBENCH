#!/usr/bin/env python3
"""A0 kanit deneyi (test amacli): OpenFOAM polyMesh okuma / yazma (polyMesher ciktisi: binary label=32|64 ya da ascii).

oku(dizin) -> dict(points (n,3) float64, faces list[np.ndarray], owner, neighbour, patches [(ad, tip, start, size, ek)])
yaz(dizin, mesh) -> binary label=32 polyMesh (points, faces faceCompactList, owner, neighbour, boundary)
"""
import os, re
import numpy as np

def _header(d):
    i = d.index(b'}') + 1
    h = d[:i].decode('latin-1')
    fmt = re.search(r'format\s+(\w+)', h).group(1)
    m = re.search(r'label=(\d+)', h)
    lab = int(m.group(1)) if m else 32
    cls = re.search(r'class\s+(\w+)', h).group(1)
    return d[i:], fmt, lab, cls

def _strip_comments(d):
    d = re.sub(rb'/\*.*?\*/', b'', d, flags=re.S)
    return re.sub(rb'//[^\n]*', b'', d)

def _bin_list(body, dt, start=0):
    m = re.compile(rb'(\d+)\s*\(').search(body, start)
    n = int(m.group(1))
    a = np.frombuffer(body, dt, n, m.end())
    return a, m.end() + a.nbytes

def _read_list(path, kind):
    d = open(path, 'rb').read()
    body, fmt, lab, cls = _header(d)
    li = '<i4' if lab == 32 else '<i8'
    if fmt == 'binary':
        if kind == 'points':
            m = re.compile(rb'(\d+)\s*\(').search(body)
            n = int(m.group(1))
            return np.frombuffer(body, '<f8', 3 * n, m.end()).reshape(n, 3).copy()
        if kind == 'faces':
            if cls == 'faceCompactList':
                off, e = _bin_list(body, li)
                flat, _ = _bin_list(body, li, e)
                off = off.astype(np.int64); flat = flat.astype(np.int64)
                return [flat[off[i]:off[i + 1]] for i in range(len(off) - 1)]
            raise SystemExit('faces: %s binary desteklenmiyor' % cls)
        a, _ = _bin_list(body, li)
        return a.astype(np.int64)
    body = _strip_comments(body)
    if kind == 'points':
        m = re.compile(rb'(\d+)\s*\(').search(body)
        n = int(m.group(1))
        v = re.findall(rb'\(([^()]*)\)', body[m.end():])[:n]
        return np.array([[float(x) for x in s.split()] for s in v], dtype=np.float64)
    if kind == 'faces':
        m = re.compile(rb'(\d+)\s*\(').search(body)
        v = re.findall(rb'\d+\(([^()]*)\)', body[m.end():])
        return [np.array([int(x) for x in s.split()], dtype=np.int64) for s in v]
    m = re.compile(rb'(\d+)\s*\(').search(body)
    n = int(m.group(1))
    return np.array(body[m.end():].split(b')')[0].split()[:n], dtype=np.int64)

def oku(d):
    pm = os.path.join(d, 'constant', 'polyMesh') if os.path.isdir(os.path.join(d, 'constant')) else d
    M = {'points': _read_list(os.path.join(pm, 'points'), 'points'), 'faces': _read_list(os.path.join(pm, 'faces'), 'faces'),
         'owner': _read_list(os.path.join(pm, 'owner'), 'owner'), 'neighbour': _read_list(os.path.join(pm, 'neighbour'), 'neighbour')}
    b = _strip_comments(open(os.path.join(pm, 'boundary'), 'rb').read()).decode('latin-1')
    b = b[b.index('}') + 1:]
    P = []
    for m in re.finditer(r'(\w+)\s*\{([^}]*)\}', b):
        e = dict(re.findall(r'(\w+)\s+([^;]+);', m.group(2)))
        P.append((m.group(1), e.get('type', 'patch'), int(e['startFace']), int(e['nFaces']), e))
    M['patches'] = P
    M['nCells'] = int(max(M['owner'].max(), M['neighbour'].max() if len(M['neighbour']) else -1)) + 1
    return M

def patch_faces(M, ad):
    for n, t, s, k, e in M['patches']:
        if n == ad:
            return s, k
    raise KeyError(ad)

def _hdr(cls, obj, note=''):
    return ('FoamFile\n{\n    version     2.0;\n    format      binary;\n    arch        "LSB;label=32;scalar=64";\n'
            '    class       %s;\n%s    location    "constant/polyMesh";\n    object      %s;\n}\n\n' %
            (cls, ('    note        "%s";\n' % note) if note else '', obj)).encode()

def yaz(d, M):
    pm = os.path.join(d, 'constant', 'polyMesh')
    os.makedirs(pm, exist_ok=True)
    def wl(fn, cls, arr, dt, note=''):
        with open(os.path.join(pm, fn), 'wb') as f:
            f.write(_hdr(cls, fn, note))
            a = np.ascontiguousarray(arr, dtype=dt)
            n = a.shape[0]
            f.write(b'%d\n(' % n); f.write(a.tobytes()); f.write(b')\n')
    wl('points', 'vectorField', M['points'], '<f8')
    off = np.zeros(len(M['faces']) + 1, np.int64)
    off[1:] = np.cumsum([len(f) for f in M['faces']])
    flat = np.concatenate(M['faces']) if M['faces'] else np.zeros(0, np.int64)
    with open(os.path.join(pm, 'faces'), 'wb') as f:
        f.write(_hdr('faceCompactList', 'faces'))
        f.write(b'%d\n(' % len(off)); f.write(off.astype('<i4').tobytes()); f.write(b')\n')
        f.write(b'%d\n(' % len(flat)); f.write(flat.astype('<i4').tobytes()); f.write(b')\n')
    note = 'nPoints:%d nCells:%d nFaces:%d nInternalFaces:%d' % (len(M['points']), M['nCells'], len(M['faces']), len(M['neighbour']))
    wl('owner', 'labelList', M['owner'], '<i4', note)
    wl('neighbour', 'labelList', M['neighbour'], '<i4', note)
    with open(os.path.join(pm, 'boundary'), 'w') as f:
        f.write('FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n'
                '    location    "constant/polyMesh";\n    object      boundary;\n}\n\n%d\n(\n' % len(M['patches']))
        for n, t, s, k, e in M['patches']:
            f.write('    %s\n    {\n        type            %s;\n' % (n, t))
            for kk, vv in e.items():
                if kk not in ('type', 'nFaces', 'startFace'):
                    f.write('        %-15s %s;\n' % (kk, vv))
            f.write('        nFaces          %d;\n        startFace       %d;\n    }\n' % (k, s))
        f.write(')\n')
