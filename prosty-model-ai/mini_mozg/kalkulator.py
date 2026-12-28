"""Kalkulator z własnym parserem (tokenizer + zstępujący rekursywnie).

Obsługuje: + - * : (i 'razy', 'x'), nawiasy, potęgę ^ i **, pierwiastek,
procent ('15% z 200', '10%'), przecinek dziesiętny po polsku, kolejność
działań. Dzielenie przez zero -> komunikat po polsku, nie wyjątek na zewnątrz.
"""

from __future__ import annotations

import math
import re


class BladObliczen(Exception):
    pass


_TOKEN_RE = re.compile(r"\s*(?:(\d+(?:[.,]\d+)?)|([+\-*/^%()])|(razy|pierwiastek|sqrt))")


def _tokenizuj(expr: str):
    toks, i = [], 0
    while i < len(expr):
        if expr[i].isspace():
            i += 1
            continue
        m = _TOKEN_RE.match(expr, i)
        if not m or m.start() != i:
            raise BladObliczen(f"nie rozumiem fragmentu: {expr[i:]!r}")
        liczba, op, slowo = m.groups()
        if liczba is not None:
            toks.append(("liczba", float(liczba.replace(",", "."))))
        elif op is not None:
            toks.append(("op", op))
        else:
            toks.append(("op", "*" if slowo == "razy" else slowo))
        i = m.end()
    toks.append(("koniec", None))
    return toks


class Parser:
    """Gramatyka: expr -> term (+/- term)* ; term -> czynnik (*// czynnik)* ;
    czynnik -> podstawa (^ czynnik)? ; podstawa -> liczba%?, (expr), pierwiastek..."""

    def __init__(self, toks):
        self.toks = toks
        self.i = 0

    def _obecny(self):
        return self.toks[self.i]

    def _wez(self, rodzaj=None, wartosc=None):
        tok = self.toks[self.i]
        if rodzaj and tok[0] != rodzaj:
            raise BladObliczen(f"oczekiwano {rodzaj}, jest {tok[0]}")
        if wartosc and tok[1] != wartosc:
            raise BladObliczen(f"oczekiwano {wartosc!r}, jest {tok[1]!r}")
        self.i += 1
        return tok

    def parsuj(self):
        wartosc = self._expr()
        if self._obecny()[0] != "koniec":
            raise BladObliczen("zostały resztki wyrażenia po obliczeniu")
        return wartosc

    def _expr(self):
        wartosc = self._term()
        while self._obecny()[1] in ("+", "-"):
            op = self._wez()[1]
            prawa = self._term()
            wartosc = wartosc + prawa if op == "+" else wartosc - prawa
        return wartosc

    def _term(self):
        wartosc = self._czynnik()
        while self._obecny()[1] in ("*", "/"):
            op = self._wez()[1]
            prawa = self._czynnik()
            if op == "/" and prawa == 0:
                raise BladObliczen("nie można dzielić przez zero")
            wartosc = wartosc * prawa if op == "*" else wartosc / prawa
        return wartosc

    def _czynnik(self):
        wartosc = self._podstawa()
        if self._obecny()[1] == "^":
            self._wez()
            wartosc = wartosc ** self._czynnik()   # prawostronna łączność
        return wartosc

    def _podstawa(self):
        tok = self._obecny()
        if tok[1] in ("+", "-"):
            self._wez()
            wartosc = self._podstawa()
            return wartosc if tok[1] == "+" else -wartosc
        if tok[1] in ("pierwiastek", "sqrt"):
            self._wez()
            arg = self._podstawa()
            if arg < 0:
                raise BladObliczen("pierwiastek z liczby ujemnej nie istnieje (w liczbach rzeczywistych)")
            return math.sqrt(arg)
        if tok[1] == "(":
            self._wez()
            wartosc = self._expr()
            self._wez("op", ")")
        elif tok[0] == "liczba":
            wartosc = self._wez()[1]
        else:
            raise BladObliczen(f"nieoczekiwany token: {tok[1]!r}")
        if self._obecny()[1] == "%":     # np. 200 * 10%
            self._wez()
            wartosc /= 100.0
        return wartosc


_PROCENT_Z = re.compile(r"(\d+(?:[.,]\d+)?)\s*%\s*z\s*(\d+(?:[.,]\d+)?)")


def licz(expr: str) -> float:
    expr = expr.strip().strip("?").strip()
    expr = expr.replace("**", "^").replace("×", "*").replace(":", "/")
    m = _PROCENT_Z.fullmatch(expr)
    if m:
        return float(m.group(1).replace(",", ".")) / 100.0 * float(m.group(2).replace(",", "."))
    expr = re.sub(r"(\d)\s*x\s*(\d)", r"\1*\2", expr)   # 12x9
    return Parser(_tokenizuj(expr)).parsuj()


def sformatuj(wartosc: float) -> str:
    if abs(wartosc - round(wartosc)) < 1e-9:
        return str(int(round(wartosc)))
    return f"{wartosc:.6f}".rstrip("0").rstrip(".").replace(".", ",")


def czy_to_dzialanie(tekst: str) -> bool:
    t = tekst.strip().lower()
    if re.search(r"\d\s*%\s*z\s*\d", t):
        return True
    if t.startswith(("policz", "oblicz", "ile to", "ile jest", "pierwiastek")):
        return True
    return bool(re.search(r"\d\s*[-+*/^x×]\s*-?\d|\d\s*[-+*/^]\s*\(|pierwiastek|sqrt\s*\(", t))
