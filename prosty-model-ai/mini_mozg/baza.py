"""Lokalna baza wiedzy w SQLite: fakty + leksykon form + zdania z internetu.

Po co SQLite, a nie JSON: szybkie zapytania (indeksy + FTS5), trwałe zapisy
przyrostowe (nauka ze strony nie przepisuje całego pliku) i mały rozmiar —
cały słownik form (~4,3 tys.) i baza faktów mieszczą się w jednym pliku
baza.db (dziesięć–setki KB), a wersja .db.gz jest jeszcze mniejsza.

Tabele:
- fakt                pytania->odpowiedzi (z baza_wiedzy.json, od użytkownika
                      lub automatycznie po wyszukaniu w internecie),
- fakt_fts            pełny tekst pytań *po lematyzacji* (szukanie działa też
                      dla odmienionych pytań: 'stolica niemiec' trafia w fakt),
- forma               forma->lemat (seed z leksykon.py + formy nauczone z WWW),
- strona / zdanie     strony pobrane przez internet.py i ich zdania (FTS).

Plik bazy: dane/baza.db (gitignored; w repo trzymamy baza.db.gz, z którego
baza odtwarza się przy pierwszym starcie, gdy .db nie ma).
"""

from __future__ import annotations

import gzip
import json
import sqlite3
import threading
from pathlib import Path

from .jezyk import lematyzuj, normalizuj, tokeny, tokeny_lemat
from .leksykon import FORMY

# słowa pytające/funkcyjne, które nie niosą treści przy dopasowaniu faktów
_STOP = {
    "jak", "jaka", "jaki", "jakie", "kto", "co", "gdzie", "kiedy", "dlaczego",
    "ile", "czy", "czym", "jest", "sa", "byc", "miec", "to", "ten", "ta", "te", "tamten", "ktory",
    "sie", "w", "z", "na", "do", "i", "a", "albo", "lub", "ze", "ze", "po",
    "od", "przy", "dla", "przez", "o", "u", "za", "nad", "pod", "miedzy",
    "nazywana", "nazywany", "nazywa", "zwana", "zwany",
}


# rozszerzenia tylko do wyszukiwania (nie zmieniają lematyzacji):
# 'długość rzeki' ma trafiać w fakt o 'najdłuższej rzece' i odwrotnie
_ROZSZERZENIA = {"dlugosc": ["dlugi"], "szerokosc": ["szeroki"],
                "wysokosc": ["wysoki"]}


def _terminy(tekst: str):
    terminy = [t for t in tokeny_lemat(tekst) if len(t) >= 3 and t not in _STOP]
    for zrodlo, zamienniki in _ROZSZERZENIA.items():
        if zrodlo in terminy:
            terminy += [z for z in zamienniki if z not in terminy]
    return terminy


def _zapytanie_fts(tekst: str) -> str:
    terminy = _terminy(tekst)
    return " OR ".join(f'"{t}"' for t in terminy)


def _pokrycie(terminy_zapytania, tekst_dokumentu: str) -> int:
    dok = set(tokeny_lemat(tekst_dokumentu))
    return sum(1 for t in terminy_zapytania if t in dok)


class BazaDanych:
    """Jedna baza SQLite: fakty, formy słownikowe i zdania nauczone z WWW."""

    def __init__(self, katalog, sciezka=None):
        self.katalog = Path(katalog)
        self.sciezka = Path(sciezka) if sciezka else self.katalog / "baza.db"
        if not self.sciezka.exists() and sciezka is None:
            gz = self.katalog / "baza.db.gz"
            if gz.exists():
                self.sciezka.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(gz, "rb") as zr, open(self.sciezka, "wb") as zap:
                    zap.write(zr.read())
        self.sciezka.parent.mkdir(parents=True, exist_ok=True)
        self._lokalne = threading.local()
        self._tworz_tabele()
        if self.conn.execute("SELECT COUNT(*) FROM fakt").fetchone()[0] == 0:
            self._zasej()

    # ------------------------------------------------------------ budowa
    @property
    def conn(self):
        """Połączenie SQLite per wątek (serwer WWW obsługuje wątki równolegle:
        połączenie utworzone w jednym wątku nie może być użyte w innym)."""
        polaczenie = getattr(self._lokalne, "conn", None)
        if polaczenie is None:
            polaczenie = sqlite3.connect(str(self.sciezka), timeout=30)
            self._lokalne.conn = polaczenie
        return polaczenie

    def _tworz_tabele(self):
        c = self.conn
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS fakt(
                id INTEGER PRIMARY KEY, pytanie TEXT, odpowiedz TEXT, zrodlo TEXT);
            CREATE VIRTUAL TABLE IF NOT EXISTS fakt_fts
                USING fts5(plemat, odpowiedz);
            CREATE TABLE IF NOT EXISTS forma(
                forma TEXT PRIMARY KEY, lemat TEXT);
            CREATE TABLE IF NOT EXISTS strona(
                url TEXT PRIMARY KEY, tytul TEXT, data TEXT);
            CREATE TABLE IF NOT EXISTS zdanie(
                id INTEGER PRIMARY KEY, tekst TEXT, url TEXT, UNIQUE(tekst, url));
            CREATE VIRTUAL TABLE IF NOT EXISTS zdanie_fts
                USING fts5(plemat, tekst);
            """
        )
        c.commit()

    def _zasej(self):
        plik = self.katalog / "baza_wiedzy.json"
        if plik.exists():
            dane = json.loads(plik.read_text(encoding="utf-8"))
            for wpis in dane.get("qa", []):
                for p in wpis.get("pytania", []):
                    self.zapisz_fakt(p, wpis["odpowiedz"], "baza_wiedzy.json",
                                     zatwierdzaj=False)
        self.conn.executemany(
            "INSERT OR IGNORE INTO forma(forma, lemat) VALUES(?,?)",
            sorted(FORMY.items()))
        self.conn.commit()

    # ------------------------------------------------------------ fakty
    def zapisz_fakt(self, pytanie: str, odpowiedz: str, zrodlo: str = "uzytkownik",
                    zatwierdzaj: bool = True):
        ple = " ".join(tokeny_lemat(pytanie))
        kursor = self.conn.execute(
            "INSERT INTO fakt(pytanie, odpowiedz, zrodlo) VALUES(?,?,?)",
            (normalizuj(pytanie).strip(" ?"), odpowiedz.strip(), zrodlo))
        self.conn.execute(
            "INSERT INTO fakt_fts(rowid, plemat, odpowiedz) VALUES(?,?,?)",
            (kursor.lastrowid, ple, odpowiedz.strip()))
        if zatwierdzaj:
            self.conn.commit()

    def zapytaj(self, tekst: str):
        """Odpowiedź z bazy albo None: najpierw dokładne pytanie, potem FTS po lematach."""
        klucz = normalizuj(tekst).strip(" ?")
        wiersz = self.conn.execute(
            "SELECT odpowiedz FROM fakt WHERE pytanie=? LIMIT 1", (klucz,)).fetchone()
        if wiersz:
            return wiersz[0]
        zap = _zapytanie_fts(tekst)
        if not zap:
            return None
        terminy = _terminy(tekst)
        try:
            kandydaci = self.conn.execute(
                "SELECT rowid, odpowiedz, plemat FROM fakt_fts "
                "WHERE fakt_fts MATCH ? ORDER BY rank LIMIT 5", (zap,)).fetchall()
        except sqlite3.Error:
            return None
        najlepszy, wynik = 0, None
        for _rowid, odpowiedz, ple in kandydaci:
            pok = sum(1 for t in terminy if t in ple.split())
            if pok > najlepszy:
                najlepszy, wynik = pok, odpowiedz
        # próg: min. 2 trafione terminy treści; pojedynczy termin tylko gdy
        # jest specyficzny (rzadki w bazie) — inaczej dopasuje wszystko
        if not wynik:
            return None
        if najlepszy >= 2:
            return wynik
        if najlepszy == 1 and len(terminy) == 1:
            try:
                ile = self.conn.execute(
                    "SELECT COUNT(*) FROM fakt_fts WHERE fakt_fts MATCH ?",
                    ('"%s"' % terminy[0],)).fetchone()[0]
                razem = self.conn.execute(
                    "SELECT COUNT(*) FROM fakt").fetchone()[0]
            except sqlite3.Error:
                return None
            if ile <= max(3, razem // 10):
                return wynik
        return None

    # ------------------------------------------------- nauka ze stron WWW
    def zapisz_strone(self, url: str, tytul: str, zdania) -> dict:
        """Zapisz stronę i jej zdania; wyharvestuj nowe formy słów do słownika."""
        self.conn.execute(
            "INSERT OR REPLACE INTO strona(url, tytul, data) VALUES(?,?,date('now'))",
            (url, tytul))
        nowe_formy = 0
        zapisane = 0
        for zdanie in zdania:
            zdanie = zdanie.strip()
            if len(zdanie) < 25:
                continue
            kursor = self.conn.execute(
                "INSERT OR IGNORE INTO zdanie(tekst, url) VALUES(?,?)", (zdanie, url))
            if kursor.rowcount:
                zapisane += 1
                ple = " ".join(tokeny_lemat(zdanie))
                self.conn.execute(
                    "INSERT INTO zdanie_fts(rowid, plemat, tekst) VALUES(?,?,?)",
                    (kursor.lastrowid, ple, zdanie))
            for tok in tokeny(zdanie):
                if tok in FORMY or len(tok) < 4:
                    continue
                lem = lematyzuj(tok)
                if lem != tok and len(lem) >= 3:
                    FORMY[tok] = lem          # żyje też w bieżącej sesji
                    self.conn.execute(
                        "INSERT OR IGNORE INTO forma(forma, lemat) VALUES(?,?)",
                        (tok, lem))
                    nowe_formy += 1
        self.conn.commit()
        return {"zdania": zapisane, "formy": nowe_formy}

    def szukaj_w_zdaniach(self, tekst: str):
        """(zdanie, url) nauczone z internetu albo None."""
        zap = _zapytanie_fts(tekst)
        if not zap:
            return None
        terminy = _terminy(tekst)
        try:
            kandydaci = self.conn.execute(
                "SELECT rowid, tekst, plemat FROM zdanie_fts "
                "WHERE zdanie_fts MATCH ? ORDER BY rank LIMIT 5", (zap,)).fetchall()
        except sqlite3.Error:
            return None
        najlepszy, wynik = 0, None
        for rowid, zdanie, ple in kandydaci:
            pok = sum(1 for t in terminy if t in ple.split())
            if pok > najlepszy:
                url = self.conn.execute(
                    "SELECT url FROM zdanie WHERE id=?", (rowid,)).fetchone()
                najlepszy, wynik = pok, (zdanie, url[0] if url else "")
        if not wynik:
            return None
        if najlepszy >= 2:
            return wynik
        if najlepszy == 1 and len(terminy) == 1:
            try:
                ile = self.conn.execute(
                    "SELECT COUNT(*) FROM zdanie_fts WHERE zdanie_fts MATCH ?",
                    ('"%s"' % terminy[0],)).fetchone()[0]
                razem = self.conn.execute(
                    "SELECT COUNT(*) FROM zdanie").fetchone()[0]
            except sqlite3.Error:
                return None
            if ile <= max(3, razem // 10):
                return wynik
        return None

    # ------------------------------------------------------------ stan
    def statystyki(self) -> dict:
        def ile(sql):
            return self.conn.execute(sql).fetchone()[0]
        return {
            "fakty": ile("SELECT COUNT(*) FROM fakt"),
            "formy": ile("SELECT COUNT(*) FROM forma"),
            "strony": ile("SELECT COUNT(*) FROM strona"),
            "zdania": ile("SELECT COUNT(*) FROM zdanie"),
            "rozmiar_b": self.sciezka.stat().st_size if self.sciezka.exists() else 0,
        }

    def zamknij(self):
        polaczenie = getattr(self._lokalne, "conn", None)
        if polaczenie is not None:
            polaczenie.close()
            self._lokalne.conn = None


def zbuduj(katalog, zapisz_gz: bool = True) -> dict:
    """Zbuduj bazę od zera (dane/baza.db) i opcjonalnie eksport .gz. Zwraca statystyki."""
    katalog = Path(katalog)
    sciezka = katalog / "baza.db"
    if sciezka.exists():
        sciezka.unlink()
    baza = BazaDanych(katalog, sciezka=sciezka)
    baza.conn.execute("VACUUM")
    baza.conn.commit()
    stat = baza.statystyki()
    baza.zamknij()
    if zapisz_gz:
        surowy = sciezka.read_bytes()
        with open(katalog / "baza.db.gz", "wb") as plik:
            with gzip.GzipFile(filename="baza.db", mode="wb",
                               compresslevel=9, mtime=0, fileobj=plik) as gz:
                gz.write(surowy)
        stat["rozmiar_gz_b"] = (katalog / "baza.db.gz").stat().st_size
    return stat
