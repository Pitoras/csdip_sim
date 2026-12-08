"""Szachownica tablic: jedno okno podzielone na siatkę pól, w każdym polu dowolna tablica
(odjazdy, przyjazdy, peronowa) w dowolnym stylu i z własną konfiguracją. Pole może zajmować kilka
kolumn / wierszy. W trybie edycji kliknięcie pola otwiera okienko wyboru tablicy, a przeciągnięcie myszą
przenosi tablicę na inne pole (zajęte pole tej samej wielkości – zamiana miejscami). Oprócz tablic pole
może zawierać zegar: klapkowy w stylu Pragotronu albo analogowy.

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
RODZAJE = [("odjazdy", "Odjazdy"), ("przyjazdy", "Przyjazdy"), ("peron", "Peronowa (krawędziowa)"),
           ("zegar", "Zegar")]
STYLE_ZEGARA = [("klapki", "Klapkowy (Pragotron)"), ("analog", "Analogowy (tarcza)")]


def style_rodzaju(typ):
    """[(klucz, opis)] stylów dostępnych dla rodzaju pola."""
    if typ == "zegar":
        return STYLE_ZEGARA
    return [(k, dict(T.STYLE)[k]) for k in T.style_typu(typ)]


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
        for k in ("peron", "tor", "peron_tryb", "tft_zegar", "klapki_zegar", "lcd1w_zegar",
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
        self.cv = tk.Canvas(okno.kontener, highlightthickness=0, bg="#0a0a0a")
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
        cv.configure(bg="#0a0a0a")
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
        self.zapisz()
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
