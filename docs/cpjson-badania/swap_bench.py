#!/usr/bin/env python3
"""Paired AB/BA bench swapping _json .so between subprocess launches.
Usage: swap_bench.py <corpora> <rounds> <loads|dumps> label=so_path ..."""
import os, shutil, statistics, subprocess, sys

PY = '/tmp/cp-research/build/python'
TARGET = '/tmp/cp-research/build/build/lib.linux-x86_64-3.16/_json.cpython-316-x86_64-linux-gnu.so'
TMP = TARGET + '.swap'

BENCH_LOADS = r'''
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
'''
BENCH_DUMPS = r'''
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
'''

def run(so, code, path, loops):
    shutil.copy(so, TMP); os.replace(TMP, TARGET)
    out = subprocess.run([PY, '-B', '-c', code, path, str(loops)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())

def main():
    corpora_dir, rounds, mode = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    variants = [a.split('=', 1) for a in sys.argv[4:]]
    code = BENCH_LOADS if mode == 'loads' else BENCH_DUMPS
    for docname in sorted(os.listdir(corpora_dir)):
        path = os.path.join(corpora_dir, docname); size = os.path.getsize(path)
        loops = max(3, min(20000, int(25_000_000 / max(size, 1))))
        samples = {l: [] for l, _ in variants}
        for r in range(rounds):
            order = variants if r % 2 == 0 else list(reversed(variants))
            for label, so in order:
                samples[label].append(run(so, code, path, loops))
        base = samples[variants[0][0]]
        line = f'{docname:24s} {size:7d} B'
        for label, _ in variants:
            med = statistics.median(samples[label])
            line += f'  {label}={med*1e6:8.1f}us'
            if label != variants[0][0]:
                ch = [100.0 * (b - s) / b for b, s in zip(base, samples[label])]
                line += f'({statistics.median(ch):+6.2f}%,{sum(1 for c in ch if c > 0)}/{len(ch)})'
        print(line, flush=True)

if __name__ == '__main__': main()
