//! MiniMozg w Rucie: te same algorytmy co wersja Python (mini_mozg/), ale
//! goraca sciezka (trening klasyfikatorow) jest rownolegla (rayon).
//!
//! - jezyk: normalizacja (bez ogonkow), lematyzacja regulowa + wyjatki
//!   (lustro mini_mozg/jezyk.py),
//! - Bayes: zliczanie tokenow rownolegle (shardy + merge),
//! - siec: embeddingi tokenow + trigramy znakowe -> ukryta ReLU -> softmax;
//!   gradienty mini-batcha liczone rownolegle (par_iter), redukowane
//!   deterministycznie (collect zachowuje kolejnosc), potem aktualizacja.

use rayon::prelude::*;
use std::collections::{BTreeMap, BTreeSet};

// ---------------------------------------------------------------- jezyk

pub fn normalizuj(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        for lc in ch.to_lowercase() {
            match lc {
                '\u{300}'..='\u{36f}' => {} // znaki lacczace (odrzucamy)
                'ą' | 'à' | 'á' | 'â' | 'ã' | 'ä' => out.push('a'),
                'ć' => out.push('c'),
                'ę' => out.push('e'),
                'ł' => out.push('l'),
                'ń' => out.push('n'),
                'ó' | 'ò' | 'ô' | 'õ' | 'ö' => out.push('o'),
                'ś' => out.push('s'),
                'ź' | 'ż' => out.push('z'),
                c => out.push(c),
            }
        }
    }
    out
}

const WYJATKI: &[(&str, &str)] = &[
    ("kota", "kot"), ("koty", "kot"), ("kotem", "kot"), ("kocie", "kot"),
    ("kotow", "kot"), ("kotami", "kot"), ("kotom", "kot"), ("kotach", "kot"),
    ("psa", "pies"), ("psy", "pies"), ("psem", "pies"), ("psow", "pies"),
    ("ptaki", "ptak"), ("ptaka", "ptak"), ("ptakow", "ptak"), ("ptakom", "ptak"),
    ("zwierzeta", "zwierze"), ("zwierzeciem", "zwierze"), ("zwierzeciu", "zwierze"),
    ("zwierzat", "zwierze"), ("zwierz", "zwierze"), ("zwierze", "zwierze"),
    ("dzieci", "dziecko"), ("dzieciom", "dziecko"),
    ("ludzie", "czlowiek"), ("ludzi", "czlowiek"), ("czlowiek", "czlowiek"),
    ("czesc", "hej"), ("hejka", "hej"), ("siema", "hej"), ("witaj", "hej"),
    ("dzieki", "dziekuje"), ("dziekujemy", "dziekuje"), ("dziekuje", "dziekuje"),
    ("przepraszam", "przepraszam"), ("wybaczcie", "wybacz"), ("spoko", "ok"),
];

const KONCOWKI: &[&str] = &[
    "ymi", "ami", "ach", "ego", "emu", "ych", "ow", "om", "em", "ej", "ym", "im",
    "ie", "y", "i", "a", "e", "u",
];

pub fn lematyzuj(token: &str) -> String {
    for (forma, lemat) in WYJATKI {
        if token == *forma {
            return lemat.to_string();
        }
    }
    for konc in KONCOWKI {
        if token.ends_with(konc) && token.len() - konc.len() >= 3 {
            return token[..token.len() - konc.len()].to_string();
        }
    }
    token.to_string()
}

pub fn tokeny(tekst: &str) -> Vec<String> {
    let mut wynik = Vec::new();
    let mut biezacy = String::new();
    for ch in normalizuj(tekst).chars() {
        if ch.is_ascii_alphanumeric() {
            biezacy.push(ch);
        } else if !biezacy.is_empty() {
            wynik.push(std::mem::take(&mut biezacy));
        }
    }
    if !biezacy.is_empty() {
        wynik.push(biezacy);
    }
    wynik
}

pub fn tokeny_lemat(tekst: &str) -> Vec<String> {
    tokeny(tekst).iter().map(|t| lematyzuj(t)).collect()
}

/// Cechy sieci: lematy + trigramy znakowe (^tok$), lustro Python _cechy.
pub fn cechy(tekst: &str) -> Vec<String> {
    let mut wynik = Vec::new();
    for tok in tokeny_lemat(tekst) {
        wynik.push(tok.clone());
        let padded: Vec<char> = format!("^{}$", tok).chars().collect();
        if padded.len() >= 3 {
            for i in 0..=padded.len() - 3 {
                wynik.push(padded[i..i + 3].iter().collect());
            }
        }
    }
    wynik
}

// ---------------------------------------------------------------- Bayes

pub struct Bayes {
    zliczenia: BTreeMap<String, BTreeMap<String, usize>>,
    dokumenty: BTreeMap<String, usize>,
    totals: BTreeMap<String, usize>,
    slownictwo: BTreeSet<String>,
}

impl Bayes {
    pub fn ucz(przyklady: &[(String, String)]) -> Bayes {
        // rownolegle zliczanie w shardach, potem deterministyczny merge
        let czesci: Vec<(
            BTreeMap<String, BTreeMap<String, usize>>,
            BTreeMap<String, usize>,
            BTreeSet<String>,
        )> = przyklady
            .par_iter()
            .map(|(tekst, etykieta)| {
                let mut z: BTreeMap<String, BTreeMap<String, usize>> = BTreeMap::new();
                let mut d: BTreeMap<String, usize> = BTreeMap::new();
                let mut v: BTreeSet<String> = BTreeSet::new();
                for tok in tokeny_lemat(tekst) {
                    *z.entry(etykieta.clone())
                        .or_default()
                        .entry(tok.clone())
                        .or_insert(0) += 1;
                    v.insert(tok);
                }
                *d.entry(etykieta.clone()).or_insert(0) += 1;
                (z, d, v)
            })
            .collect();
        let mut zliczenia: BTreeMap<String, BTreeMap<String, usize>> = BTreeMap::new();
        let mut dokumenty: BTreeMap<String, usize> = BTreeMap::new();
        let mut slownictwo: BTreeSet<String> = BTreeSet::new();
        for (z, d, v) in czesci {
            for (klasa, mapa) in z {
                let docelowa = zliczenia.entry(klasa).or_default();
                for (tok, n) in mapa {
                    *docelowa.entry(tok).or_insert(0) += n;
                }
            }
            for (klasa, n) in d {
                *dokumenty.entry(klasa).or_insert(0) += n;
            }
            slownictwo.extend(v);
        }
        let totals = zliczenia
            .iter()
            .map(|(k, mapa)| (k.clone(), mapa.values().sum()))
            .collect();
        Bayes { zliczenia, dokumenty, totals, slownictwo }
    }

    pub fn przewiduj(&self, tekst: &str) -> (Option<String>, f64) {
        let alfa = 1.0f64;
        let toks = tokeny_lemat(tekst);
        let v = self.slownictwo.len().max(1) as f64;
        let suma_dok: usize = self.dokumenty.values().sum();
        let n_klas = self.dokumenty.len().max(1) as f64;
        let mut logi: Vec<(String, f64)> = Vec::new();
        for (klasa, dok) in &self.dokumenty {
            let mut w = ((*dok as f64 + alfa) / (suma_dok as f64 + alfa * n_klas)).ln();
            let razem = self.totals.get(klasa).copied().unwrap_or(0) as f64;
            for tok in &toks {
                let c = self
                    .zliczenia
                    .get(klasa)
                    .and_then(|m| m.get(tok))
                    .copied()
                    .unwrap_or(0) as f64;
                w += ((c + alfa) / (razem + alfa * v)).ln();
            }
            logi.push((klasa.clone(), w));
        }
        if logi.is_empty() {
            return (None, 0.0);
        }
        let (najlepsza, _lw) = logi
            .iter()
            .fold(logi[0].clone(), |a, b| if b.1 > a.1 { b.clone() } else { a });
        let m = logi.iter().map(|(_, w)| *w).fold(f64::NEG_INFINITY, f64::max);
        let suma: f64 = logi.iter().map(|(_, w)| (w - m).exp()).sum();
        let pewnosc = (logi.iter().find(|(k, _)| *k == najlepsza).unwrap().1 - m).exp() / suma;
        (Some(najlepsza), pewnosc)
    }
}

// ---------------------------------------------------------------- siec

struct Rng(u64);

impl Rng {
    fn nastepny(&mut self) -> u64 {
        // splitmix64
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn f64(&mut self) -> f64 {
        ((self.nastepny() >> 11) as f64) / ((1u64 << 53) as f64)
    }
    fn gauss(&mut self, skala: f64) -> f64 {
        let u1 = self.f64().max(1e-12);
        let u2 = self.f64();
        (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos() * skala
    }
}

struct Grad {
    strata: f64,
    demb_rzadki: Vec<(usize, Vec<f64>)>,
    dW1: Vec<Vec<f64>>,
    db1: Vec<f64>,
    dW2: Vec<Vec<f64>>,
    db2: Vec<f64>,
}

pub struct Siec {
    pub klasy: Vec<String>,
    slownictwo: BTreeMap<String, usize>,
    dim: usize,
    ukryta: usize,
    emb: Vec<Vec<f64>>,
    w1: Vec<Vec<f64>>,
    b1: Vec<f64>,
    w2: Vec<Vec<f64>>,
    b2: Vec<f64>,
}

impl Siec {
    pub fn nowy(klasy: Vec<String>) -> Siec {
        Siec {
            klasy,
            slownictwo: BTreeMap::new(),
            dim: 10,
            ukryta: 24,
            emb: Vec::new(),
            w1: Vec::new(),
            b1: Vec::new(),
            w2: Vec::new(),
            b2: Vec::new(),
        }
    }

    fn indeksy(&self, tekst: &str) -> Vec<usize> {
        cechy(tekst)
            .iter()
            .filter_map(|c| self.slownictwo.get(c).copied())
            .collect()
    }

    fn forward(&self, idxs: &[usize]) -> (Vec<f64>, Vec<f64>, Vec<f64>, Vec<f64>) {
        let (d, h, c) = (self.dim, self.ukryta, self.klasy.len());
        let mut x = vec![0.0; d];
        if !idxs.is_empty() {
            for &idx in idxs {
                for j in 0..d {
                    x[j] += self.emb[idx][j];
                }
            }
            for v in &mut x {
                *v /= idxs.len() as f64;
            }
        }
        let h_pre: Vec<f64> = (0..h)
            .map(|k| self.b1[k] + (0..d).map(|j| x[j] * self.w1[j][k]).sum::<f64>())
            .collect();
        let hvec: Vec<f64> = h_pre.iter().map(|v| if *v > 0.0 { *v } else { 0.0 }).collect();
        let logits: Vec<f64> = (0..c)
            .map(|j| self.b2[j] + (0..h).map(|k| hvec[k] * self.w2[k][j]).sum::<f64>())
            .collect();
        let m = logits.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let exps: Vec<f64> = logits.iter().map(|v| (v - m).exp()).collect();
        let suma: f64 = exps.iter().sum();
        let p: Vec<f64> = exps.iter().map(|v| v / suma).collect();
        (x, h_pre, hvec, p)
    }

    fn gradient(&self, idxs: &[usize], y: usize) -> Grad {
        let (d, h, c) = (self.dim, self.ukryta, self.klasy.len());
        let (x, h_pre, hv, p) = self.forward(idxs);
        let strata = -p[y].max(1e-12).ln();
        let dlogits: Vec<f64> = (0..c)
            .map(|j| p[j] - if j == y { 1.0 } else { 0.0 })
            .collect();
        let dW2: Vec<Vec<f64>> = (0..h)
            .map(|k| (0..c).map(|j| hv[k] * dlogits[j]).collect())
            .collect();
        let dh: Vec<f64> = (0..h)
            .map(|k| {
                let s: f64 = (0..c).map(|j| dlogits[j] * self.w2[k][j]).sum();
                if h_pre[k] > 0.0 { s } else { 0.0 }
            })
            .collect();
        let dW1: Vec<Vec<f64>> = (0..d)
            .map(|j| (0..h).map(|k| x[j] * dh[k]).collect())
            .collect();
        let dx: Vec<f64> = (0..d)
            .map(|j| (0..h).map(|k| dh[k] * self.w1[j][k]).sum())
            .collect();
        let demb_rzadki = idxs
            .iter()
            .map(|&idx| {
                let g: Vec<f64> = if idxs.is_empty() {
                    vec![0.0; d]
                } else {
                    dx.iter().map(|v| v / idxs.len() as f64).collect()
                };
                (idx, g)
            })
            .collect();
        Grad { strata, demb_rzadki, dW1, db1: dh, dW2, db2: dlogits }
    }

    /// Trening mini-batch: gradienty chunkow liczone rownolegle (rayon),
    /// zbierane w oryginalnej kolejnosci (determinizm), aplikowane per chunk.
    pub fn ucz(&mut self, przyklady: &[(String, String)], epoki: usize, lr: f64) -> f64 {
        let mut slownictwo: BTreeMap<String, usize> = BTreeMap::new();
        for (tekst, _) in przyklady {
            for cecha in cechy(tekst) {
                let nastepny = slownictwo.len();
                slownictwo.entry(cecha).or_insert(nastepny);
            }
        }
        self.slownictwo = slownictwo;
        let (v, d, h, c) = (
            self.slownictwo.len(),
            self.dim,
            self.ukryta,
            self.klasy.len(),
        );
        let mut rng = Rng(1234);
        self.emb = (0..v)
            .map(|_| (0..d).map(|_| rng.gauss(0.3)).collect())
            .collect();
        let skala1 = (2.0 / d as f64).sqrt();
        self.w1 = (0..d)
            .map(|_| (0..h).map(|_| rng.gauss(skala1)).collect())
            .collect();
        self.b1 = vec![0.0; h];
        let skala2 = (2.0 / h as f64).sqrt();
        self.w2 = (0..h)
            .map(|_| (0..c).map(|_| rng.gauss(skala2)).collect())
            .collect();
        self.b2 = vec![0.0; c];

        let rozmiar_chunka = ((przyklady.len() + 7) / 8).max(1);
        let mut strata = f64::INFINITY;
        let mut kolejnosc: Vec<usize> = (0..przyklady.len()).collect();
        for _epoka in 0..epoki {
            // tasowanie Fisher-Yates (jak shuffle w Pythonie): chunki nie moga
            // byc jednoklasowe, bo dane wejsciowe sa pogrupowane klasami
            for i in (1..kolejnosc.len()).rev() {
                let j = (rng.f64() * (i + 1) as f64) as usize;
                kolejnosc.swap(i, j.min(i));
            }
            strata = 0.0;
            for chunk_idx in kolejnosc.chunks(rozmiar_chunka) {
                let chunk: Vec<&(String, String)> = chunk_idx
                    .iter()
                    .map(|&i| &przyklady[i])
                    .collect();
                let grady: Vec<Grad> = chunk
                    .par_iter()
                    .map(|(tekst, etykieta)| {
                        let y = self
                            .klasy
                            .iter()
                            .position(|k| k == etykieta)
                            .expect("nieznana klasa w danych");
                        self.gradient(&self.indeksy(tekst), y)
                    })
                    .collect(); // collect zachowuje kolejnosc -> determinizm
                let skala = lr / chunk.len() as f64;
                for g in &grady {
                    strata += g.strata;
                    for k in 0..h {
                        for j in 0..c {
                            self.w2[k][j] -= skala * g.dW2[k][j];
                        }
                    }
                    for j in 0..c {
                        self.b2[j] -= skala * g.db2[j];
                    }
                    for j in 0..d {
                        for k in 0..h {
                            self.w1[j][k] -= skala * g.dW1[j][k];
                        }
                    }
                    for k in 0..h {
                        self.b1[k] -= skala * g.db1[k];
                    }
                    for (idx, gv) in &g.demb_rzadki {
                        for j in 0..d {
                            self.emb[*idx][j] -= skala * gv[j];
                        }
                    }
                }
            }
            strata /= przyklady.len().max(1) as f64;
        }
        strata
    }

    pub fn przewiduj(&self, tekst: &str) -> (Option<String>, f64) {
        let idxs = self.indeksy(tekst);
        if idxs.is_empty() {
            return (None, 0.0);
        }
        let (_, _, _, p) = self.forward(&idxs);
        let najlepsza = p
            .iter()
            .enumerate()
            .fold(0usize, |a, (i, v)| if *v > p[a] { i } else { a });
        (Some(self.klasy[najlepsza].clone()), p[najlepsza])
    }
}

// ---------------------------------------------------------------- pomocnicze

pub fn podziel(przyklady: &[(String, String)]) -> (Vec<(String, String)>, Vec<(String, String)>) {
    let mut per: BTreeMap<String, Vec<(String, String)>> = BTreeMap::new();
    for ex in przyklady {
        per.entry(ex.1.clone()).or_default().push(ex.clone());
    }
    let (mut train, mut test) = (Vec::new(), Vec::new());
    for (_klasa, lista) in per {
        for (i, ex) in lista.into_iter().enumerate() {
            if (i + 1) % 4 == 0 {
                test.push(ex);
            } else {
                train.push(ex);
            }
        }
    }
    (train, test)
}

pub fn dokladnosc<F: Fn(&str) -> Option<String>>(
    przewiduj: F,
    przyklady: &[(String, String)],
) -> f64 {
    if przyklady.is_empty() {
        return 0.0;
    }
    let dobre = przyklady
        .iter()
        .filter(|(tekst, etykieta)| przewiduj(tekst).as_deref() == Some(etykieta.as_str()))
        .count();
    dobre as f64 / przyklady.len() as f64
}

// ---------------------------------------------------------------- korpus WWW
// Goraca sciezka nauki z internetu: ranking zdan wzgledem pytania oraz
// statystyki korpusu liczone rownolegle (rayon, deterministyczny wynik).

const STOP_RANKINGU: &[&str] = &[
    "jak", "jaka", "jaki", "jakie", "kto", "co", "gdzie", "kiedy", "dlaczego",
    "ile", "czy", "czym", "jest", "sa", "byc", "miec", "ten", "ta", "te", "to",
    "ktory", "ktora", "ktore", "sie", "w", "z", "na", "do", "i", "a", "albo",
    "lub", "ze", "po", "od", "przy", "dla", "przez", "o", "u", "za", "nad",
    "pod", "miedzy",
];

const SLOVA_LICZBOWE: &[&str] = &[
    "dlugosc", "szerokosc", "wysokosc", "powierzchnia", "odleglosc", "wiek",
    "lata", "rok", "ludnosc", "populacja", "masa", "predkosc", "temperatura",
    "cena", "ilosc", "liczba", "metry", "kilometry", "kilometrow", "kilometra",
];

#[derive(Debug, Clone, PartialEq)]
pub struct WynikZdania {
    pub indeks: usize,
    pub tekst: String,
    pub punkty: f64,
    pub pokrycie: usize,
}

#[derive(Debug, Clone, Default, PartialEq)]
pub struct StatystykiKorpusu {
    pub tokeny: BTreeMap<String, usize>,
    pub bigramy: BTreeMap<(String, String), usize>,
}

fn termy_pytania(zapytanie: &str) -> BTreeSet<String> {
    tokeny_lemat(zapytanie)
        .into_iter()
        .filter(|tok| tok.chars().count() >= 3 && !STOP_RANKINGU.contains(&tok.as_str()))
        .collect()
}

/// Rankingu je równolegle wszystkie zdania; sortowanie jest deterministyczne:
/// punkty malejaco, potem pokrycie, potem pierwotna kolejnosc zdania.
pub fn ranking_zadan(zapytanie: &str, zdania: &[String]) -> Vec<WynikZdania> {
    let termy = termy_pytania(zapytanie);
    if termy.is_empty() {
        return Vec::new();
    }
    let liczbowe = tokeny(zapytanie)
        .iter()
        .any(|tok| SLOVA_LICZBOWE.contains(&tok.as_str()))
        || termy
            .iter()
            .any(|tok| SLOVA_LICZBOWE.contains(&tok.as_str()));
    let mut wyniki: Vec<WynikZdania> = zdania
        .par_iter()
        .enumerate()
        .filter_map(|(indeks, zdanie)| {
            if zdanie.chars().count() < 20 {
                return None;
            }
            let lematy: BTreeSet<String> = tokeny_lemat(zdanie).into_iter().collect();
            let pokrycie = termy.intersection(&lematy).count();
            if pokrycie == 0 {
                return None;
            }
            let mut punkty =
                pokrycie as f64 * 2.0 + pokrycie as f64 / lematy.len().max(1) as f64;
            if liczbowe && zdanie.chars().any(|c| c.is_numeric()) {
                punkty += 2.0;
            }
            let znorm = normalizuj(zdanie);
            if znorm.contains("zobacz tez")
                || znorm.contains("nawigacja")
                || znorm.contains("polityka prywatnosci")
            {
                punkty -= 3.0;
            }
            Some(WynikZdania {
                indeks,
                tekst: zdanie.clone(),
                punkty,
                pokrycie,
            })
        })
        .collect();
    wyniki.sort_by(|a, b| {
        b.punkty
            .partial_cmp(&a.punkty)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| b.pokrycie.cmp(&a.pokrycie))
            .then_with(|| a.indeks.cmp(&b.indeks))
    });
    wyniki.truncate(10);
    wyniki
}

/// Statystyki tokenow i bigramow po znormalizowanych tokenach (rayon + merge).
pub fn statystyki_korpusu(teksty: &[String]) -> StatystykiKorpusu {
    let czesci: Vec<(
        BTreeMap<String, usize>,
        BTreeMap<(String, String), usize>,
    )> = teksty
        .par_iter()
        .map(|tekst| {
            let toks = tokeny(tekst);
            let mut tokeny = BTreeMap::new();
            for tok in &toks {
                *tokeny.entry(tok.clone()).or_default() += 1;
            }
            let mut bigramy = BTreeMap::new();
            for para in toks.windows(2) {
                *bigramy
                    .entry((para[0].clone(), para[1].clone()))
                    .or_default() += 1;
            }
            (tokeny, bigramy)
        })
        .collect();
    let mut wynik = StatystykiKorpusu::default();
    for (tokeny, bigramy) in czesci {
        for (tok, n) in tokeny {
            *wynik.tokeny.entry(tok).or_default() += n;
        }
        for (para, n) in bigramy {
            *wynik.bigramy.entry(para).or_default() += n;
        }
    }
    wynik
}

#[cfg(test)]
mod testy {
    use super::*;

    fn przykladowe() -> Vec<(String, String)> {
        let dane: &[(&str, &[&str])] = &[
            ("powitanie", &["czesc", "hej", "dzien dobry", "witaj"]),
            ("pytanie_o_czas", &["ktora godzina", "jaki jest dzien", "podaj date"]),
            ("podziekowanie", &["dziekuje", "dzieki", "wielkie dzieki"]),
        ];
        dane.iter()
            .flat_map(|(k, ts)| ts.iter().map(move |t| (t.to_string(), k.to_string())))
            .collect()
    }

    #[test]
    fn lematy_dzialaja() {
        assert_eq!(lematyzuj("koty"), "kot");
        assert_eq!(lematyzuj("kotem"), "kot");
        assert_eq!(lematyzuj("pomocy"), "pomoc");
        assert_eq!(tokeny_lemat("hejka!"), tokeny_lemat("siema"));
    }

    #[test]
    fn bayes_uczy_sie_zabawkowego_zbioru() {
        let ex = przykladowe();
        let b = Bayes::ucz(&ex);
        let acc = dokladnosc(|t| b.przewiduj(t).0, &ex);
        assert!(acc >= 0.9, "dokladnosc={acc}");
    }

    #[test]
    fn ranking_wybiera_zdanie_z_liczba() {
        let zdania = vec![
            "Manhattan jest jedną z dzielnic Nowego Jorku.".to_string(),
            "Manhattan ma około 21,6 km długości.".to_string(),
            "W mieście działa wiele muzeów i teatrów.".to_string(),
        ];
        let wynik = ranking_zadan("Jaką długość ma Manhattan?", &zdania);
        assert_eq!(wynik.first().map(|w| w.indeks), Some(1));
        assert!(wynik[0].pokrycie >= 2, "pokrycie={}", wynik[0].pokrycie);
    }

    #[test]
    fn korpus_liczy_tokeny_i_bigramy() {
        let teksty = vec!["Kot je kota.".to_string(), "Kot śpi.".to_string()];
        let st = statystyki_korpusu(&teksty);
        assert_eq!(st.tokeny.get("kot"), Some(&2));
        assert_eq!(
            st.bigramy.get(&("kot".to_string(), "je".to_string())),
            Some(&1)
        );
    }

    #[test]
    fn siec_uczy_sie_zabawkowego_zbioru() {
        let ex = przykladowe();
        let klasy = vec!["podziekowanie".into(), "powitanie".into(), "pytanie_o_czas".into()];
        let mut s = Siec::nowy(klasy);
        let strata = s.ucz(&ex, 150, 0.8);
        assert!(strata < 0.5, "strata={strata}");
        let acc = dokladnosc(|t| s.przewiduj(t).0, &ex);
        assert!(acc >= 0.9, "dokladnosc={acc}");
    }
}
