//! CLI: minimozg-siec porownaj <intencje.json>
//!             minimozg-siec prognozuj <intencje.json> "<tekst>"
//!             minimozg-siec bench <intencje.json> [krotnosc] [epoki]

use minimozg_siec::{Bayes, Siec, dokladnosc, podziel};
use std::time::Instant;

fn wczytaj(sciezka: &str) -> Vec<(String, String)> {
    let tekst = std::fs::read_to_string(sciezka)
        .unwrap_or_else(|e| panic!("nie mozna wczytac {sciezka}: {e}"));
    let wartosc: serde_json::Value =
        serde_json::from_str(&tekst).unwrap_or_else(|e| panic!("zly JSON w {sciezka}: {e}"));
    let mut wynik = Vec::new();
    if let Some(obj) = wartosc.as_object() {
        for (klasa, lista) in obj {
            if let Some(arr) = lista.as_array() {
                for v in arr {
                    if let Some(s) = v.as_str() {
                        wynik.push((s.to_string(), klasa.clone()));
                    }
                }
            }
        }
    }
    wynik
}

fn klasy_z(przyklady: &[(String, String)]) -> Vec<String> {
    let mut klasy: Vec<String> = przyklady.iter().map(|(_, k)| k.clone()).collect();
    klasy.sort();
    klasy.dedup();
    klasy
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let tryb = args.first().map(|s| s.as_str()).unwrap_or("porownaj");
    let plik = args
        .get(1)
        .map(|s| s.as_str())
        .unwrap_or("dane/intencje.json");
    let przyklady = wczytaj(plik);
    println!("# wczytano {} przykladow z {}", przyklady.len(), plik);

    match tryb {
        "porownaj" => {
            let (train, test) = podziel(&przyklady);
            let t0 = Instant::now();
            let bayes = Bayes::ucz(&train);
            println!("# Bayes wyszkolony w {:?} na {} przykladach", t0.elapsed(), train.len());

            let klasy = klasy_z(&przyklady);
            let mut siec = Siec::nowy(klasy);
            let t1 = Instant::now();
            let strata = siec.ucz(&train, 160, 0.8);
            println!(
                "# Siec wyszkolona w {:?} na {} watkach rayon, strata koncowa {:.4}",
                t1.elapsed(),
                rayon::current_num_threads(),
                strata
            );
            println!(
                "Bayes  train={:.3} test={:.3}",
                dokladnosc(|t| bayes.przewiduj(t).0, &train),
                dokladnosc(|t| bayes.przewiduj(t).0, &test)
            );
            println!(
                "Siec   train={:.3} test={:.3}",
                dokladnosc(|t| siec.przewiduj(t).0, &train),
                dokladnosc(|t| siec.przewiduj(t).0, &test)
            );
        }
        "prognozuj" => {
            let tekst = args.get(2).map(|s| s.as_str()).unwrap_or("czesc");
            let bayes = Bayes::ucz(&przyklady);
            let mut siec = Siec::nowy(klasy_z(&przyklady));
            siec.ucz(&przyklady, 160, 0.8);
            println!(
                "{tekst:?}\n  Bayes: {:?} ({:.3})\n  Siec:  {:?} ({:.3})",
                bayes.przewiduj(tekst),
                bayes.przewiduj(tekst).1,
                siec.przewiduj(tekst),
                siec.przewiduj(tekst).1
            );
        }
        "bench" => {
            let krotnosc: usize = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(20);
            let epoki: usize = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(30);
            let mut duze: Vec<(String, String)> = Vec::with_capacity(przyklady.len() * krotnosc);
            for _ in 0..krotnosc {
                duze.extend(przyklady.iter().cloned());
            }
            let mut siec = Siec::nowy(klasy_z(&duze));
            let t0 = Instant::now();
            let strata = siec.ucz(&duze, epoki, 0.8);
            let czas = t0.elapsed();
            println!(
                "# bench: {} przykladow x {} epok = {} aktualizacji przykladowych\n\
                 # czas {:?} na {} watkach rayon -> {:.0} przykladow/s, strata {:.4}",
                duze.len(),
                epoki,
                duze.len() * epoki,
                czas,
                rayon::current_num_threads(),
                duze.len() as f64 * epoki as f64 / czas.as_secs_f64(),
                strata
            );
            // inference: 1000 predykcji na tekstach z danych (cyklicznie)
            let t2 = Instant::now();
            let mut trafne = 0usize;
            for (tekst, etykieta) in duze.iter().cycle().take(1000) {
                if siec.przewiduj(tekst).0.as_deref() == Some(etykieta.as_str()) {
                    trafne += 1;
                }
            }
            let czas_inf = t2.elapsed();
            println!(
                "# inference: 1000 predykcji w {:?} -> {:.0}/s (trafnych {}/1000)",
                czas_inf,
                1000.0 / czas_inf.as_secs_f64(),
                trafne
            );
        }
        _ => {
            eprintln!("uzycie: minimozg-siec <porownaj|prognozuj|bench> <intencje.json> [tekst]");
            std::process::exit(2);
        }
    }
}
