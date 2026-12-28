"""Testy modułu internet.py na fejkowych odpowiedziach (bez sieci)."""

import io
import sys
import unittest
import urllib.error

from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_mozg.internet import pobierz_strone, szukaj_w_interniecie  # noqa: E402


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


def opener_offline(req, timeout=None):
    raise urllib.error.URLError("brak sieci")


class TestInternet(unittest.TestCase):
    def test_pobierz_strone(self):
        d = pobierz_strone("https://example.org/wisla", opener=opener_strony)
        self.assertIsNotNone(d)
        self.assertEqual(d["tytul"], "Strona o Wiśle")
        self.assertGreaterEqual(len(d["zdania"]), 2)
        self.assertNotIn("sekret", d["tekst"])       # script wycięty
        self.assertNotIn("color:red", d["tekst"])    # style wycięty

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


if __name__ == "__main__":
    unittest.main()
