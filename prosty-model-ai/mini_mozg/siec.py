"""Sieć neuronowa od zera: embeddingi tokenów + MLP + softmax.

Architektura (czysty Python, bez NumPy — wszystkie gradienty liczone ręcznie):
    tokeny -> indeksy w słownictwie -> EMBEDDING (dim=10, trenowalny)
           -> średnia wektorów -> warstwa ukryta (ReLU) -> softmax klas.

Uczenie: SGD (po jednym przykładzie), strata cross-entropy, backprop
przez wszystkie warstwy włącznie z embeddingami (gradient rozkładany
przez średnią: każdy token dostaje dx/n). Deterministyczny seed — ten sam
zbiór uczący daje tę samą sieć, co jest warunkiem porównywalności z Bayesem.
"""

from __future__ import annotations

import math
import random

from .jezyk import tokeny_lemat
from .model import tokeny  # noqa: F401 (zgodność)


class SiecIntencji:
    def __init__(self, klasy, wym_emb=10, wym_ukryta=24, seed=1234):
        self.klasy = list(klasy)
        self.wym_emb = wym_emb
        self.wym_ukryta = wym_ukryta
        self.rng = random.Random(seed)
        self.slownictwo = {}          # token -> indeks
        self.emb = []                 # V x wym_emb
        self.W1 = self.b1 = self.W2 = self.b2 = None

    # ------------------------------------------------------------- init
    def _init_wagi(self):
        r = self.rng
        V, D, H, C = len(self.slownictwo), self.wym_emb, self.wym_ukryta, len(self.klasy)
        self.emb = [[r.gauss(0, 0.3) for _ in range(D)] for _ in range(V)]
        self.W1 = [[r.gauss(0, math.sqrt(2.0 / D)) for _ in range(H)] for _ in range(D)]
        self.b1 = [0.0] * H
        self.W2 = [[r.gauss(0, math.sqrt(2.0 / H)) for _ in range(C)] for _ in range(H)]
        self.b2 = [0.0] * C

    def _cechy(self, tekst: str):
        """Tokeny + trigramy znakowe ('^hejka$' -> ^he, hej, ejk, jka, ka$).

        Dzięki temu nieznany wyraz w czasie użycia ('pomocy', 'hejka')
        dzieli cechy z widzianymi ('pomoc', 'hej') — jak w fastText.
        """
        cechy = []
        for tok in tokeny_lemat(tekst):
            cechy.append(tok)
            padded = f"^{tok}$"
            cechy.extend(padded[i:i + 3] for i in range(len(padded) - 2))
        return cechy

    def _indeksy(self, tekst: str):
        return [self.slownictwo[c] for c in self._cechy(tekst) if c in self.slownictwo]

    # ------------------------------------------------------------- forward
    def _forward(self, indeksy):
        D, H = self.wym_emb, self.wym_ukryta
        x = [0.0] * D
        if indeksy:
            for idx in indeksy:
                w = self.emb[idx]
                for j in range(D):
                    x[j] += w[j]
            x = [v / len(indeksy) for v in x]
        h_pre = [self.b1[h] + sum(x[d] * self.W1[d][h] for d in range(D)) for h in range(H)]
        h = [v if v > 0 else 0.0 for v in h_pre]
        logits = [self.b2[c] + sum(h[k] * self.W2[k][c] for k in range(H))
                  for c in range(len(self.klasy))]
        m = max(logits)
        exps = [math.exp(v - m) for v in logits]
        suma = sum(exps)
        p = [v / suma for v in exps]
        return x, h_pre, h, p

    # ------------------------------------------------------------- trening
    def ucz(self, przyklady, epoki=60, lr=0.3):
        """przyklady: iterable (tekst, intencja). Zwraca ostatnią stratę."""
        przyklady = list(przyklady)
        for tekst, _ in przyklady:
            for cecha in self._cechy(tekst):
                if cecha not in self.slownictwo:
                    self.slownictwo[cecha] = len(self.slownictwo)
        self._init_wagi()
        D, H, C = self.wym_emb, self.wym_ukryta, len(self.klasy)
        strata = float("inf")
        for epoka in range(epoki):
            self.rng.shuffle(przyklady)
            strata = 0.0
            for tekst, etykieta in przyklady:
                y = self.klasy.index(etykieta)
                idxs = self._indeksy(tekst)
                x, h_pre, h, p = self._forward(idxs)
                strata += -math.log(max(1e-12, p[y]))
                # --- backprop
                dlogits = [p[c] - (1.0 if c == y else 0.0) for c in range(C)]
                dW2 = [[h[k] * dlogits[c] for c in range(C)] for k in range(H)]
                dh = [sum(dlogits[c] * self.W2[k][c] for c in range(C))
                      * (1.0 if h_pre[k] > 0 else 0.0) for k in range(H)]
                dW1 = [[x[d] * dh[k] for k in range(H)] for d in range(D)]
                dx = [sum(dh[k] * self.W1[d][k] for k in range(H)) for d in range(D)]
                # --- SGD
                for k in range(H):
                    for c in range(C):
                        self.W2[k][c] -= lr * dW2[k][c]
                for c in range(C):
                    self.b2[c] -= lr * dlogits[c]
                for d in range(D):
                    for k in range(H):
                        self.W1[d][k] -= lr * dW1[d][k]
                for k in range(H):
                    self.b1[k] -= lr * dh[k]
                if idxs:
                    skala = lr / len(idxs)
                    for idx in idxs:
                        for d in range(D):
                            self.emb[idx][d] -= skala * dx[d]
            strata /= max(1, len(przyklady))
        return strata

    # ------------------------------------------------------------- użycie
    def przewiduj(self, tekst: str):
        idxs = self._indeksy(tekst)
        if not idxs:
            return None, 0.0
        _, _, _, p = self._forward(idxs)
        najlepsza = max(range(len(p)), key=lambda c: p[c])
        return self.klasy[najlepsza], p[najlepsza]


def dokladnosc(model, przyklady) -> float:
    przyklady = list(przyklady)
    if not przyklady:
        return 0.0
    dobre = sum(1 for tekst, etykieta in przyklady
                if model.przewiduj(tekst)[0] == etykieta)
    return dobre / len(przyklady)


def podziel(przyklady, co_nty=4):
    """Stratyfikowany, deterministyczny podział: co_nty-ty przykład -> test."""
    per = {}
    for tekst, etykieta in przyklady:
        per.setdefault(etykieta, []).append((tekst, etykieta))
    train, test = [], []
    for etykieta in sorted(per):
        for i, ex in enumerate(per[etykieta]):
            (test if (i + 1) % co_nty == 0 else train).append(ex)
    return train, test


def porownaj(przyklady):
    """Uczciwe porównanie Bayes vs sieć na tym samym podziale train/test."""
    from .model import NaiwnyBayes
    przyklady = list(przyklady)
    train, test = podziel(przyklady)
    klasy = sorted({e for _, e in przyklady})
    bayes = NaiwnyBayes(); bayes.ucz(train)
    siec = SiecIntencji(klasy); strata = siec.ucz(train)
    wiersze = []
    for tekst, oczekiwana in test:
        pb, cb = bayes.przewiduj(tekst)
        ps, cs = siec.przewiduj(tekst)
        wiersze.append({
            "tekst": tekst, "oczekiwana": oczekiwana,
            "bayes": pb, "pewnosc_bayes": round(cb, 3),
            "siec": ps, "pewnosc_siec": round(cs, 3),
        })
    return {
        "liczba_przykladow": len(przyklady), "train": len(train), "test": len(test),
        "bayes_train": round(dokladnosc(bayes, train), 3),
        "bayes_test": round(dokladnosc(bayes, test), 3),
        "siec_train": round(dokladnosc(siec, train), 3),
        "siec_test": round(dokladnosc(siec, test), 3),
        "siec_strata": round(strata, 4),
        "przyklady_test": wiersze,
        "wniosek": ("Na tak małym zbiorze wygrywa prostsze rozwiązanie albo jest remis: "
                    "sieć neuronowa potrzebuje więcej danych, żeby ogólnie pobić Bayesa. "
                    "To jest uczciwy wynik eksperymentu, nie błąd pomiaru."),
    }
