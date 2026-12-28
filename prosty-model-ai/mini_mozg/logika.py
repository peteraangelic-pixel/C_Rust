"""Prosty silnik logiki: przechodniość relacji 'jest' (sylogizm).

Składnia kanoniczna (świadome uproszczenie eksperymentu — patrz README):
  przesłanki po ';':  "wszyscy koty sa zwierzeta" / "mruczek jest kot" /
                      "reks nie jest kot"
  pytanie:            "czy mruczek jest zwierzeta?"
Odpowiedź tak/nie/nie-wiadomo wraz z łańcuchem dowodu.
Uwaga: formy podajemy w jednej, kanonicznej formie (mianownik) — model
nie odmienia jeszcze polskiego jak człowiek.
"""

from __future__ import annotations

from .jezyk import lematyzuj, tokeny
from .model import normalizuj  # noqa: F401

KWANTYFIKATORY = {"wszyscy", "wszystkie", "kazdy", "kazde"}


def _pojedyncza(termin: str) -> str:
    """Bardzo prosty lematyzator mnogiej: 'koty'->'kot', 'ptaki'->'ptak'."""
    wynik = []
    for tok in termin.split():
        if len(tok) > 3 and tok[-1] in ("y", "i"):
            tok = tok[:-1]
        wynik.append(tok)
    return " ".join(wynik)


def _krawedz(czesc: str):
    """'wszyscy A sa B' / 'x jest B' / 'x nie jest B' -> (A, B, pozytywna) lub None."""
    toks = tokeny(czesc)
    if not toks:
        return None
    if toks[0] in KWANTYFIKATORY and "sa" in toks:
        i = toks.index("sa")
        return (_pojedyncza(" ".join(toks[1:i])), " ".join(toks[i + 1:]), True)
    if "nie" in toks and "jest" in toks and toks.index("nie") + 1 == toks.index("jest"):
        i = toks.index("jest")
        return (" ".join(toks[:i - 1]), " ".join(toks[i + 1:]), False)
    if "jest" in toks:
        i = toks.index("jest")
        return (" ".join(toks[:i]), " ".join(toks[i + 1:]), True)
    return None


def _pytanie(czesc: str):
    toks = tokeny(czesc)
    if not toks or toks[0] != "czy" or "jest" not in toks:
        return None
    i = toks.index("jest")
    neg = i >= 2 and toks[i - 1] == "nie"
    podmiot = " ".join(toks[1:i - 1] if neg else toks[1:i])
    return podmiot, " ".join(toks[i + 1:]), neg


def _klucz(termin: str) -> str:
    """Klucz dopasowania: lematy tokenów ('kotem' i 'koty' -> 'kot')."""
    return " ".join(lematyzuj(tok) for tok in tokeny(termin))


def sprawdz(tekst: str, relacje_pamieci=None):
    """Zwraca odpowiedź logiczną (str) albo None, jeśli to nie jest zapytanie logiczne."""
    czesci = [c for c in tekst.split(";") if c.strip()]
    zap = _pytanie(czesci[-1]) if czesci else None
    if zap is None:
        return None
    krawedzie = []
    for cz in czesci[:-1]:
        k = _krawedz(cz)
        if k and k[0] and k[1]:
            krawedzie.append(k)
    for k in (relacje_pamieci or []):   # nauczone wcześniej fakty 'x jest y'
        if len(k) == 3:
            krawedzie.append((normalizuj(k[0]), normalizuj(k[2]), True))

    podmiot, cel, neg_pytania = zap
    # dopasowujemy po lematach, ale dowód pokazujemy w formach ze zdania
    wyswietl = {}
    for a, b, _p in krawedzie:
        wyswietl.setdefault(_klucz(a), _pojedyncza(normalizuj(a)))
        wyswietl.setdefault(_klucz(b), normalizuj(b))
    pk, ck = _klucz(podmiot), _klucz(cel)
    wyswietl.setdefault(pk, normalizuj(podmiot))
    wyswietl.setdefault(ck, normalizuj(cel))
    pozytywne = {(_klucz(a), _klucz(b)) for a, b, p in krawedzie if p}
    negatywne = {(_klucz(a), _klucz(b)) for a, b, p in krawedzie if not p}

    # przeszukiwanie w głąb: łańcuch podmiot -> ... -> cel
    def znajdz(start, stop, sciezka, odwiedzone):
        if start == stop:
            return sciezka
        if start in odwiedzone:
            return None
        odwiedzone = odwiedzone | {start}
        for a, b in sorted(pozytywne):
            if a == start:
                r = znajdz(b, stop, sciezka + [b], odwiedzone)
                if r:
                    return r
        return None

    lancuch = znajdz(pk, ck, [podmiot], set())
    def _formatuj(lancuch):
        return " -> ".join([wyswietl.get(pk, podmiot)]
                            + [wyswietl.get(k, k) for k in lancuch[1:]])
    if neg_pytania:
        if lancuch:
            return (f"Nie. Z przesłanek wynika, że {podmiot} jest {cel} "
                    f"({_formatuj(lancuch)}), więc zaprzeczenie jest fałszywe.")
        return f"Z podanych przesłanek nie wynika, że {podmiot} jest {cel}."
    if (pk, ck) in negatywne and not lancuch:
        return f"Nie. W przesłankach jest wprost: {podmiot} nie jest {cel}."
    if lancuch:
        return f"Tak. Dowód: {_formatuj(lancuch)}."
    return (f"Nie wiadomo na podstawie podanych przesłanek "
            f"(brak łańcucha {podmiot} -> ... -> {cel}).")
