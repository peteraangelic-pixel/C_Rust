"""Testy pętli samodoskonalenia: CV, warianty odmiany, komendy czatu, log nieznanych."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_mozg import MiniMozg                              # noqa: E402
from mini_mozg import samodoskonalenie as sd                # noqa: E402
from mini_mozg.jezyk import tokeny                          # noqa: E402

DANE = Path(__file__).resolve().parent.parent / "dane"


def _tiny_dane(tmp: Path) -> Path:
    d = tmp / "dane"
    d.mkdir()
    intencje = {
        "powitanie": ["cześć", "hejka wszystkim", "dzień dobry", "witajcie"],
        "pozegnanie": ["do widzenia", "na razie", "żegnam", "trzymaj się"],
        "zart": ["opowiedz żart", "rozśmiesz mnie", "znasz żart", "powiedz coś śmiesznego"],
    }
    (d / "intencje.json").write_text(json.dumps(intencje, ensure_ascii=False),
                                     encoding="utf-8")
    (d / "baza_wiedzy.json").write_text(json.dumps({"qa": []}), encoding="utf-8")
    return d


class TestPętla(unittest.TestCase):
    def test_podziel_cv_pokrywa_wszystko(self):
        przyklady = sd.wczytaj_przyklady(DANE)
        folds = sd.podziel_cv(przyklady, 5)
        suma = [ex for f in folds for ex in f]
        self.assertEqual(sorted(suma), sorted(przyklady))

    def test_warianty_zmieniaja_jedno_slowo(self):
        przyklady = [("widziałem koty w ogrodzie", "test"),
                     ("dzieci czytały książki w szkole", "test")]
        war = sd.warianty(przyklady)
        self.assertTrue(war)
        zrodla = {tekst for tekst, _e in przyklady}
        for tekst, etykieta in war:
            self.assertEqual(etykieta, "test")
            self.assertNotIn(tekst, zrodla)
            self.assertGreaterEqual(len(tokeny(tekst)), 4)

    def test_ocen_szybka(self):
        oc = sd.ocen_szybka(DANE)
        self.assertGreaterEqual(oc["bayes_cv"], 0.5)
        self.assertLessEqual(oc["bayes_cv"], 1.0)
        self.assertGreater(oc["form_slownika"], 4000)
        self.assertEqual(oc["nieznane"]["liczba"], 0)

    def test_ulepsz_zapisuje_konfig_i_raport(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "dane"
            d.mkdir()
            for nazwa in ("intencje.json", "baza_wiedzy.json"):
                shutil.copy(DANE / nazwa, d / nazwa)
            raport = sd.ulepsz(d)
            self.assertTrue((d / "samodoskonalenie.json").exists())
            self.assertTrue((d / "raport_jakosci.json").exists())
            konfig = sd.wczytaj_konfig(d)
            self.assertIn("prog_pewnosci", konfig)
            self.assertIn("decyzja", raport["walidacja_wariantow"])
            self.assertIn("bayes_czyste", raport["walidacja_wariantow"])


class TestCzatSamodoskonalenie(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.dane = _tiny_dane(tmp)
        self.mozg = MiniMozg(katalog_danych=self.dane,
                              pamiec_path=tmp / "p.json",
                              sciezka_bazy=tmp / "b.db",
                              dostep_do_internetu=False)

    def tearDown(self):
        if self.mozg.baza_danych:
            self.mozg.baza_danych.zamknij()
        self.tmp.cleanup()

    def test_oceń_siebie(self):
        r = self.mozg.odpowiedz("oceń siebie")
        self.assertIn("autoocena", r.lower())
        self.assertIn("%", r)
        self.assertEqual(self.mozg.ostatnie_zrodlo, "autoocena/samodoskonalenie")

    def test_nieznane_trafiaja_do_logu(self):
        self.mozg.odpowiedz("jaka jest stolica Islandii?")
        log = Path(self.tmp.name) / "nieznane.log"
        self.assertTrue(log.exists())
        self.assertIn("Islandii", log.read_text(encoding="utf-8"))
        r = self.mozg.odpowiedz("oceń siebie")
        self.assertIn("Pytania bez odpowiedzi w logu: 1", r)

    def test_samodoskonal_sie(self):
        r = self.mozg.odpowiedz("samodoskonal się")
        self.assertIn("Samodoskonalenie wykonane", r)
        self.assertTrue((self.dane / "samodoskonalenie.json").exists())


if __name__ == "__main__":
    unittest.main()
