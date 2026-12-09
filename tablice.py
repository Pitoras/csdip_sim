"""Tablice odjazdów/przyjazdów: lokalny serwer HTTP + dane w JSON.

Program serwuje strony z folderu web/ pod http://127.0.0.1:<port>/ :
  /klapki.html  – tablica klapkowa (Solari)
  /led.html     – tablica LED RGB z modułów 96×64 (styl CSDIP / Portal Pasażera)
  /lcd.html     – tablica LCD monochromatyczna (białe na niebieskim)
Dane: /api/tablica.json?typ=odjazdy|przyjazdy – z okna „Na żywo”, a gdy go nie ma – przykładowe.
Strony można otworzyć w dowolnej przeglądarce (także na innym komputerze w sieci, jeśli
w ustawieniach włączysz „tablice dostępne w sieci lokalnej”).
"""
import json
import re
import os
import random
import threading
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import slowa as S

import live as L

import engine as E

WEB = os.path.join(E.ZASOBY, "web")
LOGOTYPY = os.path.join(E.DANE, "logotypy")      # pliki użytkownika: <KOD PRZEWOŹNIKA>.png
ROZSZ_LOGO = (".png", ".webp", ".jpg", ".jpeg", ".gif")


def logotypy():
    """Kod przewoźnika (wielkie litery) -> nazwa pliku z katalogu dane/logotypy."""
    wyn = {}
    try:
        for f in sorted(os.listdir(LOGOTYPY)):
            kod, roz = os.path.splitext(f)
            if roz.lower() in ROZSZ_LOGO:
                wyn.setdefault(kod.upper(), f)
    except OSError:
        pass
    return wyn

UWAGI_ODW = "Odwołany/cancelled"


def _peron(p):
    """Perony w API bywają rzymskie (II) – na tablicach arabskie."""
    from slowa import z_rzymskich
    p = str(p or "").strip()
    r = z_rzymskich(p)
    return str(r) if r else p


def _przez(p: L.Postoj, wstecz=False):
    """Stacje pośrednie z postojem handlowym: dla odjazdów dalej po trasie, dla przyjazdów wcześniejsze."""
    if wstecz:
        tr = p.trasa[1:p.idx]
    else:
        koniec = p.skr_do or p.do
        tr = []
        for t in p.trasa[p.idx + 1:]:
            if t[1] == koniec:
                break
            tr.append(t)
    out = []
    for _, nazwa, typ in tr:
        t = (typ or "").lower()
        if "techn" in t or "bez zatrzym" in t or "przejazd" in t:
            continue
        out.append(nazwa)
    return out


def wiersze(tablica, cfg, typ="odjazdy", teraz=None, ile=24):
    teraz = teraz or datetime.now()
    wzorce = [w.strip() for w in str(cfg.get("wazne_stacje", "")).split(",")]
    out = []
    widoczne = {}
    for p in tablica.okno(teraz - timedelta(hours=4), teraz + timedelta(hours=12)):
        if p.techniczny or p.przejazd:
            continue
        if typ == "odjazdy":
            if p.odj is None or p.rola == "koncowa":
                continue
            plan = p.odj
            op = p.op_odj()          # z zapasem postoju, gdy API nie podało jeszcze opóźnienia odjazdu
            rzecz = plan + timedelta(minutes=op or 0)
            cel = p.skr_do or p.do
            przez = _przez(p)
            peron, tor = p.peron_o or p.peron_p, p.tor_o or p.tor_p
        else:
            if p.przyj is None or p.rola == "poczatkowa":
                continue
            plan = p.przyj
            op = p.op_p or 0
            rzecz = plan + timedelta(minutes=op or 0)
            cel = p.skr_od or p.ze
            przez = _przez(p, wstecz=True)
            peron, tor = p.peron_p or p.peron_o, p.tor_p or p.tor_o
        # znika w chwili rzeczywistego odjazdu / przyjazdu (tak samo jak z tablic peronowych),
        # odwołane – o planowej godzinie
        if (rzecz if not p.odwolany else plan) <= teraz:
            continue
        widoczne[p.klucz] = p
        # na tablicy – jak w zapowiedziach: w górę do pełnych 5 min (krok z ustawień)
        op = S.zaokraglij_opoznienie(int(op or 0), int(cfg.get("krok_opoznienia", 5) or 5))
        uwagi = []
        if p.odwolany:
            uwagi.append(UWAGI_ODW)
        elif op and op > 0:
            uwagi.append(f"Opóźniony/delayed {op} min")
        if p.skr_do and typ == "odjazdy":
            uwagi.append(f"Kursuje do/terminates at {p.skr_do}")
        if p.skr_od and typ == "przyjazdy":
            uwagi.append(f"Kursuje od/from {p.skr_od}")
        out.append((plan, p.klucz, {
            "id": "|".join(map(str, p.klucz)) + "|" + typ,
            "godz": plan.strftime("%H:%M"),
            "opozn": int(op or 0),
            "kat": p.kategoria, "numer": p.numer, "nazwa": p.nazwa, "przew": p.przewoznik,
            "cel": cel, "przez": przez,
            "przez_wazne": L.wybierz_przez(przez, 3, wzorce),
            "peron": _peron(peron), "tor": str(tor or ""),
            "odwolany": bool(p.odwolany), "uwagi": uwagi,
        }))
    out.sort(key=lambda x: x[0])
    out = out[:ile]
    # dziennik: kiedy pociąg wszedł na tablicę / z niej zszedł (pamięć wspólna dla wszystkich okien)
    pam = tablica.__dict__.setdefault("_dz_wiersze", {})
    teraz_kl = {k for _, k, _ in out}
    if typ in pam:
        for k in teraz_kl - pam[typ]:
            if k in widoczne:
                L.dziennik(f"TAB  {typ}: + {widoczne[k].opis_dz()}")
        for k in pam[typ] - teraz_kl:
            p = tablica.postoje.get(k)
            L.dziennik(f"TAB  {typ}: − {p.opis_dz() if p else k}")
    pam[typ] = teraz_kl
    return [r for _, _, r in out]


# ------------------------------------------------------------------ dane przykładowe

_DEMO = [
    ("TLK", "IC", "18170", "Mamry", "Olsztyn Główny", ["Kielce", "Radom Główny", "Warszawa Centralna", "Iława Główna"]),
    ("IC", "IC", "3820", "", "Szczecin Główny", ["Częstochowa", "Ostrów Wielkopolski", "Poznań Główny", "Krzyż"]),
    ("R", "KS", "40564", "", "Gliwice", ["Katowice", "Chorzów Batory", "Ruda Śląska", "Zabrze"]),
    ("EIC", "IC", "1300", "Ondraszek", "Bielsko-Biała Główna", ["Warszawa Zachodnia", "Kraków Płaszów", "Oświęcim"]),
    ("R", "PR", "87302", "", "Poznań Główny", ["Szczecin Dąbie", "Stargard", "Choszczno", "Krzyż", "Wronki"]),
    ("RP", "KM", "70113", "", "Krynica-Zdrój", ["Brzesko Okocim", "Bochnia", "Tarnów", "Nowy Sącz"]),
    ("EIP", "IC", "4500", "", "Gdynia Główna", ["Warszawa Centralna", "Iława Główna", "Gdańsk Główny"]),
    ("R", "KS", "40112", "", "Wisła Uzdrowisko", ["Katowice", "Tychy", "Pszczyna", "Goczałkowice-Zdrój", "Skoczów", "Ustroń"]),
    ("IC", "IC", "83192", "Przemyślanin", "Przemyśl Główny", ["Bochnia", "Brzesko Okocim", "Tarnów", "Dębica", "Rzeszów Główny"]),
    ("R", "PR", "33113", "", "Łódź Fabryczna", ["Koluszki", "Łódź Widzew"]),
    ("TLK", "IC", "35106", "", "Gdynia Główna", ["Giżycko", "Białystok", "Ełk", "Olsztyn Główny"]),
    ("R", "KS", "40780", "", "Lubliniec", ["Herby Stare", "Kalety"]),
    ("IC", "IC", "6120", "Kormoran", "Białystok", ["Koluszki", "Warszawa Wschodnia", "Łapy"]),
    ("R", "PR", "34303", "", "Katowice", ["Dulowa", "Krzeszowice", "Trzebinia", "Jaworzno Szczakowa"]),
]


def wiersze_demo(typ="odjazdy", teraz=None):
    teraz = teraz or datetime.now()
    rnd = random.Random(teraz.strftime("%Y%m%d%H"))
    t = teraz.replace(second=0, microsecond=0)
    out = []
    for i, (kat, przew, nr, nazwa, cel, przez) in enumerate(_DEMO):
        t = t + timedelta(minutes=rnd.choice([3, 5, 7, 9, 12, 14]))
        op = rnd.choice([0, 0, 0, 0, 5, 10, 25, 40, 90]) if i % 3 else 0
        odw = (i == 9)
        uwagi = [UWAGI_ODW] if odw else ([f"Opóźniony/delayed {op} min"] if op else [])
        if typ == "przyjazdy":
            przez = list(reversed(przez))
        out.append({"id": f"demo{i}|{typ}", "godz": t.strftime("%H:%M"), "opozn": 0 if odw else op,
                    "kat": kat, "numer": nr, "nazwa": nazwa, "przew": przew, "cel": cel, "przez": przez,
                    "przez_wazne": przez[:2], "peron": str(rnd.randint(1, 4)), "tor": str(rnd.randint(1, 8)),
                    "odwolany": odw, "uwagi": uwagi})
    return out


# ------------------------------------------------------------------ tablice peronowe (krawędziowe)

def _klucz_peronu(x):
    m = re.match(r"\d+", str(x))
    return (int(m.group()) if m else 9999, str(x))


def wszystkie_perony(tablica):
    """Wszystkie perony i tory stacji z całego wczytanego rozkładu (wszystkie dni, także przejazdy
    i pociągi techniczne z podanym torem) – nie tylko te, przy których zaraz coś stanie.
    Liczone raz na wczytany rozkład."""
    pam = tablica.__dict__.get("_perony")
    if pam and pam[0] == len(tablica.postoje):
        return {k: set(v) for k, v in pam[1].items()}
    perony = {}
    for p in tablica.postoje.values():
        for per, tor in ((p.peron_p, p.tor_p), (p.peron_o, p.tor_o)):
            per = _peron(per)
            if per:
                perony.setdefault(per, set()).add(str(tor or ""))
    tablica.__dict__["_perony"] = (len(tablica.postoje), perony)
    return {k: set(v) for k, v in perony.items()}


def peronowe(tablica, cfg, teraz=None):
    """Pociągi, które właśnie wjeżdżają albo stoją przy peronach, i lista peronów z torami.
    Oczekuje: najbliższy pociąg z wolnego toru – przyjeżdżający do peron_wczesniej_min (5) przed przyjazdem,
    zaczynający bieg do peron_wczesniej_pocz_min (30) przed odjazdem; nie wcześniej niż odjedzie poprzedni.
    Wjeżdża: od chwili zapowiedzi wjazdu (auto_wjazd_min przed rzeczywistym przyjazdem) do przyjazdu;
    stoi: od przyjazdu do rzeczywistego odjazdu. Stacja początkowa – od podstawienia
    (auto_poczatkowa_min przed odjazdem); kończący bieg – jeszcze 3 min po przyjeździe.

    Potwierdzenie: pociąg pojawia się (i znika przed końcem okna, np. gdy opóźnienie wzrosło) dopiero, gdy
    dwie ostatnie odpowiedzi API zgodnie to wskazują – Tablica.stabilny(). Etap „wjeżdża” / „stoi” tak samo.
    Po końcu okna (odjazd, 3 min po przyjeździe końcowym) znika od razu. Pamięć jest wspólna dla wszystkich
    tablic i automatu zapowiedzi tej stacji (trzymana przy obiekcie rozkładu)."""
    teraz = teraz or datetime.now()
    wj = timedelta(minutes=int(cfg.get("auto_wjazd_min", 3) or 3))
    pocz = timedelta(minutes=int(cfg.get("auto_poczatkowa_min", 10) or 10))
    wzorce = [w.strip() for w in str(cfg.get("wazne_stacje", "")).split(",")]
    krok = int(cfg.get("krok_opoznienia", 5) or 5)
    wczesniej = timedelta(minutes=int(cfg.get("peron_wczesniej_min", 5) or 0))
    wczesniej_pocz = timedelta(minutes=int(cfg.get("peron_wczesniej_pocz_min", 30) or 0))
    out, nastepne = [], {}
    perony = wszystkie_perony(tablica)

    def okno(q, koncowa):
        """(od, do, przyjazd, chwila odniesienia) okna pociągu przy peronie albo None."""
        rp_, ro_ = q.rzecz_przyj(), q.rzecz_odj()
        if q.rola == "poczatkowa":                # odniesienie: odjazd (wcześniejsze wystawienie od odjazdu)
            return (ro_ - pocz, ro_, ro_, ro_) if ro_ else None
        if koncowa:
            return (rp_ - wj, rp_ + timedelta(minutes=3), rp_, rp_) if rp_ else None
        return (rp_ - wj, ro_, rp_, rp_) if rp_ and ro_ else None

    kandydaci = []
    for p in tablica.okno(teraz - timedelta(hours=6), teraz + timedelta(hours=6)):
        if p.techniczny or p.przejazd:
            continue
        koncowa = p.rola == "koncowa"
        per = _peron((p.peron_p if koncowa else p.peron_o) or p.peron_p or p.peron_o)
        tor = str((p.tor_p if koncowa else p.tor_o) or p.tor_p or p.tor_o or "")
        if p.odwolany:
            continue
        ro = p.rzecz_odj()
        # kilka najbliższych odjazdów z toru (wyświetlacze krawędziowe kat. B i B-, Ipi-6 § 10 ust. 10)
        if not koncowa and ro and teraz - timedelta(minutes=1) <= ro <= teraz + timedelta(hours=3):
            opn = S.zaokraglij_opoznienie(int(p.op_odj() or 0), krok)
            nastepne.setdefault(f"{per}|{tor}", []).append((ro, {
                "godz": p.odj.strftime("%H:%M") if p.odj else "", "opozn": opn, "kat": p.kategoria,
                "numer": p.numer, "nazwa": p.nazwa, "przew": p.przewoznik, "cel": p.skr_do or p.do,
                "przez": _przez(p), "tor": tor, "peron": per}))
        ok = okno(p, koncowa)
        if not ok:
            continue
        pp = p.poprzedni()
        kandydaci.append((p, per, tor, koncowa, ok, okno(pp, koncowa) if pp else None))

    # wcześniejsze wystawienie: najbliższy pociąg z toru pojawia się już wtedy, gdy tor jest wolny (poprzedni
    # odjechał): przyjeżdżający najwyżej „peron_wczesniej_min” przed przyjazdem, zaczynający bieg najwyżej
    # „peron_wczesniej_pocz_min” przed odjazdem. Nie dotyczy pociągów, które kolidują z poprzednim na torze.
    poczatek = {}
    if wczesniej or wczesniej_pocz:
        tory_kand = {}
        for k in kandydaci:
            tory_kand.setdefault((k[1], k[2]), []).append(k)
        for lst in tory_kand.values():
            lst.sort(key=lambda k: k[4][0])
            koniec_poprz = None
            for p, _, _, _, ok, okp in lst:
                for nazwa, o in (("t", ok), ("p", okp)):
                    if o:
                        start = o[3] - (wczesniej_pocz if p.rola == "poczatkowa" else wczesniej)
                        if koniec_poprz is not None:
                            start = max(start, koniec_poprz)
                        poczatek[(p.klucz, nazwa)] = min(o[0], start)
                koniec_poprz = ok[1] if koniec_poprz is None else max(koniec_poprz, ok[1])

    for p, per, tor, koncowa, ok, okp in kandydaci:
        od, do_, rp, _ = ok
        od = poczatek.get((p.klucz, "t"), od)
        od_p = poczatek.get((p.klucz, "p"), okp[0]) if okp else None
        etap = "stoi"
        kl = ("peron",) + tuple(p.klucz)
        opis = f"peron {p.opis_dz()}"
        if teraz >= do_:                         # odjechał / minął czas po przyjeździe końcowym – od razu
            tablica.wymus(kl, False, opis)
            continue
        if not tablica.stabilny(kl, od <= teraz, (od_p <= teraz) if okp else None, opis,
                                bez_api=p.odp_api < 2):
            continue
        if p.rola != "poczatkowa":
            etap = "stoi" if tablica.stabilny(kl + ("stoi",), teraz >= rp, (teraz >= okp[2]) if okp else None,
                                              "etap stoi " + opis, bez_api=p.odp_api < 2) else \
                ("wjeżdża" if teraz >= ok[0] else "oczekuje")
        elif teraz < ok[0]:
            etap = "oczekuje"                    # przed podstawieniem
        plan = p.przyj if koncowa else p.odj
        op = S.zaokraglij_opoznienie(int((p.op_p if koncowa else p.op_odj()) or 0), krok)
        przez = _przez(p, wstecz=True) if koncowa else _przez(p)
        uwagi = [f"Opóźniony/delayed {op} min"] if op > 0 else []
        out.append({
            "id": "|".join(map(str, p.klucz)) + "|peron",
            "godz": plan.strftime("%H:%M") if plan else "", "opozn": op,
            "kat": p.kategoria, "numer": p.numer, "nazwa": p.nazwa, "przew": p.przewoznik,
            "cel": (p.skr_od or p.ze) if koncowa else (p.skr_do or p.do), "przez": przez,
            "przez_wazne": L.wybierz_przez(przez, 3, wzorce),
            "peron": per, "tor": tor, "odwolany": False, "uwagi": uwagi,
            "etap": etap, "koncowa": koncowa,
        })
    return {"perony": [{"peron": k, "tory": sorted((t for t in v if t), key=_klucz_peronu)}
                       for k, v in sorted(perony.items(), key=lambda x: _klucz_peronu(x[0]))],
            "pociagi": out,
            "nastepne": {k: [r for _, r in sorted(v, key=lambda x: x[0])[:3]] for k, v in nastepne.items()}}


def peronowe_demo(teraz=None):
    teraz = teraz or datetime.now()
    w = wiersze_demo("odjazdy", teraz)
    perony = {"1": ["1", "2"], "2": ["3", "4"], "3": ["5", "6"], "4": ["7", "8"]}
    pociagi = []
    for i, (per, tory) in enumerate(perony.items()):
        for j, tor in enumerate(tory):
            if (i + j) % 3 == 2:                # część torów pusta
                continue
            r = dict(w[(i * 2 + j) % len(w)], peron=per, tor=tor, odwolany=False,
                     etap="wjeżdża" if (i + j) % 2 else "stoi", koncowa=(i == 3 and j == 0))
            if r["koncowa"]:
                r["cel"], r["przez_wazne"] = "Kraków Główny", ["Tarnów", "Bochnia"]
            r["uwagi"] = [u for u in r["uwagi"] if not u.startswith("Odwołany")]
            pociagi.append(r)
    nastepne = {}
    for i, (per, tory) in enumerate(perony.items()):
        for j, tor in enumerate(tory):
            nastepne[f"{per}|{tor}"] = [dict(w[(i * 2 + j + k * 3) % len(w)], peron=per, tor=tor) for k in range(3)]
    return {"perony": [{"peron": k, "tory": v} for k, v in perony.items()], "pociagi": pociagi,
            "nastepne": nastepne}


# ------------------------------------------------------------------ serwer

class SerwerTablic:
    def __init__(self, dostawca, port=8513, siec=False, log=print):
        """dostawca(typ) -> dict z danymi tablicy."""
        self.dostawca, self.port, self.siec, self.log = dostawca, port, siec, log
        self.httpd = None

    def adres(self, strona=""):
        return f"http://127.0.0.1:{self.port}/{strona}"

    def start(self):
        if self.httpd:
            return True
        dostawca = self.dostawca

        class H(SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=WEB, **k)

            def log_message(self, *a):
                pass

            def end_headers(self):
                self.send_header("Cache-Control", "no-store")
                super().end_headers()

            def do_GET(self):
                u = urlparse(self.path)
                if u.path == "/api/tablica.json":
                    typ = (parse_qs(u.query).get("typ") or ["odjazdy"])[0]
                    try:
                        dane = dostawca("przyjazdy" if typ == "przyjazdy" else "odjazdy")
                        b = json.dumps(dane, ensure_ascii=False).encode("utf-8")
                        self.send_response(200)
                    except Exception as e:
                        b = json.dumps({"blad": str(e)}, ensure_ascii=False).encode("utf-8")
                        self.send_response(500)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if u.path == "/api/logotypy.json":
                    b = json.dumps(logotypy()).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if u.path.startswith("/logotypy/"):
                    nazwa = os.path.basename(u.path)
                    p = os.path.join(LOGOTYPY, nazwa)
                    if nazwa in logotypy().values() and os.path.isfile(p):
                        with open(p, "rb") as f:
                            b = f.read()
                        self.send_response(200)
                        self.send_header("Content-Type", self.guess_type(p))
                        self.send_header("Content-Length", str(len(b)))
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        self.wfile.write(b)
                    else:
                        self.send_error(404)
                    return
                if u.path in ("/", ""):
                    self.path = "/index.html"
                return super().do_GET()

        for port in range(self.port, self.port + 20):
            try:
                self.httpd = ThreadingHTTPServer(("0.0.0.0" if self.siec else "127.0.0.1", port), H)
                self.port = port
                break
            except OSError:
                continue
        if not self.httpd:
            self.log("Nie udało się uruchomić serwera tablic (zajęte porty)")
            return False
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.log(f"Serwer tablic: {self.adres()}")
        return True

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd = None
