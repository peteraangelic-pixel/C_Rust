"""Szybkie wyszukiwanie i nauka z internetu (wyłącznie stdlib Pythona).

Architektura retrieval:

1. ``szukaj_w_interniecie`` odpytuje **równolegle** wiele darmowych źródeł:
   polską Wikipedię/API (wraz z ekstraktami), polskie projekty sióstrzane
   Wikimedia (Wiktionary, Wikibooks, Wikisource, Wikiquote, Wikivoyage,
   Wikinews, Wikiversity) oraz DuckDuckGo HTML (dla PWN, GOV, EDU i innych
   polskich serwisów). Wyniki są deduplikowane i rankingowane według trafności
   tytułu/opisu oraz zaufania do domeny.
2. ``pobierz_strone`` pobiera dowolną stronę, usuwa HTML/script/style/nav,
   dzieli treść na zdania i cache'uje wynik.
3. ``odpowiedz_z_internetu`` pobiera równolegle najlepsze strony, rankuje
   zdania względem pytania (lematy + bonus za liczbę przy pytaniach
   ilościowych) i zwraca jedno zdanie wraz ze źródłem. Ranking może wykonać
   akcelerator Rust/Rayon (``mini_mozg.rust_akcelerator``), a bez niego tę
   samą logikę liczy fallback w Pythonie.

Wszystkie operacje sieciowe mają timeouty i degradują się do ``[]``/``None``
offline — czat nigdy nie wywala się przez brak internetu.
"""

from __future__ import annotations

import copy
import gzip
import html
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser

from .jezyk import czy_metazdanie, tokeny, tokeny_lemat

_UA = {
    "User-Agent": "Mozilla/5.0 (compatible; MiniMozg/1.0; +https://github.com/peteraangelic-pixel/C_Rust)",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.5",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
}
_LIMIT_BAJTOW = 600_000
_CACHE_SZUKANIA_S = 600
_CACHE_STRONY_S = 1800
_CACHE_MAX = 256

_cache: dict = {}
_cache_lock = threading.Lock()

# (nazwa do odpowiedzi, host API, waga rankingu). Polska Wikipedia jest
# obsługiwana osobnym providerem z ekstraktami, więc tu jej nie dublujemy.
ZRODLA_WIKIMEDIA = (
    ("Polski Wiktionary", "pl.wiktionary.org", 2.6),
    ("Polskie Wikibooks", "pl.wikibooks.org", 1.7),
    ("Polskie Wikisource", "pl.wikisource.org", 1.6),
    ("Polski Wikivoyage", "pl.wikivoyage.org", 1.6),
    ("Polskie Wikinews", "pl.wikinews.org", 1.5),
    ("Polski Wikikcytaty", "pl.wikiquote.org", 1.4),
    ("Polski Wikiversity", "pl.wikiversity.org", 1.4),
)

_DOMENY_ZAUFANE = (
    "encyklopedia.pwn.pl", "sjp.pwn.pl", "poradnia.pwn.pl",
    ".gov.pl", ".edu.pl", "pl.wikipedia.org", "wikimedia.org",
)
_STOP_RANKINGU = {
    "jak", "jaka", "jaki", "jakie", "kto", "co", "gdzie", "kiedy", "dlaczego",
    "ile", "czy", "czym", "jest", "sa", "byc", "miec", "ten", "ta", "te", "to",
    "ktory", "ktora", "ktore", "sie", "w", "z", "na", "do", "i", "a", "albo",
    "lub", "ze", "po", "od", "przy", "dla", "przez", "o", "u", "za", "nad",
    "pod", "miedzy",
}
_SLOWA_LICZBOWE = {
    "dlugosc", "szerokosc", "wysokosc", "powierzchnia", "odleglosc", "wiek",
    "lata", "rok", "ludnosc", "populacja", "masa", "predkosc", "temperatura",
    "cena", "ilosc", "liczba", "metry", "kilometry", "kilometrow", "kilometra",
}


# --------------------------------------------------------------------- cache
def _klucz_openera(opener) -> str:
    return (f"{getattr(opener, '__module__', '')}:"
            f"{getattr(opener, '__qualname__', type(opener).__name__)}")


def _z_cache(klucz):
    teraz = time.monotonic()
    with _cache_lock:
        wpis = _cache.get(klucz)
        if wpis is None:
            return None
        if wpis[0] <= teraz:
            _cache.pop(klucz, None)
            return None
        return copy.deepcopy(wpis[1])


def _do_cache(klucz, wartosc, ttl_s: float):
    teraz = time.monotonic()
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            _cache.pop(next(iter(_cache)), None)
        _cache[klucz] = (teraz + ttl_s, copy.deepcopy(wartosc))


def wyczysc_cache():
    """Czyści pamięć podręczną wyszukiwania i stron (używane w testach)."""
    with _cache_lock:
        _cache.clear()


# --------------------------------------------------------------------- HTTP
def _dekoduj(surowe: bytes) -> str:
    if not surowe:
        return ""
    poczatek = surowe[:4096].decode("ascii", "ignore").lower()
    m = re.search(r"charset=([a-z0-9_-]+)", poczatek)
    kandydaci = ([m.group(1)] if m else []) + ["utf-8", "windows-1250"]
    for kodowanie in kandydaci:
        try:
            return surowe.decode(kodowanie)
        except (UnicodeDecodeError, LookupError):
            continue
    return surowe.decode("utf-8", "ignore")


def _odkoduj_sciskanie(surowe: bytes, naglowki) -> bytes:
    kodowanie = ""
    try:
        if naglowki is not None:
            kodowanie = str(naglowki.get("Content-Encoding", "") or "").lower()
    except Exception:
        kodowanie = ""
    try:
        if kodowanie == "gzip" or surowe[:2] == b"\x1f\x8b":
            return gzip.decompress(surowe)
        if kodowanie == "deflate":
            try:
                return zlib.decompress(surowe)
            except zlib.error:
                return zlib.decompress(surowe, -zlib.MAX_WBITS)
    except Exception:
        return surowe
    return surowe


def _pobierz(url, opener, timeout, limit=_LIMIT_BAJTOW):
    zadanie = urllib.request.Request(url, headers=_UA)
    with opener(zadanie, timeout=timeout) as odp:
        # bufor na ewentualny gzip; odpowiedź końcowa i tak jest przycinana
        surowy = odp.read(limit * 4)
        naglowki = getattr(odp, "headers", None)
        if naglowki is None and hasattr(odp, "info"):
            try:
                naglowki = odp.info()
            except Exception:
                naglowki = None
        return _odkoduj_sciskanie(surowy, naglowki)[:limit]


def _host_publiczny(url: str) -> bool:
    """Prosty guard SSRF: blokuj localhost i adresy prywatne/link-local."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if not host or host == "localhost" or host.endswith(".local"):
        return False
    usluga = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        informacje = socket.getaddrinfo(host, usluga, proto=socket.IPPROTO_TCP)
    except Exception:
        return False
    if not informacje:
        return False
    for info in informacje:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except Exception:
            return False
        if not ip.is_global:
            return False
    return True


# ---------------------------------------------------------------- clean HTML
class _CzyszczenieHTML(HTMLParser):
    """Zbiera tytuł i tekst strony, pomijając script/style/nav/reklamy."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tytul_bufor = []
        self.kawalki = []
        self._w_tytule = False
        self._pomin = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "nav", "footer", "header",
                   "aside", "form", "svg"):
            self._pomin += 1
        elif tag == "title":
            self._w_tytule = True
        elif tag in ("p", "br", "li", "div", "section", "article", "main",
                     "h1", "h2", "h3"):
            self.kawalki.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "nav", "footer", "header",
                   "aside", "form", "svg") and self._pomin:
            self._pomin -= 1
        elif tag == "title":
            self._w_tytule = False
        elif tag in ("p", "li", "div", "section", "article", "main"):
            self.kawalki.append("\n")

    def handle_data(self, data):
        if self._pomin:
            return
        if self._w_tytule:
            self.tytul_bufor.append(data)
        self.kawalki.append(data)


def _zdania_z_tekstu(tekst: str, maks=180):
    tekst = re.sub(r"\s+", " ", tekst)
    czesci = re.split(r"(?<=[.!?])\s+", tekst)
    wynik, widziane = [], set()
    for cz in czesci:
        cz = cz.strip()
        klucz = cz.lower()
        if 25 <= len(cz) <= 400 and klucz not in widziane and not czy_metazdanie(cz):
            if cz.lower().startswith(("zobacz też", "menu", "nawigacja",
                                       "polityka prywatności", "cookies")):
                continue
            widziane.add(klucz)
            wynik.append(cz)
        if len(wynik) >= maks:
            break
    return wynik


def pobierz_strone(url: str, *, opener=urllib.request.urlopen, timeout: float = 8.0):
    """Pobierz dowolną stronę; dict z tekstem i zdaniami albo None (offline/błąd)."""
    if not url.startswith(("http://", "https://")):
        return None
    klucz = ("strona", url, _klucz_openera(opener))
    cached = _z_cache(klucz)
    if cached is not None:
        return cached
    # Guard tylko dla prawdziwego urlopen; fejkowe openery w testach omijają DNS.
    if opener is urllib.request.urlopen and not _host_publiczny(url):
        return None
    try:
        surowy = _pobierz(url, opener, timeout)
    except Exception:
        return None
    parser = _CzyszczenieHTML()
    try:
        parser.feed(_dekoduj(surowy))
    except Exception:
        return None
    tytul = " ".join("".join(parser.tytul_bufor).split()).strip() or url
    tekst = "".join(parser.kawalki)
    tekst = re.sub(r"[ \t]+", " ", tekst)
    tekst = re.sub(r"\n{2,}", "\n", tekst).strip()
    wynik = {"url": url, "tytul": tytul, "tekst": tekst[:8000],
             "zdania": _zdania_z_tekstu(tekst)}
    _do_cache(klucz, wynik, _CACHE_STRONY_S)
    return wynik


def pobierz_strony(urls, *, opener=urllib.request.urlopen, timeout: float = 8.0,
                   maks: int = 3):
    """Pobierz równolegle co najwyżej ``maks`` stron; kolejność jak w ``urls``."""
    wybrane, widziane = [], set()
    for url in urls:
        if url and url not in widziane:
            widziane.add(url)
            wybrane.append(url)
        if len(wybrane) >= maks:
            break
    if not wybrane:
        return []
    wyniki = [None] * len(wybrane)
    executor = ThreadPoolExecutor(max_workers=min(4, len(wybrane)))
    futures = {
        executor.submit(pobierz_strone, url, opener=opener, timeout=timeout): i
        for i, url in enumerate(wybrane)
    }
    try:
        for fut in as_completed(futures, timeout=timeout + 2):
            idx = futures[fut]
            try:
                wyniki[idx] = fut.result()
            except Exception:
                wyniki[idx] = None
    except Exception:
        pass
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return [w for w in wyniki if w]


# ------------------------------------------------------------- providerzy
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


def _szukaj_ddg(q: str, opener, timeout: float, limit: int):
    try:
        surowy = _pobierz("https://html.duckduckgo.com/html/?"
                          + urllib.parse.urlencode({"q": q}), opener, timeout)
        parser = _WynikiDDG()
        parser.feed(_dekoduj(surowy))
    except Exception:
        return []
    wyniki = []
    for w in parser.wyniki:
        url = _prawdziwy_url(w["href"])
        if not url.startswith("http"):
            continue
        wyniki.append({
            "tytul": " ".join(w["tytul"].split()),
            "url": url,
            "opis": " ".join(w["opis"].split())[:400],
            "zrodlo": "web (DuckDuckGo)",
            "waga": 1.0,
        })
    return wyniki[:limit]


def _czysty_snippet(tekst: str) -> str:
    tekst = re.sub(r"<[^>]+>", " ", tekst or "")
    return re.sub(r"\s+", " ", html.unescape(tekst)).strip()


def _szukaj_wikimedia(q: str, opener, timeout: float, limit: int,
                      host: str, nazwa: str, waga: float):
    zapytanie = urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": q,
        "srnamespace": 0, "srlimit": max(1, limit), "format": "json",
        "formatversion": 2,
    })
    try:
        dane = json.loads(_dekoduj(_pobierz(
            f"https://{host}/w/api.php?{zapytanie}", opener, timeout, 300_000)))
    except Exception:
        return []
    trafienia = dane.get("query", {}).get("search", []) if isinstance(dane, dict) else []
    wyniki = []
    for traf in trafienia:
        if not isinstance(traf, dict):
            continue
        tytul = str(traf.get("title", "")).strip()
        if not tytul:
            continue
        url = "https://" + host + "/wiki/" + urllib.parse.quote(
            tytul.replace(" ", "_"), safe="")
        wyniki.append({
            "tytul": tytul, "url": url,
            "opis": _czysty_snippet(str(traf.get("snippet", "") or ""))[:400],
            "zrodlo": nazwa, "waga": waga,
        })
    return wyniki


def _szukaj_wikipedii_wyciagi(q: str, opener, timeout: float, limit: int):
    """Polska Wikipedia: search + wstęp artykułu jednym zapytaniem API."""
    zapytanie = urllib.parse.urlencode({
        "action": "query", "generator": "search", "gsrsearch": q,
        "gsrnamespace": 0, "gsrlimit": max(1, min(limit, 3)),
        "prop": "extracts|info", "exintro": 1, "explaintext": 1,
        "exsectionformat": "plain", "inprop": "url",
        "format": "json", "formatversion": 2,
    })
    try:
        dane = json.loads(_dekoduj(_pobierz(
            f"https://pl.wikipedia.org/w/api.php?{zapytanie}",
            opener, timeout, 500_000)))
    except Exception:
        return []
    strony = dane.get("query", {}).get("pages", []) if isinstance(dane, dict) else []
    if isinstance(strony, dict):
        strony = list(strony.values())
    wyniki = []
    for strona in sorted(strony, key=lambda s: s.get("index", 999) if isinstance(s, dict) else 999):
        if not isinstance(strona, dict):
            continue
        tytul = str(strona.get("title", "")).strip()
        ekstrakt = re.sub(r"\s+", " ", str(strona.get("extract", "") or "")).strip()
        if not tytul or not ekstrakt:
            continue
        url = str(strona.get("fullurl", "") or "")
        if not url:
            url = "https://pl.wikipedia.org/wiki/" + urllib.parse.quote(
                tytul.replace(" ", "_"), safe="")
        wyniki.append({
            "tytul": tytul, "url": url, "opis": ekstrakt[:900],
            "zrodlo": "Polska Wikipedia", "waga": 3.0,
        })
    return wyniki


# zachowana nazwa historyczna dla ewentualnych importów/wtyczek
def _szukaj_wikipedii(q: str, opener, timeout: float, limit: int):
    return _szukaj_wikipedii_wyciagi(q, opener, timeout, limit)


# ------------------------------------------------------------------ ranking
def _termy_pytania(tekst: str):
    terminy, widziane = [], set()
    for t in tokeny_lemat(tekst):
        if len(t) >= 3 and t not in _STOP_RANKINGU and t not in widziane:
            widziane.add(t)
            terminy.append(t)
    return terminy


def _pokrycie(terminy, tekst: str) -> int:
    lematy = set(tokeny_lemat(tekst))
    return sum(1 for t in terminy if t in lematy)


def _kanoniczny_url(url: str) -> str:
    p = urllib.parse.urlparse(url or "")
    host = (p.hostname or "").lower()
    sciezka = (p.path or "/").rstrip("/") or "/"
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
             if not k.lower().startswith("utm_")]
    return host + sciezka + (("?" + urllib.parse.urlencode(query)) if query else "")


def _punkt_wyniku(wynik: dict, terminy_set, pozycja: int) -> float:
    tytul = set(tokeny_lemat(wynik.get("tytul", "")))
    opis = set(tokeny_lemat(wynik.get("opis", "")))
    punkty = float(wynik.get("waga", 1.0)) * 2.0
    punkty += 3.0 * len(terminy_set & tytul)
    punkty += 1.5 * len(terminy_set & opis)
    host = (urllib.parse.urlparse(wynik.get("url", "")).hostname or "").lower()
    if any(host == d or host.endswith(d) for d in _DOMENY_ZAUFANE):
        punkty += 1.5
    return punkty - 0.05 * pozycja


def _polacz_wyniki(zapytanie: str, listy, limit: int):
    terminy = set(_termy_pytania(zapytanie))
    najlepsze = {}
    for lista in listy:
        for pozycja, wynik in enumerate(lista or []):
            url = str(wynik.get("url", "") or "").strip()
            if not url.startswith("http"):
                continue
            czysty = {
                "tytul": " ".join(str(wynik.get("tytul", "")).split()),
                "url": url,
                "opis": " ".join(str(wynik.get("opis", "")).split())[:900],
                "zrodlo": str(wynik.get("zrodlo", "web")),
                "waga": float(wynik.get("waga", 1.0)),
            }
            klucz = _kanoniczny_url(url)
            punkty = _punkt_wyniku(czysty, terminy, pozycja)
            czysty["_punkty"] = punkty
            if klucz not in najlepsze or punkty > najlepsze[klucz]["_punkty"]:
                najlepsze[klucz] = czysty
    wyniki = sorted(najlepsze.values(), key=lambda w: -w["_punkty"])
    for w in wyniki:
        w["punkty_rangi"] = round(w.pop("_punkty"), 3)
    return wyniki[:limit]


def _wszystkie_wyniki(q: str, opener, timeout: float, limit: int):
    executor = ThreadPoolExecutor(max_workers=8)
    futures = {}

    def dodaj(fn, *args):
        futures[executor.submit(fn, *args)] = fn.__name__

    listy = []
    try:
        dodaj(_szukaj_ddg, q, opener, timeout, max(limit, 5))
        dodaj(_szukaj_wikipedii_wyciagi, q, opener, timeout, min(limit, 3))
        for nazwa, host, waga in ZRODLA_WIKIMEDIA:
            dodaj(_szukaj_wikimedia, q, opener, timeout, 2, host, nazwa, waga)
        for fut in as_completed(futures, timeout=timeout + 2):
            try:
                listy.append(fut.result() or [])
            except Exception:
                continue
    except Exception:
        pass
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return _polacz_wyniki(q, listy, limit)


def szukaj_w_interniecie(q: str, *, opener=urllib.request.urlopen,
                         timeout: float = 5.0, limit: int = 5):
    """Przeszukaj równolegle polskie źródła i web; offline -> []."""
    if not str(q).strip():
        return []
    klucz = ("szukaj", str(q).strip().lower(), limit, _klucz_openera(opener))
    cached = _z_cache(klucz)
    if cached is not None:
        return cached
    wyniki = _wszystkie_wyniki(str(q), opener, timeout, max(1, limit))
    if wyniki:
        _do_cache(klucz, wyniki, _CACHE_SZUKANIA_S)
    return wyniki


# -------------------------------------------------------------- odpowiedź
def _ranking_zdan_python(zapytanie: str, zdania):
    terminy = _termy_pytania(zapytanie)
    if not terminy:
        return []
    terminy_set = set(terminy)
    liczbowe = bool(set(tokeny(zapytanie)) & _SLOWA_LICZBOWE) or bool(
        terminy_set & _SLOWA_LICZBOWE)
    wyniki = []
    for i, zdanie in enumerate(zdania):
        if len(zdanie) < 20 or czy_metazdanie(zdanie):
            continue
        lematy = set(tokeny_lemat(zdanie))
        pokrycie = len(terminy_set & lematy)
        if not pokrycie:
            continue
        punkty = pokrycie * 2.0 + pokrycie / max(1, len(lematy))
        if liczbowe and any(c.isdigit() for c in zdanie):
            punkty += 2.0
        if any(x in zdanie.lower() for x in (
                "zobacz też", "nawigacja", "polityka prywatności", "menu")):
            punkty -= 3.0
        wyniki.append({"indeks": i, "tekst": zdanie,
                       "punkty": punkty, "pokrycie": pokrycie})
    wyniki.sort(key=lambda w: (-w["punkty"], -w["pokrycie"], w["indeks"]))
    return wyniki[:10]


def _ranking_zdan(zapytanie: str, zdania):
    """Ranking zdań: Rust/Rayon, jeśli binarka jest dostępna; inaczej Python.

    Dla małych pakietów porównujemy też wynik Pythona i bierzemy lepszy pod
    względem pokrycia — Rust ma prostszy lematyzator, więc polska fleksja
    bywa tam słabsza niż w pełnym leksykonie Pythona.
    """
    zdania = list(zdania)
    rust = None
    try:
        from .rust_akcelerator import ranking_zadan as ranking_rust
        rust = ranking_rust(zapytanie, zdania)
    except Exception:
        rust = None
    python = _ranking_zdan_python(zapytanie, zdania) if len(zdania) <= 1000 else []
    if rust:
        przekonwertowane = []
        for idx, punkty, pokrycie in rust:
            if 0 <= idx < len(zdania):
                przekonwertowane.append({
                    "indeks": int(idx), "tekst": zdania[idx],
                    "punkty": float(punkty), "pokrycie": int(pokrycie),
                })
        if przekonwertowane:
            if not python:
                return przekonwertowane
            if przekonwertowane[0]["pokrycie"] >= python[0]["pokrycie"]:
                return przekonwertowane
    return python


def odpowiedz_z_internetu(q: str, *, opener=urllib.request.urlopen,
                          timeout: float = 5.0, limit: int = 8,
                          z_pobraniem_stron: bool = True,
                          maks_stron: int = 3):
    """Znajdź odpowiedź: równoległe źródła -> równoległe strony -> ranking zdań.

    Zwraca dict ``{odpowiedz, url, tytul, zrodlo, pewnosc, wyniki, strony}``
    albo ``None`` offline / przy braku wystarczająco trafnych zdań.
    """
    if not str(q).strip():
        return None
    wyniki = szukaj_w_interniecie(str(q), opener=opener, timeout=timeout,
                                  limit=limit)
    if not wyniki:
        return None

    zrodlo_po_url = {
        w["url"]: w for w in wyniki
    }
    strony = []
    kandydaci = []
    if z_pobraniem_stron:
        strony = pobierz_strony(
            [w["url"] for w in wyniki], opener=opener,
            timeout=min(timeout + 1.0, 8.0), maks=maks_stron)
        for strona in strony:
            meta = zrodlo_po_url.get(strona["url"], {})
            for zdanie in strona.get("zdania", []):
                kandydaci.append({
                    "tekst": zdanie, "url": strona["url"],
                    "tytul": strona.get("tytul", meta.get("tytul", "")),
                    "zrodlo": meta.get("zrodlo", "web"),
                })
    # Snippety po stronach: przy remisie punktowym lepsza jest treść strony.
    for w in wyniki:
        if w.get("opis"):
            kandydaci.append({
                "tekst": w["opis"], "url": w["url"],
                "tytul": w.get("tytul", ""), "zrodlo": w.get("zrodlo", "web"),
            })
    if not kandydaci:
        return None

    teksty_rankingowe = [
        f"{k.get('tytul', '')} {k['tekst']}".strip() for k in kandydaci
    ]
    ranking = _ranking_zdan(str(q), teksty_rankingowe)
    terminy = _termy_pytania(str(q))
    najlepszy = None
    pewnosc = 0.0
    if ranking:
        top = ranking[0]
        pokrycie = int(top["pokrycie"])
        stosunek = pokrycie / max(1, len(terminy))
        pewnosc = min(1.0, 0.35 + 0.65 * stosunek + (0.10 if pokrycie >= 2 else 0.0))
        if pokrycie >= 1 and (pokrycie >= 2 or len(terminy) <= 1 or stosunek >= 0.5):
            kand = kandydaci[int(top["indeks"])]
            najlepszy = {
                "odpowiedz": kand["tekst"].strip(),
                "url": kand["url"], "tytul": kand.get("tytul", ""),
                "zrodlo": kand.get("zrodlo", "web"),
            }
    if najlepszy is None:
        # ostatnia deska: sam opis najlepszego wyniku, jeśli w ogóle pasuje
        topw = wyniki[0]
        pokrycie = _pokrycie(terminy, topw.get("opis", "") + " " + topw.get("tytul", ""))
        if topw.get("opis") and pokrycie >= 1:
            najlepszy = {
                "odpowiedz": topw["opis"].strip(), "url": topw["url"],
                "tytul": topw.get("tytul", ""), "zrodlo": topw.get("zrodlo", "web"),
            }
            pewnosc = 0.45
        else:
            return None
    return {
        **najlepszy,
        "pewnosc": round(float(pewnosc), 3),
        "wyniki": wyniki,
        "strony": [
            {"url": s["url"], "tytul": s.get("tytul", ""), "tekst": s.get("tekst", ""),
             "zdania": s.get("zdania", [])}
            for s in strony
        ],
    }
