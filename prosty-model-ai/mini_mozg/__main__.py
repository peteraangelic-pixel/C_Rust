"""Uruchomienie:  python -m mini_mozg            (tryb rozmowy)
                python -m mini_mozg "ile to 12*9?"  (jedno pytanie)

Wyłącz internet (deterministycznie, np. do testów): MINI_MOZG_OFFLINE=1 python -m mini_mozg
"""

from __future__ import annotations

import os
import sys

from .czat import MiniMozg


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    offline = bool(os.environ.get("MINI_MOZG_OFFLINE"))
    mozg = MiniMozg(dostep_do_internetu=not offline)

    if argv:   # jedno pytanie z linii poleceń
        print(mozg.odpowiedz(" ".join(argv)))
        return 0

    print("MiniMózg 0.1 — wpisz 'pomoc' albo 'koniec'. Ctrl+C kończy.")
    try:
        while True:
            try:
                tekst = input("Ty: ").strip()
            except EOFError:
                break
            if not tekst:
                continue
            if tekst.lower() in ("koniec", "wyjdź", "exit", "quit"):
                print("MiniMózg: Do widzenia!")
                break
            print(f"MiniMózg: {mozg.odpowiedz(tekst)}")
    except KeyboardInterrupt:
        print("\nMiniMózg: Do widzenia!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
