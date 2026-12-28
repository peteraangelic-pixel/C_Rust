"""Wiedza: baza lokalna, pamięć (nauczanie) i opcjonalny internet (Wikipedia).

Kolejność użycia w czacie: najpierw to, co model wie / czego go nauczono,
a dopiero gdy nie wie — próba internetu. Brak sieci nie jest błędem krytycznym:
zwraca None i rozmowa idzie dalej (tryb offline).
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

from .model import normalizuj

PREFIKSY_PYTAJACE = (
    "jaka jest", "jaki jest", "jakie jest", "jakie sa", "jaka", "jaki", "jakie",
    "kto jest", "kto", "gdzie jest", "gdzie", "kiedy", "czym jest", "co to jest", "co",
)


def temat_z_pytania(pytanie: str) -> str:
    t = normalizuj(pytanie).strip(" ?")
    for p in sorted(PREFIKSY_PYTAJACE, key=len, reverse=True):
        if t == p or t.startswith(p + " "):
            t = t[len(p):].strip(" ?")
            break
    return t


class Pamiec:
    """Trwała pamięć w JSON: pary pytanie->odpowiedź i relacje 'x jest y'."""

    def __init__(self, sciezka):
        self.sciezka = Path(sciezka)
        self.qa = {}
        self.relacje = []
        if self.sciezka.exists():
            try:
                dane = json.loads(self.sciezka.read_text(encoding="utf-8"))
                self.qa = dane.get("qa", {})
                self.relacje = dane.get("relacje", [])
            except (ValueError, OSError):
                pass  # uszkodzona pamięć nie zabija modelu — zaczynamy od zera

    def zapisz(self):
        self.sciezka.parent.mkdir(parents=True, exist_ok=True)
        self.sciezka.write_text(
            json.dumps({"qa": self.qa, "relacje": self.relacje},
                       ensure_ascii=False, indent=1), encoding="utf-8")

    def naucz_qa(self, pytanie: str, odpowiedz: str) -> None:
        self.qa[normalizuj(pytanie).strip(" ?")] = odpowiedz.strip()
        self.zapisz()

    def naucz_relacji(self, a: str, b: str) -> None:
        wpis = [a.strip(), "jest", b.strip()]
        if wpis not in self.relacje:
            self.relacje.append(wpis)
        self.zapisz()

    def zapytaj(self, pytanie: str):
        klucz = normalizuj(pytanie).strip(" ?")
        if klucz in self.qa:
            return self.qa[klucz]
        temat = temat_z_pytania(pytanie)
        return self.qa.get(temat)


def pobierz_z_wikipedii(temat: str, *, opener=urllib.request.urlopen, timeout: float = 5.0):
    """Krótkie podsumowanie z polskiej Wikipedii; None gdy brak/offline.

    Jedno zapytanie API: wyszukiwanie + ekstrakt strony (plain text).
    """
    zapytanie = urllib.parse.urlencode({
        "action": "query", "generator": "search", "gsrsearch": temat,
        "gsrlimit": 1, "prop": "extracts", "explaintext": 1, "format": "json",
    })
    url = f"https://pl.wikipedia.org/w/api.php?{zapytanie}"
    try:
        with opener(url, timeout=timeout) as odp:
            dane = json.loads(odp.read().decode("utf-8", "ignore"))
        strony = dane.get("query", {}).get("pages", {})
        if not strony:
            return None
        strona = sorted(strony.values(), key=lambda s: s.get("index", 0))[0]
        tekst = (strona.get("extract") or "").strip()
        return tekst[:600] if tekst else None
    except Exception:
        return None   # offline / błąd sieci / brak wyników — zwijamy do None
