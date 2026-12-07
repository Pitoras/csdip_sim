"""Szachownica tablic: jedno okno podzielone na siatkę pól, w każdym polu dowolna tablica
(odjazdy, przyjazdy, peronowa) w dowolnym stylu i z własną konfiguracją. Pole może zajmować kilka
kolumn / wierszy. W trybie edycji kliknięcie pola otwiera okienko wyboru tablicy.

Układy zapisują się w dane/szachownica.json – osobno dla każdej stacji (plus układ domyślny).
Po zmianie stacji w oknie „Na żywo” szachownica sama wczytuje układ tej stacji.
"""
import copy
import json
import time
import tkinter as tk
from tkinter import ttk

import engine as E
import tablice_okno as T

PLIK = "szachownica.json"
RODZAJE = [("odjazdy", "Odjazdy"), ("przyjazdy", "Przyjazdy"), ("peron", "Peronowa (krawędziowa)")]
STYLE = [("klapki", "Klapkowa"), ("led", "LED"), ("lcd", "LCD"), ("tft", "TFT (tylko peronowa)")]


DOMYSLNY = "(domyślny)"


def pusty_uklad():
    return {"wiersze": 2, "kolumny": 2, "pola": []}


def wczytaj_plik():
    """{"uklady": {nazwa stacji | "(domyślny)": układ}}; stary plik z jednym układem → domyślny."""
    try:
        with open(f"{E.DANE}/{PLIK}", encoding="utf-8") as f:
            u = json.load(f)
    except (OSError, ValueError):
        u = {}
    if isinstance(u, dict) and "pola" in u:
        u = {"uklady": {DOMYSLNY: u}}
    if not isinstance(u, dict) or not isinstance(u.get("uklady"), dict):
        u = {"uklady": {}}
    u["uklady"].setdefault(DOMYSLNY, pusty_uklad())
    return u


class Komorka:
    """Jedno pole szachownicy z tablicą. Udaje przed tablicą okno (u, daj_dzwiek)."""

    def __init__(self, okno, cfg):
        self.okno, self.cfg, self.app = okno, cfg, okno.app
        self.u = copy.deepcopy(T.DOMYSLNE)
        for st, wart in (cfg.get("ust") or {}).items():
            self.u.setdefault(st, {}).update(wart)
        for k in ("peron", "tor", "peron_tryb", "tft_zegar"):
            if k in cfg:
                self.u[k] = cfg[k]
        self.typ = cfg.get("typ", "odjazdy")
        self.styl = cfg.get("styl", "klapki")
        if self.styl == "tft" and self.typ != "peron":
            self.styl = "led"
        self.u["typ"], self.u["styl"] = self.typ, self.styl
        self.cv = tk.Canvas(okno.kontener, highlightthickness=0, bg="#0a0a0a")
        self.cv.bind("<Button-1>", lambda e: okno.klik(cfg["r"], cfg["c"]))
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
        if self.typ == "peron":
            import peronowe
            self.tab = peronowe.KLASY[st](self, self.cv, self.u.setdefault(st, {}), self.u.get("peron", ""),
                                          self.u.get("tor", ""), self.u.get("peron_tryb", "najblizszy"))
        else:
            self.tab = T.KLASY[st](self, self.cv, self.typ, self.u[st])
        self.tab.dane = self.pobierz() or {"wiersze": [], "perony": [], "pociagi": []}
        self.tab.zbuduj(w, h)

    def pobierz(self):
        try:
            if self.typ == "peron":
                d = self.app.dane_peronow()
                klucz = json.dumps(d, sort_keys=True, default=str)
            else:
                d = self.app.dane_tablicy(self.typ)
                klucz = json.dumps(d.get("wiersze"), sort_keys=True, default=str) + str(d.get("demo"))
        except Exception as e:
            print("szachownica:", e)
            return None
        self.t, self.dane_s = time.monotonic(), klucz
        return d

    def tik(self):
        if not self.tab:
            return 200
        if time.monotonic() - self.t >= 5:
            stare = self.dane_s
            d = self.pobierz()
            if d is not None and self.dane_s != stare:
                self.tab.ustaw_dane(d)
        return self.tab.tik()


class OknoSzachownicy(tk.Toplevel):
    _monitor = T.OknoTablicy._monitor
    pelny_ekran_ = T.OknoTablicy.pelny_ekran
    daj_dzwiek = T.OknoTablicy.daj_dzwiek

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Tablice – szachownica")
        self.geometry("1400x800")
        self.configure(bg="#0a0a0a")
        self.plik = wczytaj_plik()
        stacja = self.stacja()
        self.nazwa = stacja if stacja in self.plik["uklady"] else DOMYSLNY
        self.uklad = self.plik["uklady"][self.nazwa]
        self._ost_stacja = stacja
        self.pasek = tk.Frame(self, bg="#222")
        self.pasek.pack(fill="x")
        op = dict(bg="#222", fg="white")
        # układy zapisane dla stacji
        tk.Label(self.pasek, text=" układ:", **op).pack(side="left")
        self.v_nazwa = tk.StringVar(value=self.nazwa)
        self.cb_uklad = ttk.Combobox(self.pasek, textvariable=self.v_nazwa, state="readonly", width=24)
        self.cb_uklad.pack(side="left")
        self.cb_uklad.bind("<<ComboboxSelected>>", lambda e: self.wczytaj(self.v_nazwa.get()))
        self.b_zapisz = tk.Button(self.pasek, command=self.zapisz_dla_stacji)
        self.b_zapisz.pack(side="left", padx=4, pady=2)
        tk.Button(self.pasek, text="Usuń układ", command=self.usun_uklad).pack(side="left", pady=2)
        self.v_auto = tk.IntVar(value=int(self.plik.get("auto", 1)))
        tk.Checkbutton(self.pasek, text="zmieniaj razem ze stacją", variable=self.v_auto, command=self.zapisz,
                       selectcolor="#444", activebackground="#333", activeforeground="white", **op) \
            .pack(side="left", padx=(6, 0))
        tk.Label(self.pasek, text="  │", bg="#222", fg="#666").pack(side="left")
        tk.Label(self.pasek, text=" wiersze:", **op).pack(side="left")
        self.v_w = tk.IntVar(value=self.uklad["wiersze"])
        tk.Spinbox(self.pasek, from_=1, to=8, textvariable=self.v_w, width=3, command=self.zmiana_siatki) \
            .pack(side="left")
        tk.Label(self.pasek, text=" kolumny:", **op).pack(side="left")
        self.v_k = tk.IntVar(value=self.uklad["kolumny"])
        tk.Spinbox(self.pasek, from_=1, to=8, textvariable=self.v_k, width=3, command=self.zmiana_siatki) \
            .pack(side="left")
        self.v_edycja = tk.IntVar(value=0 if self.uklad["pola"] else 1)
        tk.Checkbutton(self.pasek, text="edycja (kliknij pole, by wybrać tablicę)", variable=self.v_edycja,
                       command=self.przebuduj, selectcolor="#444", activebackground="#333",
                       activeforeground="white", **op).pack(side="left", padx=10)
        tk.Button(self.pasek, text="Pełny ekran (F11)", command=self.pelny_ekran).pack(side="right", padx=4, pady=2)
        self.kontener = tk.Frame(self, bg="#0a0a0a")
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
        self.odswiez_pasek()
        self.after(80, self.przebuduj)

    # --- pełny ekran: bez paska i bez edycji
    def pelny_ekran(self, wl=None):
        if (not self._fs if wl is None else wl):
            self.v_edycja.set(0)
        self.pelny_ekran_(wl)
        self._pozniej()

    # --- układy dla stacji
    def stacja(self):
        return (self.app.z.cfg.get("stacja_nazwa") or "").strip() if hasattr(self.app, "z") else ""

    def odswiez_pasek(self):
        nazwy = [DOMYSLNY] + sorted(k for k in self.plik["uklady"] if k != DOMYSLNY)
        self.cb_uklad["values"] = nazwy
        self.v_nazwa.set(self.nazwa)
        st = self.stacja()
        self.b_zapisz.configure(text=f"Zapisz dla stacji: {st}" if st else "Zapisz dla stacji (wybierz w „Na żywo”)",
                                state="normal" if st else "disabled")
        self.title(f"Tablice – szachownica – {self.nazwa}")

    def wczytaj(self, nazwa):
        if nazwa not in self.plik["uklady"]:
            return
        self.nazwa = nazwa
        self.uklad = self.plik["uklady"][nazwa]
        self.v_w.set(self.uklad["wiersze"])
        self.v_k.set(self.uklad["kolumny"])
        self.odswiez_pasek()
        self.zapisz()
        self.przebuduj()

    def zapisz_dla_stacji(self):
        st = self.stacja()
        if not st:
            return
        self.plik["uklady"][st] = copy.deepcopy(self.uklad)
        self.wczytaj(st)

    def usun_uklad(self):
        if self.nazwa == DOMYSLNY:
            self.plik["uklady"][DOMYSLNY] = pusty_uklad()
            self.wczytaj(DOMYSLNY)
            return
        from tkinter import messagebox
        if not messagebox.askyesno("Szachownica", f"Usunąć układ stacji „{self.nazwa}”?", parent=self):
            return
        del self.plik["uklady"][self.nazwa]
        self.wczytaj(DOMYSLNY)

    def sprawdz_stacje(self):
        """Stacja zmieniona w „Na żywo” – wczytaj jej układ (jeśli jest zapisany)."""
        st = self.stacja()
        if st != self._ost_stacja:
            self._ost_stacja = st
            # stacja bez własnego układu – domyślny (edycje nie nadpisują układu poprzedniej stacji)
            cel = st if st in self.plik["uklady"] else DOMYSLNY
            if self.v_auto.get() and cel != self.nazwa:
                self.wczytaj(cel)
            else:
                self.odswiez_pasek()

    def zapisz(self):
        self.plik["uklady"][self.nazwa] = self.uklad
        self.plik["auto"] = int(self.v_auto.get())
        try:
            E.zapisz_json(PLIK, self.plik)
        except OSError as e:
            print("szachownica:", e)

    def zmiana_siatki(self):
        try:
            self.uklad["wiersze"] = max(1, min(8, int(self.v_w.get())))
            self.uklad["kolumny"] = max(1, min(8, int(self.v_k.get())))
        except (tk.TclError, ValueError):
            return
        W, K = self.uklad["wiersze"], self.uklad["kolumny"]
        # pola poza siatką znikają, rozpiętość przycinana do siatki
        self.uklad["pola"] = [p for p in self.uklad["pola"] if p["r"] < W and p["c"] < K]
        for p in self.uklad["pola"]:
            p["rs"] = max(1, min(p.get("rs", 1), W - p["r"]))
            p["cs"] = max(1, min(p.get("cs", 1), K - p["c"]))
        self.zapisz()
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
        self.zapisz()
        self.przebuduj()

    def zamknij(self):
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
        self.v_styl = tk.StringVar(value=dict(STYLE).get(self.cfg.get("styl"), "Klapkowa"))
        ttk.Label(g, text="Tablica").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        cb = ttk.Combobox(g, textvariable=self.v_typ, values=[t for _, t in RODZAJE], state="readonly", width=24)
        cb.grid(row=0, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.pola())
        ttk.Label(g, text="Styl").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        cb = ttk.Combobox(g, textvariable=self.v_styl, values=[t for _, t in STYLE], state="readonly", width=24)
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
        st = {t: k for k, t in STYLE}[self.v_styl.get()]
        return "led" if st == "tft" and self._typ() != "peron" else st

    def pola(self):
        self._zbierz()
        for w in self.ramka.winfo_children():
            w.destroy()
        self.wart = {}
        typ, st = self._typ(), self._styl()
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
                d = self.okno.app.dane_peronow()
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
            if st == "tft":
                v_z = tk.StringVar(value=self.cfg.get("tft_zegar", "prawy"))
                wiersz("Zegar", ttk.Combobox(self.ramka, textvariable=v_z, state="readonly", width=8,
                                             values=("prawy", "lewy", "brak")))
                self.wart["tft_zegar"] = v_z
        pola = list(T.POLA.get(st, []))
        if typ == "peron":
            pola = [p for p in pola if p[0] not in ("wiersze", "na_modul", "panele", "cel")]
            if st == "lcd":
                pola = [("panele_peron", "moduły", 3, 8, 1)] + pola
        for k, opis, mn, mx, kr in pola:
            v = tk.IntVar(value=int(ust.get(k, mn)))
            wiersz(opis, tk.Spinbox(self.ramka, from_=mn, to=mx, increment=kr, textvariable=v, width=6))
            self.wart["ust:" + k] = v
        if st == "klapki":
            for k, opis in (("dzwiek", "dźwięk"),) + ((("auto", "autodopasowanie"),) if typ != "peron" else ()):
                v = tk.IntVar(value=int(ust.get(k, 1)))
                wiersz("", ttk.Checkbutton(self.ramka, text=opis, variable=v))
                self.wart["ust:" + k] = v
        if r == 0:
            ttk.Label(self.ramka, text="(brak ustawień)").grid(row=0, column=0)

    def _zbierz(self):
        if not self.wart:
            return
        typ, st = self._typ(), self._styl()
        for k, v in self.wart.items():
            try:
                x = v.get()
            except tk.TclError:
                continue
            if k.startswith("ust:"):
                self.cfg["ust"].setdefault(st, {})[k[4:]] = int(x)
            elif k == "peron_tryb":
                self.cfg[k] = "lista" if x == "kilka najbliższych" else "najblizszy"
            else:
                self.cfg[k] = x
        self.cfg["typ"], self.cfg["styl"] = typ, {t: k for k, t in STYLE}[self.v_styl.get()]

    def ok(self):
        self._zbierz()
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
