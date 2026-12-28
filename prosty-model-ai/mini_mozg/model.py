"""Model 'od zera': naiwny klasyfikator Bayesa (uczenie tylko z stdlib).

Uczymy się na plikach JSON z folderu dane/ — żadnych wag z internetu,
żadnych bibliotek ML. Model = zliczenia tokenów per intencja + reguła Bayesa.
To nie jest wielki LLM; to uczciwy, mały, trenowany od zera klasyfikator
intencji rozmowy. Poniżej niego (w czat.py) dokładamy moduły symboliczne:
kalkulator, logikę i pamięć/internet.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from .jezyk import normalizuj, tokeny, tokeny_lemat  # noqa: F401  (re-eksport)

class NaiwnyBayes:
    """Klasyfikator intencji: P(intencja) * Π P(token|intencja), z wygładzaniem."""

    def __init__(self, alfa: float = 1.0):
        self.alfa = alfa
        self._zliczenia = defaultdict(Counter)   # intencja -> Counter tokenów
        self._dokumenty = Counter()              # intencja -> liczba przykładów
        self._slownictwo = set()

    def ucz(self, przyklady) -> None:
        """przyklady: iterable (tekst, intencja)."""
        for tekst, intencja in przyklady:
            for tok in tokeny_lemat(tekst):
                self._zliczenia[intencja][tok] += 1
                self._slownictwo.add(tok)
            self._dokumenty[intencja] += 1

    def przewiduj(self, tekst: str):
        """Zwraca (intencja, pewność 0..1 po softmaxie logarytmów)."""
        toks = tokeny_lemat(tekst)
        V = max(1, len(self._slownictwo))
        suma_dok = sum(self._dokumenty.values()) or 1
        logi = {}
        for intencja, dok in self._dokumenty.items():
            w = math.log((dok + self.alfa) / (suma_dok + self.alfa * len(self._dokumenty)))
            razem = sum(self._zliczenia[intencja].values())
            for tok in toks:
                w += math.log((self._zliczenia[intencja][tok] + self.alfa)
                              / (razem + self.alfa * V))
            logi[intencja] = w
        if not logi:
            return None, 0.0
        najlepsza = max(logi, key=logi.get)
        m = max(logi.values())
        exps = {k: math.exp(v - m) for k, v in logi.items()}
        pewnosc = exps[najlepsza] / sum(exps.values())
        return najlepsza, pewnosc
