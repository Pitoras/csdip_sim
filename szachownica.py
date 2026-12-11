"""Szachownica tablic: jedno okno podzielone na siatkę pól, w każdym polu dowolna tablica
(odjazdy, przyjazdy, peronowa) w dowolnym stylu i z własną konfiguracją. Pole może zajmować kilka
kolumn / wierszy. W trybie edycji kliknięcie pola otwiera okienko wyboru tablicy, a przeciągnięcie myszą
przenosi tablicę na inne pole (zajęte pole tej samej wielkości – zamiana miejscami). Oprócz tablic pole
może zawierać zegar: klapkowy w stylu Pragotronu albo analogowy.

Układy zapisują się w dane/szachownica.json jako profile stacji („Zapisz” / „Zapisz jako…”) – zmiany
na ekranie trafiają do pliku dopiero po zapisaniu. Po zmianie stacji w „Na żywo” szachownica wczytuje
profil tej stacji, a dla stacji bez układu
proponuje automatyczne wygenerowanie (generuj_uklad – odjazdy/przyjazdy + krawędziowe wszystkich peronów).
"""
import copy
import json
import time
import tkinter as tk
from tkinter import ttk

import engine as E
import tablice_okno as T

PLIK = "szachownica.json"
RODZAJE = [("odjazdy", "Odjazdy"), ("przyjazdy", "Przyjazdy"), ("peron", "Peronowa (krawędziowa)"),
           ("zegar", "Zegar")]
STYLE_ZEGARA = [("klapki", "Klapkowy (Pragotron)"), ("analog", "Analogowy (tarcza)")]


def style_rodzaju(typ):
    """[(klucz, opis)] stylów dostępnych dla rodzaju pola."""
    if typ == "zegar":
        return STYLE_ZEGARA
    return [(k, dict(T.STYLE)[k]) for k in T.style_typu(typ)]


DOMYSLNY = "(domyślny)"          # tylko przy przenoszeniu starego pliku
BEZ_STACJI = "(bez stacji)"
MAKS = 10                    # największa siatka: 10 × 10

# --- automatyczne generowanie układu dla stacji
ZAWARTOSC = [("oba_perony", "Odjazdy, przyjazdy i wszystkie perony"),
             ("odj_perony", "Odjazdy i wszystkie perony"),
             ("oba", "Tylko odjazdy i przyjazdy"),
             ("perony", "Tylko wszystkie perony")]
ZESTAWY = [("csdip", "CSDIP: LED i TFT"),
           ("modern", "Modernizacja: LCD, krawędziowe LCD 1W / 2W"),
           ("klapki", "Klapki"),
           ("flipdot", "FlipDot + Led-Matrix")]
# zestaw -> (styl tablic odjazdów/przyjazdów, styl krawędziowych)
STYLE_ZESTAWU = {"csdip": ("led", "tft"), "modern": ("lcd", "lcd"), "klapki": ("klapki", "klapki"),
                 "flipdot": ("flipdot", "ledmatrix")}


def _nat(x):
    """Klucz sortowania „naturalnego”: 2 < 2a < 10."""
    import re
    m = re.match(r"(\d+)(.*)", str(x))
    return (0, int(m.group(1)), m.group(2)) if m else (1, 0, str(x))


def generuj_uklad(perony, zawartosc="oba_perony", zestaw="csdip", lcd_w="2w"):
    """Układ szachownicy dla stacji. perony: {peron: {tory}}. Zwraca (układ, uwagi).

    Krawędziowe jednego peronu leżą obok siebie w poziomie (peron nie jest dzielony między wiersze, jeśli
    się da), perony rosnąco; zegary na krawędziowych symetrycznie – lewa połowa peronu z zegarem po lewej,
    prawa po prawej. Odjazdy i przyjazdy obok siebie nad krawędziowymi."""
    st_glowne, st_kraw = STYLE_ZESTAWU[zestaw]
    if zestaw == "modern" and lcd_w == "1w":
        st_kraw = "lcd1w"
    glowne = {"oba_perony": ["odjazdy", "przyjazdy"], "odj_perony": ["odjazdy"], "oba": ["odjazdy", "przyjazdy"],
              "perony": []}[zawartosc]
    uwagi = []
    grupy = []
    if zawartosc != "oba":
        for p in sorted(perony, key=_nat):
            tory = sorted({t for t in perony[p] if t}, key=_nat) or [""]
            grupy.append((p, tory))
        if not grupy:
            uwagi.append("brak peronów w rozkładzie stacji – bez tablic krawędziowych")
    if not grupy and not glowne:
        return pusty_uklad(), uwagi

    def pakuj(K):
        """Perony w wiersze po kolei, peronu nie dzielimy (chyba że ma więcej krawędzi niż kolumn)."""
        wiersze, w = [], []
        for p, tory in grupy:
            kaw = [tory[i:i + K] for i in range(0, len(tory), K)]
            for k in kaw:
                if sum(len(x[1]) for x in w) + len(k) > K:
                    wiersze.append(w)
                    w = []
                w.append((p, k))
        if w:
            wiersze.append(w)
        return wiersze

    import math
    najl = None
    k_min = max([2 if len(glowne) == 2 else 1] + [min(MAKS, len(t)) for _, t in grupy])
    for K in range(k_min, MAKS + 1):
        wiersze = pakuj(K)
        Re = len(wiersze)
        # odjazdy i przyjazdy: przy parzystej liczbie kolumn obok siebie, przy nieparzystej – jedna nad
        # drugą na całą szerokość (równe tablice)
        # wysokość odjazdów/przyjazdów rośnie z liczbą peronów (duża stacja – dużo pociągów na liście)
        if not glowne:
            Rm = 0
        elif len(glowne) == 2 and K % 2:
            Rm = 2 * max(1, math.ceil(Re / 3))
        else:
            Rm = max(1, math.ceil(Re / 2))
        R = Rm + Re
        if R > MAKS:
            continue
        # okno ~16:9; tablice szersze niż wyższe – szukamy pól o proporcjach ~2,2:1, mało pustych pól
        proporcja = (1.78 * R) / K
        puste = (R * K - Rm * K - sum(len(t) for w in wiersze for _, t in w)) / (R * K)
        koszt = abs(math.log(proporcja / 2.2)) + 0.8 * puste
        if len(glowne) == 2 and K % 2:
            koszt += 0.15                             # wolimy odjazdy i przyjazdy obok siebie
        if najl is None or koszt < najl[0]:
            najl = (koszt, K, wiersze, Rm)
    if najl is None:                                  # za dużo peronów – przycinamy do 10 wierszy
        K = MAKS
        wiersze = pakuj(K)
        Rm = 1 if glowne else 0
        pominiete = sorted({p for w in wiersze[MAKS - Rm:] for p, _ in w}, key=_nat)
        wiersze = wiersze[:MAKS - Rm]
        uwagi.append("nie zmieściły się perony: " + ", ".join(pominiete))
    else:
        _, K, wiersze, Rm = najl
    if not grupy:                                     # same odjazdy/przyjazdy – obok siebie
        K, Rm = len(glowne), 1
    pola = []
    if glowne and len(glowne) == 2 and K % 2 and Rm >= 2:    # jedna nad drugą
        h = Rm // 2
        for i, typ in enumerate(glowne):
            pola.append({"r": i * h, "c": 0, "rs": h if i == 0 else Rm - h, "cs": K, "typ": typ,
                         "styl": st_glowne, "ust": {}})
    elif glowne:
        szer = [K] if len(glowne) == 1 else [(K + 1) // 2, K // 2]
        c = 0
        for typ, cs in zip(glowne, szer):
            pola.append({"r": 0, "c": c, "rs": Rm, "cs": cs, "typ": typ, "styl": st_glowne, "ust": {}})
            c += cs
    kl_zeg = T.ZEGAR_STYLU.get(st_kraw, (None,))[0]
    for i, w in enumerate(wiersze):
        c = 0                                         # od lewej – czyta się jak rozkład: perony rosnąco
        for p, tory in w:
            n = len(tory)
            for j, tor in enumerate(tory):
                pole = {"r": Rm + i, "c": c, "rs": 1, "cs": 1, "typ": "peron", "styl": st_kraw, "ust": {},
                        "peron": p, "tor": tor, "peron_tryb": "najblizszy"}
                if kl_zeg and n > 1:                  # symetrycznie: lewa połowa – lewy, prawa – prawy
                    if n % 2 and j == n // 2:
                        pole[kl_zeg] = "brak"
                    else:
                        pole[kl_zeg] = "lewy" if j < n / 2 else "prawy"
                pola.append(pole)
                c += 1
    return {"wiersze": Rm + len(wiersze), "kolumny": K, "pola": pola}, uwagi


class DialogGenerowania(tk.Toplevel):
    """Wybór, co i w jakim stylu wygenerować. wynik(zawartosc, zestaw, lcd_w) albo odrzuc()."""

    def __init__(self, okno, stacja, wynik, odrzuc=None, pyt_auto=False):
        super().__init__(okno)
        self.title("Auto generowanie układu")
        self.transient(okno)
        self.resizable(False, False)
        self.okno, self._wynik, self._odrzuc = okno, wynik, odrzuc
        ost = okno.plik.get("generator", {})
        r = ttk.Frame(self, padding=12)
        r.pack(fill="both")
        nagl = (f"Stacja „{stacja}” nie ma jeszcze układu tablic. Wygenerować?" if pyt_auto
                else f"Układ tablic dla stacji „{stacja}”")
        ttk.Label(r, text=nagl, font=("TkDefaultFont", 10, "bold"), wraplength=420).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.v_zaw = tk.StringVar(value=ost.get("zawartosc", "oba_perony"))
        self.v_zes = tk.StringVar(value=ost.get("zestaw", "csdip"))
        self.v_lcd = tk.StringVar(value=ost.get("lcd_w", "2w"))
        fz = ttk.LabelFrame(r, text="Tablice", padding=6)
        fz.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        for k, n in ZAWARTOSC:
            ttk.Radiobutton(fz, text=n, value=k, variable=self.v_zaw).pack(anchor="w")
        fs = ttk.LabelFrame(r, text="Styl", padding=6)
        fs.grid(row=1, column=1, sticky="nsew")
        for k, n in ZESTAWY:
            ttk.Radiobutton(fs, text=n, value=k, variable=self.v_zes, command=self._lcd).pack(anchor="w")
        self.f_lcd = ttk.Frame(fs)
        self.f_lcd.pack(anchor="w", padx=(22, 0))
        ttk.Label(self.f_lcd, text="krawędziowe:").pack(side="left")
        for k, n in (("1w", "LCD 1W"), ("2w", "LCD 2W")):
            ttk.Radiobutton(self.f_lcd, text=n, value=k, variable=self.v_lcd).pack(side="left", padx=2)
        self._lcd()
        ttk.Label(r, text="Krawędziowe wg peronów rosnąco, tablice jednego peronu obok siebie; zegary "
                          "na krawędziowych symetrycznie po lewej i prawej stronie.", wraplength=420,
                  foreground="#555").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        b = ttk.Frame(r)
        b.grid(row=3, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Generuj", command=self.ok).pack(side="left", padx=4)
        ttk.Button(b, text="Nie generuj" if pyt_auto else "Anuluj", command=self.anuluj).pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.anuluj)
        self.grab_set()

    def _lcd(self):
        stan = "normal" if self.v_zes.get() == "modern" else "disabled"
        for w in self.f_lcd.winfo_children():
            w.configure(state=stan)

    def ok(self):
        w = (self.v_zaw.get(), self.v_zes.get(), self.v_lcd.get())
        self.destroy()
        self._wynik(*w)

    def anuluj(self):
        self.destroy()
        if self._odrzuc:
            self._odrzuc()


def pusty_uklad():
    return {"wiersze": 2, "kolumny": 2, "pola": []}


def wczytaj_plik():
    """{"stacje": {stacja: {"profile": {nazwa: układ}, "aktywny": nazwa}}, "auto", "generator", "bez_auto"}.
    Stary format ({"uklady": {stacja | "(domyślny)": układ}} albo sam układ) – przenoszony do profili
    „Podstawowy”; dawny układ domyślny trafia do „(bez stacji)”."""
    try:
        with open(f"{E.DANE}/{PLIK}", encoding="utf-8") as f:
            u = json.load(f)
    except (OSError, ValueError):
        u = {}
    if not isinstance(u, dict):
        u = {}
    if "pola" in u:
        u = {"uklady": {DOMYSLNY: u}}
    if isinstance(u.get("uklady"), dict):
        st = u.setdefault("stacje", {})
        for nazwa, uk in u.pop("uklady").items():
            if nazwa == DOMYSLNY and not uk.get("pola"):
                continue
            klucz = BEZ_STACJI if nazwa == DOMYSLNY else nazwa
            st.setdefault(klucz, {"profile": {}, "aktywny": "Podstawowy"})["profile"].setdefault("Podstawowy", uk)
    if not isinstance(u.get("stacje"), dict):
        u["stacje"] = {}
    return u


class Komorka:
    """Jedno pole szachownicy z tablicą. Udaje przed tablicą okno (u, daj_dzwiek)."""

    def __init__(self, okno, cfg):
        self.okno, self.cfg, self.app = okno, cfg, okno.app
        self.u = copy.deepcopy(T.DOMYSLNE)
        for st, wart in (cfg.get("ust") or {}).items():
            self.u.setdefault(st, {}).update(wart)
        for k in ("peron", "tor", "peron_tryb", "tft_zegar", "klapki_zegar", "lcd1w_zegar", "lcd_zegar",
                  "ledmatrix_przez"):
            if k in cfg:
                self.u[k] = cfg[k]
        self.typ = cfg.get("typ", "odjazdy")
        self.styl = cfg.get("styl", "klapki")
        if self.typ == "zegar":
            self.styl = self.styl if self.styl in dict(STYLE_ZEGARA) else "klapki"
        else:
            self.styl = T.styl_dla(self.typ, self.styl)
        self.u["typ"], self.u["styl"] = self.typ, self.styl
        self.cv = tk.Canvas(okno.kontener, highlightthickness=0, bg="#000000")
        self.cv.bind("<ButtonPress-1>", lambda e: okno.chwyc(cfg, e))
        self.cv.bind("<B1-Motion>", lambda e: okno.ciagnij(e))
        self.cv.bind("<ButtonRelease-1>", lambda e: okno.upusc(cfg, e))
        self.cv.bind("<Double-Button-1>", lambda e: okno.pelny_ekran())
        self.tab = None
        self.dane_s = None
        self.t = 0

    # interfejs, którego tablice oczekują od okna
    def daj_dzwiek(self):
        return self.okno.daj_dzwiek()

    def zbuduj(self):
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        if w < 20 or h < 20:
            return
        st = self.styl
        if self.typ == "zegar":
            self.tab = ZegarPola(self, self.cv, st, self.u["klapki"])
            self.tab.zbuduj(w, h)
            return
        if self.typ == "peron":
            import peronowe
            self.tab = peronowe.KLASY[st](self, self.cv, self.u.setdefault(st, {}), self.u.get("peron", ""),
                                          self.u.get("tor", ""), self.u.get("peron_tryb", "najblizszy"))
        else:
            self.tab = T.KLASY[st](self, self.cv, self.typ,
                                   self.u.setdefault(st if st != "tft" else "led", dict(T.DOMYSLNE.get(st, {}))))
        self.tab.dane = self.pobierz() or {"wiersze": [], "perony": [], "pociagi": []}
        self.tab.zbuduj(w, h)

    def pobierz(self):
        if self.typ == "zegar":
            return None
        try:
            if self.typ == "peron":
                d = self.app.dane_peronow(self.okno.zrodlo)
                klucz = json.dumps(d, sort_keys=True, default=str)
            else:
                d = self.app.dane_tablicy(self.typ, self.okno.zrodlo)
                klucz = json.dumps(d.get("wiersze"), sort_keys=True, default=str) + str(d.get("demo"))
        except Exception as e:
            print("szachownica:", e)
            return None
        self.t, self.dane_s = time.monotonic(), klucz
        return d

    def tik(self):
        if not self.tab:
            return 200
        if self.typ != "zegar" and time.monotonic() - self.t >= 5:
            stare = self.dane_s
            d = self.pobierz()
            if d is not None and self.dane_s != stare:
                self.tab.ustaw_dane(d)
        return self.tab.tik()


class ZegarPola:
    """Zegar w polu szachownicy: klapkowy (Pragotron – klapka godzin i minut) albo analogowy (tarcza)."""

    def __init__(self, okno, cv, styl, u):
        self.okno, self.cv, self.styl, self.u = okno, cv, styl, u
        self.dane = {}
        self._sek = None
        self.kl = []
        self.t_kl = None

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        if self.styl == "analog":
            r = min(w, h) * 0.45
            cv.create_oval(w / 2 - r * 1.06, h / 2 - r * 1.06, w / 2 + r * 1.06, h / 2 + r * 1.06, fill="#2a2d33",
                           outline="#15171b", width=max(2, int(r * 0.03)))
            self.xy = (w / 2, h / 2, r)
            self._sek = None
            return
        # Pragotron: dwie klapki w proporcjach 100×88 + ramka, wpasowane w pole
        cw, ch = 2 * 100 + 46, 88 + 20
        s = min(w * 0.92 / cw, h * 0.8 / ch)
        x = (w - cw * s) / 2 + 12 * s
        y = (h - ch * s) / 2 + 10 * s
        self.ob = T.Obrazy({})
        self.kl = T.zegar_pragotron(cv, self.ob, x, y, 100 * s, 88 * s, s)

    def ustaw_dane(self, d):
        pass

    def tik(self):
        from datetime import datetime
        if self.styl == "analog":
            s = datetime.now().second
            if s != self._sek:
                self._sek = s
                T.rysuj_zegar(self.cv, *self.xy, "zegar")
            return 200
        t = datetime.now()
        self.kl[0].ustaw(f"{t.hour:02d}")
        self.kl[1].ustaw(f"{t.minute:02d}")
        if all(k.gotowa() for k in self.kl):
            self.t_kl = None
            return 250
        teraz = time.monotonic()
        fr = 1 / (max(1, int(self.u.get("szybkosc", 9))) * 4)
        if self.t_kl is None or teraz - self.t_kl > 0.25:
            self.t_kl, n = teraz, 1
        else:
            n = min(4, int((teraz - self.t_kl) / fr))
            self.t_kl += n * fr
        for _ in range(n):
            start = sum(1 for k in self.kl if k.klatka())
            if start and self.u.get("dzwiek", 1):
                dz = self.okno.daj_dzwiek()
                if dz:
                    dz.glosnosc = self.u.get("glosnosc", 60) / 100
                    dz.klik(start)
        for k in self.kl:
            k.narysuj()
        return max(5, int((self.t_kl + fr - time.monotonic()) * 1000))


class OknoSzachownicy(tk.Toplevel):
    _monitor = T.OknoTablicy._monitor
    pelny_ekran_ = T.OknoTablicy.pelny_ekran
    daj_dzwiek = T.OknoTablicy.daj_dzwiek

    def __init__(self, app, zrodlo="lokalne"):
        super().__init__(app)
        self.app = app
        self.zrodlo = zrodlo                    # „lokalne” (własny rozkład) albo „live” (API)
        self.title("Tablice – szachownica")
        self.geometry("1400x800")
        self.configure(bg="#000000")
        self.plik = wczytaj_plik()
        # roboczy układ: zmiany (siatka, pola, generowanie) trafiają do pliku dopiero po „Zapisz”
        self.st_klucz, self.profil, self.uklad, self.zmiany = None, None, pusty_uklad(), False
        self._ost_stacja = self.stacja()
        self.pasek = tk.Frame(self, bg="#222")
        self.pasek.pack(fill="x")
        op = dict(bg="#222", fg="white")
        self.l_stacja = tk.Label(self.pasek, **op, font=("TkDefaultFont", 9, "bold"))
        self.l_stacja.pack(side="left", padx=(4, 0))
        tk.Label(self.pasek, text=" profil:", **op).pack(side="left")
        self.v_nazwa = tk.StringVar()
        self.cb_uklad = ttk.Combobox(self.pasek, textvariable=self.v_nazwa, state="readonly", width=20)
        self.cb_uklad.pack(side="left")
        self.cb_uklad.bind("<<ComboboxSelected>>", lambda e: self.wybierz_profil(self.v_nazwa.get()))
        tk.Button(self.pasek, text="Zapisz", command=self.zapisz_profil).pack(side="left", padx=(4, 0), pady=2)
        tk.Button(self.pasek, text="Zapisz jako…", command=self.zapisz_jako).pack(side="left", padx=2, pady=2)
        tk.Button(self.pasek, text="Usuń profil", command=self.usun_profil).pack(side="left", pady=2)
        tk.Button(self.pasek, text="Auto generowanie", command=self.auto_generuj).pack(side="left", padx=4, pady=2)
        self.v_auto = tk.IntVar(value=int(self.plik.get("auto", 1)))
        tk.Checkbutton(self.pasek, text="zmieniaj razem ze stacją", variable=self.v_auto,
                       command=self.zapisz_ustawienia,
                       selectcolor="#444", activebackground="#333", activeforeground="white", **op) \
            .pack(side="left", padx=(6, 0))
        tk.Label(self.pasek, text="  │", bg="#222", fg="#666").pack(side="left")
        tk.Label(self.pasek, text=" wiersze:", **op).pack(side="left")
        self.v_w = tk.IntVar(value=self.uklad["wiersze"])
        tk.Spinbox(self.pasek, from_=1, to=MAKS, textvariable=self.v_w, width=3, command=self.zmiana_siatki) \
            .pack(side="left")
        tk.Label(self.pasek, text=" kolumny:", **op).pack(side="left")
        self.v_k = tk.IntVar(value=self.uklad["kolumny"])
        tk.Spinbox(self.pasek, from_=1, to=MAKS, textvariable=self.v_k, width=3, command=self.zmiana_siatki) \
            .pack(side="left")
        self.v_edycja = tk.IntVar(value=0 if self.uklad["pola"] else 1)
        tk.Checkbutton(self.pasek, text="edycja (kliknij pole, by wybrać tablicę)", variable=self.v_edycja,
                       command=self.przebuduj, selectcolor="#444", activebackground="#333",
                       activeforeground="white", **op).pack(side="left", padx=10)
        tk.Button(self.pasek, text="Pełny ekran (F11)", command=self.pelny_ekran).pack(side="right", padx=4, pady=2)
        self.kontener = tk.Frame(self, bg="#000000")
        self.kontener.pack(fill="both", expand=True)
        self.kontener.bind("<Configure>", lambda e: self._pozniej())
        self.bind("<F11>", lambda e: self.pelny_ekran())
        self.bind("<Escape>", lambda e: self.pelny_ekran(False))
        self.protocol("WM_DELETE_WINDOW", self.zamknij)
        self._fs, self._fs_tryb, self._geom = False, None, None
        self.dzwiek = None
        self.komorki = []
        self.puste = []
        self._po = self._petla = None
        self._t_stacji = 0
        self._robocze = {}               # stacja -> (profil, układ) z niezapisanymi zmianami (do końca sesji)
        self._pytane = set()             # stacje, dla których w tej sesji proponowano generowanie
        self.zaladuj_stacje(self._ost_stacja)
        self.v_edycja.set(0 if self.uklad["pola"] else 1)
        self.after(80, self.przebuduj)

    # --- pełny ekran: bez paska i bez edycji
    def pelny_ekran(self, wl=None):
        if (not self._fs if wl is None else wl):
            self.v_edycja.set(0)
        self.pelny_ekran_(wl)
        self._pozniej()

    # --- układy dla stacji
    def stacja(self):
        if hasattr(self.app, "nazwa_stacji"):
            return (self.app.nazwa_stacji(self.zrodlo) or "").strip()
        return (self.app.z.cfg.get("stacja_nazwa") or "").strip() if hasattr(self.app, "z") else ""

    # --- profile układu (tylko bieżącej stacji)
    def profile(self, utworz=False):
        st = self.plik["stacje"].get(self.st_klucz)
        if st is None and utworz:
            st = self.plik["stacje"][self.st_klucz] = {"profile": {}, "aktywny": ""}
        return st or {"profile": {}, "aktywny": ""}

    def odswiez_pasek(self):
        nazwy = sorted(self.profile()["profile"])
        self.cb_uklad["values"] = nazwy
        self.v_nazwa.set((self.profil or "(niezapisany)") + (" *" if self.zmiany else ""))
        self.l_stacja.configure(text=self.st_klucz)
        self.title(f"Tablice – szachownica – {self.st_klucz} – {self.profil or 'niezapisany'}"
                   + (" *" if self.zmiany else ""))

    def _ustaw(self, profil, uklad):
        self.profil, self.uklad, self.zmiany = profil, copy.deepcopy(uklad), False
        self.v_w.set(self.uklad["wiersze"])
        self.v_k.set(self.uklad["kolumny"])
        self.odswiez_pasek()
        self.przebuduj()

    def zaladuj_stacje(self, st):
        """Profile stacji: aktywny (ostatnio wybrany) albo pierwszy; bez profili – pusty, niezapisany.
        Niezapisane zmiany bieżącej stacji odkładane są do pamięci i wracają po powrocie na nią."""
        if self.st_klucz and self.zmiany:
            self._robocze[self.st_klucz] = (self.profil, copy.deepcopy(self.uklad))
        self.st_klucz = st or BEZ_STACJI
        if self.st_klucz in self._robocze:
            profil, uklad = self._robocze.pop(self.st_klucz)
            self._ustaw(profil, uklad)
            self.zmieniono()
            return
        pr = self.profile()
        nazwa = pr.get("aktywny") if pr.get("aktywny") in pr["profile"] else next(iter(sorted(pr["profile"])), None)
        self._ustaw(nazwa, pr["profile"][nazwa] if nazwa else pusty_uklad())

    def czy_porzucic(self):
        """Niezapisane zmiany: Tak – zapisz, Nie – porzuć, Anuluj – zostań. True, gdy można iść dalej."""
        if not self.zmiany:
            return True
        from tkinter import messagebox
        o = messagebox.askyesnocancel("Szachownica", f"Układ „{self.profil or 'niezapisany'}” stacji "
                                      f"{self.st_klucz} ma niezapisane zmiany. Zapisać?", parent=self)
        if o is None:
            return False
        return self.zapisz_profil() if o else True

    def wybierz_profil(self, nazwa):
        pr = self.profile()["profile"]
        if nazwa not in pr or nazwa == self.profil and not self.zmiany:
            self.odswiez_pasek()
            return
        if not self.czy_porzucic():
            self.odswiez_pasek()
            return
        self.profile(True)["aktywny"] = nazwa
        self.zapisz_ustawienia()
        self._ustaw(nazwa, pr[nazwa])

    def zapisz_profil(self):
        if not self.profil:
            return self.zapisz_jako()
        pr = self.profile(True)
        pr["profile"][self.profil] = copy.deepcopy(self.uklad)
        pr["aktywny"] = self.profil
        self.zmiany = False
        self._robocze.pop(self.st_klucz, None)
        self.zapisz_ustawienia()
        self.odswiez_pasek()
        return True

    def zapisz_jako(self):
        from tkinter import simpledialog, messagebox
        pr = self.profile()["profile"]
        n = 1
        while f"Profil {n}" in pr:
            n += 1
        nazwa = simpledialog.askstring("Zapisz jako", f"Nazwa profilu układu dla stacji {self.st_klucz}:",
                                       initialvalue=self.profil or getattr(self, "_proponowana", "") or f"Profil {n}",
                                       parent=self)
        nazwa = (nazwa or "").strip()
        if not nazwa:
            return False
        if nazwa in pr and nazwa != self.profil and not messagebox.askyesno(
                "Szachownica", f"Profil „{nazwa}” już istnieje. Nadpisać?", parent=self):
            return False
        self.profil = nazwa
        return self.zapisz_profil()

    def usun_profil(self):
        from tkinter import messagebox
        if not self.profil:
            if self.zmiany and messagebox.askyesno("Szachownica", "Porzucić niezapisany układ?", parent=self):
                self.zmiany = False
                self.zaladuj_stacje(self.st_klucz)
            return
        if not messagebox.askyesno("Szachownica", f"Usunąć profil „{self.profil}” stacji {self.st_klucz}?",
                                   parent=self):
            return
        pr = self.profile(True)
        pr["profile"].pop(self.profil, None)
        if not pr["profile"]:
            del self.plik["stacje"][self.st_klucz]
        self.zmiany = False
        self.zapisz_ustawienia()
        self.zaladuj_stacje(self.st_klucz)

    def zmieniono(self):
        """Układ roboczy zmieniony – do zapisania przyciskiem „Zapisz” / „Zapisz jako…”."""
        self.zmiany = True
        self.odswiez_pasek()

    # --- automatyczne generowanie
    def _perony_stacji(self):
        """{peron: {tory}} z całego wczytanego rozkładu stacji albo None, gdy stacja nie jest wczytana."""
        import tablice
        t = self.app.tablica_dla(self.zrodlo) if hasattr(self.app, "tablica_dla") else \
            getattr(self.app, "tablica_aktywna", None)
        if t is None or not t.postoje:
            return None
        return tablice.wszystkie_perony(t)

    def auto_generuj(self, pyt_auto=False):
        from tkinter import messagebox
        st = self.stacja()
        perony = self._perony_stacji()
        if not st or perony is None:
            if not pyt_auto:
                messagebox.showinfo("Szachownica", ("Najpierw wczytaj stację w oknie „Na żywo”" if
                                    self.zrodlo == "live" else "Najpierw dodaj pociągi w zakładce „Tablice”")
                                    + " – układ powstaje z peronów i torów rozkładu.", parent=self)
            return
        if st != self.st_klucz:                      # okno pokazuje inną stację (bez „zmieniaj razem ze stacją”)
            if not self.czy_porzucic():
                return
            self.zaladuj_stacje(st)
        if not pyt_auto and self.uklad.get("pola"):
            if not messagebox.askyesno("Szachownica", f"Wygenerować nowy układ dla stacji „{st}”?\n\n"
                                       "Obecny układ na ekranie zostanie zastąpiony (zapisane profile zostają, "
                                       "dopóki nie klikniesz „Zapisz”).", icon="warning", parent=self):
                return

        def generuj(zaw, zes, lcd_w):
            self.plik["generator"] = {"zawartosc": zaw, "zestaw": zes, "lcd_w": lcd_w}
            uklad, uwagi = generuj_uklad(perony, zaw, zes, lcd_w)
            if st in self.plik.get("bez_auto", []):
                self.plik["bez_auto"].remove(st)
            self.zapisz_ustawienia()
            self.v_edycja.set(0)
            self._proponowana = dict(ZESTAWY)[zes].split(":")[0]
            prof = self.profil
            self._ustaw(prof, uklad)              # w bieżący profil (albo niezapisany) – do zapisania
            self.zmieniono()
            if uwagi:
                messagebox.showinfo("Szachownica", "\n".join(uwagi), parent=self)

        def odrzuc():                       # nie pytać więcej o tę stację
            if pyt_auto:
                self.plik.setdefault("bez_auto", []).append(st)
                self.zapisz_ustawienia()
        DialogGenerowania(self, st, generuj, odrzuc, pyt_auto)

    def _pytaj_o_generowanie(self):
        """Nowa stacja bez układu (i bez wcześniejszej odmowy) – propozycja wygenerowania."""
        st = self.stacja()
        if (st and self.v_auto.get() and st == self.st_klucz and not self.profile()["profile"] and not self.zmiany
                and st not in self.plik.get("bez_auto", [])
                and st not in self._pytane and self._perony_stacji() is not None and not self._fs):
            self._pytane.add(st)
            self.auto_generuj(pyt_auto=True)

    def sprawdz_stacje(self):
        """Stacja zmieniona w „Na żywo” – wczytaj jej profile (przy „zmieniaj razem ze stacją”)."""
        # sprawdzamy STAN, nie samą chwilę zmiany: jeśli przełączenie się nie udało (błąd, otwarte okienko),
        # następny obieg spróbuje znowu. Niezapisany układ poprzedniej stacji nie blokuje przełączenia –
        # czeka w pamięci (zaladuj_stacje) i wraca po powrocie na tamtą stację.
        st = self.stacja()
        cel = st or BEZ_STACJI
        if st != self._ost_stacja:
            self._ost_stacja = st
        if self.v_auto.get() and cel != self.st_klucz and not self.grab_current():
            self.zaladuj_stacje(st)
        self._pytaj_o_generowanie()

    def zapisz_ustawienia(self):
        self._zapisz_plik()

    def _zapisz_plik(self):
        """Zapis pliku: zapisane profile + ustawienia (bez roboczego układu)."""
        self.plik["auto"] = int(self.v_auto.get())
        try:
            E.zapisz_json(PLIK, self.plik)
        except OSError as e:
            print("szachownica:", e)

    def zmiana_siatki(self):
        try:
            self.uklad["wiersze"] = max(1, min(MAKS, int(self.v_w.get())))
            self.uklad["kolumny"] = max(1, min(MAKS, int(self.v_k.get())))
        except (tk.TclError, ValueError):
            return
        W, K = self.uklad["wiersze"], self.uklad["kolumny"]
        # pola poza siatką znikają, rozpiętość przycinana do siatki
        self.uklad["pola"] = [p for p in self.uklad["pola"] if p["r"] < W and p["c"] < K]
        for p in self.uklad["pola"]:
            p["rs"] = max(1, min(p.get("rs", 1), W - p["r"]))
            p["cs"] = max(1, min(p.get("cs", 1), K - p["c"]))
        self.zmieniono()
        self.przebuduj()

    def pole_w(self, r, c):
        """Pole szachownicy, które obejmuje komórkę (r, c) – także rozciągnięte z sąsiedniej."""
        for p in self.uklad["pola"]:
            if p["r"] <= r < p["r"] + p.get("rs", 1) and p["c"] <= c < p["c"] + p.get("cs", 1):
                return p
        return None

    def _pozniej(self):
        if self._po:
            self.after_cancel(self._po)
        self._po = self.after(250, self.przebuduj)

    def przebuduj(self):
        self._po = None
        for k in self.komorki:
            k.cv.destroy()
        for f in self.puste:
            f.destroy()
        self.komorki, self.puste = [], []
        W, K = self.uklad["wiersze"], self.uklad["kolumny"]
        edycja = bool(self.v_edycja.get())
        for p in self.uklad["pola"]:
            k = Komorka(self, p)
            k.cv.place(relx=p["c"] / K, rely=p["r"] / W, relwidth=p.get("cs", 1) / K, relheight=p.get("rs", 1) / W)
            if edycja:
                k.cv.configure(highlightthickness=2, highlightbackground="#f7d93a", highlightcolor="#f7d93a")
            self.komorki.append(k)
        if edycja:
            for r in range(W):
                for c in range(K):
                    if self.pole_w(r, c):
                        continue
                    f = tk.Frame(self.kontener, bg="#15171c", highlightthickness=1, highlightbackground="#555")
                    f.place(relx=c / K, rely=r / W, relwidth=1 / K, relheight=1 / W)
                    l = tk.Label(f, text="+\nkliknij, aby dodać tablicę", bg="#15171c", fg="#8a8f99",
                                 font=("Arial", 14))
                    l.place(relx=0.5, rely=0.5, anchor="center")
                    for wdg in (f, l):
                        wdg.bind("<Button-1>", lambda e, r=r, c=c: self.klik(r, c))
                    self.puste.append(f)
        self.update_idletasks()
        for k in self.komorki:
            try:
                k.zbuduj()
            except Exception:
                import traceback
                traceback.print_exc()
        if self._petla is None:
            self.petla()

    def petla(self):
        if not self.winfo_exists():
            return
        opozn = 200
        try:
            if time.monotonic() - self._t_stacji > 2:
                self._t_stacji = time.monotonic()
                self.sprawdz_stacje()
            opozn = min([k.tik() for k in self.komorki] or [200])
        except tk.TclError:
            opozn = 250
        except Exception:
            import traceback
            traceback.print_exc()
            opozn = 500
        finally:
            if self.winfo_exists():
                self._petla = self.after(max(5, int(opozn)), self.petla)

    # --- przenoszenie tablic (przeciąganie myszą w trybie edycji)
    def _komorka_pod(self, e):
        kx, ky = e.x_root - self.kontener.winfo_rootx(), e.y_root - self.kontener.winfo_rooty()
        W, K = self.uklad["wiersze"], self.uklad["kolumny"]
        kw, kh = max(1, self.kontener.winfo_width()), max(1, self.kontener.winfo_height())
        return max(0, min(W - 1, int(ky * W / kh))), max(0, min(K - 1, int(kx * K / kw)))

    def chwyc(self, cfg, e):
        self._chwyt = (cfg, self._komorka_pod(e), False) if self.v_edycja.get() else None

    def ciagnij(self, e):
        if getattr(self, "_chwyt", None):
            cfg, start, _ = self._chwyt
            if self._komorka_pod(e) != start:
                self._chwyt = (cfg, start, True)
                self.configure(cursor="fleur")

    def upusc(self, cfg, e):
        ch, self._chwyt = getattr(self, "_chwyt", None), None
        self.configure(cursor="")
        if not ch:
            return
        _, start, ruch = ch
        cel = self._komorka_pod(e)
        if not ruch or cel == start:
            self.klik(cfg["r"], cfg["c"])
            return
        # przesunięcie o tyle pól, o ile przesunięto mysz (pole rozciągnięte zachowuje rozmiar)
        self.przenies(cfg, cfg["r"] + cel[0] - start[0], cfg["c"] + cel[1] - start[1])

    def przenies(self, cfg, r, c):
        """Przenosi pole na (r, c). Zajęte miejsce: zamiana z polem tej samej wielkości, inaczej odmowa."""
        W, K = self.uklad["wiersze"], self.uklad["kolumny"]
        rs, cs = cfg.get("rs", 1), cfg.get("cs", 1)
        r, c = max(0, min(W - rs, r)), max(0, min(K - cs, c))
        if (r, c) == (cfg["r"], cfg["c"]):
            return False
        nowe = {(y, x) for y in range(r, r + rs) for x in range(c, c + cs)}
        inne = [p for p in self.uklad["pola"] if p is not cfg and any(
            (y, x) in nowe for y in range(p["r"], p["r"] + p.get("rs", 1))
            for x in range(p["c"], p["c"] + p.get("cs", 1)))]
        if inne:
            q = inne[0]
            if len(inne) == 1 and (q["r"], q["c"], q.get("rs", 1), q.get("cs", 1)) == (r, c, rs, cs):
                q["r"], q["c"] = cfg["r"], cfg["c"]          # zamiana miejscami
            else:
                self.bell()
                return False
        cfg["r"], cfg["c"] = r, c
        self.zmieniono()
        self.przebuduj()
        return True

    def klik(self, r, c):
        if not self.v_edycja.get():
            return
        p = self.pole_w(r, c)
        DialogPola(self, p or {"r": r, "c": c, "rs": 1, "cs": 1, "typ": "odjazdy", "styl": "klapki", "ust": {}},
                   nowe=p is None)

    def zatwierdz(self, cfg, nowe, usun=False):
        if not nowe:
            self.uklad["pola"] = [p for p in self.uklad["pola"] if not (p["r"] == cfg["r"] and p["c"] == cfg["c"])]
        if not usun:
            # pole rozciągnięte zabiera komórki – tablice, które tam były, znikają
            zaj = {(r, c) for r in range(cfg["r"], cfg["r"] + cfg["rs"]) for c in range(cfg["c"], cfg["c"] + cfg["cs"])}
            self.uklad["pola"] = [p for p in self.uklad["pola"] if not any(
                (r, c) in zaj for r in range(p["r"], p["r"] + p.get("rs", 1))
                for c in range(p["c"], p["c"] + p.get("cs", 1)))]
            self.uklad["pola"].append(cfg)
        self.zmieniono()
        self.przebuduj()

    def zamknij(self):
        niezap = sorted(set(self._robocze) | ({self.st_klucz} if self.zmiany else set()))
        if niezap:
            from tkinter import messagebox
            o = messagebox.askyesnocancel("Szachownica", "Niezapisane układy stacji: " + ", ".join(niezap) +
                                          (f".\n\nZapisać układ stacji {self.st_klucz}?" if self.zmiany else
                                           ".\n\nZamknąć bez zapisywania?"), parent=self)
            if o is None or (not self.zmiany and not o):
                return
            if self.zmiany and o and not self.zapisz_profil():
                return
        if self._petla:
            self.after_cancel(self._petla)
        if self.dzwiek:
            self.dzwiek.zamknij()
        self.destroy()


class DialogPola(tk.Toplevel):
    """Okienko: jaka tablica w polu i z jaką konfiguracją."""

    def __init__(self, okno, cfg, nowe):
        super().__init__(okno)
        self.okno, self.nowe = okno, nowe
        self.cfg = copy.deepcopy(cfg)
        self.cfg.setdefault("ust", {})
        self.title(f"Pole {cfg['r'] + 1}×{cfg['c'] + 1}")
        self.transient(okno)
        self.resizable(False, False)
        g = ttk.Frame(self, padding=10)
        g.pack(fill="both", expand=True)
        self.v_typ = tk.StringVar(value=dict(RODZAJE).get(self.cfg.get("typ"), "Odjazdy"))
        st0 = dict(style_rodzaju(self.cfg.get("typ", "odjazdy")))
        self.v_styl = tk.StringVar(value=st0.get(self.cfg.get("styl"), next(iter(st0.values()))))
        ttk.Label(g, text="Tablica").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        cb = ttk.Combobox(g, textvariable=self.v_typ, values=[t for _, t in RODZAJE], state="readonly", width=24)
        cb.grid(row=0, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.pola())
        ttk.Label(g, text="Styl").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        self.cb_styl = cb = ttk.Combobox(g, textvariable=self.v_styl, state="readonly", width=24)
        cb.grid(row=1, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.pola())
        W, K = okno.uklad["wiersze"], okno.uklad["kolumny"]
        ttk.Label(g, text="Zajmuje kolumn / wierszy").grid(row=2, column=0, sticky="e", padx=4, pady=3)
        f = ttk.Frame(g)
        f.grid(row=2, column=1, sticky="w")
        self.v_cs = tk.IntVar(value=self.cfg.get("cs", 1))
        self.v_rs = tk.IntVar(value=self.cfg.get("rs", 1))
        tk.Spinbox(f, from_=1, to=K - self.cfg["c"], textvariable=self.v_cs, width=3).pack(side="left")
        ttk.Label(f, text=" × ").pack(side="left")
        tk.Spinbox(f, from_=1, to=W - self.cfg["r"], textvariable=self.v_rs, width=3).pack(side="left")
        self.ramka = ttk.LabelFrame(g, text="Konfiguracja", padding=6)
        self.ramka.grid(row=3, column=0, columnspan=2, sticky="we", pady=(8, 4))
        przy = ttk.Frame(g)
        przy.grid(row=4, column=0, columnspan=2, sticky="e", pady=(6, 0))
        if not nowe:
            prz = ttk.Frame(g)
            prz.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
            ttk.Label(prz, text="Przenieś tablicę:").pack(side="left", padx=(0, 4))
            for txt, dr, dc in (("←", 0, -1), ("↑", -1, 0), ("↓", 1, 0), ("→", 0, 1)):
                ttk.Button(prz, text=txt, width=3, command=lambda dr=dr, dc=dc: self.przesun(dr, dc)) \
                    .pack(side="left", padx=1)
            ttk.Label(prz, text="  (albo przeciągnij myszą)", foreground="#666").pack(side="left")
        ttk.Button(przy, text="OK", command=self.ok).pack(side="right", padx=3)
        ttk.Button(przy, text="Anuluj", command=self.destroy).pack(side="right", padx=3)
        if not nowe:
            ttk.Button(przy, text="Usuń tablicę", command=self.usun).pack(side="left", padx=3)
        self.wart = {}
        self.pola()
        self.grab_set()

    def _typ(self):
        return {t: k for k, t in RODZAJE}[self.v_typ.get()]

    def _styl(self):
        st = style_rodzaju(self._typ())
        return {t: k for k, t in st}.get(self.v_styl.get(), st[0][0])

    def przesun(self, dr, dc):
        """Strzałki w okienku: przesuwa pole o jedno w danym kierunku (zapisuje zmiany z okienka)."""
        self._zbierz()
        oryg = next((p for p in self.okno.uklad["pola"]
                     if p["r"] == self.cfg["r"] and p["c"] == self.cfg["c"]), None)
        if oryg is None:
            return
        if self.okno.przenies(oryg, oryg["r"] + dr, oryg["c"] + dc):
            self.cfg["r"], self.cfg["c"] = oryg["r"], oryg["c"]
            self.title(f"Pole {self.cfg['r'] + 1}×{self.cfg['c'] + 1}")
            self.lift()

    def pola(self):
        self._zbierz()
        for w in self.ramka.winfo_children():
            w.destroy()
        self.wart = {}
        typ = self._typ()
        opisy = [t for _, t in style_rodzaju(typ)]
        self.cb_styl["values"] = opisy
        if self.v_styl.get() not in opisy:
            stary = {t: k for k, t in T.STYLE + STYLE_ZEGARA}.get(self.v_styl.get(), "klapki")
            nowy = T.styl_dla(typ, stary) if typ != "zegar" else ("analog" if stary == "analog" else "klapki")
            self.v_styl.set(dict(style_rodzaju(typ)).get(nowy, opisy[0]))
        st = self._styl()
        self._akt = (typ, st)
        if typ == "zegar":
            v = tk.IntVar(value=int(self.cfg["ust"].get("klapki", {}).get("dzwiek", 1)))
            if st == "klapki":
                ttk.Checkbutton(self.ramka, text="dźwięk klapek", variable=v).grid(row=0, column=0, sticky="w")
                self.wart["ust:dzwiek"] = v
            else:
                ttk.Label(self.ramka, text="(brak ustawień)").grid(row=0, column=0)
            return
        ust = copy.deepcopy(T.DOMYSLNE.get(st, {}))
        ust.update(self.cfg["ust"].get(st, {}))
        r = 0

        def wiersz(opis, widget):
            nonlocal r
            ttk.Label(self.ramka, text=opis).grid(row=r, column=0, sticky="e", padx=4, pady=2)
            widget.grid(row=r, column=1, sticky="w", pady=2)
            r += 1

        if typ == "peron":
            try:
                d = self.okno.app.dane_peronow(self.okno.zrodlo)
            except Exception:
                d = {"perony": []}
            perony = [p["peron"] for p in d.get("perony", [])]
            v_p = tk.StringVar(value=self.cfg.get("peron") or (perony[0] if perony else ""))
            v_t = tk.StringVar(value=self.cfg.get("tor", ""))
            cb_p = ttk.Combobox(self.ramka, textvariable=v_p, values=perony, width=6)
            cb_t = ttk.Combobox(self.ramka, textvariable=v_t, width=6)

            def tory(*a):
                t = next((p["tory"] for p in d.get("perony", []) if p["peron"] == v_p.get()), [])
                cb_t["values"] = t
                if t and v_t.get() not in t:
                    v_t.set(t[0])
            cb_p.bind("<<ComboboxSelected>>", tory)
            tory()
            wiersz("Peron", cb_p)
            wiersz("Tor", cb_t)
            v_tr = tk.StringVar(value="kilka najbliższych" if self.cfg.get("peron_tryb") == "lista"
                                else "pociąg przy peronie")
            wiersz("Pokaż", ttk.Combobox(self.ramka, textvariable=v_tr, state="readonly", width=20,
                                         values=("pociąg przy peronie", "kilka najbliższych")))
            self.wart.update(peron=v_p, tor=v_t, peron_tryb=v_tr)
            if st in T.ZEGAR_STYLU:
                klucz, dom = T.ZEGAR_STYLU[st]
                v_z = tk.StringVar(value=self.cfg.get(klucz, dom))
                wiersz("Zegar", ttk.Combobox(self.ramka, textvariable=v_z, state="readonly", width=8,
                                             values=("lewy", "prawy", "brak")))
                self.wart[klucz] = v_z
            if st in T.PRZEZ_STYLU:
                klucz, dom, wart = T.PRZEZ_STYLU[st]
                v_pz = tk.StringVar(value=dict(wart).get(self.cfg.get(klucz, dom), dict(wart)[dom]))
                wiersz("Przez", ttk.Combobox(self.ramka, textvariable=v_pz, state="readonly", width=12,
                                             values=[n for _, n in wart]))
                self.wart["przez:" + klucz] = v_pz
        pola = list(T.POLA.get(st, []))
        if typ == "peron":
            pola = [p for p in pola if p[0] not in ("wiersze", "na_modul", "panele", "cel")]
            if st == "lcd":
                pola = [("panele_peron", "moduły", 3, 8, 1)] + pola
            if st == "klapki":
                pola = [("cel_peron", "klapki kierunku (0 = auto)", 0, 40, 1)] + pola
        for k, opis, mn, mx, kr in pola:
            v = tk.IntVar(value=int(ust.get(k, mn)))
            wiersz(opis, tk.Spinbox(self.ramka, from_=mn, to=mx, increment=kr, textvariable=v, width=6))
            self.wart["ust:" + k] = v
        if st == "flipdot":
            v = tk.IntVar(value=int(ust.get("dzwiek", 1)))
            wiersz("", ttk.Checkbutton(self.ramka, text="dźwięk", variable=v))
            self.wart["ust:dzwiek"] = v
        if st == "klapki":
            for k, opis in (("dzwiek", "dźwięk"),) + ((("auto", "autodopasowanie"), ("zegar", "zegar"))
                                                      if typ != "peron" else ()):
                v = tk.IntVar(value=int(ust.get(k, 1)))
                wiersz("", ttk.Checkbutton(self.ramka, text=opis, variable=v))
                self.wart["ust:" + k] = v
        if r == 0:
            ttk.Label(self.ramka, text="(brak ustawień)").grid(row=0, column=0)

    def _zbierz(self):
        if not self.wart:
            return
        # pola w okienku należą do rodzaju i stylu, dla których je zbudowano – nie do nowo wybranych
        # (inaczej np. prędkość przewijania LED trafiałaby do ustawień Led-Matrix)
        typ, st = getattr(self, "_akt", (self._typ(), self._styl()))
        for k, v in self.wart.items():
            try:
                x = v.get()
            except tk.TclError:
                continue
            if k.startswith("ust:"):
                self.cfg["ust"].setdefault("klapki" if typ == "zegar" else st, {})[k[4:]] = int(x)
            elif k.startswith("przez:"):
                wart = next((w for kl, _, w in T.PRZEZ_STYLU.values() if kl == k[6:]), ())
                self.cfg[k[6:]] = {n: kk for kk, n in wart}.get(x, x)
            elif k == "peron_tryb":
                self.cfg[k] = "lista" if x == "kilka najbliższych" else "najblizszy"
            else:
                self.cfg[k] = x

    def ok(self):
        self._zbierz()
        self.cfg["typ"], self.cfg["styl"] = self._typ(), self._styl()
        try:
            self.cfg["cs"] = max(1, int(self.v_cs.get()))
            self.cfg["rs"] = max(1, int(self.v_rs.get()))
        except (tk.TclError, ValueError):
            pass
        self.destroy()
        self.okno.zatwierdz(self.cfg, self.nowe)

    def usun(self):
        self.destroy()
        self.okno.zatwierdz(self.cfg, False, usun=True)
