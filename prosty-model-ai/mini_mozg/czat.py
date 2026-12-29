"""Mózg rozmowy: łączy model intencji, kalkulator, logikę, pamięć i internet.

Kolejność rozumowania (odpowiedz):
 1. nauczanie      "naucz się: <pytanie> = <odpowiedź>" / "zapamiętaj: x jest y"
 1b. nauka z WWW   "naucz się ze strony <url>", "poszukaj: <pytanie>"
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
from . import internet as modul_internetu
from . import samodoskonalenie
from .baza import BazaDanych
from .jezyk import tokeny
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
              "  • gdy nie wiem — zapytać Wikipedii (jeśli jest internet)\n"
              "  • nauczyć się z dowolnej strony: 'naucz się ze strony https://…'\n"
              "  • szukać w internecie: 'poszukaj: ile lat ma …'\n"
              "  • 'oceń siebie' — autoocena jakości; 'samodoskonal się' — poprawka z walidacją"],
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
                 dostep_do_internetu: bool = True, uzyj_sieci: bool = False,
                 sciezka_bazy=None, pobierz_strone=None, szukaj_web=None):
        baza = Path(katalog_danych) if katalog_danych else Path(__file__).resolve().parent.parent / "dane"
        self._katalog = baza
        self.pamiec = Pamiec(pamiec_path or (baza / "pamiec.json"))
        self.szukaj = szukaj or pobierz_z_wikipedii
        self._szukaj_wlasna = szukaj is not None
        self._pobierz_strone = pobierz_strone
        self._szukaj_web = szukaj_web
        self.dostep_do_internetu = dostep_do_internetu
        self._licznik = 0

        # --- konfiguracja z samodoskonalenia (poprzednie przebiegi pętli)
        self._konfig = samodoskonalenie.wczytaj_konfig(baza)
        self._prog = float(self._konfig.get("prog_pewnosci", 0.35))

        # --- model intencji uczony od zera na dane/intencje.json
        intencje = json.loads((baza / "intencje.json").read_text(encoding="utf-8"))
        self._klasy = sorted(intencje)
        self._przyklady = [(tekst, etykieta)
                           for etykieta, teksty in intencje.items() for tekst in teksty]
        self._uzyj_sieci = uzyj_sieci
        self._trenuj()
        self.ostatnie_zrodlo = "—"
        self.ostatnia_intencja = None
        self.ostatnia_pewnosc = 0.0

        # --- lokalna baza wiedzy (pytania znane)
        self.baza_qa = {}
        for wpis in json.loads((baza / "baza_wiedzy.json").read_text(encoding="utf-8"))["qa"]:
            for p in wpis["pytania"]:
                self.baza_qa[normalizuj(p).strip(" ?")] = wpis["odpowiedz"]
        # --- baza SQLite: fakty (FTS po lematach), formy, zdania z internetu
        try:
            self.baza_danych = BazaDanych(baza, sciezka=sciezka_bazy)
        except Exception:
            self.baza_danych = None   # baza jest dodatkiem, nie warunkiem startu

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

    def _trenuj(self):
        """(Re)trening klasyfikatorów na przykładach (+warianty odmiany, jeśli
        samodoskonalenie je wcześniej zatwierdziło walidacją)."""
        przyklady = list(self._przyklady)
        if self._konfig.get("warianty_odmiany"):
            przyklady = przyklady + samodoskonalenie.warianty(przyklady)
        self.model = NaiwnyBayes()
        self.model.ucz(przyklady)
        # opcjonalnie: sieć neuronowa od zera (embedding+MLP) na tych samych danych
        self.siec = None
        self.model_typ = "naiwny Bayes"
        if self._uzyj_sieci:
            self.siec = SiecIntencji(self._klasy)
            self.siec.ucz(przyklady)
            self.model_typ = "sieć neuronowa (embedding+MLP)"

    def _zapisz_nieznane(self, tekst: str):
        """Log pytania bez odpowiedzi (materiał do autooceny i nauki)."""
        try:
            sc = Path(self.pamiec.sciezka).parent / "nieznane.log"
            with sc.open("a", encoding="utf-8") as f:
                f.write(json.dumps(
                    {"data": datetime.now().isoformat(timespec="seconds"),
                     "pytanie": tekst.strip()}, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # ------------------------------------------------- autoocena / poprawa
    def _probuj_autoocena(self, tekst: str):
        low = normalizuj(tekst)
        if any(w in low for w in ("ocen siebie", "jak ci idzie", "jakosc",
                                  "raport jakosci")):
            oc = samodoskonalenie.ocen_szybka(
                self._katalog,
                log_sc=Path(self.pamiec.sciezka).parent / "nieznane.log")
            nz = oc["nieznane"]
            ostatnie = ", ".join("„%s”" % q for q in nz.get("ostatnie", [])) or "—"
            return ("Moja autoocena (walidacja krzyżowa na zbiorze intencji):\n"
                    f"• Bayes 5-fold: {oc['bayes_cv']:.0%}\n"
                    f"• Słownik: {oc['form_slownika']} form; pokrycie danych "
                    f"treningowych: {oc['pokrycie_slownikowe']:.0%}\n"
                    f"• Zbiór intencji: {oc['przykladow']} przykładów, {oc['klas']} klas\n"
                    f"• Pytania bez odpowiedzi w logu: {nz['liczba']} "
                    f"(ostatnie: {ostatnie})\n"
                    "Napisz 'samodoskonal się', a spróbuję się poprawić i zdam "
                    "raport, czy poprawka przeszła walidację.")
        if any(w in low for w in ("samodoskonal", "ulepsz sie", "popraw sie",
                                  "popraw siebie", "ulepsz siebie")):
            raport = samodoskonalenie.ulepsz(self._katalog)
            self._konfig = samodoskonalenie.wczytaj_konfig(self._katalog)
            self._prog = float(self._konfig.get("prog_pewnosci", 0.35))
            self._trenuj()
            wal = raport["walidacja_wariantow"]
            dec = ("przyjmuję warianty odmiany" if wal["decyzja"]
                   else "odrzucam warianty odmiany (nie poprawiły walidacji)")
            def pr(x):
                return f"{x:.0%}" if isinstance(x, float) else "—"
            return ("Samodoskonalenie wykonane; zapisane w dane/samodoskonalenie.json:\n"
                    f"• Warianty odmienione zdań: walidacja czysta "
                    f"{pr(wal['zwykle'])}→{pr(wal['zwykle_z_wariantami'])}, "
                    f"na zdaniach odmienionych {pr(wal['odmiana'])}→"
                    f"{pr(wal['odmiana_z_wariantami'])} — {dec}.\n"
                    f"• Próg pewności intencji: ustawiony walidacyjnie na "
                    f"{self._prog:.2f} (domyślnie było 0,35).\n"
                    "• Przetrenowałem modele na nowym ustawieniu. "
                    "Szczegóły: dane/raport_jakosci.json.")
        return None

    # ---------------------------------------------------- nauka z internetu
    def _probuj_internetowa_nauka(self, tekst: str):
        t = tekst.strip()
        low = normalizuj(t)
        m_url = re.search(r"https?://[^\s\"']+", t)
        if m_url and any(w in low for w in ("naucz sie", "przeczytaj", "wczytaj",
                                            "zapamietaj strone", "pobierz strone")):
            url = m_url.group(0).rstrip(".,)\"")
            if not self.dostep_do_internetu and self._pobierz_strone is None:
                return ("Chciałbym pobrać tę stronę, ale mam wyłączony dostęp "
                        "do internetu.")
            pobierz = self._pobierz_strone or modul_internetu.pobierz_strone
            strona = pobierz(url)
            if not strona:
                return ("Nie udało mi się pobrać tej strony (brak internetu, "
                        "zły adres albo błąd sieci).")
            if self.baza_danych is None:
                return (f"Pobrałem stronę „{strona['tytul']}”, ale baza danych "
                        "jest niedostępna, więc nie mogę jej zapamiętać.")
            st = self.baza_danych.zapisz_strone(strona["url"], strona["tytul"],
                                                 strona["zdania"])
            return (f"Pobrałem stronę „{strona['tytul']}” i zapisałem {st['zdania']} "
                    f"zdań oraz {st['formy']} nowych form słów w lokalnej bazie. "
                    "Zapytaj mnie teraz o coś z tej strony.")
        m = re.match(r"(?i)(?:poszukaj|szukaj|znajdz|sprawdz)"
                     r"(?:\s+w\s+(?:internecie|sieci))?\s*:?\s+(.+)$", t)
        if m:
            pytanie = m.group(1).strip(" ?")
            if not self.dostep_do_internetu and self._szukaj_web is None:
                return "Mam wyłączony dostęp do internetu, więc nie mogę szukać."
            szukaj = self._szukaj_web or modul_internetu.szukaj_w_interniecie
            wyn = szukaj(pytanie)
            if not wyn:
                return "Nie znalazłem nic w internecie (albo nie mam połączenia)."
            top = wyn[0]
            if self.baza_danych is not None:
                self.baza_danych.zapisz_fakt(pytanie, top["opis"], top["url"])
            zrodla = "; ".join(w["url"] for w in wyn[:3])
            return (f"Znalazłem: {top['opis']} Źródła: {zrodla} "
                    "(zapamiętałem to w bazie.)")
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
        # 1b) nauka z internetu: "naucz się ze strony <url>", "poszukaj: <q>"
        r = self._probuj_internetowa_nauka(tekst)
        if r:
            self.ostatnie_zrodlo = "internet (nauka/szukanie)"
            return r
        # 1c) autoocena / samodoskonalenie: "oceń siebie", "samodoskonal się"
        r = self._probuj_autoocena(tekst)
        if r:
            self.ostatnie_zrodlo = "autoocena/samodoskonalenie"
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
        # 4a) zegar: aktualna data i godzina (nie wymaga intencji ani internetu)
        #     (przed FTS: 'ktora jest godzina' nie moze trafic w fakt 'ile minut...')
        r = _probuj_czas(tekst)
        if r:
            self.ostatnie_zrodlo = "zegar (data i czas)"
            return r
        # 4b) baza SQLite: dopasowanie po lematach + zdania nauczone z WWW
        if self.baza_danych is not None:
            r = self.baza_danych.zapytaj(tekst)
            if r:
                self.ostatnie_zrodlo = "baza SQLite (lokalna)"
                return r
            traf = self.baza_danych.szukaj_w_zdaniach(tekst)
            if traf:
                zdanie, zrodlo_url = traf
                self.ostatnie_zrodlo = "internet (nauczone zdanie)"
                return f"{zdanie} (źródło: {zrodlo_url})"
        # 5) intencje rozmowne. Strażnik: pytanie faktyczne (jaka/kto/co...)
        # omija intencje i idzie do internetu — sieć bywa przepewna poza danymi,
        # a Bayes ma tu konserwatywne pewności. Wyjątki konwersacyjne (co
        # potrafisz, kim jesteś, jak się masz) przechodzą, gdy Bayes jest pewny.
        intencja_b, pewnosc_b = self.model.przewiduj(tekst)
        # tokeny() = normalizacja bez ogonków: 'Jaką' -> 'jaka' (inaczej strażnik
        # nie rozpoznaje pytań faktycznych od słów z ogonkiem i oddaje je intencji)
        pierwsze = tokeny(tekst)
        faktyczne = any(t in _PYTANIE_FAKTYCZNE for t in pierwsze[:2])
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
            prog = self._prog
            if intencja and pewnosc >= prog:  # krótkie frazy: Bayes daje ~0.4-0.6
                self.ostatnie_zrodlo = f"intencja ({self.model_typ})"
                self.ostatnia_intencja = intencja
                self.ostatnia_pewnosc = round(pewnosc, 3)
                warianty = _ODPOWIEDZI[intencja]
                return warianty[self._licznik % len(warianty)]
        # 6) pytanie faktyczne -> internet, jeśli dostępny
        if faktyczne:
            if self.dostep_do_internetu:
                wynik = self.szukaj(temat or tekst)
                if wynik:
                    self.ostatnie_zrodlo = "internet (Wikipedia)"
                    return f"Z internetu (Wikipedia): {wynik}"
                if not self._szukaj_wlasna:   # brak wstrzykniętego mocka -> szeroki web
                    wyn = (self._szukaj_web
                           or modul_internetu.szukaj_w_interniecie)(temat or tekst)
                    if wyn:
                        top = wyn[0]
                        if self.baza_danych is not None:
                            self.baza_danych.zapisz_fakt(temat or tekst,
                                                         top["opis"], top["url"])
                        self.ostatnie_zrodlo = "internet (web)"
                        return f"Z internetu ({top['url']}): {top['opis']}"
            self._zapisz_nieznane(tekst)
            return ("Tego jeszcze nie wiem, a nie mam teraz dostępu do internetu "
                    "(albo internet nie odpowiedział). Możesz mnie nauczyć: "
                    f"'naucz się: {temat or tekst.strip('?')} = <odpowiedź>'.")
        # 7) fallback
        self._zapisz_nieznane(tekst)
        return ("Hmm, tego jeszcze nie rozumiem. Napisz 'pomoc', żeby zobaczyć, "
                "co umiem — albo mnie czegoś naucz.")
