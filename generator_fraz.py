"""Generowanie fraz (nagrań fragmentów) w osobnym wątku, z paskiem postępu.

Zakresy:
  • wszystkie frazy – stałe zwroty, liczebniki, godziny, opóźnienia, zestawienie składu, nazwy wszystkich
    stacji oraz wszystko z rozkładów zapisanych w dane/rozklad (nazwy pociągów, linie, kategorie, tory),
  • frazy dla wybranej stacji – zwroty + to, co padnie w zapowiedziach jej pociągów: stacje, nazwy
    pociągów, symbole linii, kategorie i przewoźnicy, tory i perony (próbne komunikaty z rozkładu),
  • frazy bez nazw stacji – zwroty, liczebniki, godziny… oraz nazwy pociągów i linie z zapisanych rozkładów,
  • same nazwy stacji – wszystkie stacje z listy.
Przed startem pyta o potwierdzenie (ile fraz, ile znaków, jakim głosem); można przerwać.
"""
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import engine as E

TYTUL = "Generowanie fraz"
ZAKRESY = [
    ("wszystkie", "Wszystkie frazy (zwroty + nazwy wszystkich stacji)"),
    ("stacja", "Frazy dla wybranej stacji (zwroty + wszystko z jej rozkładu: stacje, pociągi, linie)"),
    ("bez_stacji", "Frazy bez nazw stacji (zwroty, liczebniki, godziny, pociągi i linie…)"),
    ("stacje", "Same nazwy stacji (wszystkie)"),
]


def _czas(s):
    s = int(max(0, s))
    if s >= 3600:
        return f"{s // 3600} h {s % 3600 // 60:02d} min"
    if s >= 60:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s} s"


class OknoGenerowania(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(TYTUL)
        self.resizable(False, False)
        self.transient(app)
        self.watek = None
        self.przerwij = threading.Event()
        g = ttk.Frame(self, padding=12)
        g.pack(fill="both", expand=True)
        self.v_zakres = tk.StringVar(value="wszystkie")
        for i, (k, t) in enumerate(ZAKRESY):
            ttk.Radiobutton(g, text=t, value=k, variable=self.v_zakres, command=self._stan).grid(
                row=i, column=0, columnspan=3, sticky="w", pady=1)
        ttk.Label(g, text="Stacja:").grid(row=4, column=0, sticky="e", padx=(22, 4), pady=(4, 0))
        self.v_stacja = tk.StringVar(value=app.z.cfg.get("stacja_nazwa", ""))
        self.cb_stacja = ttk.Combobox(g, textvariable=self.v_stacja, width=36)
        self.cb_stacja.grid(row=4, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self.cb_stacja.bind("<KeyRelease>", app._podpowiedz)
        kat = app._katalog()
        if kat.stacje:
            self.cb_stacja["values"] = [s["nazwa"] for s in kat.stacje[:200]]
        self.v_kraj = tk.BooleanVar(value=True)
        self.ch_kraj = ttk.Checkbutton(
            g, text="pociągi z rozkładu całego kraju (pobierany z API raz dziennie, kilka zapytań)",
            variable=self.v_kraj)
        self.ch_kraj.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.v_pomin = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="pomiń frazy już wygenerowane (i własne nagrania)", variable=self.v_pomin) \
            .grid(row=6, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Label(g, text=f"Głos: {app.lektor.silnik().etykieta()}",
                  foreground="#555").grid(row=7, column=0, columnspan=3, sticky="w", pady=(2, 6))
        ttk.Separator(g).grid(row=8, column=0, columnspan=3, sticky="we", pady=4)
        self.pasek = ttk.Progressbar(g, length=460, mode="determinate")
        self.pasek.grid(row=9, column=0, columnspan=3, sticky="we", pady=(4, 2))
        self.v_info = tk.StringVar(value="Wybierz zakres i kliknij „Generuj…”.")
        ttk.Label(g, textvariable=self.v_info).grid(row=10, column=0, columnspan=3, sticky="w")
        self.v_fraza = tk.StringVar()
        ttk.Label(g, textvariable=self.v_fraza, foreground="#555", width=64).grid(row=11, column=0, columnspan=3,
                                                                                  sticky="w")
        przy = ttk.Frame(g)
        przy.grid(row=12, column=0, columnspan=3, sticky="e", pady=(10, 0))
        self.b_start = ttk.Button(przy, text="Generuj…", command=self.start)
        self.b_start.pack(side="right", padx=3)
        self.b_stop = ttk.Button(przy, text="Przerwij", command=self.stop, state="disabled")
        self.b_stop.pack(side="right", padx=3)
        ttk.Button(przy, text="Zamknij", command=self.zamknij).pack(side="right", padx=3)
        self.protocol("WM_DELETE_WINDOW", self.zamknij)
        self._stan()

    def _stan(self):
        self.cb_stacja.configure(state="normal" if self.v_zakres.get() == "stacja" else "disabled")
        self.ch_kraj.configure(state="normal" if self.v_zakres.get() in ("wszystkie", "bez_stacji") else "disabled")

    # --- lista fraz
    def _wszystkie_stacje(self):
        return [s["nazwa"] for s in self.app._katalog().stacje]

    def _tablica_stacji(self, nazwa):
        """Tablica (rozkład) wybranej stacji: z okna „Na żywo”, z pamięci rozkładów albo z API."""
        import live
        kat = self.app._katalog()
        st = next((s for s in kat.stacje if s["nazwa"].lower() == nazwa.strip().lower()), None)
        if st is None:
            wyn = kat.szukaj(nazwa, 1)
            st = wyn[0] if wyn else None
        if st is None:
            raise ValueError(f"Nie znam stacji „{nazwa}”. Pobierz listę stacji w oknie „Na żywo”.")
        t = self.app.tablica_aktywna
        if t is None or int(t.sid) != int(st["id"]) or not t.postoje:
            t = live.Tablica(live.Klient(self.app.z.cfg.get("api_klucz", "")), int(st["id"]), log=lambda *a: None)
            t.wczytaj_rozklad()
        return t, st["nazwa"]

    def _tablice_zapisane(self):
        """Rozkłady z dysku i aktywny w oknie „Na żywo” (bez zapytań do API)."""
        import live
        tab = {t.sid: t for t in live.tablice_z_pamieci()}
        t = self.app.tablica_aktywna
        if t is not None and t.postoje:
            tab[t.sid] = t
        return list(tab.values())

    @staticmethod
    def _probne(tablice, cfg):
        import live
        zap = []
        for t in tablice:
            zap += live.zapowiedzi_probne(t, cfg)
        return zap

    def _lista(self):
        zakres = self.v_zakres.get()
        z = self.app.z
        if zakres == "stacje":
            z_rozkl = [n for t in self._tablice_zapisane() for n in t.nazwy.values() if n]
            return [("stacje", s) for s in dict.fromkeys(self._wszystkie_stacje() + z_rozkl)]
        if zakres == "stacja":
            t, nazwa = self._tablica_stacji(self.v_stacja.get())
            stacje = sorted({n for n in t.nazwy.values() if n} | {nazwa})
            return E.lista_fragmentow(z, stacje, zapowiedzi=self._probne([t], z.cfg))
        import live
        tablice = self._tablice_zapisane()
        zap = self._probne(tablice, z.cfg)
        tory = {v for t in tablice for p in t.postoje.values() for v in (p.tor_p, p.tor_o) if v}
        perony = {v for t in tablice for p in t.postoje.values() for v in (p.peron_p, p.peron_o) if v}
        st_kraj = []
        zrodla = [f"zapisane rozkłady stacji: {len(tablice)}"] if tablice else []
        if self.v_kraj.get():
            try:
                self.app.ui(lambda: self.v_info.set("Pobieram rozkład całego kraju…"))
                j = live.rozklad_kraju(live.Klient(z.cfg.get("api_klucz", "")),
                                       log=lambda m: self.app.ui(lambda m=m: self.v_info.set(m)))
                zap_k, tory_k, st_kraj, perony_k = live.dane_kraju(j, z.cfg)
                zap += zap_k
                tory |= set(tory_k)
                perony |= set(perony_k)
                zrodla.insert(0, f"rozkład krajowy: {len(j.get('routes', []))} pociągów")
            except Exception as e:
                zrodla.insert(0, f"rozkład krajowy niedostępny ({e})")
        self._zrodla = "; ".join(zrodla) or "brak rozkładów – bez nazw pociągów i linii"
        if zakres == "bez_stacji":
            wszystkie = set(self._wszystkie_stacje()) | set(st_kraj)
            for t in tablice:
                wszystkie |= set(t.nazwy.values())
            return E.lista_fragmentow(z, [], zapowiedzi=zap, pomin=wszystkie, tory=tory, perony=perony)
        stacje = list(dict.fromkeys(self._wszystkie_stacje() + st_kraj
                                    + [n for t in tablice for n in t.nazwy.values() if n]))
        return E.lista_fragmentow(z, stacje, zapowiedzi=zap, tory=tory, perony=perony)

    # --- start / praca
    def start(self):
        zakres = self.v_zakres.get()
        if zakres in ("wszystkie", "stacje") and not self.app._katalog().stacje:
            if not messagebox.askyesno(TYTUL, "Nie ma pobranej listy stacji (okno „Na żywo” → Pobierz listę stacji)."
                                              "\nKontynuować bez nazw stacji?", parent=self):
                return
        if zakres == "stacja" and not self.v_stacja.get().strip():
            messagebox.showinfo(TYTUL, "Wybierz stację z listy.", parent=self)
            return
        self.b_start.configure(state="disabled")
        self.v_info.set("Przygotowuję listę fraz…")

        def przygotuj():
            try:
                lista = self._lista()
            except Exception as e:
                self.app.ui(lambda m=str(e): (messagebox.showerror(TYTUL, m, parent=self),
                                              self.b_start.configure(state="normal"),
                                              self.v_info.set("")))
                return
            self.app.ui(lambda: self._potwierdz(lista))
        threading.Thread(target=przygotuj, daemon=True).start()

    def _potwierdz(self, lista):
        if not self.winfo_exists():
            return
        lektor = self.app.lektor
        teksty = [t for _, t in lista]
        do_zrobienia = [t for t in teksty if lektor.stan(t) == "brak"] if self.v_pomin.get() else teksty
        opis = dict(ZAKRESY)[self.v_zakres.get()]
        if self.v_zakres.get() == "stacja":
            opis += f": {self.v_stacja.get().strip()}"
        elif self.v_zakres.get() in ("wszystkie", "bez_stacji"):
            opis += f"\nPociągi, linie i tory z: {getattr(self, '_zrodla', '–')}"
        if not do_zrobienia:
            messagebox.showinfo(TYTUL, f"{opis}\n\nWszystkie {len(teksty)} frazy są już wygenerowane.", parent=self)
            self.b_start.configure(state="normal")
            self.v_info.set("Nic do zrobienia.")
            return
        znaki = sum(len(t) for t in do_zrobienia)
        etyk = lektor.silnik().etykieta()
        if not messagebox.askyesno(
                TYTUL, f"{opis}\n\nDo wygenerowania: {len(do_zrobienia)} z {len(teksty)} fraz "
                       f"(ok. {format(znaki, ',').replace(',', ' ')} znaków)\nGłos: {etyk}\n\n"
                       "Płatne silniki (ElevenLabs, Polly) liczą znaki – to zużyje limit konta.\n"
                       "Na pewno wygenerować?", parent=self):
            self.b_start.configure(state="normal")
            self.v_info.set("Anulowano.")
            return
        self.przerwij.clear()
        self.b_stop.configure(state="normal")
        self.pasek.configure(maximum=len(do_zrobienia), value=0)
        self.watek = threading.Thread(target=self._praca, args=(do_zrobienia,), daemon=True)
        self.watek.start()

    def _praca(self, frazy):
        lektor, n = self.app.lektor, len(frazy)
        t0 = time.monotonic()
        bledy = 0
        for i, t in enumerate(frazy, 1):
            if self.przerwij.is_set():
                break
            self.app.ui(lambda t=t: self.v_fraza.set(f"„{t[:70]}”"))
            try:
                lektor.kawalki([t])
            except Exception as e:
                bledy += 1
                if bledy >= 5 and bledy == i:           # od początku same błędy – nie ma sensu ciągnąć
                    self.app.ui(lambda m=str(e): messagebox.showerror(TYTUL, f"Synteza nie działa:\n{m}",
                                                                      parent=self))
                    break
            minelo = time.monotonic() - t0
            zostalo = minelo / i * (n - i)
            self.app.ui(lambda i=i, z=zostalo: self._postep(i, n, z))
        koniec = time.monotonic() - t0
        przerw = self.przerwij.is_set()
        self.app.ui(lambda: self._koniec(n, koniec, bledy, przerw))

    def _postep(self, i, n, zostalo):
        if not self.winfo_exists():
            return
        self.pasek.configure(value=i)
        self.v_info.set(f"{i} / {n} fraz ({i * 100 // n}%) – do końca ok. {_czas(zostalo)}")

    def _koniec(self, n, czas, bledy, przerw):
        self.app.odswiez_fragmenty()
        if not self.winfo_exists():
            return
        self.b_start.configure(state="normal")
        self.b_stop.configure(state="disabled")
        self.v_fraza.set("")
        txt = ("Przerwano" if przerw else "Gotowe") + f" po {_czas(czas)}"
        if bledy:
            txt += f", błędy: {bledy} (szczegóły w konsoli)"
        self.v_info.set(txt)
        self.app.status(f"Generowanie fraz: {txt}")

    def stop(self):
        if self.watek and self.watek.is_alive():
            self.przerwij.set()
            self.v_info.set("Przerywam po bieżącej frazie…")

    def zamknij(self):
        if self.watek and self.watek.is_alive():
            if not messagebox.askyesno(TYTUL, "Generowanie trwa. Przerwać i zamknąć?", parent=self):
                return
            self.przerwij.set()
        self.destroy()
