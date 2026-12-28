"""Warstwa językowa: normalizacja, lematyzacja regułowa, synonimy.

To jest *mały, ręczny* silnik morfologiczny po polsku (nie słownik z internetu):
- WYJĄTKI: formy nieregularne i rodziny synonimiczne sprowadzane do wspólnego
  lematu (koty/kotem/kotów -> kot; hejka/witaj/cześć -> hej; dzięki -> dziekuje),
- końcówki fleksyjne: najdłuższa pasująca końcówka odcinana raz, o ile zostaje
  rdzeń długości >= 3 (pomocy -> pomoc, kotami -> kot, zdrowie/zdrowy -> zdrow).

Świadome ograniczenia: to nie jest pełna morfologia SGJP — narzędnik typu
'zwierzęciem' wymaga wyjątku słownikowego, a nowe rodziny trzeba dopisywać.
Za to zachowanie jest deterministyczne i testowalne.
"""

from __future__ import annotations

import re
import unicodedata


def normalizuj(tekst: str) -> str:
    """Małe litery + bez ogonków: 'Żółć' -> 'zolc' (ł jest wyjątkiem: ł -> l)."""
    tekst = unicodedata.normalize("NFKD", tekst.lower())
    tekst = "".join(c for c in tekst if not unicodedata.combining(c))
    return tekst.replace("ł", "l")


# formy nieregularne / synonimy -> wspólny lemat (klucze po normalizacji)
WYJATKI = {
    # rodziny rzeczownikowe (kluczowe też dla logiki)
    "kota": "kot", "koty": "kot", "kotem": "kot", "kocie": "kot",
    "kotow": "kot", "kotami": "kot", "kotom": "kot", "kotach": "kot",
    "psa": "pies", "psy": "pies", "psem": "pies", "psow": "pies",
    "ptaki": "ptak", "ptaka": "ptak", "ptakow": "ptak", "ptakom": "ptak",
    "zwierzeta": "zwierze", "zwierzeciem": "zwierze", "zwierzeciu": "zwierze",
    "zwierzat": "zwierze", "zwierz": "zwierze", "zwierze": "zwierze",
    "dzieci": "dziecko", "dzieciom": "dziecko",
    "ludzie": "czlowiek", "ludzi": "czlowiek", "czlowiek": "czlowiek",
    # powitania jako jeden lemat
    "czesc": "hej", "hejka": "hej", "siema": "hej", "witaj": "hej",
    # podziękowania jako jeden lemat
    "dzieki": "dziekuje", "dziekujemy": "dziekuje", "dziekuje": "dziekuje",
    # przeprosiny
    "przepraszam": "przepraszam", "wybaczcie": "wybacz",
    # potwierdzenia
    "spoko": "ok",
}

# końcówki fleksyjne, od najdłuższej; odcinamy co najwyżej jedną
KONCOWKI = (
    "ymi", "ami", "ach", "ego", "emu", "ych",
    "ow", "om", "em", "ej", "ym", "im",
    "ie", "y", "i", "a", "e", "u",
)


def lematyzuj(token: str) -> str:
    if token in WYJATKI:
        return WYJATKI[token]
    for konc in KONCOWKI:
        if token.endswith(konc) and len(token) - len(konc) >= 3:
            return token[: -len(konc)]
    return token


def tokeny(tekst: str) -> list:
    return re.findall(r"[a-z0-9]+", normalizuj(tekst))


def tokeny_lemat(tekst: str) -> list:
    """Tokeny znormalizowane i sprowadzone do lematów (cechy klasyfikatorów)."""
    return [lematyzuj(t) for t in tokeny(tekst)]
