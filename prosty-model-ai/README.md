# MiniMózg — prosty model AI od zera (eksperyment)

Mały, samodzielny eksperyment: **model do prostych rozmów, napisany od zera**
w czystym Pythonie (stdlib, zero bibliotek ML — zero `pip install`).
Nie ma nic wspólnego z resztą repo; to osobny projekt w tym katalogu.

## Co umie (i jak)

```
Ty ─────────────────────────────────────────────► MiniMózg
  kolejność rozumowania:
  1. nauczanie      "naucz się: stolica Norwegii = Oslo"
  2. kalkulator      "policz 2+3*4"            (własny parser)
  3. logika          sylogizm z przesłanek     (silnik relacji)
  4. wiedza lokalna  baza_wiedzy.json + pamięć (JSON na dysku)
  5. intencje        naiwny Bayes uczony od zera na dane/intencje.json
  6. internet        gdy nie wie: równolegle PL Wikipedia/Wikimedia/web,
                     pobrane strony, ranking zdań, nauka języka z tekstów
  7. fallback        uczciwe „nie wiem" + jak go nauczyć
```

| Umiejętność | Przykład | Mechanizm |
|---|---|---|
| Prosta rozmowa | `cześć`, `kim jesteś?`, `opowiedz żart` | model Bayesa (`model.py`) |
| Liczenie | `ile to 12*9?` · `15% z 200` · `pierwiastek z 144` | parser rekurencyjny (`kalkulator.py`) |
| Logika | `wszyscy koty sa zwierzeta; mruczek jest kot; czy mruczek jest zwierzeta?` | przechodniość relacji (`logika.py`) |
| Pamięć / nauka | `naucz się: … = …`, `zapamiętaj: reks jest pies` | `pamiec.json`, trwałe między uruchomieniami |
| Internet | pytanie, którego nie zna | równoległe źródła PL (Wikipedia API, Wiktionary i siostrzane projekty Wikimedia, DuckDuckGo dla PWN/GOV/EDU), pobranie najlepszych stron i wybór zdania z odpowiedzią; cache + degradacja do offline |

## Wersja przeglądarkowa (najwygodniej)

```bash
cd prosty-model-ai
python3 serwer.py            # http://localhost:8000 (tylko stdlib)
```

Czat z dymkami, chipami przykładów i panelem modelu. Każda odpowiedź ma
etykietę źródła (kalkulator / logika / pamięć / intencja / internet).
Przycisk **„Porównaj modele"** uczy Bayes i sieć na tym samym podziale
train/test i pokazuje tabelę wyników.

## Sieć neuronowa od zera (`mini_mozg/siec.py`)

Embeddingi tokenów **+ char-trigramy** (jak fastText — dzięki nim nieznane
`hejka`/`pomocy` łączy się z `hej`/`pomoc`) → warstwa ukryta ReLU → softmax,
trening SGD z ręcznie liczonym backpropem, czysty Python (bez NumPy).

Wynik porównania na zbiorze intencji (115 przykładów; train 90 / test 25 — po rozbudowie danych):

| Model | train | test (held-out) |
|---|---|---|
| naiwny Bayes | 98,9% | 64,0% |
| sieć neuronowa | 100% | 64,0% |

Remis — i to jest uczciwy wniosek eksperymentu: sieć poprawia rozpoznawanie
nieznanych form wyrazów, ale na tak małym zbiorze nie pobija prostego Bayesa
w ogólnieniu na nowe frazy (i jest przepewna poza danymi — dlatego czat ma
„strażnika": pytania faktyczne omijają intencje i idą do wiedzy/internetu).

## Leksykon odmiany, baza SQLite i nauka z internetu

Po teście na żywym modelu: stara lematyzacja odcinała jedną końcówkę na ślepo
(„ksiazka”→„ksiazk”, „robie”→„rob” — 15% poprawnych lematów na baterii 240
form odmienionych). Teraz jest prawdziwy leksykon paradygmatów
(`mini_mozg/leksykon.py`): 158 rzeczowników, 83 czasowniki i 79 przymiotników
z pełną odmianą = **4383 formy** mapowane na lemat (zmiękczenia: ksiazce→ksiazka,
epentezy: okien→okno, matek→matka; czas przeszły: robilem→robic). Na tej samej
baterii: **ponad 95%** poprawnych lematów (reszta to homografy, np. „mysle”).

Wiedza lokalna mieszka w **SQLite** (`mini_mozg/baza.py`, plik `dane/baza.db`;
w repo trzymamy eksport `baza.db.gz`, który odtwarza się sam przy starcie):
- 93 wpisy faktów (179 wariantów pytań) z wyszukiwaniem FTS **po lematach** —
  pytanie odmienione („która rzeka jest najdłuższą rzeką Polski?”) trafia;
  w czacie widać to jako źródło „baza SQLite (lokalna)”. To tylko mały rdzeń
  offline — faktów ze świata **nie trzymamy wszystkich w pliku**,
- słownik form (seed z leksykonu + formy przyjęte z WWW po progu dowodów),
- zdania ze stron, których model się nauczył, oraz statystyki języka:
  częstości form, bigramy lematów i kandydatury forma→lemat.

Szybki retrieval zamiast sztywnych faktów (`mini_mozg/internet.py`):
- brak wiedzy lokalnej → **równoległe** zapytania do polskiej Wikipedii (API
  z ekstraktami), Polskiego Wiktionary, Wikibooks/Wikisource/Wikivoyage/
  Wikinews/Wikikcytat/Wikiversity oraz DuckDuckGo (m.in. PWN, GOV, EDU);
  wyniki są deduplikowane i rankingowane (trafność tytułu/opisu + zaufanie
  do domeny), a wyszukiwania i strony trafiają do cache TTL,
 - najlepsze strony są pobierane równolegle (zdania-szablony utrzymaniowe
  Wikipedii, np. „…w dyskusji tego artykułu”, są odrzucane), a odpowiedź wybiera zdanie
  najlepiej pokrywające pytanie (lematy; przy pytaniach ilościowych bonus
  za liczbę+jedenostkę) — np. „Jaką długość ma Manhattan?” jest znajdowana
  w internecie, nie zaszyta w `baza_wiedzy.json`,
- ranking zdań może wykonać binarka Rust/Rayon (`rust_akcelerator.py`);
  bez niej działa równoważny fallback w Pythonie,
- `naucz się ze strony https://…` — pobiera stronę, zapisuje zdania,
  obserwuje formy/bigramy i proponuje korekty lematów; forma wchodzi do
  słownika dopiero po progu dowodów (≥5 potwierdzeń, ≥70% zgodności
  propozycji i ≥2 strony albo ≥15 potwierdzeń) — słownik nie uczy się
  z jednego przypadkowego wystąpienia,
- `naucz się języka: <temat>` — pobiera kilka stron o temacie i uczy się
  z ich zdań; `statystyki języka` pokazuje obserwacje i kandydatów,
- `poszukaj: <pytanie>` oraz nieznane pytanie faktyczne używają tego samego
  providera i zapisują stronę/fakt ze źródłem URL na następny raz.
Offline wszystko degraduje się do uczciwego „nie wiem”.

Skala uczciwie: modele 3–4 GB trenowano na bilionach tokenów z całego
internetu — ręczny leksykon tego nie zastąpi, a takiego modelu nie da się
ściągnąć do sandboxa (blokada hostów). Nasz model to silnik regułowy +
słownik + nauka w czasie działania; na własnej maszynie można go łączyć
z małym modelem GGUF (llama.cpp) jako osobnym „mózgiem” — to osobny krok.

Budowa bazy od zera: `python3 buduj_baze.py`. Testy: **61/61**.
Porównanie Bayes vs sieć po zmianie lematów: test 0,64 / 0,68 (było 0,64 / 0,64).

## Samodoskonalenie: autoocena → poprawka → walidacja → akceptacja/odrzucenie

Nasz model nie ma świadomości (nie ma jej żaden obecny system AI — duże modele
„rozumieją” język statystycznie, z bilionów tokenów treningowych). Ma za to
**pętlę samodoskonalenia inżynierskiego**, czyli dokładnie mechanizm:
zmierz błędy → zaproponuj poprawkę → sprawdź na danych trzymanych poza
treningiem → zachowaj tylko, jeśli pomaga. Komendy w czacie (też CLI
`python3 samodoskonal.py [--ocena]`):

- `oceń siebie` — autoocena: Bayes CV 5-fold (**72%**), pokrycie słownikowe
  danych treningowych (**44%**; było 39% — diagnostyka wymusiła uzupełnienie
  słownika o brakujące czasowniki: mieć, powiedzieć, bać…), rozmiar zbioru
  i liczba pytań bez odpowiedzi z logu (`dane/nieznane.log`),
- `samodoskonal się` — próbuje dwóch poprawek i zapisuje wynik walidacji
  w `dane/samodoskonalenie.json` + `dane/raport_jakosci.json`:
  - *warianty odmienione zdań treningowych* — na obecnym zbiorze **odrzucone**
    (sieć: czyste 67%→66%, test odmiany 56%→56%; Bayes 72%→69%),
  - *próg pewności intencji* — strojony walidacyjnie: **0,35 → 0,30**.

Granica uczciwie: pętla poprawia tylko to, co da się zmierzyć na naszym
zbiorze i słowniku. Wiedzy znikąd nie tworzy — przybywa jej z nauczania
użytkownika i internetu (patrz wyżej). Testy: **61/61**.

## Telefon (przeglądarka)

**Opcja A — podgląd z tej rozmowy (szybko, tymczasowo):** otwórz na telefonie
link podglądu na żywo z tej sesji Arena (port 8000, adres w formacie
`https://8000-....e2b.app`). Działa tylko, dopóki żyje sandbox sesji.

**Opcja B — własny serwer w domu (polecane, stałe):**

1. Zainstaluj Pythona 3.10+ (python.org). Nic więcej nie trzeba — zero zależności.
2. Pobierz projekt: `git clone -b arena/d3196bce-c-rust https://github.com/peteraangelic-pixel/C_Rust.git`
   (albo ZIP gałęzi z GitHuba), potem `cd C_Rust/prosty-model-ai`.
3. Uruchom: `python serwer.py` (Windows: `py serwer.py`). Zostaw to okno otwarte.
4. Komputer i telefon muszą być w **tym samym Wi-Fi**. Sprawdź IP komputera:
   Windows `ipconfig` (wiersz IPv4), macOS `ipconfig getifaddr en0`, Linux `hostname -I`.
5. Na telefonie otwórz: `http://<IP-komputera>:8000`, np. `http://192.168.0.15:8000`.
   Jeśli wyskoczy pytanie zapory Windows — pozwól Pythonowi na sieć prywatną.
6. Skrót jak aplikacja: Chrome (Android) ⋮ → „Dodaj do ekranu głównego";
   Safari (iPhone) Udostępnij → „Do ekranu początkowego".

**Poza domem:** nie przekierowuj portu 8000 na routerze do internetu (brak
logowania i HTTPS). Najprościej bezpiecznie: **Tailscale** — instalujesz na
komputerze i telefonie, logujesz się tym samym kontem i otwierasz
`http://<nazwa-komputera>:8000` w sieci Tailscale. Alternatywa: tunel HTTPS
(cloudflared/ngrok).

**Opcja C — demo w GitHub Actions (ok. 2 h):** workflow `minimozg-live`
(Actions → Run workflow albo push tego pliku) stawia serwer w jobie i tunel
Cloudflare; adres strony pojawia się jako adnotacja `MiniMozgNaZywo` w jobie.
To nie jest hosting docelowy (job ma limit, runner znika razem z pamięcią modelu).

**Opcja D — darmowy hosting stały (Render free):** w korzeniu repo jest
`render.yaml`. Zaloguj się na render.com kontem GitHub → New + → Blueprint →
to repo, gałąź `arena/d3196bce-c-rust` → Apply. Dostaniesz adres
`https://minimozg.onrender.com` (plan free usypia serwis po bezczynności).

Zatrzymanie: `Ctrl+C` w oknie serwera. Nauczone fakty (`dane/pamiec.json`)
zostają po restarcie — przenieś ten plik razem z folderem, jeśli zmieniasz maszynę.

## Uruchomienie (terminal)

```bash
cd prosty-model-ai
python -m mini_mozg                    # rozmowa (Ty: / MiniMózg:)
python -m mini_mozg "ile to 12*9+1?"   # jedno pytanie
MINI_MOZG_OFFLINE=1 python -m mini_mozg  # bez internetu
python -m unittest discover -s testy -v  # testy
```

Przykładowe pytania do spróbowania:
`jaka jest stolica Polski?` · `policz (2+3)^2` · `ile to 3,5*2?` ·
`wszyscy ptaki sa zwierzeta; orzel jest ptak; czy orzel jest zwierzeta?` ·
`naucz się: stolica Norwegii = Oslo` (potem zapytaj i uruchom ponownie)

## Uczciwe ograniczenia (to jest eksperyment, nie LLM)

* „Inteligencja" = Bayes na intencjach + reguły symboliczne. Nie rozumie
  swobodnego polskiego: odmiana w logice wymaga form kanonicznych
  (`mruczek jest kot`, nie `…jest kotem`), żeby relacje dało się łączyć.
* Wiedza lokalna jest mała (rdzeń offline) — brakującą znajduje równolegle
  w polskich źródłach/Wikimedia/web i uczy się z pobranych stron. Offline
  powie wprost, że nie wie.
* Brak sieci w sandboxie bywa twardy (dozwolone tylko wybrane hosty);
  model degraduje się do trybu offline zamiast się wywalić.
* Generowanie swobodnych tekstów (jak LLM) świadomie pominięto — to byłby
  trening sieci neuronowej na GPU, czyli osobny etap (Faza C w dokumencie
  siostrzanego projektu). Tu liczy się działająca pętla: rozumie → liczy →
  wnioskuje → pamięta → dopytuje internet.

## Czym jest (i czym nie jest) trenowany

W torze offline: ręcznie pisane dane w `dane/` (115 fraz intencji, baza
wiedzy) + reguły/leksykon w `mini_mozg/jezyk.py` i `leksykon.py`.
Dodatkowo — i to jest zmiana — model **uczy się w runtime z pobranych
polskich tekstów**: zdania, częstości form, bigramy oraz kandydatury
forma→lemat. Korekta językowa jest przyjmowana dopiero po progu dowodów
(większość potwierdzeń + wiele wystąpień/stron), więc pojedyncza strona
nie psuje słownika. To nie jest trening wag LLM na bilionach tokenów —
to przyrostowa obserwacja języka i retrieval ze źródłem przy odpowiedzi.

## Warstwa językowa + Rust

Rozbudowa językowa (`mini_mozg/jezyk.py`): lematyzacja regułowa
(końcówki fleksyjne + wyjątki nieregularne), synonimy sprowadzane do
wspólnego lematu (hejka/siema/cześć -> hej), 115 fraz intencji (11 klas),
intencje potwierdzenie/przeprosiny/opinia, pytanie o datę i godzinę
odpowiada zegar, logika łączy formy odmienione (`kotem`/`koty`/`zwierzęciem`).
Aktualne porównanie: Bayes test 64,0%, sieć test 64,0% (remis utrzymany
na większym zbiorze).

Crate Rust `rust/` obsługuje gorące ścieżki: Bayes + sieć (trening
mini-batch liczony równolegle przez rayon, deterministyczny reduce) oraz
**ranking zdań z internetu i statystyki korpusu** (tokeny/bigramy):
Python wywołuje binarkę przez stdin/JSON (`mini_mozg/rust_akcelerator.py`),
a gdy binarki nie ma (np. Render/sandbox), ranking robi równoważny kod
w Pythonie:

```bash
cargo run --release --manifest-path rust/Cargo.toml -- porownaj dane/intencje.json
cargo run --release --manifest-path rust/Cargo.toml -- bench dane/intencje.json 20 30
cargo run --release --manifest-path rust/Cargo.toml -- ranking - <<< '{"zapytanie":"Jaką długość ma Manhattan?","zdania":["Manhattan ma około 21,6 km długości."]}'
cargo run --release --manifest-path rust/Cargo.toml -- korpus - <<< '{"teksty":["Kot śpi."]}'
cargo test  --release --manifest-path rust/Cargo.toml
```

Weryfikacja: GitHub Actions (workflow `minimozg-rust`) — sandbox dev nie
ma toolchaina Rusta ani dostępu do crates.io. Weryfikacja korpusowej
ścieżki jest w workflow `minimozg-rust`. Python zostaje jako cienkie glue
sieciowo-bazowe (HTTP, SQLite, serwer); wąskie gardło internetu to sieć
(równoległość + cache), a CPU (Bayes/sieć/ranking/korpus) liczy Rust+rayon.

### Benchmark Python vs Rust (ten sam runner CI, 2300 przykładów × 15 epok)

| | Python (SGD, 1 wątek) | Rust (rayon, 4 wątki) |
|---|---|---|
| trening sieci | 5,85 s → 5 894 przykładów/s | 0,131 s → 263 870 przykładów/s |
| strata końcowa | 0,0001 | 0,2688 |
| inference | 16 418 predykcji/s | 445 561 predykcji/s |

Czyli ~45× szybszy trening i ~27× szybszy inference w przepustowości.
Zastrzeżenia uczciwe: to nie jest „ten sam algorytm" — Python robi SGD
po jednym przykładzie, Rust mini-batch z gradientami liczonym równolegle
i efektywnie mniejszą aktualizacją, więc po tylu samych epokach ma wyższą
stratę (w kroku `porownaj` Rust trenuje 160 epok). Na małym zbiorze
narzut rayon może zjadać zysk; liczby rosną z rozmiarem danych.

## Kolejne kroki eksperymentu

1. Rozbudować `intencje.json` i bazę wiedzy; pamięć już działa jako „uczenie w locie".
2. Forma kanoniczna → prosty lematyzator regułowy (końcówki rzeczowników).
3. ~~Mała sieć neuronowa od zera~~ — DONE: embeddingi+MLP w `siec.py`, porównanie wyżej (remis z Bayesem na małym zbiorze) oraz tryb WWW w `serwer.py` + `web/`.
4. ~~Szerszy internet: wiele źródeł + cytowanie + zaufanie do źródła~~ —
   DONE: równoległe PL Wikipedia/Wikimedia/Wiktionary/DDG, pobieranie stron,
   ranking zdań, cache i nauka języka z tekstów (kandydatury po progu dowodów).
