"""Buduje skompresowaną bazę wiedzy SQLite z danych w dane/.

    python3 buduj_baze.py

Tworzy dane/baza.db (fakty z baza_wiedzy.json + słownik form z leksykonu)
oraz dane/baza.db.gz (mtime=0 — deterministyczny eksport do repo).
Baza sama się odbudowuje przy pierwszym starcie, gdy pliku nie ma —
ten skrypt jest do jawnego przebudowania i raportu rozmiaru.
"""

from __future__ import annotations

from pathlib import Path

from mini_mozg.baza import zbuduj


def main():
    katalog = Path(__file__).resolve().parent / "dane"
    stat = zbuduj(katalog)
    print("baza.db:        ", stat["rozmiar_b"], " bajtów")
    print("baza.db.gz:     ", stat.get("rozmiar_gz_b"), " bajtów")
    print("faktów:         ", stat["fakty"])
    print("form słownikowych:", stat["formy"])
    print("stron z WWW:    ", stat["strony"], "| zdań:", stat["zdania"])


if __name__ == "__main__":
    main()
