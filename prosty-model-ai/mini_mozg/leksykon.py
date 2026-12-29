"""Leksykon fleksyjny: generator form odmienionych -> lemat (słownik odwrotny).

Zamiast odcinania jednej końcówki "na ślepo" (stare podejście: 'ksiazka'->'ksiazk',
'robie'->'rob'), mamy prawdziwe paradygmaty polskie dla rdzenia słownictwa
codziennego:

- rzeczowniki: klasy męski twardy/miękki/-u, żeński -a i miękka, nijaki -o/-ie,
  pluralia tantum, ze zmiękczeniami (ksiazka->ksiazce), epentezą
  (matka->matek, okno->okien) i nadpisaniami nieregularnymi (dziecko, czlowiek),
- czasowniki: klasy -ac1/-ac2/-ic/-ec/-owac/-uc/-nac + nieregularne
  (byc, isc, jesc, brac, moc, chciec...), czas przeszły i warunkowy,
- przymiotniki: deklinacja trzech rodzajów i liczby mnogiej.

Formy są zapisane bez ogonków (po normalizuj): 'książce' szuka się jako
'ksiazce'. Oba warianty miejscownika (-u/-ie) i dopełniacza sg (-a/-u) mapują
na ten sam lemat — lematyzator potrzebuje kierunku forma->lemat.

Budowa FORMY przy imporcie: kilka tysięcy form, milisekundy. Trwałe formy
nauczone z internetu trzyma baza SQLite (module baza.py), która dopisuje
je do tego samego słownika w pamięci.
"""

from __future__ import annotations

_SPOLGLOSKI = "bcdfghjklmnprstvwz"


def _miekka(rdzen: str) -> str:
    """Zmiękcz ostatnią głoskę rdzenia jak przed -ie: kot->koci, ksiazk->ksiazc."""
    if rdzen.endswith(("rz", "sz", "cz", "dz", "ch", "ci")):
        return rdzen[:-2] + "sz" if rdzen.endswith("ch") else rdzen
    if not rdzen:
        return rdzen
    mapa = {"k": "c", "g": "dz", "t": "ci", "d": "dzi", "s": "si", "z": "zi",
            "n": "ni", "b": "bi", "p": "pi", "f": "fi", "m": "mi", "w": "wi"}
    o = rdzen[-1]
    return rdzen[:-1] + mapa.get(o, o)


def _epenteza(rdzen: str) -> str:
    """Dopełniacz lm przy klastrze końcowym: ksiazk->ksiazek, matk->matek,
    okn->okien, jablk->jablek. Wyjątki (siostra, miasto) są w _GENPL."""
    if len(rdzen) >= 2 and rdzen[-1] in _SPOLGLOSKI and rdzen[-2] in _SPOLGLOSKI:
        return rdzen[:-1] + "e" + rdzen[-1]
    return rdzen


_GENPL = {"siostra": "siostr", "miasto": "miast", "okno": "okien"}


# ---------------------------------------------------------------- rzeczowniki
def _gen_mh(lemma, rdzen=None):
    """Męski twardy: kot, dom, ogrod, ptak..."""
    s = rdzen or lemma
    pl = s + ("i" if s.endswith(("k", "g")) else "y")
    return {lemma, pl, s + "a", s + "u", s + "owi", s + "em",
            _miekka(s) + "e", s + "ow", s + "om", s + "ami", s + "ach"}


def _gen_mm(lemma, rdzen=None, owie=False):
    """Męski miękki: kon, nauczyciel, lekarz, kamien..."""
    s = rdzen or lemma
    if owie:
        pl = s + "owie"
    elif s.endswith(("l", "j", "rz", "sz", "cz", "dz", "z", "c", "ż")):
        pl = s + "e"
    else:
        pl = _miekka(s) + "e"
    if s.endswith(("rz", "ż", "sz", "cz", "dz", "z")):
        genpl = s + "y"
    elif s.endswith("c") or s.endswith("i"):
        genpl = s + "ow"
    else:
        genpl = s + "i"
    formy = {lemma, pl, s + "a", s + "owi", _miekka(s) + "em", s + "u",
             genpl, s + "om", s + "ami", s + "ach"}
    if s.endswith("n"):
        formy.add(s + "mi")   # konmi
    return formy


def _gen_mu(lemma, rdzen=None):
    """Męski z dopełniaczem sg na -u: stol..."""
    s = rdzen or lemma
    pl = s + ("i" if s.endswith(("k", "g")) else "y")
    return {lemma, pl, s + "u", s + "owi", s + "em", _miekka(s) + "e",
            s + "ow", s + "om", s + "ami", s + "ach"}


def _gen_za(lemma, rdzen=None):
    """Żeński -a: kobieta, ksiazka, szkola, praca, droga... (też kolega: m. -a)."""
    s = rdzen or lemma[:-1]
    i = "i" if s.endswith(("k", "g", "j")) else "y"
    if s.endswith(("sz", "rz", "cz", "dz", "c", "ż", "j")):
        dat_sg = s + "y" if not s.endswith("j") else s + "i"
    else:
        dat_sg = _miekka(s) + "e"
    gen_pl = _GENPL.get(lemma, _epenteza(s))
    return {lemma, s + i, dat_sg, s + "e",
            gen_pl, s + "om", s + "ami", s + "ach"}


def _gen_zmiekka(lemma, rdzen=None):
    """Żeński miękki: noc, mysl, pomoc, milosc, pamiec, jesien..."""
    s = rdzen or lemma
    return {lemma, s + "i", s + "e", s + "a", s + "om", s + "ami", s + "ach"}


def _gen_no(lemma, rdzen=None):
    """Nijaki -o: miasto, okno, biurko, krzeslo, auto, radio, kino, jezioro..."""
    s = rdzen or lemma[:-1]
    gen_pl = _GENPL.get(lemma, _epenteza(s))
    instr = s + ("iem" if s.endswith(("k", "g", "ch")) else "em")
    return {lemma, s + "a", s + "u", instr, _miekka(s) + "e",
            gen_pl, s + "om", s + "ami", s + "ach"}


def _gen_ne(lemma, rdzen_sg, rdzen_pl):
    """Nijaki -ie/-e: zwierze, zdrowie, zdjecie, morze, pole..."""
    return {lemma, rdzen_sg + "ia", rdzen_sg + "iu", rdzen_sg + "iem",
            rdzen_pl + "a", rdzen_pl, rdzen_pl + "om", rdzen_pl + "ami",
            rdzen_pl + "ach"}


def _gen_pt(lemma, rdzen):
    """Pluralia tantum: drzwi, schody, spodnie, skrzypce, okulary..."""
    return {lemma, rdzen, rdzen + "ow", rdzen + "om",
            rdzen + "ami", rdzen + "ach"}


_RZECZ_MH = """kot ptak dom las ogrod sad staw most mur plot samochod autobus pociag
samolot statek telefon komputer telewizor sklep rynek szpital rower blok zamek
park plac targ bank kiosk budynek pomnik wieczor poranek grunt dach mlyn obiad
chleb ser zegar obraz skuter traktor kubek zegarek wilk ocean kontynent""".split()

_RZECZ_MM = """kon nauczyciel lekarz policjant cmentarz klucz przyjaciel kamien
korzen piec noz portfel""".split()

_RZECZ_MU = ["stol"]

_RZECZ_ZA = """kobieta ksiazka szkola matka dziewczyna dziewczynka kolezanka kolega
nauczycielka lekarka policjantka praca droga siostra ulica godzina minuta sekunda
data kolacja zupa salatka herbata kawa mama ciocia pogoda pora sroda sobota niedziela rzeka gora planeta gwiazda
jabko2""".split()

_RZECZ_ZM = """noc mysl pomoc milosc pamiec jesien piesn dlugosc szerokosc wysokosc""".split()

_RZECZ_NO = """miasto okno biurko krzeslo auto radio kino jezioro niebo oko ucho
jablko miasteczko""".split()

_RZECZ_NE = [
    ("zwierze", "zwierzec", "zwierzat"), ("zdrowie", "zdrowi", "zdrowi"),
    ("zdjecie", "zdjec", "zdjec"), ("wyjscie", "wyjsc", "wyjsc"),
    ("zycie", "zyci", "zyci"), ("jedzenie", "jedzeni", "jedzeni"),
    ("picie", "pici", "pici"), ("szczescie", "szczesc", "szczesc"),
    ("morze", "morz", "morz"), ("pole", "pol", "pol"),
    ("sniadanie", "sniadani", "sniadani"), ("podejscie", "podejsc", "podejsc"),
    ("towarzystwo", "towarzystw", "towarzystw"),
]

_RZECZ_PT = [("drzwi", "drzwi"), ("schody", "schod"), ("spodnie", "spodni"),
             ("skrzypce", "skrzypc"), ("okulary", "okular")]

# nieregularne: forma -> lemat (nadpisują generowane)
_RZECZ_NIEREG = {
    "pies": "pies", "psa": "pies", "psy": "pies", "psem": "pies", "psie": "pies",
    "psow": "pies", "psom": "pies", "psami": "pies", "psach": "pies",
    "maz": "maz", "meza": "maz", "mezowie": "maz", "mezow": "maz", "mezom": "maz",
    "mezami": "maz", "mezach": "maz", "mezu": "maz", "mezem": "maz", "mezowi": "maz",
    "czlowiek": "czlowiek", "ludzie": "czlowiek", "ludzi": "czlowiek",
    "ludziom": "czlowiek", "ludzmi": "czlowiek", "ludziach": "czlowiek",
    "czlowieka": "czlowiek", "czlowiekowi": "czlowiek", "czlowiekiem": "czlowiek",
    "czlowieku": "czlowiek",
    "dziecko": "dziecko", "dzieci": "dziecko", "dziecka": "dziecko",
    "dziecku": "dziecko", "dzieckiem": "dziecko", "dzieciom": "dziecko",
    "dziecmi": "dziecko", "dzieciach": "dziecko",
    "brat": "brat", "bracia": "brat", "braci": "brat", "bratu": "brat",
    "bratem": "brat", "braciom": "brat", "bracmi": "brat", "braciach": "brat",
    "dzien": "dzien", "dnia": "dzien", "dni": "dzien", "dniem": "dzien",
    "dniom": "dzien", "dniami": "dzien", "dn iach".replace(" ", ""): "dzien",
    "dniach": "dzien", "dniu": "dzien",
    "rok": "rok", "roku": "rok", "lata": "rok", "latom": "rok", "latami": "rok",
    "latach": "rok", "lat": "rok",
    "lato": "lato",
    "ogien": "ogien", "ognia": "ogien", "ognie": "ogien", "ogniem": "ogien",
    "ogniu": "ogien", "ogniom": "ogien", "ogniach": "ogien",
    "piasek": "piasek", "piaski": "piasek", "piasku": "piasek",
    "piaskiem": "piasek", "piaskach": "piasek", "piaskom": "piasek",
    "piaskami": "piasek",
    "babcia": "babcia", "babci": "babcia", "babcie": "babcia", "babciom": "babcia",
    "babciami": "babcia", "babciach": "babcia",
    "pieniadze": "pieniadze", "pieniedzy": "pieniadze", "pieniedzmi": "pieniadze",
    "pieniadzom": "pieniadze", "pieniadzach": "pieniadze", "pieniadz": "pieniadze",
    "niebo": "niebo", "niebios": "niebo", "niebiosom": "niebo",
    "niebiosami": "niebo", "niebiosach": "niebo",
    "oczy": "oko", "oczu": "oko", "oczom": "oko", "oczami": "oko",
    "oczach": "oko",
    "uszy": "ucho", "uszu": "ucho", "uszom": "ucho",
    "uszami": "ucho", "uszach": "ucho",
    "pokoj": "pokoj", "pokoje": "pokoj", "pokoju": "pokoj", "pokojem": "pokoj",
    "pokojow": "pokoj", "pokojom": "pokoj", "pokojach": "pokoj", "pokoi": "pokoj",
    "niedzieli": "niedziela",
}
for _mies in ("styczen stycznia styczniu styczniem", "luty lutego lutym",
              "marzec marca marcu marcem", "kwiecien kwietnia kwietniu kwietniem",
              "maj maja maju majem", "czerwiec czerwca czerwcu czerwcem",
              "lipiec lipca lipcu lipcem", "sierpien sierpnia sierpniu sierpniem",
              "wrzesien wrzesnia wrzesniu wrzesniem",
              "pazdziernik pazdziernika pazdzierniku pazdziernikiem",
              "listopad listopada listopadzie listopadem",
              "grudzien grudnia grudniu grudniem"):
    _cz = _mies.split()
    for _f in _cz:
        _RZECZ_NIEREG[_f] = _cz[0]

_DNI = {
    "poniedzialek": ["poniedzialek", "poniedzialku", "poniedzialkiem",
                     "poniedzialki", "poniedzialkow", "poniedzialkom",
                     "poniedzialkami", "poniedzialkach"],
    "wtorek": ["wtorek", "wtorku", "wtorkiem", "wtorki", "wtorkow", "wtorkom",
               "wtorkami", "wtorkach"],
    "czwartek": ["czwartek", "czwartku", "czwartkiem", "czwartki", "czwartkow",
                 "czwartkom", "czwartkami", "czwartkach"],
    "piatek": ["piatek", "piatku", "piatkiem", "piatki", "piatkow", "piatkom",
               "piatkami", "piatkach"],
}
for _lem, _formy in _DNI.items():
    for _f in _formy:
        _RZECZ_NIEREG[_f] = _lem


# ------------------------------------------------------------------ czasowniki
_L = ("lem", "les", "l", "la", "lo", "lismy", "liscie", "ly", "li")
_LBY = ("lbym", "labys", "laby", "libysmy", "lybysmy", "libyscie", "lybyscie")


def _pal1(rdzen: str) -> str:
    """Palatalizacja 1os. lp: pis->pisz, pros->prosz, plak->placz, rob->robie(rob+ie)."""
    if rdzen.endswith(("szcz", "żdż", "cz", "dz", "sz", "rz")):
        return rdzen
    if rdzen.endswith("st"):
        return rdzen[:-2] + "szcz"
    if not rdzen:
        return rdzen
    mapa = {"s": "sz", "z": "z", "c": "c", "k": "c", "g": "dz",
            "p": "pi", "b": "bi", "f": "fi", "m": "mi", "w": "wi"}
    o = rdzen[-1]
    return rdzen[:-1] + mapa.get(o, o)


def _przeszly(temat: str):
    return {temat + k for k in _L} | {temat + k for k in _LBY}


def _gen_ac1(inf):
    s = inf[:-2]
    return {s + k for k in ("am", "asz", "a", "amy", "acie", "aja")} | _przeszly(s + "a")


def _gen_ac2(inf):
    s = inf[:-2]
    p = _pal1(s)
    return ({p + "e", p + "esz", p + "emy", p + "ecie", p + "a"}
            | _przeszly(s + "a"))


def _gen_ic(inf):
    s = inf[:-2]
    t = "y" if inf.endswith("yc") else "i"     # uczyc->uczy, robic->robi
    if s.endswith(("l", "r", "n", "j")):
        p1 = s + "ie"          # dzwonie
    else:
        p1 = _pal1(s) + "e"    # robie, mowie, place, ucze
    return ({s + t + k for k in ("sz", "", "my", "cie", "a")} | {p1}
            | _przeszly(s + t))


def _gen_ec(inf):
    # widziec/umiec: stem bez "-iec"; myslec/slyszec/bolec: bez "-ec"
    s = inf[:-3] if inf.endswith("iec") else inf[:-2]
    if s.endswith(("m", "n", "w")):
        prez = {s + k for k in ("ie", "iesz", "iem", "iemy", "iecie", "ieja")}
    else:
        tem = "y" if s.endswith("sz") else "i"      # slyszysz, slyszymy
        prez = {_pal1(s) + "e"} | {s + tem + k for k in ("sz", "", "my", "cie", "a")}
    temat = "a" if s.endswith(("sz", "rz", "l", "r")) else "ia"
    return prez | _przeszly(s + temat)


def _gen_owac(inf):
    s = inf[:-4]
    return ({s + k for k in ("uje", "ujesz", "ujemy", "ujecie", "uja")}
            | _przeszly(s + "owa"))


def _gen_uc(inf):
    s = inf[:-3]
    return ({s + k for k in ("uje", "ujesz", "ujemy", "ujecie", "uja")}
            | _przeszly(s + "u"))


def _gen_nac(inf):
    s = inf[:-3]
    return ({s + "yn" + k for k in ("am", "asz", "a", "amy", "acie", "aja")}
            | _przeszly(s + "a"))


_CZAS_AC1 = """czytac kochac czekac sluchac szukac mieszkac ogladac przegladac pytac
odpowiadac opowiadac spotykac pomagac grac spiewac oddychac machac wzdychac badac
sprzedac bywac""".split()
_CZAS_AC2 = "pisac napisac plakac kopac sypac lapac".split()
_CZAS_IC = """robic mowic uczyc budzic tanczyc placic prosic nosic wozic wrocic kupic
zrobic dzwonic zdazyc sadzic ustawic zostawic zniszczyc lubic nienawidzic zzyczyc zobaczyc""".split()
_CZAS_EC = """umiec rozumiec widziec myslec bolec slyszec siedziec musiec uslyszec zrozumiec""".split()
_CZAS_OWAC = """pracowac budowac zapisywac malowac planowac organizowac probowac
gratulowac kupowac gotowac""".split()
_CZAS_UC = "czuc poczuc".split()
_CZAS_NAC = "zaczac".split()

_CZAS_NIEREG = {
    "byc": ["jestem", "jestes", "jest", "jestesmy", "jestescie", "sa", "byl", "byla",
            "bylo", "byli", "byly", "bylam", "byles", "bylas", "bylismy", "bylysmy",
            "byliscie", "bylyscie", "bylbym", "bylabym", "bylbys", "bylabys",
            "bede", "bedziesz", "bedzie", "bedziemy", "bedziecie", "beda", "bed"],
    "isc": ["ide", "idziesz", "idzie", "idziemy", "idziecie", "ida", "szedl", "szedla",
            "szla", "szlo", "szli", "szly", "szedlem", "szedles", "szedlam", "szlas",
            "szlismy", "szlysmy", "szliscie", "szlyscie", "poszedl", "poszla"],
    "jesc": ["jem", "jesz", "je", "jemy", "jecie", "jedza", "jadlem", "jadles",
             "jadl", "jadla", "jadlo", "jadlismy", "jadliscie", "jadly", "jadli"],
    "pic": ["pije", "pijesz", "pijemy", "pijecie", "pija", "pil", "pila",
            "pilo", "pili", "pily", "pilem", "piles", "pilam", "pilismy", "piliscie"],
    "brac": ["biore", "bierzesz", "bierze", "bierzemy", "bierzecie", "biora", "bral",
             "brala", "bralo", "brali", "braly", "bralem", "brales", "bralam",
             "bralismy", "braliscie"],
    "dac": ["dam", "dasz", "da", "damy", "dacie", "dadza", "dal", "dala", "dalo",
            "dali", "daly", "dalem", "dales", "dalam", "dalismy", "daliscie"],
    "wiedziec": ["wiem", "wiesz", "wie", "wiemy", "wiecie", "wiedza", "wiedzial",
                 "wiedziala", "wiedzialem", "wiedziales", "wiedzialismy"],
    "moc": ["moge", "mozesz", "moze", "mozemy", "mozecie", "moga", "mogl", "mogla",
            "moglo", "mogli", "mogly", "moglem", "mogles", "moglam", "moglismy",
            "mogliscie", "moglibysmy"],
    "chciec": ["chce", "chcesz", "chcemy", "chcecie", "chca", "chcial",
               "chciala", "chcialo", "chciali", "chcialy", "chcialem", "chciales",
               "chcialam", "chcialismy", "chcialiscie"],
    "pomoc": ["pomoge", "pomozesz", "pomoze", "pomozemy", "pomozecie", "pomoga",
              "pomogl", "pomogla", "pomoglo", "pomogli", "pomogly", "pomoglem",
              "pomogles", "pomoglam", "pomoglismy", "pomogliscie"],
    "jechac": ["jade", "jedziesz", "jedzie", "jedziemy", "jedziecie", "jada",
               "jechal", "jechala", "jechalo", "jechali", "jechalem", "jechales"],
    "wziac": ["wezme", "wezmiesz", "wezmie", "wezmiecie", "wezma", "wzial", "wziela",
              "wzielo", "wzieli", "wziely", "wzialem", "wzialas",
              "wzielismy", "wzieliscie"],
    "siasc": ["siade", "siadziesz", "siada", "siadamy", "siadacie", "siadl", "siadla",
              "siadlem", "siadles", "siadlas"],
    "klasc": ["klade", "kladziesz", "klada", "kladziemy", "kladziecie", "kladl",
              "kladla", "kladlem", "kladles"],
    "stawac": ["staje", "stajesz", "stajemy", "stajecie", "staja",
               "stawal", "stawala", "stawalem", "stawales"],
    "gorzec": ["goreje", "gorejesz", "gorzeje", "gorejemy", "gorejecie", "goreja",
               "gorzal", "gorzala", "gorzalo", "gorzalem", "gorzales"],
    "spac": ["spie", "spisz", "spi", "spimy", "spicie", "spia", "spalem",
             "spalas", "spal", "spala", "spalo", "spalismy", "spaliscie",
             "spaly", "spali"],
    "miec": ["mam", "masz", "ma", "mamy", "macie", "maja", "mialem", "miales",
             "mial", "miala", "mialo", "mialismy", "mialiscie", "mialy", "miali"],
    "powiedziec": ["powiem", "powiesz", "powie", "powiemy", "powiecie", "powiedza",
                   "powiedzialem", "powiedziales", "powiedzial", "powiedziala",
                   "powiedzialismy", "powiedzialiscie"],
    "bac": ["boje", "boisz", "boi", "boimy", "boicie", "boja", "balem", "bales",
            "bal", "bala", "balo", "balismy", "baliscie", "baly", "bali"],
}

# ---------------------------------------------------------------- przymiotniki
def _gen_przym(lemma):
    s = lemma[:-1] if lemma.endswith(("y", "i")) else lemma
    if s.endswith(("k", "g", "ch")):
        nsg = s + "ie"
    else:
        nsg = s + "e"
    return ({lemma, nsg, s + "a", s + "ego", s + "emu", s + "ej", s + "ym",
             s + "y", s + "e", s + "om", s + "ymi", s + "imi", s + "ych", s + "ich"})


_PRZYMIOTNIKI = """dobry zly szybki wolny nowy stary mlody duzy maly wielki ladny piekny
brzydki madry glupi wesoly smutny zdrowy chory silny slaby bogaty biedny
drogi tani latwy trudny prosty twardy miekki krotki dlugi wysoki niski gleboki
plytki czysty brudny suchy mokry cieply zimny goracy jasny ciemny swiezy pusty
pelny lekki ciezki gladki szorstki czerwony niebieski zielony zolty bialy czarny
brazowy szary rozowy fioletowy pomaranczowy srebrny zloty drewniany metalowy
plastikowy szklany papierowy polski niemiecki francuski wlasciwy aktualny lokalny
ogolny prywatny publiczny""".split()

_KOMP = {
    "lepszy": "dobry", "lepsza": "dobry", "lepsze": "dobry",
    "najlepszy": "dobry", "najlepsza": "dobry", "najlepsze": "dobry",
    "gorszy": "zly", "gorsza": "zly", "najgorszy": "zly",
    "wiekszy": "duzy", "wieksza": "duzy", "najwiekszy": "duzy",
    "mniejszy": "maly", "mniejsza": "maly", "najmniejszy": "maly",
    "ladniejszy": "ladny", "piekniejszy": "piekny", "szybszy": "szybki",
    "wolniejszy": "wolny", "starszy": "stary", "mlodszy": "mlody",
    "bogatszy": "bogaty", "nowszy": "nowy", "dluzszy": "dlugi", "dluzsza": "dlugi",
    "krotsza": "krotki", "wyzsza": "wysoki", "nizsza": "niski", "ciezsza": "ciezki",
    "szybsza": "szybki", "wolniejsza": "wolny", "starsza": "stary", "mlodsza": "mlody",
    "krotszy": "krotki", "wyzszy": "wysoki", "nizszy": "niski",
}

# --------------------------------------------- zaimki, liczebniki, drobiazgi
_EXTRA = {
    # zaimki
    "tego": "ten", "tej": "ten", "temu": "ten", "tym": "ten", "tych": "ten",
    "ta": "ten", "to": "ten", "te": "ten", "tamci": "ten",
    "tamtego": "ten", "tamtej": "ten", "tamtemu": "ten", "tamtym": "ten",
    "tamtych": "ten", "tamta": "ten", "tamto": "ten", "tamte": "ten",
    "moj": "moj", "moja": "moj", "moje": "moj", "mojego": "moj", "mojemu": "moj",
    "moim": "moj", "moi": "moj", "moich": "moj", "moimi": "moj",
    "twoj": "twoj", "twoja": "twoj", "twoje": "twoj", "twojego": "twoj",
    "twojemu": "twoj", "twoim": "twoj", "twoi": "twoj", "twoich": "twoj",
    "nasz": "nasz", "nasza": "nasz", "nasze": "nasz", "naszego": "nasz",
    "naszemu": "nasz", "naszym": "nasz", "naszych": "nasz",
    "wasz": "wasz", "wasza": "wasz", "wasze": "wasz", "waszego": "wasz",
    "waszym": "wasz", "waszych": "wasz",
    "ktory": "ktory", "ktora": "ktory", "ktore": "ktory", "ktorego": "ktory",
    "ktorej": "ktory", "ktoremu": "ktory", "ktorym": "ktory", "ktorzy": "ktory",
    "ktorych": "ktory", "ktorymi": "ktory",
    "kto": "kto", "kogo": "kto", "komu": "kto", "kim": "kto",
    "co": "co", "czego": "co", "czemu": "co", "czym": "co",
    "ja": "ja", "mnie": "ja", "mi": "ja", "mna": "ja",
    "ty": "ty", "ciebie": "ty", "cie": "ty", "ci": "ty", "tobie": "ty", "toba": "ty",
    "my": "my", "nas": "my", "nam": "my", "nami": "my",
    "wy": "wy", "was": "wy", "wam": "wy", "wami": "wy",
    "on": "on", "niego": "on", "niemu": "on", "nim": "on", "jemu": "on", "go": "on",
    "ona": "ona", "niej": "ona", "nia": "ona",
    "sie": "sie", "siebie": "sie", "sobie": "sie", "soba": "sie",
    "ono": "ono",
    "oni": "oni", "nich": "oni", "im": "oni",
    "one": "one",
    # liczebniki glowne
    "jeden": "jeden", "jedna": "jeden", "jedno": "jeden", "jednego": "jeden",
    "jednej": "jeden", "jednemu": "jeden", "jednym": "jeden", "jednych": "jeden",
    "dwa": "dwa", "dwie": "dwa", "dwaj": "dwa", "dwoch": "dwa", "dwom": "dwa",
    "dwoma": "dwa", "dwiema": "dwa", "dwu": "dwa",
    "trzy": "trzy", "trzech": "trzy", "trzem": "trzy", "trzema": "trzy",
    "cztery": "cztery", "czterech": "cztery", "czterem": "cztery",
    "czterema": "cztery", "cztermi": "cztery",
    "piec": "piec", "pieciu": "piec", "piecia": "piec", "piecmi": "piec",
    "piecioma": "piec",
    "szesc": "szesc", "szesciu": "szesc", "szescia": "szesc", "szescmi": "szesc",
    "szescioma": "szesc",
    "siedem": "siedem", "siedmiu": "siedem", "siedmioma": "siedem",
    "osiem": "osiem", "osmiu": "osiem", "osmioma": "osiem",
    "dziewiec": "dziewiec", "dziewieciu": "dziewiec", "dziewiecioma": "dziewiec",
    "dziesiec": "dziesiec", "dziesieciu": "dziesiec", "dziesiecioma": "dziesiec",
    "sto": "sto", "stu": "sto", "stom": "sto", "stami": "sto", "stach": "sto",
    "tysiac": "tysiac", "tysiecy": "tysiac", "tysiacom": "tysiac",
    "tysiacami": "tysiac", "tysiacach": "tysiac", "tysieca": "tysiac",
    "tysiecu": "tysiac", "tysiacem": "tysiac", "tysiace": "tysiac",
    # sroda/sobota/niedziela: formy generowane przez ZA, tu tylko brakujace
    "srody": "sroda", "srode": "sroda", "srodom": "sroda", "srodami": "sroda",
    "srodach": "sroda",
    "soboty": "sobota", "sobote": "sobota", "sobot": "sobota",
    "sobotom": "sobota", "sobotami": "sobota", "sobotach": "sobota",
}

# ----------------------------------------------------------------- budowa FORMY
FORMY: dict = {}


def _dodaj(formy, lemma):
    for f in formy:
        FORMY.setdefault(f, lemma)


for _lem in _RZECZ_MH:
    _dodaj(_gen_mh(_lem), _lem)
for _lem in _RZECZ_MM:
    _dodaj(_gen_mm(_lem), _lem)
_dodaj(_gen_mm("uczen", rdzen="uczni", owie=True), "uczen")
for _lem in _RZECZ_MU:
    _dodaj(_gen_mu(_lem), _lem)
for _lem in _RZECZ_ZA:
    if _lem.endswith("2"):
        continue
    _dodaj(_gen_za(_lem), _lem)
for _lem in _RZECZ_ZM:
    _dodaj(_gen_zmiekka(_lem), _lem)
for _lem in _RZECZ_NO:
    _dodaj(_gen_no(_lem), _lem)
for _lem, _ssg, _spl in _RZECZ_NE:
    _dodaj(_gen_ne(_lem, _ssg, _spl), _lem)
for _lem, _rdz in _RZECZ_PT:
    _dodaj(_gen_pt(_lem, _rdz), _lem)
for _f, _lem in _RZECZ_NIEREG.items():
    FORMY[_f] = _lem

for _inf in _CZAS_AC1:
    _dodaj(_gen_ac1(_inf), _inf)
for _inf in _CZAS_AC2:
    _dodaj(_gen_ac2(_inf), _inf)
for _inf in _CZAS_IC:
    _dodaj(_gen_ic(_inf), _inf)
for _inf in _CZAS_EC:
    _dodaj(_gen_ec(_inf), _inf)
for _inf in _CZAS_OWAC:
    _dodaj(_gen_owac(_inf), _inf)
for _inf in _CZAS_UC:
    _dodaj(_gen_uc(_inf), _inf)
for _inf in _CZAS_NAC:
    _dodaj(_gen_nac(_inf), _inf)
for _inf, _formy in _CZAS_NIEREG.items():
    _dodaj(set(_formy) | {_inf}, _inf)

for _lem in _PRZYMIOTNIKI:
    _dodaj(_gen_przym(_lem), _lem)

_LEMATY_RZ = (set(_RZECZ_MH) | set(_RZECZ_MM) | {"uczen"} | set(_RZECZ_MU)
              | {_l for _l in _RZECZ_ZA if not _l.endswith("2")} | set(_RZECZ_ZM)
              | set(_RZECZ_NO) | {_l for _l, _a, _b in _RZECZ_NE}
              | {_l for _l, _r in _RZECZ_PT} | set(_RZECZ_NIEREG.values()))
_LEMATY_CZ = (set(_CZAS_AC1) | set(_CZAS_AC2) | set(_CZAS_IC) | set(_CZAS_EC)
              | set(_CZAS_OWAC) | set(_CZAS_UC) | set(_CZAS_NAC)
              | set(_CZAS_NIEREG))
_LEMATY_PRZ = set(_PRZYMIOTNIKI)

# identycznosc lematu wygrywa z kolizjami generowanymi...
for _lem in _LEMATY_RZ | _LEMATY_CZ | _LEMATY_PRZ:
    FORMY[_lem] = _lem

# ...a jawne wyjatki (zaimki, liczebniki, stopnie) wygrywaja ze wszystkim
for _f, _lem in _EXTRA.items():
    if _f.endswith("2"):
        continue
    FORMY[_f] = _lem
FORMY.update(_KOMP)

LEMATY = {
    "rzeczowniki": _LEMATY_RZ,
    "czasowniki": _LEMATY_CZ,
    "przymiotniki": _LEMATY_PRZ,
}
