"""Testy modułu internet.py na fejkowych odpowiedziach (bez sieci)."""

import io
import json
import sys
import unittest
import urllib.error

from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_mozg.internet import (  # noqa: E402
    odpowiedz_z_internetu, pobierz_strone, pobierz_strony,
    szukaj_w_interniecie, wyczysc_cache,
)


class FakeOdp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


HTML_STRONY = """<html><head><title>Strona o Wiśle</title>
<style>body{color:red}</style></head><body>
<script>var sekret = 42;</script>
<article><h1>Wisła</h1>
<p>Wisła jest najdłuższą rzeką Polski i ma długość ponad tysiąca kilometrów.</p>
<p>Płynie ona przez Kraków, Warszawę oraz Toruń, aż uchodzi do Bałtyku.</p>
</article></body></html>""".encode("utf-8")

HTML_MANHATTAN = """<html><head><title>Manhattan</title></head><body>
<article><h1>Manhattan</h1>
<p>Manhattan jest jedną z dzielnic Nowego Jorku.</p>
<p>Manhattan ma około 21,6 km długości i około 3,7 km szerokości.</p>
<p>Powierzchnia Manhattanu wynosi około 59 km kwadratowych.</p>
</article></body></html>""".encode("utf-8")

HTML_DDG = """<html><body>
<div class="result">
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fwisla&amp;rut=x">Wisła — artykuł</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fwisla">Wisła jest najdłuższą rzeką Polski i płynie do Bałtyku.</a>
</div>
<div class="result">
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fkrk">Kraków</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fkrk">Kraków leży nad Wisłą.</a>
</div>
</body></html>""".encode("utf-8")


def opener_strony(req, timeout=None):
    return FakeOdp(HTML_STRONY)


def opener_ddg(req, timeout=None):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    assert "duckduckgo" in url, url
    return FakeOdp(HTML_DDG)


HTML_META = """<html><head><title>Komputer</title></head><body>
<article>
<p>Dokładniejsze informacje o tym, co należy poprawić, być może znajdują się w dyskusji tego artykułu.</p>
<p>Komputer to maszyna służąca do przetwarzania informacji według programu.</p>
</article></body></html>""".encode("utf-8")


def opener_meta(req, timeout=None):
    return FakeOdp(HTML_META)


def opener_offline(req, timeout=None):
    raise urllib.error.URLError("brak sieci")


def opener_wiele_zrodel(req, timeout=None):
    """Router fejkowych odpowiedzi: DDG + Wikipedia API + Wiktionary + strona."""
    url = req.full_url if hasattr(req, "full_url") else str(req)
    if "duckduckgo" in url:
        return FakeOdp(HTML_DDG)
    if "pl.wikipedia.org/w/api.php" in url and "extracts" in url:
        payload = {"query": {"pages": [{
            "index": 1, "title": "Manhattan",
            "fullurl": "https://pl.wikipedia.org/wiki/Manhattan",
            "extract": ("Manhattan jest jedną z dzielnic Nowego Jorku. "
                        "Manhattan ma około 21,6 km długości."),
        }]}}
        return FakeOdp(json.dumps(payload).encode("utf-8"))
    if "pl.wikipedia.org/w/api.php" in url:
        payload = {"query": {"search": [{
            "title": "Manhattan",
            "snippet": "Manhattan ma około 21,6 km długości.",
        }]}}
        return FakeOdp(json.dumps(payload).encode("utf-8"))
    if "pl.wiktionary.org/w/api.php" in url:
        payload = {"query": {"search": [{
            "title": "Manhattan", "snippet": "nazwa własna; dzielnica Nowego Jorku",
        }]}}
        return FakeOdp(json.dumps(payload).encode("utf-8"))
    if "example.org" in url or "pl.wikipedia.org/wiki/Manhattan" in url:
        return FakeOdp(HTML_MANHATTAN)
    raise urllib.error.URLError("brak takiego źródła w teście: " + url)


class TestInternet(unittest.TestCase):
    def test_pobierz_strone(self):
        d = pobierz_strone("https://example.org/wisla", opener=opener_strony)
        self.assertIsNotNone(d)
        self.assertEqual(d["tytul"], "Strona o Wiśle")
        self.assertGreaterEqual(len(d["zdania"]), 2)
        self.assertNotIn("sekret", d["tekst"])       # script wycięty
        self.assertNotIn("color:red", d["tekst"])    # style wycięty

    def test_pobierz_strone_odrzuca_metazdania(self):
        wyczysc_cache()
        d = pobierz_strone("https://example.org/meta", opener=opener_meta)
        self.assertIsNotNone(d)
        self.assertFalse(any("dyskusji tego artykułu" in z for z in d["zdania"]), d["zdania"])
        self.assertTrue(any("Komputer to maszyna" in z for z in d["zdania"]), d["zdania"])

    def test_pobierz_offline_i_zly_url(self):
        self.assertIsNone(pobierz_strone("https://example.org/x", opener=opener_offline))
        self.assertIsNone(pobierz_strone("ftp://example.org/x", opener=opener_strony))

    def test_szukaj_ddg(self):
        wyn = szukaj_w_interniecie("Wisła", opener=opener_ddg)
        self.assertEqual(len(wyn), 2)
        self.assertEqual(wyn[0]["url"], "https://example.org/wisla")
        self.assertIn("najdłuższą rzeką", wyn[0]["opis"])

    def test_szukaj_offline(self):
        self.assertEqual(szukaj_w_interniecie("cokolwiek", opener=opener_offline), [])

    def test_wiele_zrodel_i_deduplikacja(self):
        wyczysc_cache()
        wyn = szukaj_w_interniecie("Manhattan długość", opener=opener_wiele_zrodel,
                                   timeout=2, limit=8)
        urle = [w["url"] for w in wyn]
        self.assertEqual(len(urle), len(set(urle)))
        self.assertTrue(any("pl.wikipedia.org/wiki/Manhattan" in u for u in urle), urle)
        self.assertTrue(any(w["zrodlo"] == "Polska Wikipedia" for w in wyn), wyn)

    def test_odpowiedz_z_internetu_wybiera_zdanie(self):
        wyczysc_cache()
        r = odpowiedz_z_internetu("Jaką długość ma Manhattan?",
                                  opener=opener_wiele_zrodel, timeout=2)
        self.assertIsNotNone(r)
        self.assertIn("21,6", r["odpowiedz"])
        self.assertIn("Manhattan", r["odpowiedz"])
        self.assertTrue(r["strony"], r)

    def test_pobierz_strony_rowno_i_w_kolejnosci(self):
        wyczysc_cache()
        urls = ["https://example.org/a", "https://example.org/b",
                "https://example.org/c"]
        strony = pobierz_strony(urls, opener=opener_strony, timeout=2, maks=3)
        self.assertEqual([s["url"] for s in strony], urls)

    def test_cache_wyszukiwania(self):
        wyczysc_cache()
        wywolania = []

        def opener_liczacy(req, timeout=None):
            wywolania.append(1)
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "duckduckgo" in url:
                return FakeOdp(HTML_DDG)
            raise urllib.error.URLError("nie ma")

        q = "zapytanie tylko do cache 98765"
        pierwszy = szukaj_w_interniecie(q, opener=opener_liczacy, timeout=2)
        n1 = len(wywolania)
        drugi = szukaj_w_interniecie(q, opener=opener_liczacy, timeout=2)
        self.assertEqual(pierwszy, drugi)
        self.assertEqual(len(wywolania), n1)


if __name__ == "__main__":
    unittest.main()
