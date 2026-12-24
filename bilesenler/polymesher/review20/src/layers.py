from pathlib import Path
import csv
P=Path(__file__).resolve().parents[1]/'20'
items=list(csv.DictReader((P/'targets.csv').open()))
assert len({r['cell']for r in items})==len(items)==1681
with (P/'layers.csv').open('w',newline='')as f:
    w=csv.writer(f);w.writerow(['level','initial','changed','stillFour','leftFour','allClear','tet','angle65','det','concave'])
    for level in range(1,23):
        group=[r for r in items if int(r['level'])==level]
        flags=[int(r['mask20'])for r in group]
        w.writerow([level,len(flags),sum(int(r['interfaceChanged']) or int(r['verticesMoved']) for r in group),flags.count(15),len(flags)-flags.count(15),flags.count(0),*[sum(bool(v&k)for v in flags)for k in (1,2,4,8)]])
