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

    def test_nie_wiem_offline_podpowiada_nauczenie(self):
        r = self.m.odpowiedz("jaka jest stolica Norwegii?")
        self.assertIn("jeszcze nie wiem", r)
        self.assertIn("naucz się", r)

    def test_nauczanie_i_pamiec_trwala(self):
        self.m.odpowiedz("naucz się: stolica Norwegii = Oslo")
        swiezy = mozg_offline(self._tmp.name)   # nowa instancja czyta ten sam plik
        r = swiezy.odpowiedz("jaka jest stolica Norwegii?")
        self.assertIn("Oslo", r)

    def test_internet_gdy_nie_wie(self):
        m = MiniMozg(pamiec_path=Path(self._tmp.name) / "p2.json",
                     szukaj=lambda temat: "Oslo jest stolicą Norwegii (mock).")
        self.assertIn("Wikipedia", m.odpowiedz("jaka jest stolica Norwegii?"))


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
        self.assertEqual(lematyzuj("zdrowy"), lematyzuj("zdrowie"))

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
