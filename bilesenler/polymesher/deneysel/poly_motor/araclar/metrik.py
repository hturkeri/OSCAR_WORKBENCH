"""metrik.cpp ikilisini gerekirse derleyip cagirir (DNY_BIN, varsayilan /tmp/dny_bin)."""
import json, os, subprocess
BU = os.path.dirname(os.path.abspath(__file__)); P = os.path.join(BU, '..', 'prototip'); BIN = os.environ.get('DNY_BIN', '/tmp/dny_bin')
def ikili(ad, kay=None):
    os.makedirs(BIN, exist_ok=True); src = os.path.join(P, ad + '.cpp'); out = os.path.join(BIN, ad)
    dep = [src] + [os.path.join(P, h) for h in os.listdir(P) if h.endswith('.hpp')]
    if not os.path.exists(out) or os.path.getmtime(out) < max(map(os.path.getmtime, dep)):
        subprocess.check_call(['g++', '-O2', '-ffp-contract=off', '-std=c++17', '-fopenmp', '-Wall', src, '-o', out])
    return out
def olc(pm): return json.loads(subprocess.check_output([ikili('metrik'), pm]))
if __name__ == '__main__':
    import sys
    for p in sys.argv[1:]: print(json.dumps(olc(p)))
