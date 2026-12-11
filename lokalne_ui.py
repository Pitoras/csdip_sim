"""Zakładka „Tablice” w oknie głównym: własny rozkład jazdy (dane lokalne) dla tablic i automatu zapowiedzi."""
import copy
import os
import traceback
import tkinter as tk
from datetime import date, datetime
from tkinter import ttk, messagebox, filedialog

import engine as E
import live as L
import lokalne

KOLUMNY = [("przyj", "Przyjazd", 70), ("odj", "Odjazd", 70), ("kat", "Kat.", 50), ("numer", "Numer", 70),
           ("nazwa", "Nazwa", 110), ("przew", "Przewoźnik", 80), ("ze", "Ze stacji", 150), ("do", "Do stacji", 150),
           ("przez", "Przez", 230), ("peron", "Peron", 50), ("tor", "Tor", 45), ("opozn", "Opóźn.", 55),
           ("odwolany", "Odwołany", 70)]


class DialogPociagu(tk.Toplevel):
    def __init__(self, panel, r, tytul, ok):
        super().__init__(panel)
        self.title(tytul)
        self.transient(panel.winfo_toplevel())
        self.resizable(False, False)
        self.ok_fn = ok
        z = panel.app.z
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both")
        self.v = {}
        opisy = {"przyj": "Przyjazd (HH:MM, puste = zaczyna bieg)", "odj": "Odjazd (HH:MM, puste = kończy bieg)",
                 "kat": "Kategoria", "numer": "Numer", "nazwa": "Nazwa pociągu", "przew": "Przewoźnik (kod)",
                 "ze": "Ze stacji (początkowa)", "do": "Do stacji (docelowa)",
                 "przez": "Przez (po przecinku; dla kończącego bieg – stacje przed naszą)",
                 "peron": "Peron", "tor": "Tor", "opozn": "Opóźnienie [min]", "odwolany": "Odwołany"}
        for i, k in enumerate(lokalne.POLA):
            ttk.Label(f, text=opisy[k]).grid(row=i, column=0, sticky="e", padx=(0, 6), pady=2)
            if k == "odwolany":
                v = tk.BooleanVar(value=bool(r.get(k)))
                w = ttk.Checkbutton(f, variable=v)
            elif k in ("kat", "przew"):
                v = tk.StringVar(value=str(r.get(k) or ""))
                wart = sorted(x for x in (z.kategorie if k == "kat" else z.przewoznicy) if not x.startswith("_"))
                w = ttk.Combobox(f, textvariable=v, values=wart, width=12)
            else:
                v = tk.StringVar(value=", ".join(r.get(k) or []) if k == "przez" else str(r.get(k, "") or ""))
                w = ttk.Entry(f, textvariable=v, width=60 if k == "przez" else (8 if k in (
                    "przyj", "odj", "peron", "tor", "opozn") else 30))
            w.grid(row=i, column=1, sticky="w", pady=2)
            self.v[k] = v
        b = ttk.Frame(f)
        b.grid(row=len(lokalne.POLA), column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(b, text="OK", command=self.ok).pack(side="left", padx=4)
        ttk.Button(b, text="Anuluj", command=self.destroy).pack(side="left")
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def ok(self):
        r = {k: v.get() for k, v in self.v.items()}
        r["przez"] = [s.strip() for s in str(r["przez"]).split(",") if s.strip()]
        for k in ("przyj", "odj"):
            if r[k].strip() and not lokalne._hm(r[k]):
                messagebox.showerror("Rozkład", f"Zła godzina: {r[k]} (wpisz HH:MM)", parent=self)
                return
            t = lokalne._hm(r[k])
            r[k] = t.strftime("%H:%M") if t else ""
        if not r["przyj"] and not r["odj"]:
            messagebox.showerror("Rozkład", "Podaj przyjazd albo odjazd.", parent=self)
            return
        self.destroy()
        self.ok_fn(lokalne.popraw({"pociagi": [r]})["pociagi"][0])


class PanelTablic(ttk.Frame):
    """Edytor własnego rozkładu + tablice i automat zapowiedzi na danych lokalnych."""

    def __init__(self, rodzic, app):
        super().__init__(rodzic)
        self.app, self.z = app, app.z
        self.plik = self.z.cfg.get("lokalne_plik") or lokalne.PLIK
        self.dane = lokalne.wczytaj(self.plik)
        if not self.dane["pociagi"] and not os.path.exists(self.plik):
            self.dane = lokalne.przyklad()
        self.zmiany = False
        self._tablica = None
        self._dzien = None
        self.planer = L.Planer(self.z.cfg)
        self.automat_wl = False

        g = ttk.Frame(self)
        g.pack(fill="x", padx=6, pady=(6, 2))
        ttk.Label(g, text="Stacja:").pack(side="left")
        self.v_stacja = tk.StringVar(value=self.dane["stacja"])
        e = ttk.Entry(g, textvariable=self.v_stacja, width=30)
        e.pack(side="left", padx=(4, 12))
        self.v_stacja.trace_add("write", lambda *a: self._zmiana())
        self.v_cykl = tk.BooleanVar(value=bool(self.dane.get("cykl", True)))
        ttk.Checkbutton(g, text="Cykl dobowy (codziennie)",
                        variable=self.v_cykl, command=self._zmiana).pack(side="left")
        for t, fn in (("Zapisz jako…", self.zapisz_jako), ("Zapisz", self.zapisz), ("Wczytaj…", self.wczytaj),
                      ("Nowy", self.nowy)):
            ttk.Button(g, text=t, command=fn).pack(side="right", padx=2)
        self.l_plik = ttk.Label(self, foreground="#555")
        self.l_plik.pack(fill="x", padx=8)

        s = ttk.Frame(self)
        s.pack(fill="both", expand=True, padx=6, pady=4)
        self.tv = ttk.Treeview(s, columns=[k for k, _, _ in KOLUMNY], show="headings", selectmode="extended")
        for k, n, w in KOLUMNY:
            self.tv.heading(k, text=n)
            self.tv.column(k, width=w, anchor="w" if k in ("nazwa", "ze", "do", "przez") else "center")
        sb = ttk.Scrollbar(s, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.tag_configure("odw", background="#fbe9e9")
        self.tv.tag_configure("teraz", background="#e8f3e8")
        self.tv.bind("<Double-1>", lambda e: self.edytuj())
        self.tv.bind("<Delete>", lambda e: self.usun())

        d = ttk.Frame(self)
        d.pack(fill="x", padx=6, pady=(0, 6))
        for t, fn in (("+ Dodaj pociąg", self.dodaj), ("Edytuj", self.edytuj), ("Duplikuj", self.duplikuj),
                      ("Usuń", self.usun), ("Opóźnienie +5", lambda: self.opoznij(5)),
                      ("−5", lambda: self.opoznij(-5)), ("Odwołaj / przywróć", self.odwolaj)):
            ttk.Button(d, text=t, command=fn).pack(side="left", padx=2)
        self.v_auto = tk.BooleanVar(value=False)
        ttk.Checkbutton(d, text="AUTOMAT zapowiedzi (dane lokalne)", variable=self.v_auto,
                        command=self.przelacz_auto).pack(side="right", padx=6)
        self.b_tab = tk.Button(d, text="🖥  Tablice", font=("Segoe UI", 10, "bold"), bg="#1d4f91", fg="white",
                               activebackground="#2b67b5", activeforeground="white", relief="flat", padx=12,
                               command=lambda: self.app.pokaz_menu_tablic(self.b_tab, "lokalne"))
        self.b_tab.pack(side="right", padx=6)

        self.odswiez()
        self.after(5000, self.zegar)

    # --- dane
    def _zmiana(self):
        self.dane["stacja"] = self.v_stacja.get()
        self.dane["cykl"] = bool(self.v_cykl.get())
        self.zmiany = True
        self._tablica = None
        self._etykieta()

    def _etykieta(self):
        self.l_plik.configure(text=f"Plik: {self.plik}" + ("  •  niezapisane zmiany" if self.zmiany else "")
                              + f"  •  pociągów: {len(self.dane['pociagi'])}")

    def tablica(self):
        """live.Tablica z własnego rozkładu – przebudowywana po zmianie danych i o północy."""
        if self._tablica is None or self._dzien != date.today():
            stary = self._tablica
            self._tablica = lokalne.zbuduj(self.dane)
            self._dzien = date.today()
            if stary is not None:                     # zachowujemy potwierdzenia stanów tablic
                self._tablica.__dict__["_stabilne"] = stary.__dict__.get("_stabilne", {})
        return self._tablica

    def odswiez(self):
        sel = set(self.tv.selection())
        self.tv.delete(*self.tv.get_children())
        kl = lambda ir: (ir[1].get("odj") or ir[1].get("przyj") or "99:99")
        for i, r in sorted(enumerate(self.dane["pociagi"]), key=kl):
            w = []
            for k, _, _ in KOLUMNY:
                v = r.get(k)
                w.append(", ".join(v) if k == "przez" else ("tak" if v else "") if k == "odwolany" else
                         (f"+{v}" if v else "") if k == "opozn" else v)
            self.tv.insert("", "end", iid=str(i), values=w, tags=("odw",) if r.get("odwolany") else ())
        for i in sel:
            if self.tv.exists(i):
                self.tv.selection_add(i)
        self._etykieta()

    def _zmieniono(self):
        self.zmiany = True
        self._tablica = None
        self.odswiez()
        self.autozapis()

    def autozapis(self):
        """Roboczy rozkład zapisuje się sam (dane/rozklad_lokalny.json), plik „Zapisz jako” – na żądanie."""
        if self.plik == lokalne.PLIK:
            try:
                lokalne.zapisz(self.dane, self.plik)
                self.zmiany = False
                self._etykieta()
            except OSError as e:
                print("rozkład lokalny:", e)

    def wybrane(self):
        return [int(i) for i in self.tv.selection()]

    def dodaj(self):
        DialogPociagu(self, {"przyj": "", "odj": datetime.now().strftime("%H:%M")}, "Nowy pociąg",
                      lambda r: (self.dane["pociagi"].append(r), self._zmieniono()))

    def edytuj(self):
        w = self.wybrane()
        if not w:
            return
        i = w[0]

        def ok(r):
            self.dane["pociagi"][i] = r
            self._zmieniono()
        DialogPociagu(self, self.dane["pociagi"][i], "Edycja pociągu", ok)

    def duplikuj(self):
        for i in self.wybrane():
            self.dane["pociagi"].append(copy.deepcopy(self.dane["pociagi"][i]))
        self._zmieniono()

    def usun(self):
        w = self.wybrane()
        if w and messagebox.askyesno("Rozkład", f"Usunąć {len(w)} pociąg(ów)?", parent=self):
            for i in sorted(w, reverse=True):
                del self.dane["pociagi"][i]
            self._zmieniono()

    def opoznij(self, d):
        for i in self.wybrane():
            r = self.dane["pociagi"][i]
            r["opozn"] = max(0, int(r.get("opozn") or 0) + d)
        self._zmieniono()

    def odwolaj(self):
        for i in self.wybrane():
            r = self.dane["pociagi"][i]
            r["odwolany"] = not r.get("odwolany")
        self._zmieniono()

    # --- pliki
    def nowy(self):
        if messagebox.askyesno("Rozkład", "Wyczyścić rozkład (nowy, pusty)?", parent=self):
            self.dane = lokalne.pusty()
            self.v_stacja.set("")
            self.plik = lokalne.PLIK
            self._zmieniono()

    def wczytaj(self):
        p = filedialog.askopenfilename(parent=self, title="Wczytaj rozkład", initialdir=E.DANE,
                                       filetypes=[("Rozkład (JSON)", "*.json"), ("Wszystkie", "*.*")])
        if not p:
            return
        self.dane = lokalne.wczytaj(p)
        self.plik = p
        self.z.cfg["lokalne_plik"] = p
        self.z.zapisz_cfg()
        self.v_stacja.set(self.dane["stacja"])
        self.v_cykl.set(bool(self.dane.get("cykl", True)))
        self.zmiany = False
        self._tablica = None
        self.odswiez()

    def zapisz(self):
        try:
            lokalne.zapisz(self.dane, self.plik)
        except OSError as e:
            messagebox.showerror("Rozkład", str(e), parent=self)
            return
        self.zmiany = False
        self._etykieta()
        self.app.status(f"Zapisano rozkład: {self.plik}")

    def zapisz_jako(self):
        p = filedialog.asksaveasfilename(parent=self, title="Zapisz rozkład jako", initialdir=E.DANE,
                                         defaultextension=".json", filetypes=[("Rozkład (JSON)", "*.json")],
                                         initialfile=(self.dane["stacja"] or "rozklad") + ".json")
        if p:
            self.plik = p
            self.z.cfg["lokalne_plik"] = p
            self.z.zapisz_cfg()
            self.zapisz()

    # --- automat zapowiedzi na danych lokalnych
    def przelacz_auto(self):
        if self.v_auto.get():
            self.planer = L.Planer(self.z.cfg)
            self.automat_wl = True
            self.app.dziennik("AUTOMAT (dane lokalne) włączony")
        else:
            self.automat_wl = False
            n = self.app.glosnik.usun_auto()
            self.app.dziennik("AUTOMAT (dane lokalne) wyłączony" + (f" – usunięto {n} z kolejki" if n else ""))

    def zegar(self):
        try:
            if self.automat_wl:
                t, teraz = self.tablica(), datetime.now()
                limit = int(self.z.cfg.get("auto_waznosc_s", 120) or 120)
                for zd in self.planer.zadania(t, teraz):
                    self.planer.wykonane(zd)
                    t0 = datetime.now()
                    waz = (lambda t0=t0: ("pomin", "automat wyłączony") if not self.automat_wl else
                           ("pomin", f"czekała w kolejce ponad {limit} s")
                           if (datetime.now() - t0).total_seconds() > limit else ("ok", None))
                    if zd.postoj is None:
                        zp = E.Zapowiedz(typ=zd.typ)
                        nazwa = f"{zd.opis} – {self.z.szablony.get(zd.typ, {}).get('nazwa')}"
                        self.app.glosnik.dodaj(nazwa, lambda zp=zp: self.app.audio(zp, None), waz, auto=True)
                    else:
                        p = zd.postoj
                        prog = int(self.z.cfg.get("auto_prog_opoznienia", 5) or 5)
                        typ = L.typ_dla(p, zd.typ, prog) if zd.typ in ("wjazd", "odjazd", "opoznienie",
                                                                       "odwolanie") else zd.typ
                        zp = L.do_zapowiedzi(p, typ, self.z.cfg, t.wielu_przewoznikow(p.kategoria))
                        self.app.glosnik.dodaj(f"{zd.opis} – {p.etykieta()}", lambda zp=zp: self.app.audio(zp, None),
                                               waz, klucz=p.klucz, auto=True)
        except Exception as e:
            traceback.print_exc()
            self.app.dziennik(f"BŁĄD automatu (dane lokalne): {e}", blad=True)
        self.after(5000, self.zegar)
