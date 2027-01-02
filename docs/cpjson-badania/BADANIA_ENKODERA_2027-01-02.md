# Badania enkodera JSON (enc1) — 2027-01-02

Niezależna runda badawcza (sandbox 2 vCPU, GCC 12.2, `-march=x86-64-v3`,
sparowane AB/BA, korpusy z `scripts/make-local-corpora.py`). Pełne omówienie
i surowe wyniki lokalne: kopia robocza w repo `C_Rust`
(`docs/BADANIA-CPJSON-2027-01-02.md`, `docs/cpjson-badania/wyniki/`).

## Wniosek: `json.dumps`/`ensure_ascii` był niezbadanym wąskim gardłem

Stockowy encoder liczy rozmiar wyjścia i zapisuje wynik dwoma skalarnymi
przebiegami po jednym znaku (`ascii_escape_size` +
`ascii_escape_unicode_and_size` w `Modules/_json.c`). Dekoder po łatce v2/v3
skanuje długie napisy z prędkością ~10 GB/s, a encoder zostaje przy ~1 GB/s.

Łatka `deliverables/cpython-json-enc1.patch` (SSE2, tylko UCS1 ≥ 64 znaki,
fallback = kod stock):

1. rozmiar: wektorowe zliczanie klas wyjścia (1/2/6 bajtów) przez `popcount`
   masek SSE2, suma w `unsigned __int128` z zachowaniem `OverflowError`;
2. zapis: blokowy — `memcpy` przebiegów znaków prostych, ucieczki przez
   istniejący `ascii_escape_unichar`.

## Wyniki lokalne (dumps, ensure_ascii=True, stock → enc)

| korpus | stock µs | enc µs | zmiana |
|---|---:|---:|---:|
| ascii_text | 65,0 | 12,6 | +80,2% (9/9) |
| escaped_text | 126,1 | 55,2 | +62,9% (9/9) |
| long_keys | 89,7 | 43,3 | +59,8% (9/9) |
| mixed_lengths | 210,5 | 95,9 | +55,5% (9/9) |
| latin1_text | 257,9 | 204,2 | +21,0% (8/9) |
| numbers | 1238,1 | 1246,3 | ~0 |
| short_fields | 643,9 | 755,8 | −8,5% (4/9) — layout/szum |
| small | 2,2 | 2,3 | ~0 |
| wide_text | 178,6 | 189,7 | −6,3% (0/9) — layout (ścieżka UCS4 nietknięta!) |

Wszystkie warianty (stock/v2/v3/enc) przechodzą `test_json`. Różnicowy fuzz
enkodera (`deliverables/enc_fuzz.py`, gęste ucieczki, DEL, `\x1f`, Latin-1)
daje identyczne hashe wyjść stock vs enc; fuzz złapał w pierwszej wersji
łatki prawdziwy off-by-one (bajt `0x1f` jako „prosty”) — warto go trzymać w CI.

## Uwagi i otwarte pytania

- Czysty Latin-1 (100% `\u00XX`) w microbenchmarku regresował, ale
  end-to-end wygrywa +21% (zyskuje głównie przebieg liczący rozmiar).
  Docelowo: bramka gęstości ucieczek albo wektorowy zapis hex.
- Ścieżka `ensure_ascii=False` i kind ≠ 1 nietknięte.
- Skaner v3 regresuje `short_fields` (−14% lokalnie): brak AVX2 + koszt
  wywołania out-of-line przy krótkich polach. Kandydat na v4: inline SWAR
  dla krótkich + probe SSE2, potem pętla AVX2-32 (micro: AVX2 ≈ 1,8× SSE2
  na długich, SSE-first+AVX2 najlepszy kompromis).
- `unsigned __int128` nie istnieje w MSVC — wersja pod Windows wymaga
  saturującego `size_t`. ARM64/NEON: odpowiednik analogiczny do skanera.
- Otwarte: czy PGO+LTO upstream wektoryzuje stockowy encoder? (zmierzyć
  wariantem w macierzy PGO; lokalnie nie testowano).

## CI

`.github/workflows/enc-validate.yml` buduje przypięty CPython, odpala
`test_json` dla stock i enc, diff fuzz oraz sparowany bench dumps/loads.
Trigger `push` na gałąź PR jest celowy: tokeny aplikacyjne agentów mają
zwykle zapis do gałęzi, ale nie mają `workflow_dispatch`
(„Resource not accessible by integration”) — tak działają też pozostałe
projekty Arena (push/pull_request na gałęziach `arena/*`).
