"""Mózg rozmowy: łączy model intencji, kalkulator, logikę, pamięć i internet.

Kolejność rozumowania (odpowiedz):
 1. nauczanie      "naucz się: <pytanie> = <odpowiedź>" / "zapamiętaj: x jest y"
 2. kalkulator      "policz 2+3*4", "ile to 15% z 200?"
 3. logika          "wszyscy koty sa zwierzeta; mruczek jest kot; czy mruczek jest zwierzeta?"
 4. baza wiedzy + pamięć (pytania znane / nauczone)
 5. intencje        (klasyfikator Bayesa od zera) — powitania, żarty itd.
 6. internet        pytania faktyczne, gdy intencja jest niepewna (Wikipedia)
 7. fallback        uczciwe „nie wiem" + podpowiedź, jak nauczyć
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import kalkulator, logika
from .model import NaiwnyBayes, normalizuj
from .siec import SiecIntencji
from .wiedza import Pamiec, pobierz_z_wikipedii, temat_z_pytania

_ODPOWIEDZI = {
    "powitanie": ["Cześć! Miło Cię widzieć. Czym mogę służyć?",
                 "Dzień dobry! W czym mogę pomóc?"],
    "pozegnanie": ["Do widzenia! Miłego dnia!", "Pa! Zapraszam ponownie."],
    "jak_sie_masz": ["Dobrze, dziękuję! A Ty jak się masz?",
                     "Świetnie — właśnie się uczę nowych rzeczy. A u Ciebie?"],
    "kim_jestes": ["Jestem MiniMózg — prosty model napisany od zera (bez bibliotek ML). "
                   "Umiem rozmawiać o prostych sprawach, liczyć, wnioskować logicznie "
                   "i uczyć się od Ciebie."],
    "pomoc": ["Potrafię:\n"
              "  • policzyć: 'policz 12*9+5' albo 'ile to 15% z 200?'\n"
              "  • odpowiedzieć na proste pytania z wiedzy: 'jaka jest stolica Polski?'\n"
              "  • wnioskować: 'wszyscy koty sa zwierzeta; mruczek jest kot; czy mruczek jest zwierzeta?'\n"
              "  • nauczyć się nowego: 'naucz się: stolica Norwegii = Oslo'\n"
              "  • zapamiętać relację: 'zapamiętaj: mruczek jest kot'\n"
              "  • gdy nie wiem — zapytać Wikipedii (jeśli jest internet)"],
    "podziekowanie": ["Nie ma za co!", "Miło mi pomóc."],
    "potwierdzenie": ["Rozumiem!", "Jasne, zgadzamy się.", "Dokładnie tak."],
    "przeprosiny": ["Spokojnie, wszystko w porządku.", "Nie ma sprawy — wybaczam."],
    "opinia": ["Nie mam własnych opinii jak człowiek, ale mogę policzyć, sprawdzić fakty albo skorzystać z tego, czego mnie nauczyłeś."],
    "czas_data": ["Aktualny czas podaję poniżej, w odpowiedzi rozpoznanej jako pytanie o czas."],
    "zart": ["Dlaczego komputer poszedł do lekarza? Bo miał wirusa.",
             "Ile kosztuje żart o elektryku? Jeden żart... prąd jest za darmo.",
             "Co robi programista w ogrodzie? Kopie głębiej w dokumentacji."],
}

_DNI = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
_MIESIACE = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
            "lipca", "sierpnia", "września", "października", "listopada", "grudnia"]


def _probuj_czas(tekst: str):
    t = normalizuj(tekst)
    if not re.search(r"\b(godzin\w*|data|daty|dzien)\b", t):
        return None
    if not re.search(r"(godzin|data|dzis|ktory|jaki)", t):
        return None
    teraz = datetime.now()
    return (f"Dziś jest {_DNI[teraz.weekday()]}, {teraz.day} {_MIESIACE[teraz.month - 1]} "
            f"{teraz.year} r., godzina {teraz:%H:%M}.")


_PYTANIE_FAKTYCZNE = ("jaka", "jaki", "jakie", "kto", "gdzie", "kiedy", "co", "czym", "dlaczego", "czy")


class MiniMozg:
    def __init__(self, katalog_danych=None, pamiec_path=None, szukaj=None,
                 dostep_do_internetu: bool = True, uzyj_sieci: bool = False):
        baza = Path(katalog_danych) if katalog_danych else Path(__file__).resolve().parent.parent / "dane"
        self.pamiec = Pamiec(pamiec_path or (baza / "pamiec.json"))
        self.szukaj = szukaj or pobierz_z_wikipedii
        self.dostep_do_internetu = dostep_do_internetu
        self._licznik = 0

        # --- model intencji uczony od zera na dane/intencje.json
        intencje = json.loads((baza / "intencje.json").read_text(encoding="utf-8"))
        self.model = NaiwnyBayes()
        self.model.ucz((tekst, etykieta)
                       for etykieta, teksty in intencje.items() for tekst in teksty)
        # --- opcjonalnie: sieć neuronowa od zera (embedding+MLP) na tych samych danych
        self.siec = None
        self.model_typ = "naiwny Bayes"
        if uzyj_sieci:
            self.siec = SiecIntencji(sorted(intencje))
            self.siec.ucz((tekst, etykieta)
                          for etykieta, teksty in intencje.items() for tekst in teksty)
            self.model_typ = "sieć neuronowa (embedding+MLP)"
        self.ostatnie_zrodlo = "—"
        self.ostatnia_intencja = None
        self.ostatnia_pewnosc = 0.0

        # --- lokalna baza wiedzy (pytania znane)
        self.baza_qa = {}
        for wpis in json.loads((baza / "baza_wiedzy.json").read_text(encoding="utf-8"))["qa"]:
            for p in wpis["pytania"]:
                self.baza_qa[normalizuj(p).strip(" ?")] = wpis["odpowiedz"]

    # ------------------------------------------------------------- nauczanie
    def _probuj_nauczyc(self, tekst: str):
        t = tekst.strip()
        m = re.match(r"(?i)naucz się\s*:\s*(.+?)\s*=\s*(.+)$", t)
        if m:
            self.pamiec.naucz_qa(m.group(1), m.group(2))
            return f"Zapamiętane: {m.group(1).strip()} = {m.group(2).strip()}. Sprawdzam to przy następnym pytaniu."
        m = re.match(r"(?i)zapamiętaj\s*:\s*(.+?)\s+jest\s+(.+)$", t)
        if m:
            self.pamiec.naucz_relacji(m.group(1), m.group(2))
            return f"Zapamiętane: {m.group(1).strip()} jest {m.group(2).strip()}."
        return None

    # ------------------------------------------------------------- kalkulator
    def _probuj_liczyc(self, tekst: str):
        if not kalkulator.czy_to_dzialanie(tekst):
            return None
        # wyrazenie moze byc w srodku zdania: 'czesc, ile to 15% z 200?'
        expr = tekst.strip()
        low = expr.lower()
        for wyzwalacz in ("ile to", "ile jest", "policz", "oblicz"):
            poz = low.find(wyzwalacz)
            if poz >= 0:
                expr = expr[poz + len(wyzwalacz):].strip()
                break
        else:
            kandydaci = [i for i in (expr.find("("), low.find("pierwiastek")) if i >= 0]
            import re as _re
            m = _re.search(r"\d", expr)
            if m:
                kandydaci.append(m.start())
            if kandydaci:
                expr = expr[min(kandydaci):]
        # polskie 'pierwiastek z X' -> sqrt(X)
        expr = re.sub(r"(?i)pierwiastek\s+z\s+", "sqrt", expr)
        try:
            wynik = kalkulator.licz(expr)
        except kalkulator.BladObliczen as e:
            return f"Hmm, nie umiem tego policzyć: {e}. Przykład: 'policz 2+3*4'."
        return f"To będzie {kalkulator.sformatuj(wynik)}."

    # ------------------------------------------------------------- odpowiedz
    def odpowiedz(self, tekst: str) -> str:
        self._licznik += 1
        self.ostatnie_zrodlo = "nie wiem"
        self.ostatnia_intencja = None
        self.ostatnia_pewnosc = 0.0
        # 1) nauczanie
        r = self._probuj_nauczyc(tekst)
        if r:
            self.ostatnie_zrodlo = "pamięć (nauczanie)"
            return r
        # 2) kalkulator
        r = self._probuj_liczyc(tekst)
        if r:
            self.ostatnie_zrodlo = "kalkulator"
            return r
        # 3) logika (sylogizm / relacje nauczone)
        r = logika.sprawdz(tekst, self.pamiec.relacje)
        if r:
            self.ostatnie_zrodlo = "logika"
            return r
        # 4) baza wiedzy lokalna + pamięć nauczona
        klucz = normalizuj(tekst).strip(" ?")
        if klucz in self.baza_qa:
            self.ostatnie_zrodlo = "baza wiedzy"
            return self.baza_qa[klucz]
        r = self.pamiec.zapytaj(tekst)
        if r:
            self.ostatnie_zrodlo = "pamięć (nauczone)"
            return r
        temat = temat_z_pytania(tekst)
        if temat in self.baza_qa:
            self.ostatnie_zrodlo = "baza wiedzy"
            return self.baza_qa[temat]
        # 4b) zegar: aktualna data i godzina (nie wymaga intencji ani internetu)
        r = _probuj_czas(tekst)
        if r:
            self.ostatnie_zrodlo = "zegar (data i czas)"
            return r
        # 5) intencje rozmowne. Strażnik: pytanie faktyczne (jaka/kto/co...)
        # omija intencje i idzie do internetu — sieć bywa przepewna poza danymi,
        # a Bayes ma tu konserwatywne pewności. Wyjątki konwersacyjne (co
        # potrafisz, kim jesteś, jak się masz) przechodzą, gdy Bayes jest pewny.
        intencja_b, pewnosc_b = self.model.przewiduj(tekst)
        pierwsze = tekst.strip().lower().split()
        faktyczne = bool(pierwsze and pierwsze[0].strip("?") in _PYTANIE_FAKTYCZNE)
        # wyjątek tylko dla jawnych starterów konwersacyjnych — sama etykieta
        # Bayesa nie wystarcza ('jaka jest stolica...' wygląda jak 'jaka jest data')
        norm = normalizuj(tekst)
        konwersacyjne = any(s in norm for s in (
            "co potrafisz", "kim jestes", "jak sie masz", "co slychac",
            "twoje zdanie", "co sadzisz", "co o tym myslisz", "jakie masz zdanie"))
        if not faktyczne or konwersacyjne:
            intencja, pewnosc = intencja_b, pewnosc_b
            if self.siec is not None:
                int_s, pewn_s = self.siec.przewiduj(tekst)
                if int_s and pewn_s >= 0.5:
                    intencja, pewnosc = int_s, pewn_s
            prog = 0.35
            if intencja and pewnosc >= prog:  # krótkie frazy: Bayes daje ~0.4-0.6
                self.ostatnie_zrodlo = f"intencja ({self.model_typ})"
                self.ostatnia_intencja = intencja
                self.ostatnia_pewnosc = round(pewnosc, 3)
                warianty = _ODPOWIEDZI[intencja]
                return warianty[self._licznik % len(warianty)]
        # 6) pytanie faktyczne -> internet, jeśli dostępny
        toks = tekst.strip().lower().split()
        if toks and toks[0].strip("?") in _PYTANIE_FAKTYCZNE:
            if self.dostep_do_internetu:
                wynik = self.szukaj(temat or tekst)
                if wynik:
                    self.ostatnie_zrodlo = "internet (Wikipedia)"
                    return f"Z internetu (Wikipedia): {wynik}"
            return ("Tego jeszcze nie wiem, a nie mam teraz dostępu do internetu "
                    "(albo internet nie odpowiedział). Możesz mnie nauczyć: "
                    f"'naucz się: {temat or tekst.strip('?')} = <odpowiedź>'.")
        # 7) fallback
        return ("Hmm, tego jeszcze nie rozumiem. Napisz 'pomoc', żeby zobaczyć, "
                "co umiem — albo mnie czegoś naucz.")
