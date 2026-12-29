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
from collections import Counter
from pathlib import Path

from .jezyk import WYJATKI, czy_metazdanie, lematyzuj, normalizuj, tokeny, tokeny_lemat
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
        self._wczytaj_nauczone_formy()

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
            CREATE TABLE IF NOT EXISTS stat_token(
                forma TEXT PRIMARY KEY, lemat TEXT,
                liczba INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS stat_bigram(
                a TEXT, b TEXT, liczba INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(a, b));
            CREATE TABLE IF NOT EXISTS kandydatura_formy(
                forma TEXT, lemat TEXT, liczba INTEGER NOT NULL DEFAULT 0,
                strony INTEGER NOT NULL DEFAULT 0, ostatnia_data TEXT,
                PRIMARY KEY(forma, lemat));
            CREATE TABLE IF NOT EXISTS obserwacja_strony(
                url TEXT, forma TEXT, lemat TEXT,
                PRIMARY KEY(url, forma, lemat));
            """
        )
        c.commit()

    def _wczytaj_nauczone_formy(self):
        """Formy zaakceptowane w poprzednich sesjach wracają do lematyzatora."""
        try:
            wiersze = self.conn.execute(
                "SELECT forma, lemat FROM forma").fetchall()
        except sqlite3.Error:
            return
        for forma, lemat in wiersze:
            if forma and lemat:
                FORMY[forma] = lemat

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
        """Zapisz stronę i zdania; obserwuj język i przyjmuj formy po dowodach.

        Nowe słowo nie wchodzi do słownika po jednym wystąpieniu. Najpierw
        powstaje kandydatura forma->lemat zliczana per strona; do ``forma``
        (i lematyzatora w pamięci) trafia dopiero po progu: co najmniej
        5 potwierdzeń, dominacja propozycji >=70% oraz obserwacja na co
        najmniej 2 stronach (albo >=15 potwierdzeń na jednej długiej stronie).
        """
        self.conn.execute(
            "INSERT OR REPLACE INTO strona(url, tytul, data) VALUES(?,?,date('now'))",
            (url, tytul))
        zapisane = 0
        nowe_zdania = []
        tokeny_stat = Counter()
        bigramy_stat = Counter()
        kandydaci_lokalni = Counter()

        for zdanie_raw in zdania or []:
            zdanie = str(zdanie_raw).strip()
            if len(zdanie) < 25 or czy_metazdanie(zdanie):
                continue
            kursor = self.conn.execute(
                "INSERT OR IGNORE INTO zdanie(tekst, url) VALUES(?,?)", (zdanie, url))
            nowy = bool(kursor.rowcount)
            if nowy:
                zapisane += 1
                nowe_zdania.append(zdanie)
                ple = " ".join(tokeny_lemat(zdanie))
                self.conn.execute(
                    "INSERT INTO zdanie_fts(rowid, plemat, tekst) VALUES(?,?,?)",
                    (kursor.lastrowid, ple, zdanie))
            else:
                # zdanie już znane — nie zawyżamy statystyk ponownym zapisem
                continue
            toks = tokeny(zdanie)
            lematy = [lematyzuj(tok) for tok in toks]
            tokeny_stat.update(toks)
            bigramy_stat.update(zip(lematy, lematy[1:]))
            for tok, lem in zip(toks, lematy):
                if len(tok) < 4 or tok in FORMY or tok in WYJATKI:
                    continue
                if lem != tok and len(lem) >= 3:
                    kandydaci_lokalni[(tok, lem)] += 1

        # --- statystyki użycia języka (formy + bigramy lematów)
        # Gdy binarka Rust/Rayon jest zbudowana, tokeny/bigramy liczy ona
        # równolegle; bez niej zostają liczniki z pętli powyżej.
        try:
            from .rust_akcelerator import statystyki_korpusu as _rust_statystyki
            _dane_rust = _rust_statystyki(nowe_zdania, timeout=3.0) if nowe_zdania else None
        except Exception:
            _dane_rust = None
        if _dane_rust and _dane_rust.get("tokeny"):
            tokeny_stat = Counter(
                {str(k): int(v) for k, v in _dane_rust["tokeny"].items()})
            bigramy_rust = Counter()
            for klucz, liczba in (_dane_rust.get("bigramy") or {}).items():
                czesci = str(klucz).split(" ")
                if len(czesci) == 2:
                    bigramy_rust[(lematyzuj(czesci[0]), lematyzuj(czesci[1]))] += int(liczba)
            bigramy_stat = bigramy_rust
        for forma, liczba in tokeny_stat.items():
            lem = FORMY.get(forma) or lematyzuj(forma)
            self.conn.execute(
                """INSERT INTO stat_token(forma, lemat, liczba) VALUES(?,?,?)
                   ON CONFLICT(forma) DO UPDATE SET
                     lemat=excluded.lemat, liczba=stat_token.liczba+excluded.liczba""",
                (forma, lem, int(liczba)))
        for (a, b), liczba in bigramy_stat.items():
            self.conn.execute(
                """INSERT INTO stat_bigram(a, b, liczba) VALUES(?,?,?)
                   ON CONFLICT(a, b) DO UPDATE SET
                     liczba=stat_bigram.liczba+excluded.liczba""",
                (a, b, int(liczba)))

        # --- kandydatury form: liczba wystąpień + liczba różnych stron
        for (forma, lemat), lokalnie in kandydaci_lokalni.items():
            kursor = self.conn.execute(
                "INSERT OR IGNORE INTO obserwacja_strony(url, forma, lemat) VALUES(?,?,?)",
                (url, forma, lemat))
            nowa_strona = 1 if kursor.rowcount else 0
            self.conn.execute(
                """INSERT INTO kandydatura_formy(forma, lemat, liczba, strony, ostatnia_data)
                   VALUES(?,?,?,?,date('now'))
                   ON CONFLICT(forma, lemat) DO UPDATE SET
                     liczba=kandydatura_formy.liczba+excluded.liczba,
                     strony=kandydatura_formy.strony+excluded.strony,
                     ostatnia_data=excluded.ostatnia_data""",
                (forma, lemat, int(lokalnie), nowa_strona))

        przyjete = 0
        for forma in {f for f, _lem in kandydaci_lokalni}:
            if forma in FORMY:
                continue
            wiersze = self.conn.execute(
                "SELECT lemat, liczba, strony FROM kandydatura_formy WHERE forma=?",
                (forma,)).fetchall()
            suma = sum(int(l) for _lem, l, _s in wiersze)
            if not suma:
                continue
            lemat, liczba, strony = max(wiersze, key=lambda w: int(w[1]))
            liczba, strony = int(liczba), int(strony)
            if liczba >= 5 and liczba / suma >= 0.7 and (strony >= 2 or liczba >= 15):
                kursor = self.conn.execute(
                    "INSERT OR IGNORE INTO forma(forma, lemat) VALUES(?,?)",
                    (forma, lemat))
                FORMY[forma] = lemat
                if kursor.rowcount:
                    przyjete += 1
        self.conn.commit()
        return {
            "zdania": zapisane, "formy": przyjete,
            "kandydaci": len(kandydaci_lokalni),
            "tokeny": len(tokeny_stat), "bigramy": len(bigramy_stat),
        }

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
            if czy_metazdanie(zdanie):
                continue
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
    def statystyki_jezyka(self, limit: int = 8) -> dict:
        """Co model zaobserwował w pobranych tekstach (bez zgadywania)."""
        def wiersze(sql, params=()):
            try:
                return self.conn.execute(sql, params).fetchall()
            except sqlite3.Error:
                return []

        def scalar(sql):
            try:
                wartosc = self.conn.execute(sql).fetchone()[0]
            except Exception:
                return 0
            return int(wartosc or 0)

        return {
            "zaobserwowane_wystapienia": scalar(
                "SELECT COALESCE(SUM(liczba),0) FROM stat_token"),
            "unikalne_formy": scalar("SELECT COUNT(*) FROM stat_token"),
            "unikalne_bigramy": scalar("SELECT COUNT(*) FROM stat_bigram"),
            "kandydaci_form": scalar(
                "SELECT COUNT(DISTINCT forma) FROM kandydatura_formy"),
            "przyjete_formy": scalar("SELECT COUNT(*) FROM forma"),
            "najczestsze_formy": [
                {"forma": f, "lemat": lem, "liczba": int(n)}
                for f, lem, n in wiersze(
                    "SELECT forma, lemat, liczba FROM stat_token "
                    "ORDER BY liczba DESC, forma LIMIT ?", (limit,))],
            "najczestsze_bigramy": [
                {"bigram": f"{a} {b}", "liczba": int(n)}
                for a, b, n in wiersze(
                    "SELECT a, b, liczba FROM stat_bigram "
                    "ORDER BY liczba DESC, a, b LIMIT ?", (limit,))],
            "kandydaci": [
                {"forma": f, "lemat": lem, "liczba": int(n), "strony": int(s)}
                for f, lem, n, s in wiersze(
                    "SELECT forma, lemat, liczba, strony FROM kandydatura_formy "
                    "ORDER BY liczba DESC, forma LIMIT ?", (limit,))],
        }

    def statystyki(self) -> dict:
        def ile(sql):
            return self.conn.execute(sql).fetchone()[0]
        return {
            "fakty": ile("SELECT COUNT(*) FROM fakt"),
            "formy": ile("SELECT COUNT(*) FROM forma"),
            "strony": ile("SELECT COUNT(*) FROM strona"),
            "zdania": ile("SELECT COUNT(*) FROM zdanie"),
            "kandydaci_form": ile(
                "SELECT COUNT(DISTINCT forma) FROM kandydatura_formy"),
            "obserwacje_tokenow": ile(
                "SELECT COALESCE(SUM(liczba),0) FROM stat_token"),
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
