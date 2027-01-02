#!/usr/bin/env python3
"""Paired AB/BA bench for json.loads/json.dumps swapping the _json .so
between subprocess launches (no rebuild needed per variant).

Usage:
  enc_bench.py --python BUILD/python --target-so PATH_TO__json.so \
      --corpora DIR --rounds 9 --mode dumps stock=STOCK.so enc=ENC.so
"""
import argparse, os, shutil, statistics, subprocess, sys

BENCH = {
    'loads': r'''
import json, sys, time, gc
path, loops = sys.argv[1], int(sys.argv[2])
with open(path, "rb") as f: doc = f.read().decode("utf-8")
loads = json.loads; gc.disable()
best = None
for _ in range(5):
    t0 = time.perf_counter()
    for _ in range(loops): loads(doc)
    dt = time.perf_counter() - t0
    best = dt if best is None else min(best, dt)
print(best / loops)
''',
    'dumps': r'''
import json, sys, time, gc
path, loops = sys.argv[1], int(sys.argv[2])
with open(path, "rb") as f: obj = json.loads(f.read().decode("utf-8"))
dumps = json.dumps; gc.disable()
best = None
for _ in range(5):
    t0 = time.perf_counter()
    for _ in range(loops): dumps(obj)
    dt = time.perf_counter() - t0
    best = dt if best is None else min(best, dt)
print(best / loops)
''',
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--python', required=True)
    ap.add_argument('--target-so', required=True)
    ap.add_argument('--corpora', required=True)
    ap.add_argument('--rounds', type=int, default=9)
    ap.add_argument('--mode', choices=('loads', 'dumps'), required=True)
    ap.add_argument('variants', nargs='+', metavar='label=so_path')
    args = ap.parse_args()
    variants = [v.split('=', 1) for v in args.variants]
    code = BENCH[args.mode]
    tmp = args.target_so + '.swap'

    def run(so, path, loops):
        shutil.copy(so, tmp); os.replace(tmp, args.target_so)
        out = subprocess.run([args.python, '-B', '-c', code, path, str(loops)],
                             capture_output=True, text=True, check=True)
        return float(out.stdout.strip())

    for docname in sorted(os.listdir(args.corpora)):
        path = os.path.join(args.corpora, docname)
        size = os.path.getsize(path)
        loops = max(3, min(20000, int(25_000_000 / max(size, 1))))
        samples = {l: [] for l, _ in variants}
        for r in range(args.rounds):
            order = variants if r % 2 == 0 else list(reversed(variants))
            for label, so in order:
                samples[label].append(run(so, path, loops))
        base = samples[variants[0][0]]
        line = f'{docname:24s} {size:7d} B'
        for label, _ in variants:
            med = statistics.median(samples[label])
            line += f'  {label}={med*1e6:8.1f}us'
            if label != variants[0][0]:
                ch = [100.0 * (b - s) / b for b, s in zip(base, samples[label])]
                line += f'({statistics.median(ch):+6.2f}%,{sum(1 for c in ch if c > 0)}/{len(ch)})'
        print(line, flush=True)

if __name__ == '__main__':
    main()
