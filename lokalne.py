"""Własny rozkład jazdy (dane lokalne, bez API): wpisane ręcznie odjazdy/przyjazdy stacji.

Z wpisów powstaje zwykły obiekt live.Tablica z postojami, więc tablice odjazdów/przyjazdów, krawędziowe,
szachownica i automat zapowiedzi działają na nim tak samo jak na danych z API PKP PLK.

Plik (JSON):
{"stacja": "Poznań Garbary", "cykl": true,
 "pociagi": [{"przyj": "16:19", "odj": "16:20", "kat": "Os", "numer": "77588", "nazwa": "PKM2",
              "przew": "KW", "ze": "Opalenica", "do": "Koło", "przez": ["Poznań Wschód", "Swarzędz"],
              "peron": "2", "tor": "2", "opozn": 0, "odwolany": false}, …]}

Rola na stacji: brak godziny przyjazdu – pociąg zaczyna bieg, brak odjazdu – kończy bieg.
„przez” to stacje za naszą (dla kończącego bieg – przed naszą). Cykl dobowy: rozkład powtarza się
codziennie (wczoraj, dziś, jutro – tablice same przechodzą przez północ); bez cyklu – tylko dziś.
"""
import json
import os
from datetime import date, datetime, time as dtime, timedelta

import engine as E
import live as L

PLIK = os.path.join(E.DANE, "rozklad_lokalny.json")
POLA = ("przyj", "odj", "kat", "numer", "nazwa", "przew", "ze", "do", "przez", "peron", "tor", "opozn", "odwolany")


def pusty():
    return {"stacja": "", "cykl": True, "pociagi": []}


def popraw(d):
    """Uzupełnia brakujące pola (pliki z ręki, starsze wersje)."""
    d = dict(pusty(), **(d or {}))
    out = []
    for r in d.get("pociagi") or []:
        r = dict(r or {})
        r.setdefault("przez", [])
        if isinstance(r["przez"], str):
            r["przez"] = [s.strip() for s in r["przez"].split(",") if s.strip()]
        for k in POLA:
            r.setdefault(k, 0 if k == "opozn" else (False if k == "odwolany" else ""))
        try:
            r["opozn"] = int(r.get("opozn") or 0)
        except (TypeError, ValueError):
            r["opozn"] = 0
        out.append(r)
    d["pociagi"] = out
    return d


def wczytaj(sciezka=PLIK):
    try:
        with open(sciezka, encoding="utf-8") as f:
            return popraw(json.load(f))
    except (OSError, ValueError):
        return pusty()


def zapisz(dane, sciezka=PLIK):
    os.makedirs(os.path.dirname(os.path.abspath(sciezka)), exist_ok=True)
    tmp = sciezka + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(popraw(dane), f, ensure_ascii=False, indent=1)
    os.replace(tmp, sciezka)


def _hm(s):
    s = str(s or "").strip().replace(".", ":")
    if not s:
        return None
    try:
        h, m = s.split(":")[:2]
        return dtime(int(h) % 24, int(m))
    except (ValueError, IndexError):
        return None


def klucz_wiersza(i, r):
    return f"{i}|{r.get('kat', '')}|{r.get('numer', '')}"


def zbuduj(dane, dzien: date = None, log=lambda *a: None) -> L.Tablica:
    """Tablica (jak z API) z własnego rozkładu."""
    dane = popraw(dane)
    t = L.Tablica(None, 0, log=log)
    stacja = dane["stacja"].strip() or "Stacja"
    dzien = dzien or date.today()
    dni = (-1, 0, 1) if dane.get("cykl", True) else (0,)
    for i, r in enumerate(dane["pociagi"]):
        tp, to = _hm(r["przyj"]), _hm(r["odj"])
        if not tp and not to:
            continue
        przez = [s for s in r["przez"] if s]
        if not tp:                                   # zaczyna bieg u nas
            trasa = [stacja] + przez + [r["do"] or stacja]
            idx = 0
        elif not to:                                 # kończy bieg u nas
            trasa = [r["ze"] or stacja] + przez + [stacja]
            idx = len(trasa) - 1
        else:
            trasa = [r["ze"] or "—", stacja] + przez + [r["do"] or "—"]
            idx = 1
        for dd in dni:
            d = dzien + timedelta(days=dd)
            przyj = datetime.combine(d, tp) if tp else None
            odj = datetime.combine(d, to) if to else None
            if przyj and odj and odj < przyj:        # odjazd po północy
                odj += timedelta(days=1)
            op = int(r.get("opozn") or 0)
            p = L.Postoj(klucz=(f"lok{i}", r.get("numer") or str(i), d.isoformat()),
                         kategoria=r["kat"], przewoznik=r["przew"], numer=str(r["numer"]), nazwa=r["nazwa"],
                         trasa=[(n, s, "") for n, s in enumerate(trasa)], idx=idx, przyj=przyj, odj=odj,
                         peron_p=str(r["peron"]), tor_p=str(r["tor"]), peron_o=str(r["peron"]),
                         tor_o=str(r["tor"]), op_p=op if op > 0 and tp else None,
                         op_o=op if op > 0 and not tp else None, odwolany=bool(r.get("odwolany")))
            t.postoje[p.klucz] = p
    t.nazwa_stacji = stacja
    return t


def przyklad():
    """Mały przykładowy rozkład na start (żeby było co pokazać)."""
    return popraw({"stacja": "Stacja Przykładowa", "cykl": True, "pociagi": [
        {"przyj": "", "odj": "06:12", "kat": "Os", "numer": "77501", "przew": "KW", "do": "Poznań Główny",
         "przez": ["Swarzędz", "Poznań Wschód"], "peron": "1", "tor": "1"},
        {"przyj": "07:40", "odj": "07:42", "kat": "IC", "numer": "18170", "nazwa": "Mamry", "przew": "IC",
         "ze": "Olsztyn Główny", "do": "Kraków Główny", "przez": ["Warszawa Centralna", "Kielce"],
         "peron": "2", "tor": "3"},
        {"przyj": "08:15", "odj": "", "kat": "R", "numer": "56123", "przew": "PR", "ze": "Leszno",
         "przez": ["Kościan", "Czempiń"], "peron": "1", "tor": "2"},
    ]})
