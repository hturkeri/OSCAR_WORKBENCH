#!/usr/bin/env python3
"""Independent consistency checker for Fluent .msh files written by polyMesher (ASCII, and binary - meshFormat binary,
the default since v27.1: the binary sections 3010 / 2010 nodes, 2013 faces, 2018 periodic pairs are turned into the
equivalent ASCII lines first; int32 records, little-endian).

usage: chkmsh.py file.msh [--rot AX AY AZ ANGLE_DEG [OX OY OZ]] [--shift SX SY SZ]
Without --rot/--shift the transform is read from the (0 "periodic pair: ...") comment.
Checks: section/zone consistency, contiguous face ranges, node/cell index ranges, boundary faces have c1=0,
face orientation (right-hand normal points into c0), section (18): pairs in range, one-to-one, same node count,
nodes of every periodic face map onto the nodes of its shadow face under the transform.
Exit status 0 = all checks passed.
"""
import sys, re, math
import numpy as np

def binary_to_lines(d):
    """Text lines of a Fluent .msh holding binary sections: every '(20xx|30xx (hdr)(' .. 'End of Binary Section xx)'
    becomes '(xx (hdr)(' + one ASCII line per record + '))' (hexadecimal integers, nodes with 17 digits)."""
    out, pos = [], 0
    sec = re.compile(rb'\(([23]0)(10|12|13|18) \(([^)]*)\)\(')
    while True:
        m = sec.search(d, pos)
        if not m:
            out += d[pos:].decode('latin-1').split('\n'); break
        out += d[pos:m.start()].decode('latin-1').split('\n')[:-1] if d[pos:m.start()].strip() else []
        idx = int(m.group(2)); h = [int(x, 16) for x in m.group(3).split()]; s0 = m.end()
        out.append('(%d (%s)(' % (idx, m.group(3).decode()))
        if idx == 10:
            n, nd = h[2] - h[1] + 1, h[4]; dt = '<f8' if m.group(1) == b'30' else '<f4'
            a = np.frombuffer(d, dt, n * nd, s0).reshape(n, nd); s1 = s0 + a.nbytes
            out += [' '.join('%.17g' % x for x in r) for r in a.tolist()]
        elif idx == 13:
            n = h[2] - h[1] + 1; a = np.frombuffer(d, '<i4', (len(d) - s0) // 4, s0); i = 0
            if h[4] not in (0, 5): raise SystemExit('binary face type %d not handled' % h[4])
            for _ in range(n):
                k = int(a[i]); out.append(' '.join('%x' % x for x in a[i:i + k + 3].tolist())); i += k + 3
            s1 = s0 + 4 * i
        elif idx == 18:
            n = h[1] - h[0] + 1; a = np.frombuffer(d, '<i4', 2 * n, s0).reshape(n, 2); s1 = s0 + a.nbytes
            out += ['%x %x' % tuple(r) for r in a.tolist()]
        else:
            raise SystemExit('binary cell section with a body not handled')
        e = re.compile(rb'\)\s*End of Binary Section\s+%s%d\)\n?' % (m.group(1), idx)).match(d, s1)
        if not e: raise SystemExit('binary section %s%d: end marker not found after the data (damaged file)' % (m.group(1).decode(), idx))
        out.append('))'); pos = e.end()
    return out

def read_lines(fn):
    d = open(fn, 'rb').read()
    if re.search(rb'\([23]0(10|12|13|18) \(', d[:1 << 16]):
        return binary_to_lines(d)
    return d.decode('latin-1').split('\n')

def main():
    a = sys.argv[1:]
    fn = a[0]; rot = shift = None
    if '--rot' in a:
        v = [float(x) for x in a[a.index('--rot') + 1:a.index('--rot') + 8] if re.match(r'^-?[\d.eE+-]+$', x)]
        rot = (np.array(v[:3]), math.radians(v[3]), np.array(v[4:7]) if len(v) >= 7 else np.zeros(3))
    if '--shift' in a:
        shift = np.array([float(x) for x in a[a.index('--shift') + 1:a.index('--shift') + 4]])
    txt = read_lines(fn)
    err = []
    def bad(m):
        err.append(m)
        if len(err) <= 20: print('FAIL:', m)
    nodes = None; faces = {}; fzone = {}; zones45 = {}; pairs = []; nF = nN = nC = 0; comment = None
    i = 0
    while i < len(txt):
        L = txt[i]
        m = re.match(r'\((\d+) \(([^)]*)\)\(?$', L) or re.match(r'\((\d+) \(([^)]*)\)\)$', L)
        if L.startswith('(0 "periodic pair'): comment = L
        if re.match(r'\(45 \(', L):
            mm = re.match(r'\(45 \((\d+) (\S+) (\S+)\)\(\)\)$', L)
            if not mm: bad('bad (45 line ' + L)
            else:
                z = int(mm.group(1))
                if z in zones45: bad('duplicate zone id %d' % z)
                zones45[z] = (mm.group(2), mm.group(3))
        elif m and m.group(1) in ('10', '12', '13', '18') and L.endswith('('):
            sec = int(m.group(1)); h = [int(x, 16) for x in m.group(2).split()]
            j = i + 1; body = []
            while txt[j] != '))': body.append(txt[j]); j += 1
            if sec == 10: nodes = np.array([[float(x) for x in b.split()] for b in body]); nodes_h = h
            elif sec == 13: faces[h[0]] = (h, [[int(x, 16) for x in b.split()] for b in body])
            elif sec == 18: pairs.append((h, [[int(x, 16) for x in b.split()] for b in body]))
            i = j
        elif m and L.endswith('))') and m.group(1) in ('10', '12', '13'):
            h = [int(x, 16) for x in m.group(2).split()]
            if m.group(1) == '13' and h[0] == 0: nF = h[2]
            if m.group(1) == '10' and h[0] == 0: nN = h[2]
            if m.group(1) == '12' and h[0] == 0: nC = h[2]
        i += 1
    print('declared: nodes %d cells %d faces %d; read %d nodes, %d face zones, %d zones(45), %d (18) sections'
          % (nN, nC, nF, len(nodes), len(faces), len(zones45), len(pairs)))
    if len(nodes) != nN: bad('node count')
    # contiguous ranges
    nxt = 1; owner = {}
    for z in sorted(faces, key=lambda z: faces[z][0][1]):
        h, rows = faces[z]
        if h[1] != nxt: bad('zone %d starts at %d, expected %d' % (z, h[1], nxt))
        if h[2] - h[1] + 1 != len(rows): bad('zone %d row count %d != range' % (z, len(rows)))
        nxt = h[2] + 1
        if z not in zones45: bad('face zone %d has no (45) entry' % z)
    if nxt - 1 != nF: bad('face ranges end at %d, declared %d' % (nxt - 1, nF))
    # per face
    allf = {}; cells = set(); nbad_or = 0; nonpoly = 0
    cen = {}
    for z, (h, rows) in faces.items():
        bc = h[3]; zt = zones45.get(z, ('?',))[0]
        exp = {12: 'periodic', 8: 'shadow'}.get(bc)
        if exp and zt != exp: bad('zone %d bc %d but zone type %s' % (z, bc, zt))
        if zt in ('periodic', 'shadow') and not exp: bad('zone %d type %s but bc %d' % (z, zt, bc))
        for k, r in enumerate(rows):
            n = r[0]
            if len(r) != n + 3: bad('face %d malformed' % (h[1] + k)); continue
            nd = r[1:1 + n]; c0, c1 = r[1 + n], r[2 + n]
            if min(nd) < 1 or max(nd) > nN: bad('node index out of range face %d' % (h[1] + k))
            if c0 < 1 or c0 > nC or c1 < 0 or c1 > nC: bad('cell index out of range face %d' % (h[1] + k))
            if bc != 2 and c1 != 0: bad('boundary face %d has c1 != 0' % (h[1] + k))
            if bc == 2 and c1 == 0: bad('interior face %d has c1 == 0' % (h[1] + k))
            cells.add(c0); c1 and cells.add(c1)
            allf[h[1] + k] = (nd, c0, c1)
    if len(allf) != nF: bad('face count')
    if len(cells) != nC: bad('only %d of %d cells referenced' % (len(cells), nC))
    # orientation: right-hand normal points into c0; cell centre = mean of face centres
    acc = {}; 
    fc = {}; fn = {}
    for f, (nd, c0, c1) in allf.items():
        P = nodes[np.array(nd) - 1]; c = P.mean(0); nrm = np.zeros(3)
        for q in range(len(P)): nrm += np.cross(P[q] - c, P[(q + 1) % len(P)] - c)
        fc[f] = c; fn[f] = nrm
        for cc in (c0, c1):
            if cc: s = acc.setdefault(cc, [np.zeros(3), 0]); s[0] += c; s[1] += 1
    # cell centroid: pyramids (face, estimate) weighted by their volume, the estimate being the mean of the face
    # centres.  The plain mean of the face centres is biased towards a side that carries many small faces (e.g. the
    # pieces of a face cut by the planarity step) and then reports correctly oriented faces of flat cells.
    cen = {}
    for f, (nd, c0, c1) in allf.items():
        for cc, sg in ((c0, -1.0), (c1, 1.0)):   # fn points into c0: outward normal of c0 is -fn
            if not cc: continue
            est = acc[cc][0] / acc[cc][1]
            pv = sg * np.dot(fn[f], fc[f] - est)
            s = cen.setdefault(cc, [np.zeros(3), 0.0]); s[0] += pv * (0.75 * fc[f] + 0.25 * est); s[1] += pv
    def centre(cc):
        s = cen[cc]
        return s[0] / s[1] if s[1] > 0 else acc[cc][0] / acc[cc][1]
    for f, (nd, c0, c1) in allf.items():
        if np.dot(fn[f], centre(c0) - fc[f]) <= 0: nbad_or += 1
        if c1 and np.dot(fn[f], centre(c1) - fc[f]) >= 0: nbad_or += 1
    print('faces whose right-hand normal does not point into c0 (and away from c1): %d (of %d)' % (nbad_or, nF))
    if nbad_or: bad('orientation')
    # periodic pairs
    if not pairs: print('no (18) sections (non-periodic mesh)')
    if pairs and rot is None and shift is None and comment:
        mr = re.search(r'rotational axis (\S+) (\S+) (\S+) origin (\S+) (\S+) (\S+) m angle (\S+) deg', comment)
        ms = re.search(r'translational shift from periodic to shadow (\S+) (\S+) (\S+) m', comment)
        if mr: v = [float(x) for x in mr.groups()]; rot = (np.array(v[:3]), math.radians(v[6]), np.array(v[3:6]))
        elif ms: shift = np.array([float(x) for x in ms.groups()])
    def T(p):
        if shift is not None: return p + shift
        ax, ang, o = rot; ax = ax / np.linalg.norm(ax); c, s = math.cos(ang), math.sin(ang)
        d = p - o
        return o + d * c + np.cross(ax, d) * s + ax * np.dot(ax, d) * (1 - c)
    for h, rows in pairs:
        first, last, pz, sz = h
        print('(18) periodic zone %d (%s) shadow zone %d (%s): %d pairs' % (pz, zones45[pz], sz, zones45[sz], len(rows)))
        if first != 1 or last != len(rows): bad('(18) pair index range %d..%d vs %d rows' % (first, last, len(rows)))
        if faces[pz][0][3] != 12 or faces[sz][0][3] != 8: bad('(18) zones are not bc 12 / 8')
        pr = faces[pz][0]; sr = faces[sz][0]
        if len(rows) != pr[2] - pr[1] + 1 or len(rows) != sr[2] - sr[1] + 1: bad('(18) pair count != zone face counts')
        seenA = set(); seenB = set(); mx = 0; nlen = 0; ordrel = {'same-cyclic': 0, 'reversed-cyclic': 0, 'other': 0}
        for fa, fb in rows:
            if not (pr[1] <= fa <= pr[2]) or not (sr[1] <= fb <= sr[2]): bad('(18) face outside its zone: %d %d' % (fa, fb)); continue
            if fa in seenA or fb in seenB: bad('(18) not one-to-one at %d %d' % (fa, fb))
            seenA.add(fa); seenB.add(fb)
            na, nb = allf[fa][0], allf[fb][0]
            if len(na) != len(nb): nlen += 1; continue
            PA = np.array([T(p) for p in nodes[np.array(na) - 1]]); PB = nodes[np.array(nb) - 1]
            D = np.linalg.norm(PA[:, None] - PB[None], axis=2)
            mx = max(mx, D.min(1).max(), D.min(0).max())
            # node order relation of the two lists as written (informational; Fluent does not need it)
            tol = 1e-7 * (1 + abs(PB).max()); n = len(PB)
            if any(np.abs(PA - np.roll(PB, k, 0)).max() < tol for k in range(n)): ordrel['same-cyclic'] += 1
            elif any(np.abs(PA - np.roll(PB[::-1], k, 0)).max() < tol for k in range(n)): ordrel['reversed-cyclic'] += 1
            else: ordrel['other'] += 1
        if len(seenA) != len(rows) or len(seenB) != len(rows): bad('(18) duplicates')
        if nlen: bad('(18) %d pairs with different node counts' % nlen)
        print('  max distance of mapped periodic nodes to shadow-face nodes: %.3e m; node-order relation %s' % (mx, ordrel))
        if mx > 1e-6 * max(1.0, np.abs(nodes).max()): bad('(18) transform mismatch %.3e' % mx)
    print('RESULT:', 'FAILED (%d)' % len(err) if err else 'all checks passed')
    return 1 if err else 0
sys.exit(main())
