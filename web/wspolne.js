// Wspólne dla wszystkich tablic: pobieranie danych z programu, parametry z adresu, dane zapasowe.
"use strict";

const PARAM = new URLSearchParams(location.search);
const TYP = PARAM.get("typ") === "przyjazdy" ? "przyjazdy" : "odjazdy";

function param(nazwa, dom) {
  const v = PARAM.get(nazwa);
  if (v === null || v === "") return dom;
  const n = Number(v);
  return Number.isFinite(n) ? n : v;
}

// Dane zapasowe, gdy strona jest otwarta bez programu (np. z dysku)
function daneDemo() {
  const t0 = new Date();
  const lista = [
    ["TLK", "IC", "18170", "Mamry", "Olsztyn Główny", ["Kielce", "Radom Główny", "Warszawa Centralna", "Iława Główna"], 0],
    ["IC", "IC", "3820", "", "Szczecin Główny", ["Częstochowa", "Ostrów Wielkopolski", "Poznań Główny", "Krzyż"], 40],
    ["R", "KS", "40564", "", "Gliwice", ["Katowice", "Chorzów Batory", "Ruda Śląska", "Zabrze"], 0],
    ["EIC", "IC", "1300", "Ondraszek", "Bielsko-Biała Główna", ["Warszawa Zachodnia", "Kraków Płaszów", "Oświęcim"], 5],
    ["R", "PR", "87302", "", "Poznań Główny", ["Szczecin Dąbie", "Stargard", "Choszczno", "Krzyż", "Wronki"], 200],
    ["RP", "KM", "70113", "", "Krynica-Zdrój", ["Brzesko Okocim", "Bochnia", "Tarnów", "Nowy Sącz"], 0],
    ["EIP", "IC", "4500", "", "Gdynia Główna", ["Warszawa Centralna", "Iława Główna", "Gdańsk Główny"], 0],
    ["R", "KS", "40112", "", "Wisła Uzdrowisko", ["Katowice", "Tychy", "Pszczyna", "Skoczów", "Ustroń"], 15],
    ["IC", "IC", "83192", "Przemyślanin", "Przemyśl Główny", ["Bochnia", "Tarnów", "Dębica", "Rzeszów Główny"], 125],
    ["R", "PR", "33113", "", "Łódź Fabryczna", ["Koluszki", "Łódź Widzew"], -1],
    ["TLK", "IC", "35106", "", "Gdynia Główna", ["Giżycko", "Białystok", "Ełk", "Olsztyn Główny"], 0],
    ["R", "KS", "40780", "", "Lubliniec", ["Herby Stare", "Kalety"], 0],
  ];
  let t = new Date(t0);
  const w = lista.map((x, i) => {
    t = new Date(t.getTime() + (4 + (i * 7) % 11) * 60000);
    const odw = x[6] < 0, op = odw ? 0 : x[6];
    return {
      id: "demo" + i, godz: t.toTimeString().slice(0, 5), opozn: op, kat: x[0], przew: x[1], numer: x[2],
      nazwa: x[3], cel: x[4], przez: x[5], przez_wazne: x[5].slice(0, 2), peron: String(1 + i % 4),
      tor: String(1 + (i * 3) % 8), odwolany: odw,
      uwagi: odw ? ["Odwołany/cancelled"] : (op ? ["Opóźniony/delayed " + op + " min"] : []),
    };
  });
  return {stacja: "Stacja przykładowa", typ: TYP, demo: true, wiersze: w};
}

// Pobiera dane co `co` sekund i woła `zmiana(dane)` po każdej zmianie
function obserwujDane(zmiana, co = 15) {
  let ost = "";
  async function raz() {
    let dane;
    try {
      const r = await fetch("/api/tablica.json?typ=" + TYP, {cache: "no-store"});
      if (!r.ok) throw new Error(r.status);
      dane = await r.json();
    } catch (e) {
      dane = window.__demo || (window.__demo = daneDemo());
    }
    const s = JSON.stringify(dane.wiersze);
    if (s !== ost) {
      ost = s;
      zmiana(dane);
    }
  }
  raz();
  setInterval(raz, co * 1000);
}

// Napis „Odjazdy” / „Przyjazdy” – wg Ipi-6 §9: odjazdy żółte (RAL 1018), przyjazdy białe (RAL 9010)
const NAGLOWEK = TYP === "przyjazdy"
  ? {pl: "Przyjazdy", en: "Arrivals", de: "Ankünfte", kolor: "#f1ede1", celPl: "Ze stacji", celEn: "From"}
  : {pl: "Odjazdy", en: "Departures", de: "Abfahrten", kolor: "#f7d93a", celPl: "Do stacji", celEn: "Destination"};

// Zegarek na ekranie: ten sam czas co w programie (komputer)
function teraz() { return new Date(); }

// Pełny ekran po kliknięciu dwukrotnym
addEventListener("dblclick", () => {
  if (!document.fullscreenElement) document.documentElement.requestFullscreen?.();
  else document.exitFullscreen?.();
});

// ---------------------------------------------------------------- regulacja tablicy (wiersze itp.)
// Wartość bierze z adresu (?wiersze=…), potem z pamięci przeglądarki, potem domyślną.
// Panel pokazuje się po ruszeniu myszą (albo klawisz U); zmiana = zapis i przeładowanie strony.
function ustawienia(nazwaTablicy, pola) {
  const klucz = "tablica_" + nazwaTablicy;
  let pam = {};
  try { pam = JSON.parse(localStorage.getItem(klucz) || "{}"); } catch (e) { pam = {}; }
  const wart = {};
  for (const p of pola) {
    let v = PARAM.has(p.klucz) ? Number(PARAM.get(p.klucz)) : pam[p.klucz];
    if (!Number.isFinite(v)) v = p.dom;
    wart[p.klucz] = Math.max(p.min, Math.min(p.max, v));
  }
  const panel = document.createElement("div");
  panel.style.cssText = "position:fixed;right:12px;bottom:12px;background:rgba(10,14,30,.92);color:#eee;" +
    "font:14px Arial,sans-serif;padding:10px 14px;border:1px solid #445;border-radius:6px;display:none;z-index:9;" +
    "user-select:none";
  const zapisz = (k, v) => {
    pam[k] = v;
    try { localStorage.setItem(klucz, JSON.stringify(pam)); } catch (e) { /* tryb prywatny – trudno */ }
    const q = new URLSearchParams(location.search); q.set(k, v); location.search = q.toString();
  };
  for (const p of pola) {
    const w = document.createElement("div"); w.style.margin = "4px 0";
    const b = (t, d) => {
      const x = document.createElement("button"); x.textContent = t;
      x.style.cssText = "width:28px;height:26px;margin:0 6px;font:16px Arial;cursor:pointer";
      x.onclick = (e) => { e.stopPropagation(); zapisz(p.klucz, Math.max(p.min, Math.min(p.max, wart[p.klucz] + d))); };
      return x;
    };
    const l = document.createElement("span"); l.textContent = p.nazwa + ":"; l.style.display = "inline-block";
    l.style.width = "130px";
    const v = document.createElement("b"); v.textContent = wart[p.klucz]; v.style.display = "inline-block";
    v.style.width = "30px"; v.style.textAlign = "center";
    w.append(l, b("−", -(p.krok || 1)), v, b("+", p.krok || 1));
    panel.append(w);
  }
  const pom = document.createElement("div"); pom.style.cssText = "color:#889;font-size:11px;margin-top:6px";
  pom.textContent = "U – pokaż/ukryj · dwuklik – pełny ekran"; panel.append(pom);
  panel.addEventListener("dblclick", e => e.stopPropagation());
  document.body.append(panel);
  let t;
  const pokaz = () => { panel.style.display = "block"; clearTimeout(t); t = setTimeout(() => panel.style.display = "none", 4000); };
  addEventListener("mousemove", pokaz);
  addEventListener("keydown", e => { if (e.key === "u" || e.key === "U") {
    if (panel.style.display === "none") pokaz(); else panel.style.display = "none"; } });
  return wart;
}
