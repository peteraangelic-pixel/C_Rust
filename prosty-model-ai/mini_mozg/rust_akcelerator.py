"""Most Python -> binarka Rust (rayon) dla gorących ścieżek korpusowych.

Binarka jest opcjonalna: bez niej moduły działają na czystym Pythonie.
Ścieżkę można wymusić zmienną ``MINI_MOZG_RUST_BIN`` (workflow live buduje
crate'a przed startem serwera). Obecnie przez Rust przechodzi ranking zdań
z pobranych stron oraz statystyki korpusu (liczby tokenów/bigramów); Bayes
i sieć neuronowa mają własny, natywny tryb w tym samym crate'cie.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

_KATALOG = Path(__file__).resolve().parent.parent
_NAZWY = ("minimozg-siec", "minimozg-siec.exe")


def znajdz_binar():
    """Ścieżka do wykonywalnej binarki Rust albo None."""
    wskazana = os.environ.get("MINI_MOZG_RUST_BIN")
    kandydaci = []
    if wskazana:
        kandydaci.append(Path(wskazana).expanduser())
    kandydaci += [
        _KATALOG / "rust" / "target" / "release" / nazwa for nazwa in _NAZWY
    ]
    kandydaci += [
        _KATALOG / "rust" / "target" / "debug" / nazwa for nazwa in _NAZWY
    ]
    for sciezka in kandydaci:
        if sciezka.is_file() and os.access(sciezka, os.X_OK):
            return sciezka
    znaleziony = shutil.which("minimozg-siec")
    return Path(znaleziony) if znaleziony else None


def _uruchom(tryb: str, payload: dict, *, bin_path=None, timeout: float = 8.0):
    binarka = Path(bin_path) if bin_path else znajdz_binar()
    if binarka is None:
        return None
    try:
        proc = subprocess.run(
            [str(binarka), tryb, "-"],
            input=json.dumps(payload, ensure_ascii=False),
            text=True, encoding="utf-8", errors="ignore",
            capture_output=True, timeout=timeout, check=False,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return None


def ranking_zadan(zapytanie: str, zdania, *, bin_path=None, timeout: float = 8.0):
    """[(indeks, punkty, pokrycie)] z Rust/Rayon albo None bez binarki."""
    zdania = list(zdania)
    if not zdania:
        return None
    dane = _uruchom(
        "ranking", {"zapytanie": str(zapytanie), "zdania": zdania},
        bin_path=bin_path, timeout=timeout)
    if not isinstance(dane, list):
        return None
    wynik = []
    for item in dane:
        if not isinstance(item, dict):
            continue
        try:
            wynik.append((int(item["indeks"]), float(item["punkty"]),
                          int(item["pokrycie"])))
        except (KeyError, TypeError, ValueError):
            continue
    return wynik


def statystyki_korpusu(teksty, *, bin_path=None, timeout: float = 15.0):
    """{'tokeny': {forma: n}, 'bigramy': {'a b': n}} z Rust/Rayon albo None."""
    teksty = list(teksty)
    if not teksty:
        return None
    dane = _uruchom("korpus", {"teksty": teksty}, bin_path=bin_path,
                    timeout=timeout)
    if not isinstance(dane, dict):
        return None
    tokeny = dane.get("tokeny")
    bigramy = dane.get("bigramy")
    if not isinstance(tokeny, dict) or not isinstance(bigramy, dict):
        return None
    return {"tokeny": tokeny, "bigramy": bigramy}
