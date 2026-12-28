"""Testy bazy SQLite (fakty, FTS po lematach, nauka ze strony) i komend WWW czatu."""

import gzip
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_mozg import MiniMozg                  # noqa: E402
from mini_mozg.baza import BazaDanych, zbuduj   # noqa: E402

DANE = Path(__file__).resolve().parent.parent / "dane"


class TestBaza(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.baza = BazaDanych(DANE, sciezka=Path(self.tmp.name) / "b.db")

    def tearDown(self):
        self.baza.zamknij()
        self.tmp.cleanup()

    def test_siatka_statystyk(self):
        st = self.baza.statystyki()
        self.assertGreaterEqual(st["fakty"], 150)
        self.assertGreaterEqual(st["formy"], 4000)
        self.assertGreater(st["rozmiar_b"], 0)

    def test_zapytaj_dokladnie(self):
        self.assertIn("Paryż", self.baza.zapytaj("jaka jest stolica Francji?"))

    def test_zapytaj_odmiana_fts(self):
        odp = self.baza.zapytaj("która rzeka jest najdłuższą rzeką Polski?")
        self.assertIsNotNone(odp)
        self.assertIn("Wisła", odp)

    def test_zapytaj_nieznane(self):
        self.assertIsNone(self.baza.zapytaj("jaka jest stolica Krainy Lodu na Marsie?"))

    def test_nauka_ze_strony(self):
        zdania = [
            "Fotosynteza to proces, w którym rośliny wytwarzają tlen z wody i dwutlenku węgla.",
            "Chlorofil znajdujący się w liściach pochłania światło słoneczne potrzebne do fotosyntezy.",
        ]
        st = self.baza.zapisz_strone("https://przyklad.org/foto", "Fotosynteza", zdania)
        self.assertEqual(st["zdania"], 2)
        traf = self.baza.szukaj_w_zdaniach("co to jest fotosynteza?")
        self.assertIsNotNone(traf)
        self.assertIn("fotosyntez", traf[0].lower())
        self.assertEqual(traf[1], "https://przyklad.org/foto")

    def test_zbuduj_gz(self):
        kopia = Path(self.tmp.name) / "dane"
        kopia.mkdir()
        shutil.copy(DANE / "baza_wiedzy.json", kopia / "baza_wiedzy.json")
        stat = zbuduj(kopia)
        self.assertGreater(stat["fakty"], 100)
        gz = kopia / "baza.db.gz"
        self.assertTrue(gz.exists())
        surowy = gzip.open(gz, "rb").read()
        conn = sqlite3.connect(":memory:")
        conn.deserialize(surowy)
        self.assertGreater(conn.execute("SELECT COUNT(*) FROM fakt").fetchone()[0], 100)


class TestCzatInternet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)

        def fake_pobierz(url):
            return {"url": url, "tytul": "Wisła",
                    "zdania": ["Wisła jest najdłuższą rzeką Polski i uchodzi "
                               "do Bałtyku w Gdańsku."]}

        self.mozg = MiniMozg(
            pamiec_path=tmp / "pamiec.json", sciezka_bazy=tmp / "czat.db",
            dostep_do_internetu=False, pobierz_strone=fake_pobierz)

    def tearDown(self):
        if self.mozg.baza_danych:
            self.mozg.baza_danych.zamknij()
        self.tmp.cleanup()

    def test_nauka_ze_strony_i_pytanie(self):
        r = self.mozg.odpowiedz("naucz się ze strony https://przyklad.org/wisla")
        self.assertIn("Pobrałem", r)
        r2 = self.mozg.odpowiedz("gdzie uchodzi Wisła?")
        self.assertIn("Bałtyku", r2)
        self.assertEqual(self.mozg.ostatnie_zrodlo, "internet (nauczone zdanie)")

    def test_poszukaj_zapamietuje(self):
        tmp = Path(self.tmp.name)
        fake = lambda q: [{"tytul": "X", "url": "https://x.org/a",
                           "opis": "Ziemia ma około 4,5 miliarda lat."}]  # noqa: E731
        m = MiniMozg(pamiec_path=tmp / "p2.json", sciezka_bazy=tmp / "czat2.db",
                     dostep_do_internetu=False, szukaj_web=fake)
        try:
            r = m.odpowiedz("poszukaj: ile lat ma Ziemia")
            self.assertIn("4,5 miliarda", r)
            r2 = m.odpowiedz("ile lat ma Ziemia?")
            self.assertIn("4,5 miliarda", r2)
        finally:
            if m.baza_danych:
                m.baza_danych.zamknij()


if __name__ == "__main__":
    unittest.main()
