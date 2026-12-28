"""Benchmark Pythona: trening sieci (SGD) + inference, lustro rustowego `bench`.

Użycie: python3 bench_python.py [intencje.json] [--powtorzenia 20] [--epoki 15] [--infer 1000]
Parametry replikacji/epok trzymamy IDENTYCZNE z krokiem Rust w CI, żeby czasy
były porównywalne. Różnice algorytmiczne są wypisane wprost:
Python = SGD po jednym przykładzie (lr=0.3), Rust = mini-batch równoległy rayon (lr=0.8).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mini_mozg.siec import SiecIntencji, dokladnosc  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plik", nargs="?", default="dane/intencje.json")
    ap.add_argument("--powtorzenia", type=int, default=20)
    ap.add_argument("--epoki", type=int, default=15)
    ap.add_argument("--infer", type=int, default=1000)
    args = ap.parse_args()

    intencje = json.loads(Path(args.plik).read_text(encoding="utf-8"))
    przyklady = [(t, k) for k, teksty in intencje.items() for t in teksty]
    duze = [ex for _ in range(args.powtorzenia) for ex in przyklady]
    klasy = sorted(intencje)

    siec = SiecIntencji(klasy)
    t0 = time.perf_counter()
    strata = siec.ucz(duze, epoki=args.epoki, lr=0.3)   # Python: SGD 1 przykład naraz
    czas = time.perf_counter() - t0
    przetworzone = len(duze) * args.epoki
    print(f"# bench PYTHON (SGD, 1 watek): {len(duze)} przykladow x {args.epoki} epok "
          f"= {przetworzone} aktualizacji")
    print(f"# czas {czas:.2f}s -> {przetworzone / czas:.0f} przykladow/s, strata koncowa {strata:.4f}")
    print(f"# dokladnosc na danych treningowych: {dokladnosc(siec, duze):.3f}")

    t1 = time.perf_counter()
    trafne = 0
    for i in range(args.infer):
        tekst, etykieta = duze[i % len(duze)]
        if siec.przewiduj(tekst)[0] == etykieta:
            trafne += 1
    czas_inf = time.perf_counter() - t1
    print(f"# inference: {args.infer} predykcji w {czas_inf:.2f}s "
          f"-> {args.infer / czas_inf:.0f}/s (trafnych {trafne}/{args.infer})")


if __name__ == "__main__":
    main()
