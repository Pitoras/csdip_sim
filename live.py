"""Dane na żywo: Otwarte Dane Kolejowe PKP PLK (https://pdp-api.plk-sa.pl) -> tablica stacji -> plan zapowiedzi.

Uwaga: API podaje peron i tor tylko z rozkładu (planowe). Zmian peronu w dniu kursowania nie ma –
zmianę toru zapowiadasz ręcznie z formularza.
"""
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta

import threading

import requests

import engine as E

BASE = "https://pdp-api.plk-sa.pl"
ROZKLAD = os.path.join(E.DANE, "rozklad")


class BladAPI(Exception):
    pass


def _nazwa(v):
    """Słowniki w API bywają {id: "nazwa"} albo {id: {"name": ...}}."""
    if isinstance(v, dict):
        return v.get("name") or v.get("nm") or v.get("description") or v.get("ds") or ""
    return v or ""


class Klient:
    def __init__(self, klucz: str, log=print):
        self.klucz = (klucz or "").strip()
        self.log = log
        self.s = requests.Session()
        self.limit_h = self.limit_d = None
        self.licznik = 0
        self.ostatnie = {}            # ścieżka -> ostatnia surowa odpowiedź (do „Zapisz odpowiedź API…”)

    def get(self, sciezka, **params):
        if not self.klucz:
            raise BladAPI("Brak klucza API – wpisz go w Ustawieniach (darmowy: https://pdp-api.plk-sa.pl)")
        params = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in params.items() if v is not None}
        try:
            r = self.s.get(BASE + sciezka, params=params, timeout=60,
                           headers={"X-API-Key": self.klucz, "Accept": "application/json"})
        except requests.RequestException as e:
            raise BladAPI(f"Brak połączenia z API PLK: {e}") from None
        self.licznik += 1
        self.limit_h = r.headers.get("X-RateLimit-Hourly-Remaining", self.limit_h)
        self.limit_d = r.headers.get("X-RateLimit-Daily-Remaining", self.limit_d)
        if r.status_code != 200:
            try:
                j = r.json()
                msg = j.get("message") or j.get("detail") or j.get("title") or r.text[:200]
                kod = j.get("errorCode", "")
            except Exception:
                msg, kod = r.text[:200], ""
            if r.status_code == 429:
                msg = "przekroczony limit zapytań (pakiet Basic: 100/h, 1000/dobę). " + msg
            raise BladAPI(f"HTTP {r.status_code} {kod}: {msg}".strip())
        j = r.json()
        self.ostatnie[sciezka] = j
        return j

    # --- słowniki
    def stacje(self):
        j = self.get("/api/v1/dictionaries/stations", pageSize=10000)
        return [{"id": int(s["id"]), "nazwa": s["name"]} for s in j.get("stations", [])]

    def kategorie(self):
        j = self.get("/api/v1/dictionaries/commercial-categories")
        return j.get("commercialCategories", [])

    def przewoznicy(self):
        j = self.get("/api/v1/dictionaries/carriers")
        return j.get("carriers", [])

    # --- dane
    def rozklad(self, stacja_id, d_od: date, d_do: date):
        return self.get("/api/v1/schedules", stations=str(stacja_id), dateFrom=d_od.isoformat(),
                        dateTo=d_do.isoformat(), fullRoute=True, dictionaries=True)

    def rozklad_kraju(self, d: date, log=lambda *a: None):
        """Rozkład wszystkich pociągów pasażerskich w kraju na dzień d (bez filtra stacji), strona po stronie."""
        trasy, slowniki, strona = [], {}, 1
        while True:
            j = self.get("/api/v1/schedules", dateFrom=d.isoformat(), dateTo=d.isoformat(), fullRoute=True,
                         dictionaries=True, page=strona, pageSize=5000)
            nowe = j.get("routes", [])
            trasy += nowe
            for k, v in (j.get("dictionaries") or {}).items():
                if isinstance(v, dict):
                    slowniki.setdefault(k, {}).update(v)
            pg = j.get("pagination") or {}
            log(f"Rozkład krajowy: strona {strona}, {len(trasy)} pociągów")
            if not nowe or not pg.get("hasNextPage") or strona >= 40:
                break
            strona += 1
        return {"routes": trasy, "dictionaries": slowniki, "period": {"from": d.isoformat(), "to": d.isoformat()}}

    def realizacja(self, stacja_id):
        pociagi, stacje, strona = [], {}, 1
        while True:
            j = self.get("/api/v1/operations", stations=str(stacja_id), fullRoutes=True, withPlanned=True,
                         page=strona, pageSize=5000)
            pociagi += j.get("trains", [])
            stacje.update(j.get("stations") or {})
            pg = j.get("pagination") or {}
            if not pg.get("hasNextPage") or strona >= 10:
                break
            strona += 1
        return {"trains": pociagi, "stations": stacje}


# ------------------------------------------------------------------ katalog stacji

class Katalog:
    def __init__(self):
        self.p = os.path.join(E.DANE, "stacje.json")
        self.stacje = []
        try:
            with open(self.p, encoding="utf-8") as f:
                self.stacje = json.load(f)
        except Exception:
            pass
        self.po_id = {s["id"]: s["nazwa"] for s in self.stacje}

    def zapisz(self, stacje):
        self.stacje = sorted(stacje, key=lambda s: s["nazwa"])
        self.po_id = {s["id"]: s["nazwa"] for s in self.stacje}
        os.makedirs(E.DANE, exist_ok=True)
        with open(self.p, "w", encoding="utf-8") as f:
            json.dump(self.stacje, f, ensure_ascii=False)

    def szukaj(self, fraza, n=40):
        f = _klucz(fraza)
        if not f:
            return self.stacje[:n]
        start = [s for s in self.stacje if _klucz(s["nazwa"]).startswith(f)]
        reszta = [s for s in self.stacje if f in _klucz(s["nazwa"]) and s not in start]
        if str(fraza).strip().isdigit():
            reszta = [s for s in self.stacje if str(s["id"]) == fraza.strip()] + reszta
        return (start + reszta)[:n]


def _klucz(s):
    t = str(s or "").lower()
    for a, b in zip("ąćęłńóśźż", "acelnoszz"):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------ tablica

@dataclass
class Postoj:
    klucz: tuple
    kategoria: str = ""
    kategoria_nazwa: str = ""
    przewoznik: str = ""
    numer: str = ""
    nazwa: str = ""
    trasa: list = field(default_factory=list)      # [(id, nazwa, typ_postoju)]
    idx: int = 0
    przyj: datetime = None
    odj: datetime = None
    peron_p: str = ""
    tor_p: str = ""
    peron_o: str = ""
    tor_o: str = ""
    typ_postoju: str = ""
    op_p: int = None            # opóźnienie przyjazdu [min]
    op_o: int = None            # opóźnienie odjazdu
    op_p_pop: int = None        # opóźnienia z POPRZEDNIEJ odpowiedzi realizacji (potwierdzanie stanów)
    op_o_pop: int = None
    odp_api: int = 0            # ile odpowiedzi realizacji dotyczyło tego pociągu (0, 1, 2+)
    status: str = ""            # S/P/C/X/Q
    odwolany: bool = False
    skr_od: str = ""
    skr_do: str = ""
    potwierdzony: bool = False

    @property
    def ze(self):
        return self.trasa[0][1] if self.trasa else ""

    @property
    def do(self):
        return self.trasa[-1][1] if self.trasa else ""

    @property
    def rola(self):
        if self.skr_do and self.skr_do == self.tutaj:
            return "koncowa"
        if self.przyj is None or self.idx == 0:
            return "poczatkowa"
        if self.odj is None or self.idx == len(self.trasa) - 1:
            return "koncowa"
        return "posrednia"

    @property
    def tutaj(self):
        return self.trasa[self.idx][1] if self.trasa else ""

    @property
    def przejazd(self):
        t = self.typ_postoju.lower()
        return "bez zatrzym" in t or "przejazd" in t

    @property
    def tylko_wysiadanie(self):
        return "wysiad" in self.typ_postoju.lower()

    @property
    def tylko_wsiadanie(self):
        return "wsiad" in self.typ_postoju.lower()

    @property
    def czas_postoju(self):
        """Postój w minutach (wg rozkładu); dla stacji początkowej None."""
        if self.przyj and self.odj:
            return (self.odj - self.przyj).total_seconds() / 60
        return None

    def opozniony(self, prog=5):
        """Ipi-9 §3 ust. 16: opóźnienie „powyżej 5 minut”."""
        return self.opoznienie > prog

    @property
    def techniczny(self):
        t = self.typ_postoju.lower()
        return "techn" in t or "służb" in t or "sluzb" in t

    @property
    def czas_ref(self):
        return self.odj if self.rola == "poczatkowa" else (self.przyj or self.odj)

    def rzecz_przyj(self):
        return self.przyj + timedelta(minutes=self.op_p or 0) if self.przyj else None

    def rzecz_odj(self):
        if not self.odj:
            return None
        return self.odj + timedelta(minutes=self.op_odj())

    @property
    def opoznienie(self):
        if self.rola == "poczatkowa":
            return self.op_o or 0
        return self.op_p or 0

    def op_odj(self):
        """Opóźnienie odjazdu. Gdy API jeszcze go nie podało, szacujemy z opóźnienia przyjazdu,
        z uwzględnieniem zapasu na długim postoju: pociąg stoi co najmniej 2 min (albo tyle, ile planowo,
        gdy krócej), resztę postoju może „odrobić”."""
        if self.op_o is not None:
            return self.op_o or 0
        op_p = self.op_p or 0
        if op_p <= 0 or not self.przyj or not self.odj:
            return max(0, op_p)
        plan = (self.odj - self.przyj).total_seconds() / 60
        min_postoj = min(plan, 2)
        return max(0, int(round(op_p - (plan - min_postoj))))

    def przyjechal(self, teraz):
        """Pociąg jest już na stacji (minął rzeczywisty przyjazd) – nie zapowiadamy już jego przyjazdu."""
        rp = self.rzecz_przyj()
        return self.rola != "poczatkowa" and rp is not None and rp <= teraz

    def poprzedni(self):
        """Ten sam pociąg z opóźnieniami z poprzedniej odpowiedzi API – albo None, gdy jeszcze jej nie było
        (pociąg bez danych realizacji: None też, wtedy liczy się tylko bieżący stan)."""
        if self.odp_api < 2:
            return None
        from dataclasses import replace
        return replace(self, op_p=self.op_p_pop, op_o=self.op_o_pop)

    def opis_dz(self):
        """Krótki opis pociągu do dziennika: numer, relacja, plan i czasy rzeczywiste na naszej stacji."""
        return (f"{self.etykieta()} {self.ze}→{self.do} | plan {_hm(self.przyj)}/{_hm(self.odj)} "
                f"rzecz {_hm(self.rzecz_przyj())}/{_hm(self.rzecz_odj())} | op {self.op_p}/{self.op_o} "
                f"| peron {self.peron_p or self.peron_o or '-'} tor {self.tor_p or self.tor_o or '-'}")

    def etykieta(self):
        k = self.kategoria or "?"
        nr = self.numer or ""
        return f"{k} {nr}" + (f" „{self.nazwa}”" if self.nazwa else "")


def _czas(d: date, dzien, hhmmss):
    if not hhmmss:
        return None
    h, m, *s = (int(x) for x in str(hhmmss).split(":"))
    return datetime(d.year, d.month, d.day, h % 24, m) + timedelta(days=int(dzien or 0) + h // 24)


def _dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s)[:19])
    except ValueError:
        return None


# --- dziennik diagnostyczny: dane/dziennik/RRRR-MM-DD.txt (opóźnienia z API, tablice, zapowiedzi)
DZIENNIK = os.path.join(E.DANE, "dziennik")
_dz_lock = threading.Lock()
DZIENNIK_CFG = None          # konfiguracja (ustawia App) – klucz "dziennik"


def dziennik(tekst):
    if DZIENNIK_CFG is not None and not DZIENNIK_CFG.get("dziennik", True):
        return
    teraz = datetime.now()
    try:
        with _dz_lock:
            plik = os.path.join(DZIENNIK, f"{teraz:%Y-%m-%d}.txt")
            if not os.path.exists(plik):          # nowy dzień – sprzątamy dzienniki starsze niż 14 dni
                os.makedirs(DZIENNIK, exist_ok=True)
                granica = (teraz - timedelta(days=14)).strftime("%Y-%m-%d")
                for n in os.listdir(DZIENNIK):
                    if n.endswith(".txt") and n[:10] < granica:
                        try:
                            os.remove(os.path.join(DZIENNIK, n))
                        except OSError:
                            pass
            with open(plik, "a", encoding="utf-8") as f:
                f.write(f"{teraz:%H:%M:%S}  {tekst}\n")
    except OSError:
        pass


def _hm(t):
    return t.strftime("%H:%M") if t else "--:--"


class Tablica:
    def __init__(self, klient: Klient, stacja_id: int, log=print):
        self.k = klient
        self.sid = int(stacja_id)
        self.log = log
        self.postoje: dict = {}
        self.nazwy: dict = {}
        self.typy_postoju: dict = {}
        self.kat_nazwy: dict = {}
        self.dzien_rozkladu = None
        self.ostatnie_ops = None
        self.wersja = 0

    # --- rozkład (raz na dobę, z cache na dysku)
    def _plik_rozkladu(self, d):
        return os.path.join(ROZKLAD, f"{self.sid}_{d.isoformat()}.json")

    def wczytaj_rozklad(self, wymus=False):
        dzis = date.today()
        p = self._plik_rozkladu(dzis)
        j = None
        if not wymus and os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    j = json.load(f)
                self.log("Rozkład z pamięci (bez zapytania do API)")
            except Exception:
                j = None
        if j is None:
            j = self.k.rozklad(self.sid, dzis - timedelta(days=1), dzis + timedelta(days=1))
            os.makedirs(ROZKLAD, exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(j, f, ensure_ascii=False)
            for stary in os.listdir(ROZKLAD):           # sprzątamy stare dni
                if stary.startswith(f"{self.sid}_") and stary != os.path.basename(p):
                    try:
                        os.remove(os.path.join(ROZKLAD, stary))
                    except OSError:
                        pass
        self.przetworz_rozklad(j)
        self.dzien_rozkladu = dzis

    def przetworz_rozklad(self, j):
        dc = j.get("dictionaries") or {}
        self.nazwy = {int(k): _nazwa(v) for k, v in (dc.get("stations") or {}).items() if str(k).isdigit()}
        self.typy_postoju = {str(k): _nazwa(v) for k, v in (dc.get("stopTypes") or {}).items()}
        self.kat_nazwy = {str(k): _nazwa(v) for k, v in (dc.get("commercialCategories") or {}).items()}
        per = j.get("period") or {}
        try:
            d_od, d_do = date.fromisoformat(per["from"]), date.fromisoformat(per["to"])
        except Exception:
            d_od, d_do = date.today() - timedelta(days=1), date.today() + timedelta(days=1)
        nowe = {}
        for r in j.get("routes", []):
            st = sorted(r.get("stations", []), key=lambda s: s.get("orderNumber", 0))
            idxs = [i for i, s in enumerate(st) if int(s.get("stationId", -1)) == self.sid]
            if not idxs:
                continue
            i = idxs[0]
            s = st[i]
            trasa = [(int(x["stationId"]), self.nazwy.get(int(x["stationId"]), str(x["stationId"])),
                      self.typy_postoju.get(str(x.get("stopTypeId")), x.get("stopTypeName") or ""))
                     for x in st]
            for ds in r.get("operatingDates", []):
                try:
                    d = date.fromisoformat(ds[:10])
                except ValueError:
                    continue
                if not d_od <= d <= d_do:
                    continue
                kl = (r.get("scheduleId"), r.get("orderId"), d.isoformat())
                kat = s.get("departureCommercialCategory") or s.get("arrivalCommercialCategory") \
                    or r.get("commercialCategorySymbol") or ""
                p = Postoj(
                    klucz=kl, kategoria=kat, kategoria_nazwa=self.kat_nazwy.get(kat, ""),
                    przewoznik=r.get("carrierCode") or "",
                    numer=s.get("departureTrainNumber") or s.get("arrivalTrainNumber") or r.get("nationalNumber") or "",
                    nazwa=(r.get("name") or "").strip(), trasa=trasa, idx=i,
                    przyj=_czas(d, s.get("arrivalDay"), s.get("arrivalTime")) if i > 0 else None,
                    odj=_czas(d, s.get("departureDay"), s.get("departureTime")) if i < len(st) - 1 else None,
                    peron_p=s.get("arrivalPlatform") or "", tor_p=s.get("arrivalTrack") or "",
                    peron_o=s.get("departurePlatform") or "", tor_o=s.get("departureTrack") or "",
                    typ_postoju=trasa[i][2],
                )
                stary = self.postoje.get(kl)
                if stary:                              # zachowujemy dane z realizacji
                    for a in ("op_p", "op_o", "status", "odwolany", "skr_od", "skr_do", "potwierdzony"):
                        setattr(p, a, getattr(stary, a))
                nowe[kl] = p
        self.postoje = nowe
        self.wersja += 1
        self.log(f"Rozkład: {len(nowe)} postojów na stacji {self.nazwy.get(self.sid, self.sid)} "
                 f"({d_od:%d.%m}–{d_do:%d.%m})")

    # --- realizacja (co kilka minut)
    def wczytaj_realizacje(self):
        j = self.k.realizacja(self.sid)
        self.przetworz_realizacje(j)
        self.ostatnie_ops = datetime.now()

    def przetworz_realizacje(self, j):
        nazwy = {int(k): _nazwa(v) for k, v in (j.get("stations") or {}).items() if str(k).isdigit()}
        nazwy.update(self.nazwy)
        n = 0
        for t in j.get("trains", []):
            kl = (t.get("scheduleId"), t.get("orderId"), str(t.get("operatingDate", ""))[:10])
            p = self.postoje.get(kl)
            if not p:
                continue
            n += 1
            stare = (p.op_p, p.op_o, p.status)
            p.op_p_pop, p.op_o_pop = p.op_p, p.op_o
            p.odp_api += 1
            p.status = t.get("trainStatus") or ""
            st = sorted(t.get("stations", []), key=lambda s: (s.get("plannedSequenceNumber") or 0))
            moje = [s for s in st if int(s.get("stationId", -1)) == self.sid]
            if not moje:
                continue
            m = moje[0]
            # brak liczby w kolejnej odpowiedzi API nie kasuje znanego już opóźnienia (inaczej pociąg
            # „cofałby się” do planu, a tablice i zapowiedzi skakały)
            if m.get("arrivalDelayMinutes") is not None or p.op_p is None:
                p.op_p = m.get("arrivalDelayMinutes")
            if m.get("departureDelayMinutes") is not None or p.op_o is None:
                p.op_o = m.get("departureDelayMinutes")
            p.potwierdzony = bool(m.get("isConfirmed"))
            p.odwolany = p.status == "X" or bool(m.get("isCancelled"))
            p.skr_od = p.skr_do = ""
            if p.status == "Q" and not p.odwolany and len(st) > 1:
                i = st.index(m)
                dalej = st[i + 1:]
                wczesniej = st[:i]
                if dalej and dalej[-1].get("isCancelled"):
                    ok = [s for s in dalej if not s.get("isCancelled")]
                    kon = ok[-1] if ok else m
                    p.skr_do = nazwy.get(int(kon["stationId"]), str(kon["stationId"]))
                if wczesniej and wczesniej[0].get("isCancelled"):
                    ok = [s for s in wczesniej if not s.get("isCancelled")]
                    pocz = ok[0] if ok else m
                    p.skr_od = nazwy.get(int(pocz["stationId"]), str(pocz["stationId"]))
            nowe = (p.op_p, p.op_o, p.status)
            if nowe != stare:
                dziennik(f"API  {p.etykieta()}: op przyj {stare[0]}→{p.op_p}, odj {stare[1]}→{p.op_o}, "
                         f"status {stare[2] or '-'}→{p.status or '-'} | API: arr={m.get('arrivalDelayMinutes')} "
                         f"dep={m.get('departureDelayMinutes')} potw={m.get('isConfirmed')} "
                         f"| rzecz {_hm(p.rzecz_przyj())}/{_hm(p.rzecz_odj())}")
        self.wersja += 1
        dziennik(f"API  odpowiedź #{self.wersja}: realizacja dla {n} pociągów")
        self.log(f"Realizacja: dane dla {n} pociągów")

    def stabilny(self, klucz, teraz_war, pop_war, opis=None, bez_api=False):
        """Stan potwierdzony dwiema kolejnymi odpowiedziami API. teraz_war – warunek (np. „pociąg w oknie
        wjazdu”) policzony z bieżących opóźnień, pop_war – ten sam warunek z opóźnień z poprzedniej
        odpowiedzi. Stan zmienia się, gdy OBA są zgodne; gdy się różnią (opóźnienie właśnie skoczyło),
        zostaje dotychczasowy. Nie czeka na kolejne odświeżenie: jeśli dwie ostatnie odpowiedzi zgadzają
        się co do opóźnienia, okno otwiera się od razu w swojej chwili.
        pop_war=None (pociąg nie ma jeszcze dwóch odpowiedzi): bez_api=True – liczy się bieżący stan
        (pociąg bez realizacji albo pierwsza odpowiedź po wczytaniu stacji – ją uznajemy za pewną),
        inaczej czekamy na drugą odpowiedź."""
        pam = self.__dict__.setdefault("_stabilne", {})
        st = pam.setdefault(klucz, {"stan": False, "czeka": None})
        if pop_war is None:
            cel = bool(teraz_war) if (bez_api or self.ostatnie_ops is None) else None
        elif bool(teraz_war) == bool(pop_war):
            cel = bool(teraz_war)
        else:
            cel = None
        if cel is None:
            if bool(teraz_war) != st["stan"] and st["czeka"] != self.wersja and opis:
                dziennik(f"POTW {opis}: {'TAK' if teraz_war else 'NIE'} w odpowiedzi #{self.wersja}, "
                         f"czeka na potwierdzenie")
                st["czeka"] = self.wersja
            return st["stan"]
        if cel != st["stan"] and opis:
            dziennik(f"POTW {opis}: → {'TAK' if cel else 'NIE'}")
        st["stan"], st["czeka"] = cel, None
        return cel

    def wymus(self, klucz, stan, opis=None):
        """Ustawia stan od razu (np. pociąg odjechał – zdejmujemy bez czekania na drugą odpowiedź)."""
        pam = self.__dict__.setdefault("_stabilne", {})
        if klucz in pam and pam[klucz]["stan"] != bool(stan) and opis:
            dziennik(f"POTW {opis}: → {'TAK' if stan else 'NIE'} (od razu)")
        pam[klucz] = {"stan": bool(stan), "czeka": None}

    filtr_cfg = None     # konfiguracja z filtrem kategorii (ustawia okno „Na żywo”); None – bez filtra

    def widoczny(self, p):
        """Filtr kategorii (Na żywo): „wyklucz” – bez zaznaczonych, „tylko” – wyłącznie zaznaczone.
        Element filtra pasuje do kategorii (np. SKM, Os, IC) albo kodu przewoźnika (np. SKM, KM)."""
        cfg = self.filtr_cfg
        if not cfg:
            return True
        tryb = cfg.get("filtr_kat_tryb", "brak")
        wyb = {str(x).strip().upper() for x in (cfg.get("filtr_kat") or []) if str(x).strip()}
        if tryb not in ("wyklucz", "tylko") or not wyb:
            return True
        trafia = (p.kategoria or "").upper() in wyb or (p.przewoznik or "").upper() in wyb
        return not trafia if tryb == "wyklucz" else trafia

    def okno(self, od: datetime, do: datetime, wszystkie=False):
        """Postoje w przedziale czasu – bez odfiltrowanych kategorii (tablice, automat), chyba że wszystkie."""
        out = [p for p in self.postoje.values() if p.czas_ref and od <= p.czas_ref <= do
               and (wszystkie or self.widoczny(p))]
        return sorted(out, key=lambda p: p.czas_ref)

    def wielu_przewoznikow(self, kategoria=None):
        """Ipi-9 §3 ust. 19 pkt 2: nazwę przewoźnika podaje się, gdy pociągi tej samej kategorii obsługuje
        na danej stacji więcej niż jeden przewoźnik."""
        return len({p.przewoznik for p in self.postoje.values()
                    if p.przewoznik and (kategoria is None or p.kategoria == kategoria)}) > 1


# ------------------------------------------------------------------ postój -> zapowiedź

def wybierz_przez(kand: list, n: int, wzorce: list) -> list:
    """Ipi-9 §3.19.6: najistotniejsze stacje pośrednie (wg wzorców w nazwie), rozłożone równo po trasie,
    w kolejności trasy."""
    if n <= 0 or not kand:
        return []
    if len(kand) <= n:
        return list(kand)

    def rozloz(idx, k):
        if k >= len(idx):
            return list(idx)
        if k == 1:
            return [idx[len(idx) // 2]]
        return [idx[round(j * (len(idx) - 1) / (k - 1))] for j in range(k)]

    wazne = [i for i, s in enumerate(kand) if any(w and w.lower() in s.lower() for w in wzorce)]
    wyb = set(rozloz(wazne, n))
    if len(wyb) < n:
        reszta = [i for i in range(len(kand)) if i not in wyb]
        wyb |= set(rozloz(reszta, n - len(wyb)))
    return [kand[i] for i in sorted(wyb)]


PRZYJAZDOWE = ("wjazd", "stoi", "przejazd", "opoznienie", "odwolanie_przyjazdu", "zmiana_toru", "przesiadka",
               "skonczyl_bieg")


def do_zapowiedzi(p: Postoj, typ: str, cfg: dict, wielu_przew=False) -> E.Zapowiedz:
    wzorce = [w.strip() for w in str(cfg.get("wazne_stacje", "")).split(",")]
    koniec = p.skr_do or p.do
    kand = []
    for t in p.trasa[p.idx + 1:]:
        if t[1] == koniec:
            break
        typ_p = t[2].lower()
        if "techn" in typ_p or "bez zatrzym" in typ_p or "przejazd" in typ_p:
            continue
        kand.append(t[1])
    odjazdowy = typ in ("opoznienie_odjazdu", "odjazd_opozniony", "opoznienie_skomunikowany")
    przyj = (typ.startswith(PRZYJAZDOWE) or "wjazd" in typ) and not odjazdowy
    tor = (p.tor_p or p.tor_o) if przyj else (p.tor_o or p.tor_p)
    peron = (p.peron_p or p.peron_o) if przyj else (p.peron_o or p.peron_p)
    ze = p.skr_od or p.ze
    do = p.do
    if p.tylko_wsiadanie:                 # Ipi-9 §3.28: bez stacji początkowej
        ze = ""
    if typ == "opoznienie" and p.rola == "koncowa":   # VII.1.2: „do stacji …” tylko na stacjach pośrednich
        do = ""
    return E.Zapowiedz(
        typ=typ, kategoria=p.kategoria, kategoria_nazwa=p.kategoria_nazwa, przewoznik=p.przewoznik,
        nazwa=p.nazwa, numer=p.numer, ze=ze, do=do,
        przez=wybierz_przez(kand, int(cfg.get("przez_ile", 3)), wzorce),
        tor=tor, peron=peron,
        przyjazd=p.przyj.strftime("%H:%M") if p.przyj else "",
        odjazd=p.odj.strftime("%H:%M") if p.odj else "",
        opoznienie=p.op_odj() if odjazdowy else p.opoznienie, skr_od=p.skr_od, skr_do=p.skr_do,
        mow_przewoznika=wielu_przew,
    )


def typ_dla(p: Postoj, rodzaj: str, prog=5) -> str:
    """Rodzaj ogólny (wjazd/stoi/odjazd/opoznienie/odwolanie/przejazd) -> konkretny wzór Ipi-9."""
    op = p.opozniony(prog)
    rola = p.rola
    if rodzaj == "wjazd":
        if p.tylko_wysiadanie:
            return "wjazd_wysiadanie"
        if rola == "poczatkowa":
            return "wjazd_poczatkowa"
        if rola == "koncowa":
            return "wjazd_opozniony_koncowa" if op else "wjazd_koncowa"
        return "wjazd_opozniony_posrednia" if op else "wjazd_posrednia"
    if rodzaj == "odjazd":
        # liczy się opóźnienie odjazdu – pociąg mógł przyjechać późno, a odjechać o czasie (długi postój)
        return "odjazd_opozniony" if p.op_odj() > prog else "odjazd"
    if rodzaj == "opoznienie":
        return "podstawienie_opoznione" if rola == "poczatkowa" else "opoznienie"
    if rodzaj == "odwolanie":
        return "odwolanie_przyjazdu" if rola == "koncowa" else "odwolanie"
    return rodzaj


def typ_wjazdu(p: Postoj):
    return typ_dla(p, "wjazd")


# ------------------------------------------------------------------ automat

# Ipi-9 §3 ust. 30: wjazd i odjazd mają pierwszeństwo przed pozostałymi komunikatami
PRIORYTET = {"wjazd": 0, "odjazd": 0, "przejazd": 0, "opoznienie": 1, "podstawienie": 1, "odwolanie": 1,
             "stoi": 2, "upal": 3, "cykl": 4}


def _prio(typ):
    for k, v in PRIORYTET.items():
        if k in typ:
            return v
    return 3


@dataclass
class Zadanie:
    klucz: tuple
    prio: int
    typ: str
    postoj: object          # Postoj albo None (komunikat ogólny)
    kiedy: datetime
    opis: str


def _w_szczycie(teraz: datetime, opis: str) -> bool:
    for zakres in str(opis or "").split(","):
        try:
            a, b = (int(x) for x in zakres.strip().split("-"))
        except ValueError:
            continue
        if a <= teraz.hour < b:
            return True
    return False


class Planer:
    """Kiedy co zapowiedzieć – wg Ipi-9 §3 ust. 10, 15, 16, 17 (czasy wyprzedzenia w ustawieniach)."""
    OKNO = timedelta(seconds=90)      # spóźnione zapowiedzi starsze niż to pomijamy

    def __init__(self, cfg):
        self.cfg = cfg
        self.zrobione = set()
        self.ost_opoznienie = {}       # klucz pociągu -> (zaokr. minuty, zapowiedziany przyjazd, czas komunikatu)
        self.ost_cykl = {}

    def _c(self, k, d=0):
        try:
            return int(self.cfg.get(k, d))
        except (TypeError, ValueError):
            return d

    def zadania(self, tablica, teraz: datetime):
        out = []
        prog = self._c("auto_prog_opoznienia", 5)
        krok = self._c("krok_opoznienia", 5)

        def dodaj(kl, typ, p, kiedy, opis):
            if kl in self.zrobione or kiedy is None:
                return
            if kiedy <= teraz:
                if teraz - kiedy <= self.OKNO:
                    out.append(Zadanie(kl, _prio(typ), typ, p, kiedy, opis))
                else:
                    self.zrobione.add(kl)          # przegapione – nie nadrabiamy

        m = timedelta(minutes=1)
        for p in (tablica.okno(teraz - timedelta(hours=3), teraz + timedelta(hours=3)) if tablica else []):
            if p.techniczny:
                continue
            k = p.klucz
            rola = p.rola
            if p.przejazd:
                if self.cfg.get("auto_przejazdy"):
                    t = p.rzecz_przyj() or p.rzecz_odj()
                    dodaj(k + ("przejazd",), "przejazd", p,
                          t - self._c("auto_przejazd_min", 2) * m if t else None, "Przejazd bez zatrzymania")
                continue
            # --- odwołania (§3 ust. 17): 10 i 5 min przed, potem o planowej godzinie
            if p.odwolany:
                if self.cfg.get("auto_odwolania"):
                    typ = typ_dla(p, "odwolanie")
                    if rola == "poczatkowa":
                        czasy = [p.odj - 10 * m, p.odj - 5 * m, p.odj]
                    elif rola == "posrednia":
                        czasy = [p.przyj - 10 * m, p.przyj - 5 * m, p.odj]
                    else:
                        czasy = [p.przyj - 10 * m, p.przyj - 5 * m, p.przyj]
                    for n, t in enumerate(czasy, 1):
                        dodaj(k + ("odwolanie", n), typ, p, t, f"Odwołanie ({n}/3)")
                continue
            # --- opóźnienia (§3 ust. 16)
            op = p.opoznienie
            na_stacji = p.przyjechal(teraz)
            # o planowej godzinie odjazdu (długi postój): pociąg już stoi, więc mówimy o opóźnieniu ODJAZDU,
            # i tylko gdy faktycznie odjedzie później (postój mógł odrobić opóźnienie przyjazdu)
            if rola == "posrednia" and (p.czas_postoju or 0) > 5 and p.op_odj() > prog:
                dodaj(k + ("opoznienie", 4), "opoznienie_odjazdu", p, p.odj,
                      f"Opóźnienie odjazdu +{p.op_odj()} min (planowy odjazd)")
            if p.opozniony(prog) and not na_stacji:
                typ = typ_dla(p, "opoznienie")
                plan = p.czas_ref
                for n, mm in enumerate((10, 5, 0), 1):
                    dodaj(k + ("opoznienie", n), typ, p, plan - mm * m, f"Opóźnienie +{op} min ({n}.)")
                ost = self.ost_opoznienie.get(k)
                rzecz = p.rzecz_przyj() or p.rzecz_odj()
                if ost and rzecz and rzecz - teraz > 4 * m:
                    zaokr = S_zaokr(op, krok)
                    if zaokr != ost[0] and teraz - ost[2] >= 5 * m:
                        dodaj(k + ("opoznienie", "zm", zaokr), typ, p, teraz, f"Zmiana opóźnienia: +{op} min")
                    elif teraz >= ost[1] - 5 * m and rzecz > ost[1]:
                        # kolejny komunikat 5 min przed upływem czasu podanego w poprzednim
                        dodaj(k + ("opoznienie", "dalej", ost[1].isoformat()), typ, p, teraz,
                              f"Opóźnienie dalej: +{op} min")
            # --- wjazd (§3 ust. 15 pkt 1)
            # zapowiedź wjazdu dopiero, gdy dwie kolejne odpowiedzi API potwierdzą, że pociąg jest w oknie
            # wjazdu (pojedyncza zmiana opóźnienia nie wywoła zapowiedzi „za wcześnie”)
            def okno_wjazdu(q):
                if q.rola == "poczatkowa":
                    t_k = q.rzecz_odj()
                    t_p = t_k - self._c("auto_poczatkowa_min", 10) * m
                else:
                    t_k = q.rzecz_przyj()
                    t_p = t_k - self._c("auto_wjazd_min", 3) * m
                return t_p, t_p <= teraz < t_k
            t_wj, w_oknie = okno_wjazdu(p)
            pp = p.poprzedni()
            opis = "Wjazd (stacja początkowa)" if rola == "poczatkowa" else \
                "Wjazd" + (" (koniec biegu)" if rola == "koncowa" else "")
            if tablica.stabilny(k + ("wjazd",), w_oknie, okno_wjazdu(pp)[1] if pp else None,
                                f"zapowiedź wjazdu {p.opis_dz()}", bez_api=p.odp_api < 2) and w_oknie:
                dodaj(k + ("wjazd",), typ_dla(p, "wjazd", prog), p, teraz, opis)
            if rola == "koncowa" or p.tylko_wysiadanie:      # §3 ust. 10 pkt 3: na końcowej tylko wjazd
                continue
            # --- postój > 5 min, powtarzany co 5 min (§3 ust. 15 pkt 2)
            t_odj = p.rzecz_odj()
            start_postoju = t_wj + 5 * m if rola == "poczatkowa" else p.rzecz_przyj() + 1 * m
            prog_post = self._c("auto_postoj_min", 5)
            postoj = (t_odj - (t_wj if rola == "poczatkowa" else p.rzecz_przyj())).total_seconds() / 60
            if prog_post and postoj > prog_post:
                t = start_postoju
                n = 1
                while t <= t_odj - 3 * m:
                    dodaj(k + ("stoi", n), "stoi", p, t, f"Postój ({n}.)")
                    t += 5 * m
                    n += 1
            # --- odjazd (§3 ust. 10: na pośredniej gdy postój ≥ 5 min)
            if rola == "poczatkowa" or (self.cfg.get("auto_odjazd_posrednia") and (p.czas_postoju or 0) >= 5):
                dodaj(k + ("odjazd",), typ_dla(p, "odjazd", prog), p,
                      t_odj - self._c("auto_odjazd_min", 1) * m, "Odjazd")
            # --- upał: 15–20 min przed wjazdem (§3 ust. 12 pkt 1)
            if self.cfg.get("auto_upal"):
                dodaj(k + ("upal",), "upal", None, t_wj - 15 * m, f"Upał – przed {p.etykieta()}")

        # --- komunikaty cykliczne
        szczyt = _w_szczycie(teraz, self.cfg.get("godziny_szczytu"))
        for klucz, typ, co, przes in (("auto_bagaz", "bagaz", 60 if szczyt else 120, 3),
                                      ("auto_monitoring", "monitoring", 60 if szczyt else 120, 20),
                                      ("auto_palenie", "zakaz_palenia", 120, 40),
                                      ("auto_mroz", "mroz", 30, 10)):
            if not self.cfg.get(klucz):
                self.ost_cykl.pop(typ, None)
                continue
            ost = self.ost_cykl.get(typ)
            if ost is None:                                # pierwszy po kilku minutach, rozstrzelone
                self.ost_cykl[typ] = teraz - timedelta(minutes=co) + timedelta(minutes=przes)
                continue
            if teraz - ost >= timedelta(minutes=co):
                out.append(Zadanie(("cykl", typ, teraz.strftime("%H%M")), _prio("cykl"), typ, None, teraz,
                                   f"Komunikat cykliczny ({co} min)"))
        out.sort(key=lambda z: (z.prio, z.kiedy))
        return out

    def wykonane(self, z: Zadanie):
        self.zrobione.add(z.klucz)
        if z.postoj is None and z.klucz[0] == "cykl":
            self.ost_cykl[z.typ] = datetime.now()
        if z.postoj is not None and ("opoznienie" in z.typ or "podstawienie" in z.typ):
            p = z.postoj
            zaokr = S_zaokr(p.opoznienie, int(self.cfg.get("krok_opoznienia", 5) or 5))
            self.ost_opoznienie[p.klucz] = (zaokr, p.czas_ref + timedelta(minutes=zaokr), datetime.now())


def S_zaokr(op, krok):
    from slowa import zaokraglij_opoznienie
    return zaokraglij_opoznienie(int(op or 0), krok)


# ---------------------------------------------------------------- próbne komunikaty do generatora fraz

RODZAJE_PROBNE = ("wjazd", "stoi", "odjazd", "opoznienie", "odwolanie", "przejazd")


def zapowiedzi_probne(t: "Tablica", cfg: dict) -> list:
    """Komunikaty, jakie automat mógłby wygłosić dla każdego pociągu z rozkładu (o czasie i z opóźnieniem).

    Służą generatorowi fraz: z nich bierze nazwy pociągów, symbole linii, kategorie z API, przewoźników
    i tory w takiej postaci, w jakiej naprawdę padną w zapowiedziach."""
    from dataclasses import replace
    wynik, bylo = [], set()
    for p in list(t.postoje.values()):
        podpis = (p.kategoria, p.kategoria_nazwa, p.przewoznik, p.nazwa, tuple(x[1] for x in p.trasa),
                  p.idx, p.tor_p, p.tor_o, p.peron_p, p.peron_o)
        if podpis in bylo:
            continue
        bylo.add(podpis)
        for op in (None, 15):
            q = replace(p, op_p=op, op_o=op)
            for rodzaj in RODZAJE_PROBNE:
                try:
                    typ = typ_dla(q, rodzaj, int(cfg.get("auto_prog_opoznienia", 5) or 5))
                    wynik.append(do_zapowiedzi(q, typ, cfg, wielu_przew=True))
                except Exception:
                    pass
    return wynik


def tablice_z_pamieci(log=lambda *a: None) -> list:
    """Wszystkie rozkłady zapisane w dane/rozklad (bez zapytań do API) jako obiekty Tablica."""
    wynik = []
    if not os.path.isdir(ROZKLAD):
        return wynik
    for plik in sorted(os.listdir(ROZKLAD)):
        m = re.fullmatch(r"(\d+)_.*\.json", plik)
        if not m:
            continue
        try:
            with open(os.path.join(ROZKLAD, plik), encoding="utf-8") as f:
                j = json.load(f)
            t = Tablica(None, int(m.group(1)), log=log)
            t.przetworz_rozklad(j)
            wynik.append(t)
        except Exception as e:
            log(f"{plik}: {e}")
    return wynik


# ---------------------------------------------------------------- rozkład całego kraju (generator fraz)

def plik_kraju(d: date):
    return os.path.join(ROZKLAD, f"kraj_{d.isoformat()}.json")


def rozklad_kraju(klient: "Klient", wymus=False, log=lambda *a: None) -> dict:
    """Rozkład krajowy na dziś: z dysku (raz dziennie), a gdy go nie ma – z API. Stare dni są usuwane."""
    dzis = date.today()
    p = plik_kraju(dzis)
    if not wymus and os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    j = klient.rozklad_kraju(dzis, log=log)
    if not j.get("routes"):
        raise BladAPI("API nie zwróciło żadnych pociągów dla całego kraju.")
    os.makedirs(ROZKLAD, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(j, f, ensure_ascii=False)
    for stary in os.listdir(ROZKLAD):
        if stary.startswith("kraj_") and stary != os.path.basename(p):
            try:
                os.remove(os.path.join(ROZKLAD, stary))
            except OSError:
                pass
    return j


def dane_kraju(j: dict, cfg: dict):
    """Z rozkładu krajowego: (próbne zapowiedzi, tory, nazwy stacji, perony).

    Pociągi o tej samej kategorii, przewoźniku i nazwie dają te same frazy, więc z każdej takiej grupy
    budowany jest jeden postój; tory i perony zbierane są ze wszystkich stacji wszystkich tras."""
    dc = j.get("dictionaries") or {}
    nazwy = {int(k): _nazwa(v) for k, v in (dc.get("stations") or {}).items() if str(k).isdigit()}
    kat_nazwy = {str(k): _nazwa(v) for k, v in (dc.get("commercialCategories") or {}).items()}
    typy = {str(k): _nazwa(v) for k, v in (dc.get("stopTypes") or {}).items()}
    d = date.today()
    t = Tablica(None, 0, log=lambda *a: None)
    tory, perony, bylo = set(), set(), set()
    for r in j.get("routes", []):
        st = sorted(r.get("stations", []), key=lambda s: s.get("orderNumber", 0))
        if len(st) < 2:
            continue
        for s in st:
            for k, zb in (("arrivalTrack", tory), ("departureTrack", tory),
                          ("arrivalPlatform", perony), ("departurePlatform", perony)):
                if s.get(k):
                    zb.add(str(s[k]).strip())
        for i in sorted({0, len(st) // 2, len(st) - 1}):
            s = st[i]
            kat = s.get("departureCommercialCategory") or s.get("arrivalCommercialCategory") \
                or r.get("commercialCategorySymbol") or ""
            podpis = (kat, r.get("carrierCode") or "", (r.get("name") or "").strip(), i == 0, i == len(st) - 1)
            if podpis in bylo:
                continue
            bylo.add(podpis)
            trasa = [(int(x["stationId"]), nazwy.get(int(x["stationId"]), str(x["stationId"])),
                      typy.get(str(x.get("stopTypeId")), "")) for x in st]
            p = Postoj(
                klucz=(r.get("scheduleId"), r.get("orderId"), i), kategoria=kat,
                kategoria_nazwa=kat_nazwy.get(kat, ""), przewoznik=r.get("carrierCode") or "",
                numer=r.get("nationalNumber") or "", nazwa=(r.get("name") or "").strip(), trasa=trasa, idx=i,
                przyj=_czas(d, s.get("arrivalDay"), s.get("arrivalTime")) if i > 0 else None,
                odj=_czas(d, s.get("departureDay"), s.get("departureTime")) if i < len(st) - 1 else None,
                peron_p=s.get("arrivalPlatform") or "1", tor_p=s.get("arrivalTrack") or "1",
                peron_o=s.get("departurePlatform") or "1", tor_o=s.get("departureTrack") or "1",
                typ_postoju=trasa[i][2])
            t.postoje[p.klucz] = p
    return zapowiedzi_probne(t, cfg), sorted(tory), sorted(n for n in nazwy.values() if n), sorted(perony)
