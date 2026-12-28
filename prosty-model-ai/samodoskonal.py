"""Autoocena i samodoskonalenie MiniMózgu z linii poleceń.

    python3 samodoskonal.py              # pełna pętla: ocena -> poprawki -> walidacja -> zapis
    python3 samodoskonal.py --ocena      # tylko szybka autoocena (bez zmian)

Wyniki: dane/samodoskonalenie.json (aktywna konfiguracja czatu)
oraz dane/raport_jakosci.json (raport przed/po).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mini_mozg import samodoskonalenie as sd  # noqa: E402


def _proc(x):
    return f"{x:.0%}" if isinstance(x, (int, float)) else "—"


def main():
    katalog = Path(__file__).resolve().parent / "dane"
    if "--ocena" in sys.argv:
        oc = sd.ocen_szybka(katalog)
        print("AUTOOCENA")
        print(f"  Bayes (CV 5-fold):        {_proc(oc['bayes_cv'])}  ({oc['bayes_cv']})")
        print(f"  Pokrycie słownikowe:      {_proc(oc['pokrycie_slownikowe'])}")
        print(f"  Zbiór intencji:           {oc['przykladow']} przykładów, {oc['klas']} klas")
        print(f"  Form w słowniku:          {oc['form_slownika']}")
        print(f"  Pytań bez odpowiedzi:     {oc['nieznane']['liczba']}")
        return
    raport = sd.ulepsz(katalog)
    wal = raport["walidacja_wariantow"]
    prog = raport["prog_pewnosci"]
    print("SAMODOSKONALENIE")
    print("  Ocena PRZED: Bayes CV "
          f"{_proc(raport['przed']['bayes_cv'])}, pokrycie {_proc(raport['przed']['pokrycie_slownikowe'])}")
    print("  Warianty odmiany zdań treningowych:")
    print(f"    SIEĆ walidacja (czyste):    {_proc(wal['zwykle'])} -> {_proc(wal['zwykle_z_wariantami'])}")
    print(f"    SIEĆ test odmiany:          {_proc(wal['odmiana'])} -> {_proc(wal['odmiana_z_wariantami'])}")
    print(f"    Bayes bezpiecznik (czyste): {_proc(wal.get('bayes_czyste'))} -> {_proc(wal.get('bayes_czyste_z_wariantami'))}")
    print(f"    decyzja: {'PRZYJMUJĘ (walidacja lepsza)' if wal['decyzja'] else 'ODRZUCAM (brak poprawy)'}")
    print(f"  Próg pewności intencji: 0,35 -> {prog['wybrany']} (wybór walidacyjny)")
    print("  Ocena PO:    Bayes CV "
          f"{_proc(raport['po']['bayes_cv'])}, pokrycie {_proc(raport['po']['pokrycie_slownikowe'])}")
    print("  Zapisano: dane/samodoskonalenie.json, dane/raport_jakosci.json")


if __name__ == "__main__":
    main()
