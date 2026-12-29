"""Testy MiniMózgu (unittest, bez pytest — działa na samym stdlib).

Uruchomienie z katalogu prosty-model-ai/:
    python -m unittest discover -s testy -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_mozg import MiniMozg                  # noqa: E402
from mini_mozg import kalkulator, logika         # noqa: E402
from mini_mozg.jezyk import lematyzuj, tokeny_lemat  # noqa: E402
from mini_mozg.wiedza import Pamiec, pobierz_z_wikipedii  # noqa: E402


def mozg_offline(tmp):
    return MiniMozg(pamiec_path=Path(tmp) / "pamiec.json", dostep_do_internetu=False)


class TestKalkulator(unittest.TestCase):
    def test_kolejnosc_dzialan(self):
        self.assertEqual(kalkulator.licz("2+3*4"), 14)

    def test_nawiasy_i_potega(self):
        self.assertEqual(kalkulator.licz("(2+3)^2"), 25)

    def test_procent_z(self):
        self.assertEqual(kalkulator.licz("15% z 200"), 30)

    def test_przecinek_dziesietny(self):
        self.assertAlmostEqual(kalkulator.licz("3,5*2"), 7.0)

    def test_dzielenie_przez_zero(self):
        with self.assertRaises(kalkulator.BladObliczen):
            kalkulator.licz("1/0")

    def test_tekstowy_pierwiastek(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = mozg_offline(tmp)
            self.assertIn("12", m.odpowiedz("pierwiastek z 144"))
            self.assertIn("108", m.odpowiedz("ile to 12*9?"))
            self.assertIn("30", m.odpowiedz("ile to 15% z 200?"))
            self.assertIn("30", m.odpowiedz("cześć, ile to 15% z 200?"))  # wyrażenie w środku zdania


class TestLogika(unittest.TestCase):
    def test_sylogizm_tak(self):
        r = logika.sprawdz("wszyscy koty sa zwierzeta; mruczek jest kot; czy mruczek jest zwierzeta?")
        self.assertTrue(r.startswith("Tak."), r)

    def test_sylogizm_nie_wiadomo(self):
        r = logika.sprawdz("wszyscy koty sa zwierzeta; czy reks jest zwierzeta?")
        self.assertIn("Nie wiadomo", r)

    def test_zaprzeczenie_wprost(self):
        r = logika.sprawdz("reks nie jest kot; czy reks jest kot?")
        self.assertTrue(r.startswith("Nie."), r)


class TestRozmowaIModel(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.m = mozg_offline(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_powitanie(self):
        r = self.m.odpowiedz("cześć!")
        self.assertTrue("Cześć" in r or "Dzień dobry" in r, r)

    def test_kim_jestes(self):
        self.assertIn("MiniMózg", self.m.odpowiedz("kim jesteś?"))

    def test_pomoc(self):
        self.assertIn("policzyć", self.m.odpowiedz("co potrafisz?"))

    def test_baza_wiedzy(self):
        self.assertIn("Warszawa", self.m.odpowiedz("jaka jest stolica Polski?"))

    def test_pytanie_faktyczne_z_ogonkiem(self):
        # regresja: 'Jaką...' (z ogonkiem) nie może wpaść w intencję 'jak się masz'
        r2 = self.m.odpowiedz("Jaką długość ma rzeka Wisła?")
        self.assertIn("Wisła", r2)
        self.assertNotIn("A Ty jak się masz", r2)

    def _fake_manhattan(self, pytanie):
        return {
            "odpowiedz": "Manhattan ma około 21,6 km długości i około 3,7 km szerokości.",
            "url": "https://pl.wikipedia.org/wiki/Manhattan",
            "tytul": "Manhattan", "zrodlo": "Polska Wikipedia",
            "pewnosc": 0.95, "wyniki": [],
            "strony": [{
                "url": "https://pl.wikipedia.org/wiki/Manhattan",
                "tytul": "Manhattan",
                "zdania": [
                    "Manhattan ma około 21,6 km długości i około 3,7 km szerokości.",
                    "Manhattan jest jedną z dzielnic Nowego Jorku.",
                ],
            }],
        }

    def test_manhattan_znajduje_w_internecie(self):
        # fakt NIE jest zaszyty w pliku: odpowiedź przychodzi z providera
        tmp = Path(self._tmp.name)
        m = MiniMozg(pamiec_path=tmp / "p-manhattan.json",
                     sciezka_bazy=tmp / "manhattan.db",
                     dostep_do_internetu=False,
                     odpowiedz_z_internetu=self._fake_manhattan)
        try:
            r = m.odpowiedz("Jaką długość ma Manhattan?")
            self.assertIn("21,6", r)
            self.assertNotIn("A Ty jak się masz", r)
            self.assertIn("internet", m.ostatnie_zrodlo)
            self.assertGreater(
                m.statystyki_jezyka()["zaobserwowane_wystapienia"], 0)
        finally:
            if m.baza_danych:
                m.baza_danych.zamknij()

    def test_ile_znasz_encyklopedii_nie_jest_zartem(self):
        r = self.m.odpowiedz("Ile znasz polskich encyklopedii w internecie?")
        self.assertIn("Wikipedi", r)
        self.assertIn("Wiktionary", r)
        self.assertNotIn("wirusa", r)
        self.assertNotIn("lekarza", r)

    def test_znajdz_artykl_o_komputerach(self):
        zapytania = []

        def fake(q):
            zapytania.append(q)
            return {
                "odpowiedz": "Komputer to maszyna służąca do przetwarzania informacji.",
                "url": "https://pl.wikipedia.org/wiki/Komputer",
                "tytul": "Komputer", "zrodlo": "Polska Wikipedia",
                "pewnosc": 0.95, "wyniki": [],
                "strony": [{
                    "url": "https://pl.wikipedia.org/wiki/Komputer",
                    "tytul": "Komputer",
                    "zdania": [
                        "Komputer to maszyna służąca do przetwarzania informacji.",
                        "Dokładniejsze informacje o tym, co należy poprawić, "
                        "być może znajdują się w dyskusji tego artykułu.",
                    ],
                }],
            }

        tmp = Path(self._tmp.name)
        m = MiniMozg(pamiec_path=tmp / "p-art.json",
                     sciezka_bazy=tmp / "art.db",
                     dostep_do_internetu=False,
                     odpowiedz_z_internetu=fake)
        try:
            r = m.odpowiedz("Czy możesz wejść na Wikipedię i znaleźć artykuł o komputerach?")
            self.assertEqual(zapytania, ["komputer"])
            self.assertIn("Komputer", r)
            self.assertIn("pl.wikipedia.org/wiki/Komputer", r)
            self.assertNotIn("dyskusji tego artykułu", r)
            # metazdanie ze strony nie zostało zapisane jako „wiedza”
            traf = m.baza_danych.szukaj_w_zdaniach("dyskusji artykułu komputer")
            self.assertTrue(traf is None or "dyskusji" not in traf[0], traf)
        finally:
            if m.baza_danych:
                m.baza_danych.zamknij()

    def test_naucz_sie_jezyka_z_internetu(self):
        tmp = Path(self._tmp.name)
        m = MiniMozg(pamiec_path=tmp / "p-jezyk.json",
                     sciezka_bazy=tmp / "jezyk.db",
                     dostep_do_internetu=False,
                     odpowiedz_z_internetu=self._fake_manhattan)
        try:
            r = m.odpowiedz("naucz się języka: Manhattan")
            self.assertIn("Przeczytałem", r)
            self.assertGreater(
                m.statystyki_jezyka()["zaobserwowane_wystapienia"], 0)
        finally:
            if m.baza_danych:
                m.baza_danych.zamknij()

    def test_jak_sie_masz_nie_trafia_w_fakty(self):
        # regresja: 'jak się masz?' nie może zwrócić losowego faktu z FTS
        r = self.m.odpowiedz("jak się masz?")
        self.assertNotIn("Tydzień ma 7 dni", r)
        self.assertIn("intencja", self.m.ostatnie_zrodlo)
        self.assertIn("7 dni", self.m.odpowiedz("ile dni ma tydzień?"))

    def test_nie_wiem_offline_podpowiada_nauczenie(self):
        r = self.m.odpowiedz("jaka jest stolica Islandii?")
        self.assertIn("jeszcze nie wiem", r)
        self.assertIn("naucz się", r)

    def test_nauczanie_i_pamiec_trwala(self):
        self.m.odpowiedz("naucz się: stolica Norwegii = Oslo")
        swiezy = mozg_offline(self._tmp.name)   # nowa instancja czyta ten sam plik
        r = swiezy.odpowiedz("jaka jest stolica Norwegii?")
        self.assertIn("Oslo", r)

    def test_internet_gdy_nie_wie(self):
        tmp = Path(self._tmp.name)
        m = MiniMozg(pamiec_path=tmp / "p2.json", sciezka_bazy=tmp / "mock.db",
                     szukaj=lambda temat: "Reykjavik jest stolicą Islandii (mock).")
        try:
            self.assertIn("Wikipedia", m.odpowiedz("jaka jest stolica Islandii?"))
        finally:
            if m.baza_danych:
                m.baza_danych.zamknij()


class _FakeOdp:
    def __init__(self, dane): self._d = dane
    def read(self): return self._d
    def __enter__(self): return self
    def __exit__(self, *a): return False


class TestInternet(unittest.TestCase):
    def test_pobierz_z_wikipedii_mock(self):
        payload = json.dumps({"query": {"pages": {"1": {
            "index": 1, "extract": "Oslo jest stolicą Norwegii."}}}}).encode()

        def opener(url, timeout=5):
            return _FakeOdp(payload)

        self.assertEqual(pobierz_z_wikipedii("stolica Norwegii", opener=opener),
                         "Oslo jest stolicą Norwegii.")

    def test_pamiec_uszkodzony_json_nie_zabija(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "zly.json"
            p.write_text("{to nie jest json", encoding="utf-8")
            pam = Pamiec(p)
            self.assertEqual(pam.qa, {})


class TestJezyk(unittest.TestCase):
    def test_lematyzacja_odmiany(self):
        for forma in ("kot", "koty", "kotem", "kotów", "kota", "kotami"):
            self.assertEqual(lematyzuj(forma.replace("ó", "o")), "kot", forma)
        self.assertEqual(lematyzuj("pomocy"), "pomoc")
        # zdrowy (przymiotnik) i zdrowie (rzeczownik) to RÓŻNE lematy:
        self.assertEqual(lematyzuj("zdrowy"), "zdrowy")
        self.assertEqual(lematyzuj("zdrowie"), "zdrowie")
        self.assertEqual(lematyzuj("zdrowego"), "zdrowy")
        self.assertEqual(lematyzuj("zdrowiu"), "zdrowie")

    def test_bateria_odmiany(self):
        # formy odmienione -> oczekiwany lemat (leksykon paradygmatów)
        oczek = {
            "ksiazki": "ksiazka", "ksiazce": "ksiazka", "ksiazek": "ksiazka",
            "kobietami": "kobieta", "dzieci": "dziecko", "dzieckiem": "dziecko",
            "miast": "miasto", "szkoly": "szkola", "ucznia": "uczen",
            "uczniow": "uczen", "piece": "piec", "noze": "noz", "okien": "okno",
            "ludzie": "czlowiek", "czlowiekiem": "czlowiek", "nocy": "noc",
            "matek": "matka", "braci": "brat", "godziny": "godzina",
            "robie": "robic", "robisz": "robic", "robilismy": "robic",
            "ide": "isc", "szedlem": "isc", "jem": "jesc", "jadlem": "jesc",
            "pije": "pic", "pisze": "pisac", "piszesz": "pisac",
            "czyta": "czytac", "czytacie": "czytac", "spie": "spac",
            "spalem": "spac", "kupilem": "kupic", "dzwonie": "dzwonic",
            "umiem": "umiec", "widze": "widziec", "widzialem": "widziec",
            "biore": "brac", "moge": "moc", "chcesz": "chciec",
            "wiem": "wiedziec", "jestem": "byc", "sa": "byc",
            "mowie": "mowic", "pracuje": "pracowac", "uczy": "uczyc",
            "ucze": "uczyc", "pomogl": "pomoc", "gotuje": "gotowac",
            "szybkiego": "szybki", "szybkich": "szybki", "dobrego": "dobry",
            "lepszy": "dobry", "najlepszy": "dobry", "nowych": "nowy",
            "tego": "ten", "mojego": "moj", "ktorego": "ktory",
            "kogo": "kto", "mnie": "ja", "niego": "on", "niej": "ona",
            "dwoch": "dwa", "trzech": "trzy", "pieciu": "piec",
            "stycznia": "styczen", "lutego": "luty", "lata": "rok",
            "oczy": "oko", "rzeki": "rzeka", "najdluzsza": "dlugi",
        }
        for forma, lemat in oczek.items():
            self.assertEqual(lematyzuj(forma), lemat, forma)

    def test_synonimy_jedna_rodzina(self):
        self.assertEqual(tokeny_lemat("hejka!"), tokeny_lemat("cześć"))
        self.assertEqual(tokeny_lemat("witaj"), tokeny_lemat("siema"))

    def test_logika_z_formami_odmienionymi(self):
        r = logika.sprawdz(
            "wszyscy koty sa zwierzeta; mruczek jest kotem; czy mruczek jest zwierzeciem?")
        self.assertTrue(r.startswith("Tak."), r)

    def test_czas_i_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = mozg_offline(tmp)
            self.assertIn("godzina", m.odpowiedz("która jest godzina?"))
            self.assertEqual(m.ostatnie_zrodlo, "zegar (data i czas)")


if __name__ == "__main__":
    unittest.main()
