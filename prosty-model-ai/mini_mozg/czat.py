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
from .jezyk import tokeny, tokeny_lemat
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
              "  • gdy nie wiem — równolegle przeszukać polską Wikipedię, Wiktionary,\n"
              "    siostrzane projekty Wikimedia i web, pobrać najlepsze strony\n"
              "    i wybrać zdanie z odpowiedzią (źródło pokażę przy odpowiedzi)\n"
              "  • nauczyć się z dowolnej strony: 'naucz się ze strony https://…'\n"
              "  • uczyć się języka z tekstów: 'naucz się języka: <temat>'\n"
              "  • statystyki nauczonego języka: 'statystyki języka'\n"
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


_PYTANIE_FAKTYCZNE = ("jaka", "jaki", "jakie", "kto", "gdzie", "kiedy", "co", "czym", "dlaczego", "czy", "ile")


class MiniMozg:
    def __init__(self, katalog_danych=None, pamiec_path=None, szukaj=None,
                 dostep_do_internetu: bool = True, uzyj_sieci: bool = False,
                 sciezka_bazy=None, pobierz_strone=None, szukaj_web=None,
                 odpowiedz_z_internetu=None):
        baza = Path(katalog_danych) if katalog_danych else Path(__file__).resolve().parent.parent / "dane"
        self._katalog = baza
        self.pamiec = Pamiec(pamiec_path or (baza / "pamiec.json"))
        self.szukaj = szukaj or pobierz_z_wikipedii
        self._szukaj_wlasna = szukaj is not None
        self._pobierz_strone = pobierz_strone
        self._szukaj_web = szukaj_web
        self._odpowiedz_z_internetu = odpowiedz_z_internetu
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
    def _ma_wlasny_dostep_internetu(self) -> bool:
        return bool(self.dostep_do_internetu or self._szukaj_wlasna
                    or self._szukaj_web is not None
                    or self._odpowiedz_z_internetu is not None)

    @staticmethod
    def _normalizuj_wynik_internetu(wynik):
        if not wynik:
            return None
        if isinstance(wynik, str):
            return {"odpowiedz": wynik, "url": "", "tytul": "",
                    "zrodlo": "Polska Wikipedia", "pewnosc": 1.0,
                    "wyniki": [], "strony": []}
        if isinstance(wynik, dict):
            out = dict(wynik)
            out.setdefault("odpowiedz", "")
            out.setdefault("url", "")
            out.setdefault("tytul", "")
            out.setdefault("zrodlo", "web")
            out.setdefault("pewnosc", 1.0)
            out.setdefault("wyniki", [])
            out.setdefault("strony", [])
            return out
        return None

    def _pytaj_o_internet(self, pytanie: str):
        """Jeden punkt wejścia do internetu: mocki testowe albo szybki provider."""
        try:
            if self._odpowiedz_z_internetu is not None:
                return self._normalizuj_wynik_internetu(
                    self._odpowiedz_z_internetu(pytanie))
            if self._szukaj_wlasna:
                return self._normalizuj_wynik_internetu(self.szukaj(pytanie))
            if self._szukaj_web is not None:
                wyn = self._szukaj_web(pytanie)
                if isinstance(wyn, dict):
                    return self._normalizuj_wynik_internetu(wyn)
                if wyn:
                    top = wyn[0]
                    return {
                        "odpowiedz": top.get("opis", ""), "url": top.get("url", ""),
                        "tytul": top.get("tytul", ""), "zrodlo": top.get("zrodlo", "web"),
                        "pewnosc": 1.0, "wyniki": list(wyn), "strony": [],
                    }
                return None
            return self._normalizuj_wynik_internetu(
                modul_internetu.odpowiedz_z_internetu(pytanie, timeout=6.0))
        except Exception:
            return None

    def _ucz_z_internetu(self, pytanie: str, wynik) -> dict:
        """Zapisz pobrane strony/zdania i (przy dobrej pewności) fakt z URL."""
        totals = {"zdania": 0, "formy": 0, "kandydaci": 0, "tokeny": 0, "bigramy": 0}
        if self.baza_danych is None or not wynik:
            return totals
        for strona in wynik.get("strony") or []:
            if not isinstance(strona, dict):
                continue
            zdania = strona.get("zdania") or []
            if not zdania and strona.get("tekst"):
                zdania = modul_internetu._zdania_z_tekstu(strona["tekst"])
            st = self.baza_danych.zapisz_strone(
                str(strona.get("url", "")), str(strona.get("tytul", "")),
                zdania) or {}
            for k in totals:
                totals[k] += int(st.get(k, 0) or 0)
        odpowiedz = str(wynik.get("odpowiedz", "") or "").strip()
        try:
            pewnosc = float(wynik.get("pewnosc", 1.0))
        except (TypeError, ValueError):
            pewnosc = 1.0
        if odpowiedz and pewnosc >= 0.45:
            zrodlo = str(wynik.get("url") or wynik.get("zrodlo") or "internet")
            self.baza_danych.zapisz_fakt(pytanie, odpowiedz, zrodlo)
        return totals

    def statystyki_jezyka(self, limit: int = 8) -> dict:
        if self.baza_danych is None:
            return {"zaobserwowane_wystapienia": 0, "unikalne_formy": 0,
                    "unikalne_bigramy": 0, "kandydaci_form": 0,
                    "najczestsze_formy": [], "najczestsze_bigramy": [],
                    "kandydaci": []}
        return self.baza_danych.statystyki_jezyka(limit)

    def _probuj_statystyki_jezyka(self, tekst: str):
        low = normalizuj(tekst)
        wyzwalacze = (
            "statystyki jezyka", "jakiego polskiego sie nauczyles",
            "czego sie nauczyles z internetu", "nauczone formy",
            "kandydaci form", "kandydaci lematow",
        )
        if not any(w in low for w in wyzwalacze):
            return None
        if self.baza_danych is None:
            return "Baza danych jest niedostępna, więc nie mam statystyk języka."
        st = self.baza_danych.statystyki_jezyka(5)
        if not st["zaobserwowane_wystapienia"]:
            return ("Jeszcze nic nie zaobserwowałem w tekstach z internetu. "
                    "Napisz 'naucz się języka: <temat>' albo 'poszukaj: <pytanie>'.")
        formy = ", ".join(
            f"{x['forma']}->{x['lemat']} ({x['liczba']})"
            for x in st["najczestsze_formy"][:5]) or "—"
        kandydaci = ", ".join(
            f"{x['forma']}->{x['lemat']} ({x['liczba']}, stron: {x['strony']})"
            for x in st["kandydaci"][:5]) or "—"
        return ("Statystyki języka z pobranych tekstów:\n"
                f"• zaobserwowanych wystąpień tokenów: {st['zaobserwowane_wystapienia']}\n"
                f"• unikalnych form / bigramów: {st['unikalne_formy']} / {st['unikalne_bigramy']}\n"
                f"• kandydatów form: {st['kandydaci_form']} (przyjmuję po progu dowodów)\n"
                f"• najczęstsze formy: {formy}\n"
                f"• kandydaci: {kandydaci}")

    def _probuj_pytanie_o_zrodla(self, tekst: str):
        """'Ile znasz encyklopedii?' — pytanie o własne źródła, nie żart."""
        low = normalizuj(tekst)
        o_encyklopediach = ("encykloped" in low and any(
            w in low for w in ("ile znasz", "jakie znasz", "jakich znasz",
                               "ile masz", "wymien", "list")))
        o_zrodlach = any(w in low for w in (
            "skad bierzesz wiedze", "skad czerpiesz", "jakie masz zrodla",
            "jakie zrodla znasz", "z jakich zrodel", "jakie zrodla wiedzy"))
        if not (o_encyklopediach or o_zrodlach):
            return None
        nazwy = ["Polska Wikipedia"] + [
            n for n, _h, _w in modul_internetu.ZRODLA_WIKIMEDIA
        ]
        lista = ", ".join(nazwy)
        return (f"Znam i pytam na żywo {len(nazwy)} polskich projektów "
                f"encyklopedycznych/słownikowych: {lista}. Poza nimi "
                "przeszukuję też web (DuckDuckGo), więc trafię m.in. na PWN, "
                "GOV i EDU. Nie trzymam tych treści w pliku — gdy nie wiem, "
                "pobieram stronę teraz i cytuję jej adres jako źródło.")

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
            return (f"Pobrałem stronę „{strona['tytul']}”: zapisałem {st.get('zdania', 0)} "
                    f"zdań, zaobserwowałem {st.get('tokeny', 0)} form i "
                    f"{st.get('bigramy', 0)} bigramów; kandydatów lematów: "
                    f"{st.get('kandydaci', 0)}, przyjętych po progu dowodów: "
                    f"{st.get('formy', 0)}. Zapytaj mnie teraz o coś z tej strony.")
        m_lang = re.match(
            r"(?i)(?:naucz\s+(?:się|sie)\s+(?:języka|jezyka)|"
            r"ucz\s+(?:się|sie)\s+(?:języka|jezyka))"
            r"(?:\s+(?:ze|z)\s+(?:internetu|sieci|wyszukiwania))?"
            r"\s*(?::|-)?\s*(.+)$", t.strip())
        if m_lang:
            temat = m_lang.group(1).strip(" ?")
            if not self._ma_wlasny_dostep_internetu():
                return "Mam wyłączony dostęp do internetu, więc nie mogę się uczyć z tekstów."
            wynik = self._pytaj_o_internet(temat)
            if not wynik or not str(wynik.get("odpowiedz", "")).strip():
                return "Nie znalazłem tekstów w internecie (albo nie mam połączenia)."
            st = self._ucz_z_internetu(temat, wynik)
            js = self.statystyki_jezyka(3)
            kandydaci = ", ".join(
                f"{x['forma']}->{x['lemat']}" for x in js.get("kandydaci", [])[:3]) or "—"
            return (f"Przeczytałem teksty o temacie „{temat}”: zapisałem "
                    f"{st['zdania']} nowych zdań, zaobserwowałem {st['tokeny']} form; "
                    f"przyjętych form po progu dowodów: {st['formy']}. "
                    f"Kandydaci lematów: {kandydaci}. Źródło: "
                    f"{wynik.get('url') or wynik.get('zrodlo', 'web')}.")

        m_art = re.match(
            r"(?i)(?:czy\s+możesz\s+(?:wejść|wejsc)\s+na\s+wikipedię\s+i\s+)?"
            r"(?:znajdź|znajdz)\s+artykuł\s+o\s+(.+)$", t.strip())
        if not m_art:
            m_art = re.match(
                r"(?i)czy\s+możesz\s+(?:wejść|wejsc)\s+na\s+wikipedię"
                r"(?:\s+i\s+znaleźć)?(?:\s+artykuł)?\s+o\s+(.+)$", t.strip())
        if m_art:
            # temat sprowadzamy do lematów: 'o komputerach' -> 'komputer'
            temat = " ".join(tokeny_lemat(m_art.group(1))) or m_art.group(1).strip(" ?")
            if not self._ma_wlasny_dostep_internetu():
                return "Mam wyłączony dostęp do internetu, więc nie mogę wejść na Wikipedię."
            wynik = self._pytaj_o_internet(temat)
            if not wynik or not str(wynik.get("odpowiedz", "")).strip():
                return "Nie znalazłem artykułu (albo nie mam połączenia z internetem)."
            self._ucz_z_internetu(temat, wynik)
            tytul = str(wynik.get("tytul") or temat)
            return (f"Znalazłem artykuł „{tytul}”: "
                    f"{str(wynik['odpowiedz']).strip()} "
                    f"(źródło: {wynik.get('url') or wynik.get('zrodlo', 'web')})")

        m = re.match(r"(?i)(?:poszukaj|szukaj|znajd[zź]|sprawdz|sprawdź)"
                     r"(?:\s+w\s+(?:internecie|sieci))?\s*:?\s+(.+)$", t)
        if m:
            pytanie = m.group(1).strip(" ?")
            if not self._ma_wlasny_dostep_internetu():
                return "Mam wyłączony dostęp do internetu, więc nie mogę szukać."
            wynik = self._pytaj_o_internet(pytanie)
            if not wynik or not str(wynik.get("odpowiedz", "")).strip():
                return "Nie znalazłem nic w internecie (albo nie mam połączenia)."
            self._ucz_z_internetu(pytanie, wynik)
            zrodla = []
            for w in wynik.get("wyniki") or []:
                url = str(w.get("url", ""))
                if url and url not in zrodla:
                    zrodla.append(url)
            url0 = str(wynik.get("url", ""))
            if url0 and url0 not in zrodla:
                zrodla.insert(0, url0)
            return (f"Znalazłem: {str(wynik['odpowiedz']).strip()} "
                    f"Źródła: {'; '.join(zrodla[:3])} "
                    "(zapamiętałem strony i obserwacje językowe w bazie.)")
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
        # 1d) statystyki języka zaobserwowanego w tekstach z internetu
        r = self._probuj_statystyki_jezyka(tekst)
        if r:
            self.ostatnie_zrodlo = "internet (statystyki języka)"
            return r
        # 1e) pytanie o własne źródła wiedzy („ile znasz encyklopedii?”)
        r = self._probuj_pytanie_o_zrodla(tekst)
        if r:
            self.ostatnie_zrodlo = "pamięć (o sobie)"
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
        # 6) pytanie faktyczne -> szybki, równoległy retrieval z internetu
        if faktyczne:
            if self._ma_wlasny_dostep_internetu():
                wynik = self._pytaj_o_internet(temat or tekst)
                if wynik and str(wynik.get("odpowiedz", "")).strip():
                    self._ucz_z_internetu(temat or tekst, wynik)
                    zrodlo = str(wynik.get("zrodlo") or "web")
                    self.ostatnie_zrodlo = f"internet ({zrodlo})"
                    return (f"Z internetu ({zrodlo}): "
                            f"{str(wynik['odpowiedz']).strip()}")
            self._zapisz_nieznane(tekst)
            return ("Tego jeszcze nie wiem, a nie mam teraz dostępu do internetu "
                    "(albo internet nie odpowiedział). Możesz mnie nauczyć: "
                    f"'naucz się: {temat or tekst.strip('?')} = <odpowiedź>'.")
        # 7) fallback
        self._zapisz_nieznane(tekst)
        return ("Hmm, tego jeszcze nie rozumiem. Napisz 'pomoc', żeby zobaczyć, "
                "co umiem — albo mnie czegoś naucz.")
