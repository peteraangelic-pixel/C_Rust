"""Serwer WWW MiniMózgu — tylko stdlib (http.server), zero zależności.

Uruchomienie:  python3 serwer.py [--port 8000] [--host 0.0.0.0]
Adresy:        GET  /              strona czatu (web/index.html)
               POST /api/chat      {"wiadomosc": "..."} -> odpowiedź + źródło
               GET  /api/stan      model, internet, rozmiary pamięci
               GET  /api/porownaj  Bayes vs sieć neuronowa na podziale train/test

Bind domyślnie 0.0.0.0:PORT (środowiska podglądu proxy'ują ruch do kontenera).
Wszystkie wywołania z przeglądarki są WZGLĘDNE (/api/...) — bez localhost.
"""

from __future__ import annotations

import argparse
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mini_mozg import MiniMozg
from mini_mozg import rust_akcelerator
from mini_mozg import siec as modul_sieci

KATALOG = Path(__file__).resolve().parent
WEB = KATALOG / "web"
_PLiki = {"/": ("index.html", "text/html; charset=utf-8"),
          "/styl.css": ("styl.css", "text/css; charset=utf-8"),
          "/aplikacja.js": ("aplikacja.js", "text/javascript; charset=utf-8")}

_lock = threading.Lock()
_offline = bool(os.environ.get("MINI_MOZG_OFFLINE"))
MOZG = MiniMozg(dostep_do_internetu=not _offline, uzyj_sieci=True)
_POROWNANIE = None


def _przyklady_intencji():
    intencje = json.loads((KATALOG / "dane" / "intencje.json").read_text(encoding="utf-8"))
    return [(t, k) for k, teksty in intencje.items() for t in teksty]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):   # ciszej w logu procesu
        print(f"[serwer] {self.command} {self.path}")

    # ------------------------------------------------------------ GET
    def do_GET(self):
        if self.path == "/api/stan":
            with _lock:
                stan = {
                    "model": MOZG.model_typ,
                    "internet": MOZG.dostep_do_internetu,
                    "zrodla_internetu": [
                        "Polska Wikipedia", "Polski Wiktionary",
                        "Wikibooks/Wikisource/Wikivoyage/Wikinews",
                        "web (DuckDuckGo: PWN/GOV/EDU itd.)",
                    ],
                    "pamiec_qa": len(MOZG.pamiec.qa),
                    "pamiec_relacje": len(MOZG.pamiec.relacje),
                    "jezyk": MOZG.statystyki_jezyka(3),
                }
            return self._json(stan)
        if self.path == "/api/porownaj":
            global _POROWNANIE
            if _POROWNANIE is None:
                try:
                    with _lock:
                        if _POROWNANIE is None:
                            _POROWNANIE = modul_sieci.porownaj(_przyklady_intencji())
                except Exception as e:
                    print(f"[serwer] błąd porównania: {e!r}", flush=True)
                    return self._json({"blad": "błąd wewnętrzny serwera"}, 500)
            return self._json(_POROWNANIE)
        if self.path in _PLiki:
            nazwa, mime = _PLiki[self.path]
            dane = (WEB / nazwa).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(dane)))
            self.end_headers()
            self.wfile.write(dane)
            return
        return self._json({"blad": "nie znaleziono"}, 404)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        if self.path != "/api/chat":
            return self._json({"blad": "nie znaleziono"}, 404)
        try:
            rozmiar = int(self.headers.get("Content-Length", "0"))
            cialo = json.loads(self.rfile.read(rozmiar).decode("utf-8"))
            wiadomosc = str(cialo.get("wiadomosc", "")).strip()
            if not wiadomosc or len(wiadomosc) > 2000:
                return self._json({"blad": "pusta lub za długa wiadomość"}, 400)
        except (ValueError, UnicodeDecodeError):
            return self._json({"blad": "nieprawidłowy JSON"}, 400)
        with _lock:   # mózg ma stan (licznik wariantów, pamięć) — serializujemy
            try:
                odp = MOZG.odpowiedz(wiadomosc)
            except Exception as e:   # błąd mózgu NIE zrywa połączenia (tunel oddałby HTML)
                print(f"[serwer] błąd mózgu: {e!r}", flush=True)
                return self._json({"blad": "błąd wewnętrzny serwera"}, 500)
            wynik = {
                "odpowiedz": odp,
                "zrodlo": MOZG.ostatnie_zrodlo,
                "intencja": MOZG.ostatnia_intencja,
                "pewnosc": MOZG.ostatnia_pewnosc,
                "model": MOZG.model_typ,
            }
        return self._json(wynik)

    # ------------------------------------------------------------ pomoc
    def _json(self, obj, kod=200):
        dane = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dane)))
        self.end_headers()
        self.wfile.write(dane)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = ap.parse_args()
    serwer = ThreadingHTTPServer((args.host, args.port), Handler)
    binarka = rust_akcelerator.znajdz_binar()
    print(f"MiniMozg nasluchuje na {args.host}:{args.port} "
          f"(model: {MOZG.model_typ}, internet: {MOZG.dostep_do_internetu}, "
          f"akcelerator Rust: {binarka if binarka else 'brak (fallback Python)'})",
          flush=True)
    try:
        serwer.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
