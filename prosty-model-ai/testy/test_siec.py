"""Testy sieci neuronowej od zera + porównania Bayes vs sieć + endpointy WWW.

Uruchomienie z katalogu prosty-model-ai/:
    python -m unittest discover -s testy -v
"""

import json
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_mozg import MiniMozg                       # noqa: E402
from mini_mozg.siec import SiecIntencji, dokladnosc, podziel, porownaj  # noqa: E402

DANE = Path(__file__).resolve().parent.parent / "dane"
INTENCJE = json.loads((DANE / "intencje.json").read_text(encoding="utf-8"))
WSZYSTKIE = [(t, k) for k, teksty in INTENCJE.items() for t in teksty]
KLASY = sorted(INTENCJE)


class TestSiec(unittest.TestCase):
    def test_uczy_sie_na_caly_zbior(self):
        s = SiecIntencji(KLASY)
        strata = s.ucz(WSZYSTKIE)
        self.assertLess(strata, 0.1)
        self.assertGreaterEqual(dokladnosc(s, WSZYSTKIE), 0.95)

    def test_generalizacja_morfologiczna_char_ngramy(self):
        # 'hejka' i 'pomocy' sa tylko w zbiorze testowym podzialu;
        # trigramy znakowe powoduja, ze siec rozpoznaje pokrewne formy.
        train, _test = podziel(WSZYSTKIE)
        s = SiecIntencji(KLASY)
        s.ucz(train)
        self.assertEqual(s.przewiduj("hejka")[0], "powitanie")
        self.assertEqual(s.przewiduj("pomocy")[0], "pomoc")

    def test_porownanie_bayes_vs_siec(self):
        w = porownaj(WSZYSTKIE)
        self.assertEqual(w["train"] + w["test"], w["liczba_przykladow"])
        self.assertGreaterEqual(w["test"], 9)
        self.assertGreaterEqual(w["bayes_test"], 0.4)
        self.assertGreaterEqual(w["siec_test"], 0.4)
        self.assertGreaterEqual(w["siec_train"], 0.95)


class TestMozgZSiecia(unittest.TestCase):
    def test_siec_odpowiada_i_fakty_omijaja_intencje(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = MiniMozg(pamiec_path=Path(tmp) / "p.json",
                         dostep_do_internetu=False, uzyj_sieci=True)
            self.assertIn("sieć neuronowa", m.model_typ)
            m.odpowiedz("cześć")
            self.assertIn("intencja", m.ostatnie_zrodlo)
            # pytanie faktyczne nieznane offline nie moze zakonczyc sie intencją
            r = m.odpowiedz("jaka jest stolica Islandii?")
            self.assertEqual(m.ostatnie_zrodlo, "nie wiem")
            self.assertIn("jeszcze nie wiem", r)


class TestSerwerWWW(unittest.TestCase):
    def test_endpointy(self):
        import serwer
        from http.server import ThreadingHTTPServer
        srv = ThreadingHTTPServer(("127.0.0.1", 0), serwer.Handler)
        port = srv.server_address[1]
        import threading
        watek = threading.Thread(target=srv.serve_forever, daemon=True)
        watek.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stan", timeout=10) as r:
                stan = json.loads(r.read())
            self.assertIn("sieć", stan["model"])

            zgloszenie = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/chat",
                data=json.dumps({"wiadomosc": "ile to 6*7?"}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(zgloszenie, timeout=10) as r:
                odp = json.loads(r.read())
            self.assertIn("42", odp["odpowiedz"])
            self.assertEqual(odp["zrodlo"], "kalkulator")

            # regresja: wątki żądań + SQLite (zapytaj) — "cześć" przechodzi przez bazę
            zgloszenie2 = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/chat",
                data=json.dumps({"wiadomosc": "cześć"}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(zgloszenie2, timeout=10) as r:
                odp2 = json.loads(r.read())
            self.assertTrue(odp2["odpowiedz"])

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
                html = r.read().decode("utf-8")
            self.assertIn("MiniMózg", html)
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
