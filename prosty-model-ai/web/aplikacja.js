"use strict";
// Wszystkie wywołania są względne (/api/...) — strona działa pod dowolnym hostem podglądu.
const czat = document.getElementById("czat");
const pole = document.getElementById("pole");
const formularz = document.getElementById("formularz");

const PRZYKLADY = [
  "cześć",
  "kim jesteś?",
  "ile to 12*9+1?",
  "policz (2+3)^2",
  "ile to 15% z 200?",
  "jaka jest stolica Polski?",
  "Jaką długość ma Manhattan?",
  "wszyscy koty sa zwierzeta; mruczek jest kot; czy mruczek jest zwierzeta?",
  "opowiedz żart",
  "naucz się: stolica Norwegii = Oslo",
  "jaka jest stolica Norwegii?",
  "pomoc",
];

function dodajWiadomosc(tekst, klasa, zrodlo) {
  const wrap = document.createElement("div");
  wrap.className = "msg " + klasa;
  const dymek = document.createElement("div");
  dymek.className = "dymek";
  dymek.textContent = tekst;
  wrap.appendChild(dymek);
  if (zrodlo) {
    const z = document.createElement("div");
    z.className = "zrodlo";
    z.textContent = zrodlo;
    wrap.appendChild(z);
  }
  czat.appendChild(wrap);
  czat.scrollTop = czat.scrollHeight;
  return wrap;
}

async function pobierzJSON(resp) {
  const tekst = await resp.text();
  let dane;
  try { dane = JSON.parse(tekst); } catch (e) {
    throw new Error("serwer nie odpowiada (HTTP " + resp.status +
      ") — możliwy chwilowy problem tunelu; odśwież stronę za chwilę");
  }
  if (!resp.ok) throw new Error(dane.blad || ("HTTP " + resp.status));
  return dane;
}

async function wyslij(tekst) {
  if (!tekst.trim()) return;
  dodajWiadomosc(tekst, "uzytkownik", "");
  pole.value = "";
  const pisanie = dodajWiadomosc("MiniMózg myśli…", "mozg", "");
  pisanie.querySelector(".dymek").classList.add("pisze");
  try {
    const resp = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wiadomosc: tekst }),
    });
    const dane = await pobierzJSON(resp);
    pisanie.querySelector(".dymek").classList.remove("pisze");
    pisanie.querySelector(".dymek").textContent = dane.odpowiedz;
    const z = document.createElement("div");
    z.className = "zrodlo";
    z.textContent = "źródło: " + dane.zrodlo +
      (dane.intencja ? " · intencja: " + dane.intencja + " (" + dane.pewnosc + ")" : "");
    pisanie.appendChild(z);
  } catch (e) {
    pisanie.querySelector(".dymek").textContent = "Nie mogę teraz połączyć się z serwerem. Odśwież stronę za chwilę i spróbuj ponownie. (" + e.message + ")";
  }
  czat.scrollTop = czat.scrollHeight;
  odswiezStan();
}

formularz.addEventListener("submit", (e) => { e.preventDefault(); wyslij(pole.value); });

const kontenerPrzykladow = document.getElementById("przyklady");
for (const p of PRZYKLADY) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = p;
  b.addEventListener("click", () => wyslij(p));
  kontenerPrzykladow.appendChild(b);
}

async function odswiezStan() {
  try {
    const resp = await fetch("/api/stan");
    const s = await pobierzJSON(resp);
    document.getElementById("stan-model").textContent = s.model;
    document.getElementById("stan-internet").textContent =
      s.internet ? "włączony (" + ((s.zrodla_internetu || []).join(", ") || "web") + ")"
        : "wyłączony (offline)";
    document.getElementById("stan-pamiec").textContent =
      s.pamiec_qa + " faktów, " + s.pamiec_relacje + " relacji" +
      (s.jezyk ? " · język: " + s.jezyk.zaobserwowane_wystapienia +
        " obserwacji, " + s.jezyk.kandydaci_form + " kandydatów form" : "");
  } catch (e) { /* panel informacyjny — cisza przy błędzie */ }
}
odswiezStan();

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

function pasek(etykieta, wartosc) {
  const pct = Math.round(wartosc * 100);
  return "<div>" + etykieta + ": <b>" + pct + "%</b></div>" +
    "<div class=\"pasek\"><div style=\"width:" + pct + "%\"></div></div>";
}

document.getElementById("porownaj-btn").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const box = document.getElementById("porownanie");
  btn.disabled = true;
  box.textContent = "Uczę oba modele na podziale train/test… (sieciowe backprop w czystym Pythonie, kilka sekund)";
  try {
    const resp = await fetch("/api/porownaj");
    const d = await pobierzJSON(resp);
    let html = "<p>Zbiór: " + d.liczba_przykladow + " przykładów (train " + d.train +
      ", test " + d.test + "). Strata sieci: " + d.siec_strata + ".</p>";
    html += pasek("Bayes — zbiór uczący", d.bayes_train);
    html += pasek("Bayes — zbiór testowy", d.bayes_test);
    html += pasek("Sieć neuronowa — zbiór uczący", d.siec_train);
    html += pasek("Sieć neuronowa — zbiór testowy", d.siec_test);
    html += "<table><tr><th>Przykład testowy</th><th>Oczekiwana</th><th>Bayes</th><th>Sieć</th></tr>";
    for (const w of d.przyklady_test) {
      const okB = w.bayes === w.oczekiwana, okS = w.siec === w.oczekiwana;
      html += "<tr><td>" + esc(w.tekst) + "</td><td>" + esc(w.oczekiwana) + "</td>" +
        "<td class=\"" + (okB ? "ok" : "zle") + "\">" + esc(w.bayes) + " (" + w.pewnosc_bayes + ")</td>" +
        "<td class=\"" + (okS ? "ok" : "zle") + "\">" + esc(w.siec) + " (" + w.pewnosc_siec + ")</td></tr>";
    }
    html += "</table><p>" + d.wniosek + "</p>";
    box.innerHTML = html;
  } catch (err) {
    box.textContent = "Błąd porównania: " + err.message;
  }
  btn.disabled = false;
});
