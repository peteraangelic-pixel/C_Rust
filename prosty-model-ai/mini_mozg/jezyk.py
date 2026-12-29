"""Warstwa językowa: normalizacja, lematyzacja, synonimy.

Kolejność rozpoznawania lematu (lematyzuj):
 1. WYJĄTKI — synonimy i rodziny nieregularne/niesłownikowe (hejka->hej),
 2. FORMY z leksykonu (module leksykon.py — prawdziwe paradygmaty: kot/koty/
     kotem/kocie -> kot; robie/robisz/robilismy -> robic; ksiazce -> ksiazka),
 3. reguły czasownikowe z WALIDACJĄ: kandydat na bezokolicznik musi istnieć
     w zbiorze znanych czasowników (pisze -> pisac, pracuje -> pracowac),
 4. kandydaci rzeczownikowo-przymiotnikowi walidowani w leksykonie,
 5. stare odcięcie jednej końcówki — tylko dla słów spoza słownika (OOV).

Formy nauczone z internetu baza SQLite (baza.py) dopisuje do FORMY, więc
krok 2 obejmuje też słownictwo spoza ręcznego rdzenia.
"""

from __future__ import annotations

import re
import unicodedata

from .leksykon import FORMY, LEMATY

_CZASOWNIKI = LEMATY["czasowniki"]
_RZECZ_PRZYM = LEMATY["rzeczowniki"] | LEMATY["przymiotniki"]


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

# końcówki fleksyjne, od najdłuższej; odcinamy co najwyżej jedną (krok 5)
KONCOWKI = (
    "ymi", "ami", "ach", "ego", "emu", "ych",
    "ow", "om", "em", "ej", "ym", "im",
    "ie", "y", "i", "a", "e", "u",
)

_ZMIANY_KONCA = (("szcz", "sc"), ("żdż", "zd"), ("dzi", "d"), ("ci", "t"),
                 ("si", "s"), ("zi", "z"), ("ni", "n"), ("li", "l"),
                 ("sz", "s"), ("cz", "k"), ("dz", "g"), ("c", "k"))


def _warianty_rdzenia(rdzen: str):
    """Rdzeń + warianty po cofnięciu zmiękczenia końca (pisz->pis, ksiazc->ksiazk)."""
    yield rdzen
    for suf, zam in _ZMIANY_KONCA:
        if rdzen.endswith(suf) and len(rdzen) > len(suf):
            yield rdzen[: -len(suf)] + zam


_KONCOWKI_PRZESZLE = (
    "libysmy", "lybysmy", "libyscie", "lybyscie", "lismy", "liscie", "lyscie",
    "lbym", "labys", "laby", "liby", "lyby",
    "lem", "les", "lam", "las", "lala", "lalo", "lali", "laly", "lal",
    "la", "lo", "li", "ly", "l",
)


def _kandydaci_czasownika(tok: str):
    """Kandydaci na bezokolicznik dla form czasownikowych (walidacja u wywołującego)."""
    for konc in _KONCOWKI_PRZESZLE:
        if tok.endswith(konc) and len(tok) - len(konc) >= 2:
            p = tok[: -len(konc)]
            for v in _warianty_rdzenia(p):
                yield v + "c"
            break
    wzorce = (
        (r"(.+)ujecie$", lambda g: [g + "owac"]),
        (r"(.+)ujemy$", lambda g: [g + "owac"]),
        (r"(.+)ujesz$", lambda g: [g + "owac"]),
        (r"(.+)uje$", lambda g: [g + "owac"]),
        (r"(.+)uja$", lambda g: [g + "owac"]),
        (r"(.+)acie$", lambda g: [g + "ac"]),
        (r"(.+)icie$", lambda g: [g + "ic"]),
        (r"(.+)ycie$", lambda g: [g + "yc"]),
        (r"(.+)ecie$", lambda g: [g + "ec"] + [v + "ac" for v in _warianty_rdzenia(g)]),
        (r"(.+)amy$", lambda g: [g + "ac"]),
        (r"(.+)imy$", lambda g: [g + "ic"]),
        (r"(.+)ymy$", lambda g: [g + "yc"]),
        (r"(.+)emy$", lambda g: [g + "ec"] + [v + "ac" for v in _warianty_rdzenia(g)]),
        (r"(.+)asz$", lambda g: [g + "ac"]),
        (r"(.+)isz$", lambda g: [g + "ic"]),
        (r"(.+)ysz$", lambda g: [g + "yc"]),
        (r"(.+)esz$", lambda g: [g + "ec"] + [v + "ac" for v in _warianty_rdzenia(g)]),
        (r"(.+)aja$", lambda g: [g + "ac"]),
        (r"(.+)je$", lambda g: [g + "ac", g + "ic", g + "ec"]),
        (r"(.+)ia$", lambda g: [g + "ic", g + "yc"]),
        (r"(.+)ie$", lambda g: [g + "ic", g + "ec"] + [v + "ac" for v in _warianty_rdzenia(g)]),
        (r"(.+)a$", lambda g: [g + "ac"] + [v + "ac" for v in _warianty_rdzenia(g)]),
        (r"(.+)i$", lambda g: [g + "ic", g + "yc", g + "ec"]),
        (r"(.+)e$", lambda g: [v + "ac" for v in _warianty_rdzenia(g)] + [g + "ec", g + "ic"]),
        (r"(.+)my$", lambda g: [g + "ac", g + "ic", g + "ec"]),
        (r"(.+)m$", lambda g: [g + "ac", g + "ic", g + "ec"]),
    )
    for wzor, fn in wzorce:
        m = re.match(wzor, tok)
        if m and len(m.group(1)) >= 2:
            yield from fn(m.group(1))


def _kandydat_rzecz_przym(tok: str):
    for konc in KONCOWKI:
        if tok.endswith(konc) and len(tok) - len(konc) >= 2:
            rdzen = tok[: -len(konc)]
            kandydaci = [rdzen + "a", rdzen + "o", rdzen, rdzen + "y", rdzen + "i", rdzen + "e"]
            for v in _warianty_rdzenia(rdzen):
                kandydaci += [v + "a", v + "o", v]
            for k in kandydaci:
                if k in _RZECZ_PRZYM:
                    return k
    return None


def lematyzuj(token: str, _gleb: int = 0) -> str:
    if token in WYJATKI:
        return WYJATKI[token]
    if token in FORMY:
        return FORMY[token]
    if _gleb == 0 and token.startswith("naj") and len(token) > 5:
        r = lematyzuj(token[3:], _gleb=1)          # najszybszy -> szybszy -> szybki
        if r != token[3:]:
            return r
    for cand in _kandydaci_czasownika(token):
        if cand in _CZASOWNIKI:
            return cand
    r = _kandydat_rzecz_przym(token)
    if r:
        return r
    for konc in KONCOWKI:                            # krok 5: OOV jak dawniej
        if token.endswith(konc) and len(token) - len(konc) >= 3:
            return token[: -len(konc)]
    return token


# Zdania-szablony utrzymaniowe z Wikipedii i stron wiki (nie niosą wiedzy,
# a ranking retrieval lubi je wybierać, bo zawierają słowa „artykułu/dyskusji”).
_WZORCE_METATEKSTOWE = (
    "dokladniejsze informacje o tym, co nalezy poprawic",
    "co nalezy poprawic",
    "znajduja sie w dyskusji",
    "w dyskusji tego artykulu",
    "w dyskusji artykulu",
    "pomoz w poprawie",
    "ten artykul wymaga",
    "artykul wymaga poprawy",
    "gorace tematy",
    "[edytuj]",
    "edytuj sekcje",
)


def czy_metazdanie(tekst: str) -> bool:
    """True dla zdań-szablonów (bannerów utrzymaniowych), nie dla treści."""
    low = normalizuj(tekst)
    return any(w in low for w in _WZORCE_METATEKSTOWE)


def tokeny(tekst: str) -> list:
    return re.findall(r"[a-z0-9]+", normalizuj(tekst))


def tokeny_lemat(tekst: str) -> list:
    """Tokeny znormalizowane i sprowadzone do lematów (cechy klasyfikatorów)."""
    return [lematyzuj(t) for t in tokeny(tekst)]
