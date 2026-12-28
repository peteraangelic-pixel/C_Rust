"""Nauka z internetu: pobieranie stron i wyszukiwanie (tylko standardowa biblioteka).

Dwie operacje:
- pobierz_strone(url)  -> {'url', 'tytul', 'tekst', 'zdania'}: pobiera DOWOLNĄ
  stronę (nie tylko Wikipedię), wycina tekst z HTML (bez script/style) i dzieli
  na zdania. Czat zapisuje je potem w bazie SQLite (baza.zapisz_strone).
- szukaj_w_interniecie(q) -> lista {'tytul', 'url', 'opis'}: DuckDuckGo (HTML),
  a gdy nie odpowie — wyszukiwanie Wikipedii. Offline zwraca [] (nie rzuca).

Wszystko z timeoutami i limitem rozmiaru; brak sieci = cisza, nie wyjątek.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

_UA = {"User-Agent": "Mozilla/5.0 (compatible; MiniMozg/1.0; +https://github.com/peteraangelic-pixel/C_Rust)"}
_LIMIT_BAJTOW = 300_000


def _pobierz(url, opener, timeout, limit=_LIMIT_BAJTOW):
    zadanie = urllib.request.Request(url, headers=_UA)
    with opener(zadanie, timeout=timeout) as odp:
        return odp.read(limit)


class _CzyszczenieHTML(HTMLParser):
    """Zbiera tytuł i tekst strony, pomijając script/style."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tytul_bufor = []
        self.kawalki = []
        self._w_tytule = False
        self._pomin = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._pomin += 1
        elif tag == "title":
            self._w_tytule = True
        elif tag in ("p", "br", "li", "div", "section", "article", "h1", "h2", "h3"):
            self.kawalki.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._pomin:
            self._pomin -= 1
        elif tag == "title":
            self._w_tytule = False
        elif tag in ("p", "li", "div", "section", "article"):
            self.kawalki.append("\n")

    def handle_data(self, data):
        if self._pomin:
            return
        if self._w_tytule:
            self.tytul_bufor.append(data)
        self.kawalki.append(data)


def _zdania_z_tekstu(tekst: str, maks=150):
    tekst = re.sub(r"\s+", " ", tekst)
    czesci = re.split(r"(?<=[.!?])\s+", tekst)
    wynik, widziane = [], set()
    for cz in czesci:
        cz = cz.strip()
        if 25 <= len(cz) <= 350 and cz not in widziane:
            widziane.add(cz)
            wynik.append(cz)
        if len(wynik) >= maks:
            break
    return wynik


def pobierz_strone(url: str, *, opener=urllib.request.urlopen, timeout: float = 8.0):
    """Pobierz dowolną stronę; dict z tekstem i zdaniami albo None (offline/błąd)."""
    if not url.startswith(("http://", "https://")):
        return None
    try:
        surowy = _pobierz(url, opener, timeout)
    except Exception:
        return None
    tekst_html = surowy.decode("utf-8", "ignore")
    parser = _CzyszczenieHTML()
    try:
        parser.feed(tekst_html)
    except Exception:
        return None
    tytul = " ".join("".join(parser.tytul_bufor).split()).strip() or url
    tekst = "".join(parser.kawalki)
    tekst = re.sub(r"[ \t]+", " ", tekst)
    tekst = re.sub(r"\n{2,}", "\n", tekst).strip()
    return {"url": url, "tytul": tytul, "tekst": tekst[:4000],
            "zdania": _zdania_z_tekstu(tekst)}


class _WynikiDDG(HTMLParser):
    """Wyniki DuckDuckGo HTML: a.result__a (link) + a.result__snippet (opis)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.wyniki = []
        self._biezacy = None
        self._pole = None

    def handle_starttag(self, tag, attrs):
        atry = dict(attrs)
        klasy = (atry.get("class") or "").split()
        if tag == "a" and "result__a" in klasy:
            self._biezacy = {"href": atry.get("href", ""), "tytul": "", "opis": ""}
            self.wyniki.append(self._biezacy)
            self._pole = "tytul"
        elif tag == "a" and "result__snippet" in klasy and self._biezacy is not None:
            self._pole = "opis"   # snippet to osobny <a> zaraz po tytule

    def handle_endtag(self, tag):
        if tag == "a":
            self._pole = None

    def handle_data(self, data):
        if self._biezacy is not None and self._pole:
            self._biezacy[self._pole] += data


def _prawdziwy_url(href: str) -> str:
    href = html.unescape(href or "")
    if href.startswith("//"):
        href = "https:" + href
    zap = urllib.parse.urlparse(href)
    if "duckduckgo.com" in zap.netloc:
        parametry = urllib.parse.parse_qs(zap.query)
        uddg = parametry.get("uddg", [""])[0]
        if uddg:
            return uddg
    return href


def _szukaj_wikipedii(q: str, opener, timeout: float, limit: int):
    zapytanie = urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": q, "srlimit": limit,
        "format": "json",
    })
    try:
        surowy = _pobierz(f"https://pl.wikipedia.org/w/api.php?{zapytanie}",
                           opener, timeout)
        dane = json.loads(surowy.decode("utf-8", "ignore"))
    except Exception:
        return []
    wyniki = []
    for traf in dane.get("query", {}).get("search", []):
        tytul = traf.get("title", "")
        opis = re.sub(r"<[^>]+>", "", traf.get("snippet", "") or "")
        opis = html.unescape(re.sub(r"\s+", " ", opis)).strip()
        url = "https://pl.wikipedia.org/wiki/" + urllib.parse.quote(
            tytul.replace(" ", "_"))
        wyniki.append({"tytul": tytul, "url": url, "opis": opis[:400]})
    return wyniki


def szukaj_w_interniecie(q: str, *, opener=urllib.request.urlopen,
                         timeout: float = 8.0, limit: int = 5):
    """DuckDuckGo, fallback Wikipedia; offline -> []."""
    try:
        surowy = _pobierz("https://html.duckduckgo.com/html/?"
                          + urllib.parse.urlencode({"q": q}), opener, timeout)
        parser = _WynikiDDG()
        parser.feed(surowy.decode("utf-8", "ignore"))
        wyniki = []
        for w in parser.wyniki:
            url = _prawdziwy_url(w["href"])
            if not url.startswith("http"):
                continue
            wyniki.append({
                "tytul": " ".join(w["tytul"].split()),
                "url": url,
                "opis": " ".join(w["opis"].split())[:400],
            })
        if wyniki:
            return wyniki[:limit]
    except Exception:
        pass
    return _szukaj_wikipedii(q, opener, timeout, limit)
