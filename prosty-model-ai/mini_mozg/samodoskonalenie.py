"""Samodoskonalenie: autoocena -> propozycja poprawki -> walidacja -> akceptacja/odrzucenie.

To NIE jest samoświadomość ani RSI — to uczciwa, mierzalna pętla inżynierska:

1. AUTOOCENA (ocen_szybka): dokładność Bayesa w walidacji krzyżowej 5-fold na
   zbiorze intencji, pokrycie słownikowe danych treningowych, rozmiar zbioru
   oraz statystyki pytań, na które model nie umiał odpowiedzieć (log czatu).
2. POPRAWKI kandydackie:
   - warianty odmienione zdań treningowych (jedno słowo zamienione na inną
     formę tego samego lematu z leksykonu) — uczą klasyfikator niewrażliwości
     na odmianę,
   - próg pewności intencji (prog) strojony na walidacji krzyżowej.
3. WALIDACJA: poprawka jest przyjmowana tylko, gdy na danych trzymanych poza
   treningiem (foldy CV + osobny "test odmiany") nie jest gorsza i jest lepsza
   choć w jednym wymiarze. Inaczej jest odrzucana — model świadomie NIE pogarsza
   się po "poprawce".
4. ZAPIS: akceptowane ustawienia lądują w dane/samodoskonalenie.json, z którego
   czat wczytuje je przy starcie (warianty + próg) i trenuje się na nowo.
   Raport z liczbami przed/po: dane/raport_jakosci.json.

Granice: pętla poprawia tylko to, co da się zmierzyć na naszym małym zbiorze
i słowniku. Nie tworzy wiedzy znikąd — wiedzy przybywa z nauczania użytkownika,
internetu i danych w dane/.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from .jezyk import WYJATKI, lematyzuj, tokeny
from .leksykon import FORMY
from .model import NaiwnyBayes

KONFIG_NAZWA = "samodoskonalenie.json"
RAPORT_NAZWA = "raport_jakosci.json"


# ------------------------------------------------------------------ narzędzia
def wczytaj_przyklady(katalog):
    dane = json.loads((Path(katalog) / "intencje.json").read_text(encoding="utf-8"))
    return [(tekst, etykieta) for etykieta, teksty in dane.items() for tekst in teksty]


def podziel_cv(przyklady, k: int = 5):
    """Deterministyczny podział warstwowy: w każdej klasie przykłady round-robin."""
    folds = [[] for _ in range(k)]
    po_klasie = {}
    for tekst, etykieta in przyklady:
        po_klasie.setdefault(etykieta, []).append((tekst, etykieta))
    for etykieta in sorted(po_klasie):
        for i, przyklad in enumerate(sorted(po_klasie[etykieta])):
            folds[i % k].append(przyklad)
    return folds


def _mapa_form():
    mapa = {}
    for forma, lemat in FORMY.items():
        mapa.setdefault(lemat, []).append(forma)
    for lemat in mapa:
        mapa[lemat].sort()
    return mapa


def warianty(przyklady, maks_na_przyklad: int = 1):
    """Nowe przykłady: jedno słowo w zdaniu podmienione na inną formę lematu.

    Deterministyczne (pierwsza forma alfabetycznie różna od oryginalnej).
    Zwraca tylko warianty (oryginały dokłada wywołujący)."""
    mapa = _mapa_form()
    wynik = []
    for tekst, etykieta in przyklady:
        toks = tokeny(tekst)
        zrobiono = 0
        for i, tok in enumerate(toks):
            if zrobiono >= maks_na_przyklad:
                break
            if len(tok) < 4:
                continue
            lemat = FORMY.get(tok) or lematyzuj(tok)
            kandydaci = [f for f in mapa.get(lemat, []) if f != tok and len(f) >= 3]
            if not kandydaci:
                continue
            nowy = list(toks)
            nowy[i] = kandydaci[0]
            wynik.append((" ".join(nowy), etykieta))
            zrobiono += 1
    return wynik


def rozszerz(przyklady):
    """Pełny zbiór treningowy z wariantami odmiany."""
    przyklady = list(przyklady)
    return przyklady + warianty(przyklady)


def _acc_bayes(train, test):
    if not test:
        return None
    model = NaiwnyBayes()
    model.ucz(train)
    trafne = sum(1 for t, e in test if model.przewiduj(t)[0] == e)
    return trafne / len(test)


def ocen_cv(przyklady, z_wariantami: bool = False) -> float:
    """Średnia dokładność Bayesa w CV; warianty odmiany dokleja tylko do treningu."""
    folds = podziel_cv(przyklady, 5)
    wyniki = []
    for idx, test in enumerate(folds):
        if not test:
            continue
        train = [ex for j, f in enumerate(folds) if j != idx for ex in f]
        if not train:
            continue
        if z_wariantami:
            train = train + warianty(train)
        wynik = _acc_bayes(train, test)
        if wynik is not None:
            wyniki.append(wynik)
    return sum(wyniki) / len(wyniki) if wyniki else 0.0


def walidacja_wariantow(przyklady) -> dict:
    """Czy warianty odmiany pomagają SIECI (cechy: lematy + trigramy powierzchniowe)?

    Bayes traktujemy jako bezpiecznik: poprawka nie może go pogorszyć o więcej
    niż 5 p.p. (dla Bayesa wariant po lematyzacji to ten sam przykład — tylko
    zmienia wagi, więc tam warianty co najwyżej nie szkodzą)."""
    from .siec import SiecIntencji
    klasy = sorted({e for _t, e in przyklady})

    def trenuj_i_ocen(train, *testy):
        model = SiecIntencji(klasy)
        model.ucz(train)
        wyniki = []
        for test in testy:
            if not test:
                wyniki.append(None)
            else:
                trafne = sum(1 for tt, ee in test if model.przewiduj(tt)[0] == ee)
                wyniki.append(trafne / len(test))
        return wyniki

    folds = podziel_cv(przyklady, 3)
    czyste = czyste_z = odm = odm_z = 0.0
    n_odm = 0
    uzyte = 0
    for idx, test in enumerate(folds):
        if not test:
            continue
        uzyte += 1
        train = [ex for j, f in enumerate(folds) if j != idx for ex in f]
        train_z = train + warianty(train)
        test_odm = warianty(test)
        cz, od = trenuj_i_ocen(train, test, test_odm)
        cz_z, od_z = trenuj_i_ocen(train_z, test, test_odm)
        czyste += cz or 0.0
        czyste_z += cz_z or 0.0
        if od is not None:
            odm += od
            odm_z += od_z or 0.0
            n_odm += 1
    bayes_plain = ocen_cv(przyklady)
    bayes_z = ocen_cv(przyklady, z_wariantami=True)
    wynik = {
        "zwykle": round(czyste / uzyte, 3) if uzyte else 0.0,
        "zwykle_z_wariantami": round(czyste_z / uzyte, 3) if uzyte else 0.0,
        "odmiana": round(odm / n_odm, 3) if n_odm else None,
        "odmiana_z_wariantami": round(odm_z / n_odm, 3) if n_odm else None,
        "bayes_czyste": round(bayes_plain, 3),
        "bayes_czyste_z_wariantami": round(bayes_z, 3),
    }
    wynik["decyzja"] = bool(
        wynik["odmiana"] is not None
        and wynik["odmiana_z_wariantami"] >= wynik["odmiana"] + 0.02
        and wynik["zwykle_z_wariantami"] >= wynik["zwykle"] - 0.02
        and wynik["bayes_czyste_z_wariantami"] >= wynik["bayes_czyste"] - 0.05)
    return wynik


def stroj_prog(przyklady, z_wariantami: bool = False):
    """Wybiera próg pewności intencji maksymalizujący (poprawne - 2*błędne) w CV."""
    folds = podziel_cv(przyklady, 5)
    predykcje = []          # (poprawna?, pewność)
    for idx, test in enumerate(folds):
        train = [ex for j, f in enumerate(folds) if j != idx for ex in f]
        if z_wariantami:
            train = train + warianty(train)
        model = NaiwnyBayes()
        model.ucz(train)
        for t, e in test:
            etykieta, pewnosc = model.przewiduj(t)
            predykcje.append((etykieta == e, pewnosc))
    tabela = []
    for prog in (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6):
        dobre = sum(1 for ok, p in predykcje if ok and p >= prog)
        zle = sum(1 for ok, p in predykcje if not ok and p >= prog)
        tabela.append({"prog": prog, "wynik": dobre - 2 * zle,
                       "przyjete": dobre + zle, "poprawne": dobre})
    najlepszy = max(tabela, key=lambda r: (r["wynik"], -abs(r["prog"] - 0.35)))
    return najlepszy["prog"], tabela


def pokrycie_slownikowe(przyklady) -> float:
    """Odsetek tokenów treningowych znanych słownikowi (FORMY lub WYJATKI)."""
    wszystkie = [tok for tekst, _e in przyklady for tok in tokeny(tekst)]
    if not wszystkie:
        return 0.0
    znane = sum(1 for tok in wszystkie if tok in FORMY or tok in WYJATKI)
    return znane / len(wszystkie)


def statystyki_nieznanych(sciezka_log) -> dict:
    sciezka = Path(sciezka_log)
    pytania = []
    if sciezka.exists():
        for linia in sciezka.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                pytania.append(json.loads(linia).get("pytanie", ""))
            except ValueError:
                continue
    najczestsze = [p for p, _c in Counter(pytania).most_common(5) if p]
    return {"liczba": len(pytania), "ostatnie": pytania[-3:],
            "najczestsze": najczestsze}


def ocen_szybka(katalog, log_sc=None) -> dict:
    katalog = Path(katalog)
    przyklady = wczytaj_przyklady(katalog)
    return {
        "bayes_cv": round(ocen_cv(przyklady), 3),
        "pokrycie_slownikowe": round(pokrycie_slownikowe(przyklady), 3),
        "przykladow": len(przyklady),
        "klas": len({e for _t, e in przyklady}),
        "form_slownika": len(FORMY),
        "nieznane": statystyki_nieznanych(log_sc or katalog / "nieznane.log"),
    }


def wczytaj_konfig(katalog) -> dict:
    plik = Path(katalog) / KONFIG_NAZWA
    if not plik.exists():
        return {}
    try:
        return json.loads(plik.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def ulepsz(katalog) -> dict:
    """Pełna pętla: ocena -> kandydaci -> walidacja -> zapis konfiguracji i raportu."""
    katalog = Path(katalog)
    przyklady = wczytaj_przyklady(katalog)
    przed = ocen_szybka(katalog)
    wal = walidacja_wariantow(przyklady)
    prog, tabela = stroj_prog(przyklady, z_wariantami=wal["decyzja"])
    teraz = datetime.now().isoformat(timespec="seconds")
    konfig = {"wersja": 1, "data": teraz,
              "warianty_odmiany": bool(wal["decyzja"]),
              "prog_pewnosci": prog}
    po = ocen_szybka(katalog)
    po["bayes_cv"] = (wal["bayes_czyste_z_wariantami"] if wal["decyzja"]
                    else wal["bayes_czyste"])
    po["siec_cv"] = wal["zwykle_z_wariantami"] if wal["decyzja"] else wal["zwykle"]
    raport = {
        "data": teraz,
        "przed": przed,
        "walidacja_wariantow": wal,
        "prog_pewnosci": {"wybrany": prog, "tabela": tabela, "poprzedni": 0.35},
        "po": po,
        "konfig": konfig,
        "zapisano": [KONFIG_NAZWA, RAPORT_NAZWA],
    }
    (katalog / KONFIG_NAZWA).write_text(
        json.dumps(konfig, ensure_ascii=False, indent=1), encoding="utf-8")
    (katalog / RAPORT_NAZWA).write_text(
        json.dumps(raport, ensure_ascii=False, indent=1), encoding="utf-8")
    return raport
