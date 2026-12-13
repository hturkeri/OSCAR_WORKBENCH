import sys, struct, numpy as np
src, dst = sys.argv[1], sys.argv[2]
nc = int(sys.argv[3]) if len(sys.argv) > 3 else 0
ne = int(sys.argv[4]) if len(sys.argv) > 4 else 0
d = np.load(src)
ax = [d[k].astype(float) for k in ('Zmean', 'Zseg', 'c', 'eta')]
names = [str(x) for x in d['columns']]
v = d['values'].astype(float)
def resample(v, axis, old, new):
    idx = np.searchsorted(old, new, side='right') - 1
    idx = np.clip(idx, 0, len(old) - 2)
    t = (new - old[idx]) / (old[idx + 1] - old[idx])
    a = np.take(v, idx, axis=axis); b = np.take(v, idx + 1, axis=axis)
    sh = [1] * v.ndim; sh[axis] = len(new)
    return a + t.reshape(sh) * (b - a)
if nc:
    new = np.linspace(0, 1, nc); v = resample(v, 2, ax[2], new); ax[2] = new
if ne:
    new = np.concatenate([np.linspace(-1, 0, ne // 2 + 1), np.linspace(0, 1, ne - ne // 2)[1:]])
    v = resample(v, 3, ax[3], new); ax[3] = new
with open(dst, 'wb') as f:
    f.write(struct.pack('4i', *v.shape[:4])); f.write(struct.pack('i', len(names)))
    for a in ax: f.write(a.tobytes())
    for n in names: b = n.encode(); f.write(struct.pack('i', len(b))); f.write(b)
    f.write(np.ascontiguousarray(v).tobytes())
print(v.shape, len(names))
