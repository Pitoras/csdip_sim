"""CSDIP Sim – główne okno (formularz zapowiedzi), wzory wg Ipi-9."""
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from datetime import datetime
import time
import traceback
import webbrowser

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import audio as A
import engine as E
import slowa as S
import tts as T

from wersja import WERSJA

TYTUL = "CSDIP Sim"
GITHUB = "https://github.com/Pitoras/csdip_sim"
AUTOR = "Piotr Lenartowicz – Pitoras"

GRUPY = [
    ("Podstawowe", ["wjazd_poczatkowa", "wjazd_posrednia", "wjazd_koncowa", "wjazd_wysiadanie", "stoi", "odjazd"]),
    ("Opóźnienia", ["opoznienie", "podstawienie_opoznione", "opoznienie_skomunikowany", "wjazd_opozniony_posrednia",
                    "wjazd_opozniony_koncowa", "wjazd_opozniony_inny_peron", "odjazd_opozniony"]),
    ("Zmiany i odwołania", ["zmiana_toru", "odwolanie", "odwolanie_przyjazdu", "skonczyl_bieg", "kz_odcinek",
                            "przejazd"]),
    ("Inne", ["przesiadka", "dodatkowy", "najblizszy", "brak_gastronomii", "zmiana_zestawienia", "wlasny"]),
    ("Cykliczne i pogodowe", ["bagaz", "monitoring", "zakaz_palenia", "upal", "mroz"]),
]


def otworz(sciezka):
    try:
        if sys.platform == "win32":
            os.startfile(sciezka)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", sciezka])
        else:
            subprocess.Popen(["xdg-open", sciezka])
    except Exception as e:
        messagebox.showerror(TYTUL, str(e))


# ------------------------------------------------------------------ kolejka mówienia

class Glosnik(threading.Thread):
    """Jedna kolejka do głośnika – zapowiedzi nigdy nie nakładają się na siebie."""

    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.q = queue.Queue()
        self.odtw = A.Odtwarzacz()
        self._koniec = 0.0                 # chwila końca ostatniej zapowiedzi (time.monotonic)
        self._stop = threading.Event()

    def _odczekaj(self):
        """Odstęp od poprzedniej zapowiedzi (odstep_zapowiedzi_s); synteza, która trwała, wlicza się w odstęp.
        Przerywane przez stop()."""
        try:
            odst = float(self.app.z.cfg.get("odstep_zapowiedzi_s", 3) or 0)
        except (TypeError, ValueError):
            odst = 3.0
        zostalo = self._koniec + odst - time.monotonic()
        if zostalo > 0:
            self._stop.clear()
            self._stop.wait(zostalo)

    def _sprawdz(self, waznosc, opis, fn):
        """Ważność zapowiedzi z kolejki: (opis, fn) do wygłoszenia albo None, gdy już nieaktualna."""
        if waznosc is None:
            return opis, fn
        try:
            stan, dane = waznosc()
        except Exception as e:
            stan, dane = "pomin", f"błąd sprawdzania ważności ({e})"
        if stan == "pomin":
            self.app.ui(lambda o=opis, d=dane: self.app.dziennik(f"✖ Pominięto (nieaktualna: {d}) – {o}"))
            return None
        if stan == "zmiana":
            nowy_opis, nowe_fn = dane
            self.app.ui(lambda o=opis, n=nowy_opis: self.app.dziennik(f"↻ Zaktualizowano przed wygłoszeniem: {o} → {n}"))
            return nowy_opis, nowe_fn
        return opis, fn

    def run(self):
        while True:
            opis, fn, waznosc, klucz, auto = self.q.get()
            try:
                # 1) czy zapowiedź jest jeszcze aktualna (kolejka mogła urosnąć, stacja / stan pociągu się zmienić)
                spr = self._sprawdz(waznosc, opis, fn)
                if spr is None:
                    continue
                opis, fn = spr
                self.app.ui(lambda o=opis: self.app.status(f"Przygotowuję: {o}"))
                tekst, a = fn()
                # 2) i jeszcze raz tuż przed głośnikiem – synteza mogła trwać
                if waznosc is not None:
                    spr = self._sprawdz(waznosc, opis, fn)
                    if spr is None:
                        continue
                    if spr[1] is not fn:
                        opis, fn = spr
                        tekst, a = fn()
                self.app.ui(lambda t=tekst, o=opis: self.app.dziennik(f"▶ {o}: {t}"))
                self.app.ui(lambda o=opis: self.app.status(f"Mówię: {o}"))
                self.app.ui(lambda k=klucz: self.app.mowi(k))
                self._anuluj = False
                self._odczekaj()
                if self._anuluj:                  # „Stop” w trakcie odstępu – ta też nie leci
                    continue
                if waznosc is not None and self._sprawdz(waznosc, opis, fn) is None:
                    continue                      # np. automat wyłączony w trakcie odstępu
                self.teraz_auto = auto
                self.odtw.graj(a)
                self._koniec = time.monotonic()
            except Exception as e:
                traceback.print_exc()
                msg = f"{type(e).__name__}: {e}"
                self.app.ui(lambda m=msg: self.app.dziennik("BŁĄD syntezy/odtwarzania: " + m, blad=True))
            finally:
                self.teraz_auto = False
                self.app.ui(lambda: self.app.status(""))
                self.app.ui(lambda: self.app.mowi(None))
                self.app.ui(self.app.odswiez_fragmenty)

    def dodaj(self, opis, fn, waznosc=None, klucz=None, auto=False):
        """waznosc() -> ("ok", None) | ("pomin", powód) | ("zmiana", (nowy_opis, nowe_fn))"""
        import live
        live.dziennik(f"KOLEJKA + {opis}")
        self.q.put((opis, fn, waznosc, klucz, auto))

    def usun_auto(self):
        """Wyłączenie automatu: z kolejki wypadają zapowiedzi automatu (ręczne zostają), a jeśli właśnie
        leci zapowiedź automatu – milknie. Zwraca liczbę usuniętych."""
        zostaw, n = [], 0
        try:
            while True:
                el = self.q.get_nowait()
                if el[4]:
                    n += 1
                else:
                    zostaw.append(el)
        except queue.Empty:
            pass
        for el in zostaw:
            self.q.put(el)
        self._stop.set()
        if getattr(self, "teraz_auto", False):
            self.odtw.stop()
            n += 1
        return n

    def stop(self):
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass
        self._anuluj = True
        self._stop.set()
        self.odtw.stop()


# ------------------------------------------------------------------ okno główne

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.z = E.Zasoby()
        import live as _live_mod
        _live_mod.DZIENNIK_CFG = self.z.cfg       # dziennik diagnostyczny wł./wył. wg ustawień
        self.bud = E.Budowniczy(self.z)
        self.lektor = T.Lektor(self.z)
        self.ui_q = queue.Queue()
        self.glosnik = Glosnik(self)
        self.glosnik.start()
        self._live = None
        self._po_id = None
        self._fragmenty = []

        self.title(f"{TYTUL} {WERSJA}")
        self.geometry("1280x820")
        self.minsize(1100, 700)
        if sys.platform != "win32" and "clam" in ttk.Style().theme_names():
            ttk.Style().theme_use("clam")

        self.buduj_menu()
        sb = ttk.Frame(self)
        sb.pack(side="bottom", fill="x")
        # zakładki: „Zapowiedzi” (formularz komunikatu) i „Tablice” (własny rozkład – dane lokalne)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=4, pady=(4, 0))
        zap = ttk.Frame(self.nb)
        self.nb.add(zap, text="  Zapowiedzi  ")
        gora = ttk.Frame(zap)
        gora.pack(fill="both", expand=False, padx=6, pady=(6, 0))
        self.buduj_typy(gora)
        self.buduj_parametry(gora)
        self.buduj_pociag(gora)
        dol = ttk.Frame(zap)
        dol.pack(fill="both", expand=True, padx=6, pady=6)
        self.buduj_podglad(dol)
        import lokalne_ui
        self.panel_tablic = lokalne_ui.PanelTablic(self.nb, self)
        self.nb.add(self.panel_tablic, text="  Tablice (własny rozkład)  ")

        self.status_v = tk.StringVar()
        ttk.Label(sb, textvariable=self.status_v, anchor="w").pack(side="left", fill="x", expand=True, padx=6)
        self.silnik_v = tk.StringVar()
        ttk.Label(sb, textvariable=self.silnik_v, anchor="e", foreground="#555").pack(side="right", padx=6)

        self.wybierz_typ("wjazd_posrednia")
        self.fv["kategoria"].set("IC")
        self.fv["przewoznik"].set("IC")
        self._pokaz_silnik()
        self.after(100, self._pompa)
        self._kofeina = None
        self.after(500, self.nie_wygaszaj)
        self.protocol("WM_DELETE_WINDOW", self.zamknij_program)

    # --- monitor nie gaśnie, dopóki program działa (tablice na ścianie, automat zapowiedzi)
    def nie_wygaszaj(self):
        wl = bool(self.z.cfg.get("nie_wygaszaj", True))
        try:
            if sys.platform == "win32":
                import ctypes
                ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002
                ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if wl else 0))
            elif sys.platform == "darwin":
                if wl and self._kofeina is None:
                    import subprocess
                    self._kofeina = subprocess.Popen(["caffeinate", "-di", "-w", str(os.getpid())])
                elif not wl and self._kofeina is not None:
                    self._kofeina.terminate()
                    self._kofeina = None
            elif wl:                                      # Linux / X11: odśwież wygaszacz co minutę
                import shutil
                import subprocess
                if shutil.which("xdg-screensaver"):
                    subprocess.Popen(["xdg-screensaver", "reset"], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        except Exception as e:
            print("nie_wygaszaj:", e)
        self.after(50_000, self.nie_wygaszaj)        # odnawiamy (i reagujemy na zmianę w Ustawieniach)

    def zamknij_program(self):
        try:
            if sys.platform == "win32":
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            if self._kofeina is not None:
                self._kofeina.terminate()
        except Exception:
            pass
        self.destroy()

    # --- wątki -> GUI
    def ui(self, fn):
        self.ui_q.put(fn)

    def _pompa(self):
        # błąd w jednym zadaniu nie może zatrzymać pompy (wtedy nic z wątków już by nie docierało do okna)
        try:
            for _ in range(500):
                fn = self.ui_q.get_nowait()
                try:
                    fn()
                except Exception:
                    zglos_wyjatek("zadanie UI")
        except queue.Empty:
            pass
        self.after(100, self._pompa)

    def report_callback_exception(self, exc, val, tb):
        """Wyjątek w obsłudze zdarzenia Tk – do dziennika (zamiast cichego wypisania na niewidoczną konsolę)."""
        zglos_wyjatek("Tk", (exc, val, tb))

    def _monitor_zasobow(self):
        """Co 10 min stan zasobów do dziennika – do szukania wycieków przy wielogodzinnej pracy."""
        try:
            import live
            obr = len(self.tk.call("image", "names"))
            itemy, widg = 0, 0
            stos = [self]
            while stos:
                w = stos.pop()
                widg += 1
                if w.winfo_class() == "Canvas":
                    itemy += len(w.find_all())
                stos.extend(w.winfo_children())
            live.dziennik(f"ZASOBY pamięć {pamiec_mb()} MB · wątki {threading.active_count()} · okna/widżety {widg}"
                          f" · obrazy Tk {obr} · elementy płócien {itemy} · kolejka UI {self.ui_q.qsize()}"
                          f" · kolejka głośnika {self.glosnik.q.qsize()}")
        except Exception:
            zglos_wyjatek("monitor zasobów")
        self.after(600_000, self._monitor_zasobow)

    def status(self, s):
        self.status_v.set(s)

    def mowi(self, klucz):
        """Pociąg, którego zapowiedź właśnie leci z głośnika (None – cisza) – podświetlenie na liście na żywo."""
        self.mowi_klucz = klucz
        if self._live is not None and self._live.winfo_exists():
            self._live.podswietl_mowiony()

    def dziennik(self, s, blad=False):
        print(s)
        if self._live is not None and self._live.winfo_exists():
            self._live.log(s)          # okno na żywo zapisuje też do pliku dziennika
        else:
            import live
            live.dziennik(("BŁĄD " if blad else "APP  ") + s)
            if blad:
                self.status(s)

    def _pokaz_silnik(self):
        c = self.z.cfg
        self.silnik_v.set(f"Głos: {T.OPISY.get(c.get('tts'), c.get('tts'))} – {c.get('glos') or 'domyślny'} · "
                          f"tryb: {c.get('tryb')} · {'1×' if c.get('wyswietlacze', True) else '2×'}")

    # ================================================================ menu
    def buduj_menu(self):
        m = tk.Menu(self)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="Nowa zapowiedź", command=self.wyczysc)
        f.add_command(label="Wczytaj zapowiedź…", command=self.wczytaj_json)
        f.add_command(label="Zapisz zapowiedź…", command=self.zapisz_json)
        f.add_separator()
        f.add_command(label="Zapisz WAV…", command=self.zapisz_wav)
        f.add_separator()
        f.add_command(label="Biblioteka nagrań…", command=lambda: Biblioteka(self))
        f.add_command(label="Lista fragmentów do wygenerowania (CSV)…", command=self.eksport_listy)
        f.add_command(label="Frazy do przeczytania (TXT)…", command=self.eksport_txt)
        f.add_command(label="Generuj frazy (wszystkie / dla stacji / bez stacji / same stacje)…",
                      command=self.generuj_frazy)
        f.add_command(label="Ustawienia…", command=lambda: Ustawienia(self))
        f.add_command(label="Przeładuj szablony i słowniki", command=self.przeladuj)
        f.add_command(label="Otwórz folder danych", command=lambda: otworz(E.DANE))
        f.add_command(label="Gdzie są dane?", command=lambda: messagebox.showinfo(
            "Folder danych", f"Ustawienia, nagrania i logotypy:\n{E.DANE}", parent=self))
        f.add_separator()
        f.add_command(label="Zakończ", command=self.destroy)
        m.add_cascade(label="Plik", menu=f)
        m.add_command(label="Zapowiedzi", command=lambda: self.nb.select(0))
        m.add_command(label="Tablice", command=lambda: self.nb.select(self.panel_tablic))
        m.add_command(label="Na żywo", command=self.otworz_live)
        p = tk.Menu(m, tearoff=0)
        p.add_command(label="Wytyczne Ipi-9 (strona PLK)…", command=lambda: webbrowser.open(
            "https://www.plk-sa.pl/klienci-i-kontrahenci/akty-prawne-i-przepisy/"
            "instrukcje-pkp-polskich-linii-kolejowych-sa/infrastruktura-pasazerska"))
        p.add_command(label="Klucz API PLK…", command=lambda: webbrowser.open("https://pdp-api.plk-sa.pl/"))
        p.add_separator()
        p.add_command(label="O programie…", command=self.o_programie)
        m.add_cascade(label="Pomoc", menu=p)
        self.config(menu=m)

    def o_programie(self):
        """Okno z autorem i licencją (zgodnie z LICENSE nie wolno go usuwać)."""
        w = tk.Toplevel(self)
        w.title(f"O programie – {TYTUL}")
        w.transient(self)
        ttk.Label(w, text=TYTUL, font=("Segoe UI", 16, "bold")).pack(padx=20, pady=(16, 0))
        ttk.Label(w, text=f"wersja {WERSJA}").pack(padx=20, pady=(0, 4))
        ttk.Label(w, text="Symulator zapowiedzi głosowych i tablic informacyjnych\n"
                          "na wzór PKP PLK (Ipi-9, Ipi-6)", justify="center").pack(padx=20)
        ttk.Label(w, text=f"Autor: {AUTOR}", font=("Segoe UI", 10, "bold")).pack(padx=20, pady=(10, 2))
        ttk.Label(w, text="Kod otwarty. Nie usuwaj danych autora, nie sprzedawaj.\n"
                          "Program niezwiązany z PKP PLK S.A.", justify="center").pack(padx=20)
        link = tk.Label(w, text=GITHUB, fg="#1a5fb4", cursor="hand2", font=("Segoe UI", 10, "underline"))
        link.pack(padx=20, pady=(6, 0))
        link.bind("<Button-1>", lambda e: webbrowser.open(GITHUB))
        ttk.Label(w, text="nowe wersje, kod źródłowy i paczki nagrań", foreground="#555").pack(padx=20)
        txt = tk.Text(w, width=74, height=16, wrap="word", font=("Consolas", 9))
        try:
            txt.insert("1.0", (E.ZASOBY / "LICENSE").read_text(encoding="utf-8"))
        except Exception:
            txt.insert("1.0", f"CSDIP Sim\nCopyright (c) 2026 {AUTOR}\n"
                              "Pełna treść licencji: plik LICENSE.")
        txt.config(state="disabled")
        txt.pack(padx=12, pady=10, fill="both", expand=True)
        ttk.Button(w, text="Zamknij", command=w.destroy).pack(pady=(0, 12))

    # --- tablice odjazdów: w oknie programu (Tk) albo w przeglądarce (serwer w tle)
    tablica_aktywna = None          # ustawia okno „Na żywo” (dane z API)
    _zrodlo_www = "lokalne"         # z czego korzystają tablice w przeglądarce (ostatnio otwierane)

    def tablica_dla(self, zrodlo):
        """„live” – rozkład z API (okno Na żywo), „lokalne” – własny rozkład z zakładki Tablice."""
        if zrodlo == "live":
            return self.tablica_aktywna
        p = getattr(self, "panel_tablic", None)
        return p.tablica() if p is not None else None

    def nazwa_stacji(self, zrodlo):
        if zrodlo == "live":
            return self.z.cfg.get("stacja_nazwa", "")
        p = getattr(self, "panel_tablic", None)
        return (p.stacja_ok or "").strip() if p is not None else ""

    def menu_tablic(self, t, zrodlo="lokalne"):
        """Menu tablic dla danego źródła danych (zakładka Tablice – lokalne, okno Na żywo – live)."""
        for typ, opis in (("odjazdy", "odjazdy"), ("przyjazdy", "przyjazdy"),
                          ("dzielona", "odjazdy + przyjazdy (podział)"), ("peron", "peronowa (krawędziowa)")):
            t.add_command(label=f"Tablica w oknie – {opis}",
                          command=lambda ty=typ: self.okno_tablicy(ty, zrodlo=zrodlo))
        t.add_command(label="Szachownica tablic (kilka tablic w jednym oknie)…",
                      command=lambda: self.okno_szachownicy(zrodlo))
        t.add_separator()
        w = tk.Menu(t, tearoff=0)
        for typ in ("odjazdy", "przyjazdy"):
            for nazwa, strona in (("klapkowa (Solari)", "klapki"), ("LED (moduły 96×64)", "led"), ("LCD", "lcd")):
                w.add_command(label=f"{typ.capitalize()} – {nazwa}",
                              command=lambda s=strona, ty=typ: self.otworz_tablice(s, ty, zrodlo))
            w.add_separator()
        w.add_command(label="Kopiuj adresy tablic (do przeglądarki na innym ekranie)",
                      command=lambda: (setattr(self, "_zrodlo_www", zrodlo), self.adresy_tablic()))
        t.add_cascade(label="W przeglądarce", menu=w)

    def pokaz_menu_tablic(self, przycisk, zrodlo):
        """Menu tablic rozwijane pod przyciskiem „Tablice”."""
        m = tk.Menu(przycisk, tearoff=0)
        self.menu_tablic(m, zrodlo)
        try:
            m.tk_popup(przycisk.winfo_rootx(), przycisk.winfo_rooty() + przycisk.winfo_height())
        finally:
            m.grab_release()

    def okno_szachownicy(self, zrodlo="lokalne"):
        try:
            import szachownica
        except ImportError as e:
            messagebox.showerror("Tablice", f"Do tablic w oknie potrzebny jest Pillow i numpy:\n\n"
                                 f"pip install pillow numpy\n\n({e})", parent=self)
            return
        szachownica.OknoSzachownicy(self, zrodlo)

    def okno_tablicy(self, typ, styl=None, zrodlo="lokalne"):
        try:
            import tablice_okno
        except ImportError as e:
            messagebox.showerror("Tablica", f"Do tablic w oknie potrzebny jest Pillow i numpy:\n\n"
                                 f"pip install pillow numpy\n\n({e})", parent=self)
            return
        tablice_okno.OknoTablicy(self, typ, styl, zrodlo)

    def serwer_tablic(self):
        if getattr(self, "_serwer", None) is None:
            import tablice
            self._serwer = tablice.SerwerTablic(self.dane_tablicy, port=int(self.z.cfg.get("tablice_port", 8513) or 8513),
                                                siec=bool(self.z.cfg.get("tablice_siec")),
                                                log=lambda m: self.ui(lambda: self.status(m)))
            if not self._serwer.start():
                self._serwer = None
        return self._serwer

    def dane_tablicy(self, typ, zrodlo=None):
        """Wywoływane też z wątku serwera – bez dotykania Tk."""
        import tablice
        from datetime import datetime as _dt
        zrodlo = zrodlo or self._zrodlo_www
        t = self.tablica_dla(zrodlo)
        if t is not None and t.postoje:
            return {"stacja": self.nazwa_stacji(zrodlo), "typ": typ, "demo": False,
                    "czas": _dt.now().isoformat(timespec="seconds"), "wiersze": tablice.wiersze(t, self.z.cfg, typ)}
        return {"stacja": "Stacja przykładowa", "typ": typ, "demo": True,
                "czas": _dt.now().isoformat(timespec="seconds"), "wiersze": tablice.wiersze_demo(typ)}

    def dane_peronow(self, zrodlo=None):
        """Pociągi wjeżdżające i stojące przy peronach (tablice peronowe / krawędziowe)."""
        import tablice
        t = self.tablica_dla(zrodlo or self._zrodlo_www)
        if t is not None and t.postoje:
            d = tablice.peronowe(t, self.z.cfg)
            d["demo"] = False
            return d
        d = tablice.peronowe_demo()
        d["demo"] = True
        return d

    def otworz_tablice(self, strona, typ, zrodlo="lokalne"):
        self._zrodlo_www = zrodlo
        s = self.serwer_tablic()
        if s:
            webbrowser.open(s.adres(f"{strona}.html?typ={typ}"))

    def adresy_tablic(self):
        s = self.serwer_tablic()
        if not s:
            return
        import socket
        host = "127.0.0.1"
        if s.siec:
            try:
                host = socket.gethostbyname(socket.gethostname())
            except OSError:
                pass
        adresy = [f"http://{host}:{s.port}/{st}.html?typ={ty}" for ty in ("odjazdy", "przyjazdy")
                  for st in ("klapki", "led", "lcd")]
        self.clipboard_clear()
        self.clipboard_append("\n".join(adresy))
        messagebox.showinfo(TYTUL, "Skopiowano do schowka:\n\n" + "\n".join(adresy) +
                            "\n\nParametry w adresie: &panele=8 &bloki=3 &v=32 (LED, px/s) "
                            "&krok=500 (LCD, ms) &wiersze=12 &szybkosc=3 (klapki, znaki/s)")

    def otworz_live(self):
        import live_ui
        if self._live is not None and self._live.winfo_exists():
            self._live.lift()
            return
        self._live = live_ui.OknoNaZywo(self)

    # ================================================================ lewa kolumna: rodzaj
    def buduj_typy(self, rodzic):
        lf = ttk.LabelFrame(rodzic, text="Rodzaj komunikatu")
        lf.pack(side="left", fill="y")
        self.tv_typ = ttk.Treeview(lf, columns=("ipi",), show="tree headings", height=21, selectmode="browse")
        self.tv_typ.heading("#0", text="Wzór")
        self.tv_typ.heading("ipi", text="Ipi-9")
        self.tv_typ.column("#0", width=245)
        self.tv_typ.column("ipi", width=72)
        self.tv_typ.pack(fill="y", expand=True, padx=4, pady=4)
        self.tv_typ.bind("<<TreeviewSelect>>", lambda e: self.zmiana_typu())
        self.wypelnij_typy()

    def wypelnij_typy(self):
        self.tv_typ.delete(*self.tv_typ.get_children())
        uzyte = set()
        szab = self.z.szablony
        for grupa, klucze in GRUPY:
            g = self.tv_typ.insert("", "end", iid="g:" + grupa, text=grupa, open=True)
            for k in klucze:
                if k in szab:
                    self.tv_typ.insert(g, "end", iid=k, text=szab[k].get("nazwa", k), values=(szab[k].get("ipi", ""),))
                    uzyte.add(k)
        reszta = [k for k in self.z.typy() if k not in uzyte]
        if reszta:                                   # szablony dopisane przez użytkownika
            g = self.tv_typ.insert("", "end", iid="g:Własne", text="Własne szablony", open=True)
            for k in reszta:
                self.tv_typ.insert(g, "end", iid=k, text=szab[k].get("nazwa", k), values=(szab[k].get("ipi", ""),))

    def typ(self):
        sel = self.tv_typ.selection()
        return sel[0] if sel and not sel[0].startswith("g:") else "wjazd_posrednia"

    def wybierz_typ(self, k):
        if self.tv_typ.exists(k):
            self.tv_typ.selection_set(k)
            self.tv_typ.see(k)

    def zmiana_typu(self):
        sel = self.tv_typ.selection()
        if sel and sel[0].startswith("g:"):
            return
        self.podglad()

    # ================================================================ środek: parametry
    def _pole(self, ramka, r, c, etyk, klucz, szer=12, combo=None):
        ttk.Label(ramka, text=etyk).grid(row=r, column=c * 2, sticky="e", padx=(6, 3), pady=2)
        v = tk.StringVar()
        if combo is not None:
            w = ttk.Combobox(ramka, textvariable=v, values=combo, width=szer)
        else:
            w = ttk.Entry(ramka, textvariable=v, width=szer)
        w.grid(row=r, column=c * 2 + 1, sticky="w", pady=2)
        v.trace_add("write", lambda *a: self._odloz_podglad())
        self.fv[klucz] = v
        return w

    def buduj_parametry(self, rodzic):
        self.fv = {}
        g = ttk.LabelFrame(rodzic, text="Parametry")
        g.pack(side="left", fill="both", padx=6)
        p = self._pole
        p(g, 0, 0, "Tor", "tor", 7)
        p(g, 0, 1, "Peron", "peron", 7)
        p(g, 1, 0, "Przyjazd (GG:MM)", "przyjazd", 7)
        p(g, 1, 1, "Odjazd (GG:MM)", "odjazd", 7)
        p(g, 2, 0, "Opóźnienie [min]", "opoznienie", 7)
        self.okolo_v = tk.StringVar()
        ttk.Label(g, textvariable=self.okolo_v, foreground="#555").grid(row=2, column=2, columnspan=2, sticky="w")
        p(g, 3, 0, "Przyczyna (z powodu…)", "przyczyna", 34, E.PRZYCZYNY).grid(columnspan=3)
        p(g, 4, 0, "Nowy tor", "nowy_tor", 7)
        p(g, 4, 1, "Nowy peron", "nowy_peron", 7)
        p(g, 5, 0, "Kierunek / skomunik.", "kierunek", 24).grid(columnspan=3)
        p(g, 6, 0, "Skrócona od stacji", "skr_od", 14)
        p(g, 6, 1, "do stacji", "skr_do", 14)
        p(g, 7, 0, "Informacja dodatkowa", "info", 38).grid(columnspan=3)
        ttk.Label(g, text="Własny tekst").grid(row=8, column=0, sticky="ne", padx=(6, 3))
        self.txt_wlasny = tk.Text(g, height=3, width=38, wrap="word")
        self.txt_wlasny.grid(row=8, column=1, columnspan=3, sticky="we", pady=2)
        self.txt_wlasny.bind("<KeyRelease>", lambda e: self._odloz_podglad())
        self.sprost_v = tk.BooleanVar(value=False)
        ttk.Checkbutton(g, text="„Uwaga, sprostowanie” (§3 ust. 29)", variable=self.sprost_v,
                        command=self.podglad).grid(row=9, column=1, columnspan=3, sticky="w", pady=(4, 0))

    # ================================================================ prawa kolumna: pociąg
    def buduj_pociag(self, rodzic):
        g = ttk.LabelFrame(rodzic, text="Pociąg")
        g.pack(side="left", fill="both", expand=True)
        p = self._pole
        p(g, 0, 0, "Kategoria", "kategoria", 10, sorted(k for k in self.z.kategorie if not k.startswith("_")))
        p(g, 1, 0, "Przewoźnik (kod)", "przewoznik", 10, sorted(self.z.przewoznicy))
        p(g, 2, 0, "Nazwa pociągu", "nazwa", 22)
        p(g, 3, 0, "Numer (info)", "numer", 10)
        self.mow_przew = tk.BooleanVar(value=False)
        ttk.Checkbutton(g, text="mów nazwę przewoźnika", variable=self.mow_przew,
                        command=self.podglad).grid(row=4, column=1, sticky="w")
        self.cb_ze = p(g, 5, 0, "Ze stacji", "ze", 22, [])
        self.cb_do = p(g, 6, 0, "Do stacji", "do", 22, [])
        for cb in (self.cb_ze, self.cb_do):
            cb.bind("<KeyRelease>", self._podpowiedz)
        ttk.Label(g, text="Przez stacje").grid(row=7, column=0, sticky="ne", padx=(6, 3), pady=2)
        ramka = ttk.Frame(g)
        ramka.grid(row=7, column=1, sticky="w", pady=2)
        self.lb_przez = tk.Listbox(ramka, height=5, width=21, exportselection=False)
        self.lb_przez.grid(row=0, column=0, rowspan=4)
        for i, (t, fn) in enumerate((("↑", lambda: self._przez_przesun(-1)), ("↓", lambda: self._przez_przesun(1)),
                                     ("✕", self._przez_usun))):
            ttk.Button(ramka, text=t, width=3, command=fn).grid(row=i, column=1, padx=2)
        self.przez_nowa = tk.StringVar()
        self.cb_przez = ttk.Combobox(g, textvariable=self.przez_nowa, width=20)
        self.cb_przez.grid(row=8, column=1, sticky="w")
        self.cb_przez.bind("<KeyRelease>", self._podpowiedz)
        self.cb_przez.bind("<Return>", lambda e: self._przez_dodaj())
        ttk.Button(g, text="Dodaj", command=self._przez_dodaj).grid(row=8, column=1, sticky="e")
        self.buduj_zestawienie(g)

    # --- zestawienie składu (Ipi-9: usytuowanie wagonów; podawane tylko w komunikatach o wjeździe)
    MIEJSCA = (("poczatek", "Początek"), ("srodek", "Środek"), ("koniec", "Koniec"))

    def buduj_zestawienie(self, rodzic):
        z = ttk.LabelFrame(rodzic, text="Zestawienie składu – tylko przy wjeździe")
        z.grid(row=9, column=0, columnspan=2, sticky="we", padx=4, pady=(6, 2))
        self.zv = {}

        def zmienna(klucz):
            v = tk.StringVar()
            v.trace_add("write", lambda *a: self._odloz_podglad())
            self.zv[klucz] = v
            return v
        for c, t in enumerate(("", "Wagony nr", "Sektor", "Do stacji (grupa)")):
            ttk.Label(z, text=t, foreground="#555").grid(row=0, column=c, sticky="w", padx=2)
        for r, (k, t) in enumerate(self.MIEJSCA, 1):
            ttk.Label(z, text=t).grid(row=r, column=0, sticky="e", padx=(4, 2))
            ttk.Entry(z, textvariable=zmienna(f"{k}_nr"), width=10).grid(row=r, column=1, padx=2, pady=1)
            ttk.Entry(z, textvariable=zmienna(f"{k}_sektor"), width=4).grid(row=r, column=2, padx=2, pady=1)
            cb = ttk.Combobox(z, textvariable=zmienna(f"{k}_do"), width=16)
            cb.grid(row=r, column=3, padx=2, pady=1)
            cb.bind("<KeyRelease>", self._podpowiedz)
        ttk.Label(z, text="1. klasa").grid(row=4, column=0, sticky="e", padx=(4, 2))
        ttk.Combobox(z, textvariable=zmienna("kl1"), width=8, state="readonly",
                     values=("", "początek", "środek", "koniec")).grid(row=4, column=1, padx=2, pady=1)
        ttk.Entry(z, textvariable=zmienna("kl1_sektor"), width=4).grid(row=4, column=2, padx=2, pady=1)
        ttk.Label(z, text="Przesyłki – wagon nr").grid(row=5, column=0, columnspan=2, sticky="e", padx=(4, 2))
        ttk.Entry(z, textvariable=zmienna("przesylki"), width=4).grid(row=5, column=2, padx=2, pady=1)
        ttk.Label(z, text="np. „1-7”, „8, 12”, „11–18”; sektor zamiast położenia",
                  foreground="#777").grid(row=6, column=0, columnspan=4, sticky="w", padx=4)

    def zestawienie(self):
        v = {k: x.get().strip() for k, x in self.zv.items()}
        wagony = [{"nr": v[f"{k}_nr"], "gdzie": k, "sektor": v[f"{k}_sektor"], "do": v[f"{k}_do"]}
                  for k, _ in self.MIEJSCA if v[f"{k}_nr"]]
        kl1 = {"początek": "poczatek", "środek": "srodek", "koniec": "koniec"}.get(v["kl1"], "")
        return dict(wagony=wagony, kl1=kl1, kl1_sektor=v["kl1_sektor"], przesylki=v["przesylki"])

    def wypelnij_zestawienie(self, zp):
        for x in self.zv.values():
            x.set("")
        for g in zp.wagony or []:
            k = g.get("gdzie") if g.get("gdzie") in dict(self.MIEJSCA) else None
            if k:
                for pole in ("nr", "sektor", "do"):
                    self.zv[f"{k}_{pole}"].set(g.get(pole, "") or "")
        self.zv["kl1"].set({"poczatek": "początek", "srodek": "środek", "koniec": "koniec"}.get(zp.kl1, ""))
        self.zv["kl1_sektor"].set(zp.kl1_sektor or "")
        self.zv["przesylki"].set(zp.przesylki or "")

    def _katalog(self):
        if not hasattr(self, "_kat"):
            import live
            self._kat = live.Katalog()
        return self._kat

    def _podpowiedz(self, e):
        if e.keysym in ("Up", "Down", "Return", "Escape"):
            return
        kat = self._katalog()
        if kat.stacje:
            e.widget["values"] = [s["nazwa"] for s in kat.szukaj(e.widget.get(), 25)]

    def _przez_dodaj(self):
        t = self.przez_nowa.get().strip()
        if t:
            self.lb_przez.insert("end", t)
            self.przez_nowa.set("")
            self.podglad()

    def _przez_usun(self):
        for i in reversed(self.lb_przez.curselection()):
            self.lb_przez.delete(i)
        self.podglad()

    def _przez_przesun(self, d):
        sel = self.lb_przez.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + d
        if 0 <= j < self.lb_przez.size():
            t = self.lb_przez.get(i)
            self.lb_przez.delete(i)
            self.lb_przez.insert(j, t)
            self.lb_przez.selection_set(j)
            self.podglad()

    # ================================================================ dół: podgląd + fragmenty
    def buduj_podglad(self, rodzic):
        lewa = ttk.LabelFrame(rodzic, text="Podgląd tekstu (można poprawić i wygłosić ręcznie)")
        lewa.pack(side="left", fill="both", expand=True)
        self.txt_podglad = tk.Text(lewa, height=9, wrap="word", font=("Segoe UI", 11))
        self.txt_podglad.pack(fill="both", expand=True, padx=4, pady=4)
        self.uwagi_v = tk.StringVar()
        ttk.Label(lewa, textvariable=self.uwagi_v, foreground="#b04000").pack(anchor="w", padx=4)
        pr = ttk.Frame(lewa)
        pr.pack(fill="x", padx=4, pady=4)
        ttk.Button(pr, text="▶ Odsłuchaj", command=self.wyglos).pack(side="left")
        ttk.Button(pr, text="■ Stop", command=self.glosnik.stop).pack(side="left", padx=4)
        self.gong_v = tk.BooleanVar(value=bool(self.z.cfg.get("gong", True)))
        ttk.Checkbutton(pr, text="gong", variable=self.gong_v).pack(side="left", padx=6)
        ttk.Button(pr, text="Zapisz WAV…", command=self.zapisz_wav).pack(side="left", padx=4)
        ttk.Button(pr, text="▶ Wygłoś tekst z podglądu", command=self.wyglos_podglad).pack(side="right")

        prawa = ttk.LabelFrame(rodzic, text="Fragmenty do syntezy (dwuklik = odsłuchaj)")
        prawa.pack(side="left", fill="both", padx=(6, 0))
        self.tv_fr = ttk.Treeview(prawa, columns=("stan",), show="tree headings", height=9)
        self.tv_fr.heading("#0", text="Fragment")
        self.tv_fr.heading("stan", text="Stan")
        self.tv_fr.column("#0", width=330)
        self.tv_fr.column("stan", width=115, stretch=False)
        sb = ttk.Scrollbar(prawa, orient="vertical", command=self.tv_fr.yview)
        self.tv_fr.configure(yscrollcommand=sb.set)
        self.tv_fr.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        sb.pack(side="left", fill="y", pady=4)
        self.tv_fr.tag_configure("brak", foreground="#c00000")
        self.tv_fr.tag_configure("cache", foreground="#207020")
        self.tv_fr.tag_configure("nagranie", foreground="#1050b0")
        self.tv_fr.bind("<Double-Button-1>", lambda e: self.odsluchaj_fragment())

    # ================================================================ logika formularza
    def _odloz_podglad(self):
        if self._po_id:
            self.after_cancel(self._po_id)
        self._po_id = self.after(250, self.podglad)

    def zapowiedz(self) -> E.Zapowiedz:
        v = {k: x.get().strip() for k, x in self.fv.items()}
        try:
            op = int(v.get("opoznienie") or 0)
        except ValueError:
            op = 0
        return E.Zapowiedz(
            typ=self.typ(), kategoria=v["kategoria"], przewoznik=v["przewoznik"], nazwa=v["nazwa"],
            numer=v["numer"], ze=v["ze"], do=v["do"], przez=list(self.lb_przez.get(0, "end")),
            tor=v["tor"], peron=v["peron"], nowy_tor=v["nowy_tor"], nowy_peron=v["nowy_peron"],
            przyjazd=v["przyjazd"], odjazd=v["odjazd"], opoznienie=op, przyczyna=v["przyczyna"],
            kierunek=v["kierunek"], info=v["info"], skr_od=v["skr_od"], skr_do=v["skr_do"],
            tekst=self.txt_wlasny.get("1.0", "end").strip(), mow_przewoznika=self.mow_przew.get(),
            sprostowanie=self.sprost_v.get(), **self.zestawienie())

    def wypelnij(self, zp: E.Zapowiedz):
        for k, var in self.fv.items():
            val = getattr(zp, k, "")
            var.set("" if val in (None, 0) and k == "opoznienie" else str(val or ""))
        self.lb_przez.delete(0, "end")
        for s in zp.przez:
            self.lb_przez.insert("end", s)
        self.mow_przew.set(bool(zp.mow_przewoznika))
        self.sprost_v.set(bool(zp.sprostowanie))
        self.txt_wlasny.delete("1.0", "end")
        self.txt_wlasny.insert("1.0", zp.tekst or "")
        self.wypelnij_zestawienie(zp)
        self.wybierz_typ(zp.typ)
        self.podglad()

    def podglad(self):
        self._po_id = None
        zp = self.zapowiedz()
        czesci = self.lektor.czesci(self.bud, zp)
        uwagi = list(self.bud.uwagi)
        self.txt_podglad.delete("1.0", "end")
        self.txt_podglad.insert("1.0", "\n⟲ ".join(E.tekst_calosci(c) for c in czesci))
        try:
            op = int(self.fv["opoznienie"].get() or 0)
        except ValueError:
            op = 0
        z = S.zaokraglij_opoznienie(op, int(self.z.cfg.get("krok_opoznienia", 5) or 5))
        self.okolo_v.set(f"→ „około {S.okolo_minut(z)}”" if op > 0 else "")
        self.uwagi_v.set("; ".join(dict.fromkeys(uwagi)))
        self._fragmenty = list(dict.fromkeys(t for c in czesci for t, _ in self.lektor.jednostki(c)))
        self.odswiez_fragmenty()

    def odswiez_fragmenty(self):
        self.tv_fr.delete(*self.tv_fr.get_children())
        opis = {"brak": "do wygenerowania", "cache": "w pamięci", "nagranie": "nagranie własne"}
        for i, t in enumerate(self._fragmenty):
            try:
                st = self.lektor.stan(t)
            except Exception:
                st = "brak"
            self.tv_fr.insert("", "end", iid=str(i), text=t, values=(opis[st],), tags=(st,))

    def odsluchaj_fragment(self):
        sel = self.tv_fr.selection()
        if sel:
            t = self._fragmenty[int(sel[0])]
            self.glosnik.dodaj("fragment", lambda: (t, self.lektor.kawalki([t])[0]))

    def audio(self, zp, gong=None):
        bud = E.Budowniczy(self.z)          # osobny – działa w wątku
        return self.lektor.audio_zapowiedzi(bud, zp, gong)

    def wyglos(self):
        zp = self.zapowiedz()
        g = self.gong_v.get()
        self.glosnik.dodaj(self.z.szablony[zp.typ].get("nazwa", zp.typ), lambda: self.audio(zp, g))

    def wyglos_podglad(self):
        tekst = self.txt_podglad.get("1.0", "end").replace("⟲", "").strip()
        if tekst:
            zp = E.Zapowiedz(typ="wlasny", tekst=tekst)
            g = self.gong_v.get()
            self.glosnik.dodaj("tekst z podglądu", lambda: self.audio(zp, g))

    def zapisz_wav(self):
        p = filedialog.asksaveasfilename(defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if not p:
            return
        zp, g = self.zapowiedz(), self.gong_v.get()

        def praca():
            try:
                _, a = self.audio(zp, g)
                A.zapisz_wav(p, a)
                self.ui(lambda: self.status(f"Zapisano {p}"))
            except Exception as e:
                self.ui(lambda m=str(e): messagebox.showerror(TYTUL, m))
            self.ui(self.odswiez_fragmenty)
        threading.Thread(target=praca, daemon=True).start()

    def wyczysc(self):
        for v in self.fv.values():
            v.set("")
        self.lb_przez.delete(0, "end")
        self.txt_wlasny.delete("1.0", "end")
        self.sprost_v.set(False)
        self.podglad()

    def zapisz_json(self):
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Zapowiedź", "*.json")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self.zapowiedz().jako_dict(), f, ensure_ascii=False, indent=2)

    def wczytaj_json(self):
        p = filedialog.askopenfilename(filetypes=[("Zapowiedź", "*.json")])
        if p:
            with open(p, encoding="utf-8") as f:
                self.wypelnij(E.Zapowiedz.z_dict(json.load(f)))

    def generuj_frazy(self):
        import generator_fraz
        generator_fraz.OknoGenerowania(self)

    def lista_fragmentow(self):
        return E.lista_fragmentow(self.z, [s["nazwa"] for s in self._katalog().stacje])

    def eksport_listy(self):
        """CSV: grupa; tekst; nazwa pliku WAV (do podmiany w dane/nagrania); stan w cache."""
        lista = self.lista_fragmentow()
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="fragmenty_do_wygenerowania.csv",
                                         filetypes=[("CSV", "*.csv")])
        if not p:
            return
        import csv
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["nr", "grupa", "tekst", "plik", "stan"])
            for i, (g, t) in enumerate(lista, 1):
                w.writerow([i, g, t, T.nazwa_pliku(t) + ".wav", self.lektor.stan(t)])
        bez_st = "" if self._katalog().stacje else " (bez stacji – pobierz listę stacji w oknie Na żywo)"
        self.status(f"Zapisano {len(lista)} fragmentów do {p}{bez_st}")

    def eksport_txt(self):
        """Same frazy, jedna w linii, każda zakończona kropką – w kolejności z listy CSV (stacje na końcu)."""
        if not self._katalog().stacje and not messagebox.askyesno(
                TYTUL, "Nie ma pobranej listy stacji (okno Na żywo → Pobierz listę stacji).\n"
                       "Zapisać frazy bez stacji?"):
            return
        lista = self.lista_fragmentow()
        p = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="frazy.txt",
                                         filetypes=[("Tekst", "*.txt")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write("\n".join(t.rstrip(" .!?,:;") + "." for _, t in lista) + "\n")
            self.status(f"Zapisano {len(lista)} fraz do {p}")

    def przeladuj(self):
        cfg = dict(self.z.cfg)
        self.z.przeladuj()
        self.z.cfg.update(cfg)
        t = self.typ()
        self.wypelnij_typy()
        self.wybierz_typ(t)
        self.podglad()
        self.status("Przeładowano szablony i słowniki")

    def po_zmianie_ustawien(self):
        self.gong_v.set(bool(self.z.cfg.get("gong")))
        self._pokaz_silnik()
        if self._live is not None and self._live.winfo_exists():
            self._live.planer.cfg = self.z.cfg
        self.podglad()


# ------------------------------------------------------------------ okno: biblioteka nagrań

class Biblioteka(tk.Toplevel):
    """Co jest w cache syntezy i we własnych nagraniach; podmiana, ponowne generowanie, bank stacji."""

    def __init__(self, app: App):
        super().__init__(app)
        self.app = app
        self.lektor = app.lektor
        self.title("Biblioteka nagrań")
        self.geometry("1000x600")
        gora = ttk.Frame(self)
        gora.pack(fill="x", padx=6, pady=6)
        ttk.Label(gora, text="Szukaj:").pack(side="left")
        self.szuk = tk.StringVar()
        e = ttk.Entry(gora, textvariable=self.szuk, width=30)
        e.pack(side="left", padx=4)
        e.bind("<KeyRelease>", lambda ev: self.odswiez())
        ttk.Button(gora, text="Folder danych", command=lambda: otworz(E.DANE)).pack(side="right")
        ttk.Button(gora, text="Folder nagrań", command=lambda: otworz(T.NAGRANIA)).pack(side="right", padx=4)
        ttk.Button(gora, text="⟳ Odśwież", command=self.odswiez).pack(side="right", padx=4)
        self.l_info = ttk.Label(gora, foreground="#555")
        self.l_info.pack(side="left", padx=10)

        # stan faktyczny folderu dane/nagrania: folder główny (własne nagrania) i każdy podfolder (głos / paczka)
        kol = ("silnik", "glos", "czas", "wlasne")
        self.tv = ttk.Treeview(self, columns=kol, show="tree headings", selectmode="extended")
        self.tv.heading("#0", text="Folder / tekst")
        self.tv.column("#0", width=480)
        for k, n, s in zip(kol, ("Silnik", "Głos", "Plik z dnia", "Uwagi"), (70, 190, 120, 140)):
            self.tv.heading(k, text=n)
            self.tv.column(k, width=s)
        self._otwarte = set()
        self._t_odsw = 0.0
        self.tv.bind("<<TreeviewOpen>>", lambda e: self._otwarte.add(self.tv.focus()))
        self.tv.bind("<<TreeviewClose>>", lambda e: self._otwarte.discard(self.tv.focus()))
        # po powrocie do okna (np. po zmianach w Eksploratorze) – odświeżenie
        self.bind("<FocusIn>", lambda e: self._odswiez_przy_powrocie() if e.widget is self else None)
        self.tv.pack(fill="both", expand=True, padx=6)
        self.tv.bind("<Double-Button-1>", lambda e: self.odtworz())

        d = ttk.Frame(self)
        d.pack(fill="x", padx=6, pady=6)
        ttk.Button(d, text="▶ Odtwórz", command=self.odtworz).pack(side="left")
        ttk.Button(d, text="Generuj ponownie", command=self.regeneruj).pack(side="left", padx=4)
        ttk.Button(d, text="Podmień własnym nagraniem (WAV)…", command=self.podmien).pack(side="left", padx=4)
        ttk.Button(d, text="Usuń zaznaczone pliki…", command=self.usun_wlasne).pack(side="left", padx=4)
        ttk.Button(d, text="Eksportuj WAV…", command=self.eksport).pack(side="left", padx=4)
        ttk.Button(d, text="Generuj frazy…", command=self.app.generuj_frazy).pack(side="right")

        n = ttk.LabelFrame(self, text="Wygeneruj dowolne słowo / zdanie")
        n.pack(fill="x", padx=6, pady=(0, 6))
        self.nowy = tk.StringVar()
        ttk.Entry(n, textvariable=self.nowy, width=60).pack(side="left", padx=4, pady=4)
        ttk.Button(n, text="Generuj i odtwórz", command=self.generuj).pack(side="left")
        ttk.Label(n, text="Plik „Kraków Główny.wav” w folderze nagrań własnych zastępuje syntezę tego tekstu.",
                  foreground="#555").pack(side="left", padx=10)
        self.odswiez()

    def _odswiez_przy_powrocie(self):
        if time.monotonic() - self._t_odsw > 2:
            self.odswiez()

    def odswiez(self):
        """Lista z dysku (nie z zapisanego indeksu): każdy plik .wav w dane/nagrania, pogrupowany wg folderów.
        Wpisy indeksu po plikach, których już nie ma, są usuwane."""
        self._t_odsw = time.monotonic()
        L = self.lektor
        L._mapa_nagran(odswiez=True)
        indeks = L.indeks()
        znikly = [k for k in indeks if not os.path.exists(os.path.join(T.NAGRANIA, k))]
        if znikly:
            for k in znikly:
                del indeks[k]
            try:
                L._zapisz_indeks()
            except OSError:
                pass
        zazn = set(self.tv.selection())
        self.tv.delete(*self.tv.get_children())
        f = self.szuk.get().lower()
        wlasny = str(self.app.z.cfg.get("folder_nagran") or "")
        silnika = T.nazwa_pliku(L.silnik().etykieta())
        grupy, n_plik = {}, 0
        for kat, podk, pliki in os.walk(T.NAGRANIA):
            podk[:] = sorted(p for p in podk if not p.startswith("."))
            rel = os.path.relpath(kat, T.NAGRANIA)
            grupa = "" if rel == "." else rel.split(os.sep)[0]
            for p in pliki:
                if not p.lower().endswith(".wav"):
                    continue
                n_plik += 1
                pelna = os.path.join(kat, p)
                wpis = indeks.get(os.path.relpath(pelna, T.NAGRANIA)) or {}
                tekst = wpis.get("tekst") or p[:-4]
                if f and f not in tekst.lower():
                    continue
                grupy.setdefault(grupa, []).append((tekst, pelna, wpis))
        for grupa in sorted(grupy, key=lambda g: (g != "", g.lower())):
            pl = sorted(grupy[grupa], key=lambda x: x[0].lower())
            uw = ("własne – pierwszeństwo" if grupa == "" else
                  "własny folder nagrań" if grupa == wlasny else
                  "folder bieżącego silnika" if grupa == silnika else "")
            gid = "dir|" + grupa
            self.tv.insert("", "end", iid=gid, open=bool(f) or gid in self._otwarte,
                           text=f"{grupa or 'Własne nagrania (folder główny)'}  ({len(pl)})",
                           values=("", "", "", uw))
            for tekst, pelna, wpis in pl:
                try:
                    czas = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(pelna)))
                except OSError:
                    czas = ""
                self.tv.insert(gid, "end", iid=pelna, text=tekst,
                               values=(wpis.get("silnik", ""), wpis.get("glos", ""), czas,
                                       "TAK" if grupa == "" else ""))
        for i in zazn:
            if self.tv.exists(i):
                self.tv.selection_add(i)
        self.l_info.configure(text=f"{n_plik} plików w {len([g for g in grupy if g])} folderach"
                              + (f" · własny folder: {wlasny}" if wlasny else ""))

    def wybrane(self):
        return [self.tv.item(i, "text") for i in self.tv.selection() if not i.startswith("dir|")]

    def _pliki(self):
        return [i for i in self.tv.selection() if not i.startswith("dir|") and os.path.exists(i)]

    def odtworz(self):
        pliki = self._pliki()
        if pliki:                                # odtwarzamy dokładnie zaznaczone pliki
            opis = " | ".join(self.tv.item(i, "text") for i in pliki)
            self.app.glosnik.dodaj("fragment", lambda: (opis, A.sklej(
                [x for p in pliki for x in (A.przytnij(A.wczytaj_wav(p)), A.cisza(300))])))

    def regeneruj(self):
        tk_ = self.wybrane()
        if tk_:
            def praca():
                try:
                    self.lektor.kawalki(tk_, odswiez=True)
                except Exception as e:
                    self.app.ui(lambda m=str(e): messagebox.showerror(TYTUL, m))
                self.app.ui(self.odswiez)
                self.app.ui(self.odtworz)
            threading.Thread(target=praca, daemon=True).start()

    def podmien(self):
        tk_ = self.wybrane()
        if len(tk_) != 1:
            messagebox.showinfo(TYTUL, "Zaznacz jeden fragment.", parent=self)
            return
        p = filedialog.askopenfilename(filetypes=[("WAV", "*.wav")], parent=self)
        if p:
            try:
                A.wczytaj_wav(p)
            except Exception as e:
                messagebox.showerror(TYTUL, f"To nie jest obsługiwany plik WAV (PCM): {e}", parent=self)
                return
            shutil.copy(p, os.path.join(T.NAGRANIA, T.nazwa_pliku(tk_[0]) + ".wav"))
            self.odswiez()
            self.app.odswiez_fragmenty()

    def usun_wlasne(self):
        pliki = self._pliki()
        if not pliki or not messagebox.askyesno(TYTUL, f"Usunąć {len(pliki)} zaznaczonych plików z dysku?",
                                                parent=self):
            return
        for p in pliki:
            try:
                os.remove(p)
            except OSError as e:
                messagebox.showerror(TYTUL, str(e), parent=self)
                break
        self.odswiez()
        self.app.odswiez_fragmenty()

    def eksport(self):
        tk_ = self.wybrane()
        if len(tk_) != 1:
            return
        p = filedialog.asksaveasfilename(defaultextension=".wav", initialfile=T.nazwa_pliku(tk_[0]) + ".wav",
                                         parent=self)
        if p:
            threading.Thread(target=lambda: A.zapisz_wav(p, self.lektor.kawalki(tk_)[0]), daemon=True).start()

    def generuj(self):
        t = self.nowy.get().strip()
        if t:
            self.app.glosnik.dodaj("fragment", lambda: (t, self.lektor.kawalki([t])[0]))
            self.after(3000, self.odswiez)

    def bank(self):
        """Generuje wszystkie fragmenty trybu modułowego (zwroty, liczebniki, godziny, stacje…)."""
        lista = [t for _, t in self.app.lista_fragmentow()]
        brak = [t for t in lista if self.lektor.stan(t) == "brak"]
        if not brak:
            messagebox.showinfo(TYTUL, f"Wszystkie {len(lista)} fragmenty są już wygenerowane.", parent=self)
            return
        znaki = sum(len(t) for t in brak)
        if not messagebox.askyesno(TYTUL, f"Do wygenerowania: {len(brak)} z {len(lista)} fragmentów "
                                          f"(ok. {znaki} znaków) obecnym głosem.\n"
                                          "SAPI: kilka–kilkanaście minut; Polly: płatne wg cennika AWS.",
                                   parent=self):
            return

        def praca():
            try:
                for i in range(0, len(brak), 50):
                    self.lektor.kawalki(brak[i:i + 50])
                    g = min(len(brak), i + 50)
                    self.app.ui(lambda g=g: self.app.status(f"Generowanie: {g}/{len(brak)}"))
                self.app.ui(lambda: self.app.status("Wszystkie fragmenty wygenerowane"))
            except Exception as e:
                self.app.ui(lambda m=str(e): messagebox.showerror(TYTUL, m))
            self.app.ui(self.odswiez)
            self.app.ui(self.app.odswiez_fragmenty)
        threading.Thread(target=praca, daemon=True).start()


# ------------------------------------------------------------------ okno: ustawienia

class Ustawienia(tk.Toplevel):
    POLA = [
        ("API PLK", [
            ("api_klucz", "Klucz API (X-API-Key)", "haslo", 50),
        ]),
        ("Synteza mowy", [
            ("tts", "Silnik", "tts", 0),
            ("glos", "Głos", "glos", 40),
            ("tempo", "Tempo (SAPI −10…10, Polly/Edge %)", "int", 6),
            ("polly_region", "Polly: region", "str", 16),
            ("polly_klucz", "Polly: Access Key ID", "str", 30),
            ("polly_sekret", "Polly: Secret Key", "haslo", 40),
            ("polly_silnik", "Polly: silnik", ("standard", "neural", "generative"), 0),
            ("eleven_klucz", "ElevenLabs: klucz API", "haslo", 40),
            ("eleven_model", "ElevenLabs: model", ("eleven_multilingual_v2", "eleven_v4", "eleven_v4_turbo",
                                                   "eleven_v3", "eleven_turbo_v2_5", "eleven_flash_v2_5"), 0),
            ("eleven_stability", "ElevenLabs: stabilność (0–1)", "float", 6),
            ("eleven_similarity", "ElevenLabs: podobieństwo (0–1)", "float", 6),
            ("eleven_style", "ElevenLabs: styl (0–1)", "float", 6),
            ("eleven_seed", "ElevenLabs: seed (puste = losowo)", "str", 12),
            ("tryb", "Tryb syntezy", ("zdania", "moduly"), 0),
            ("dziennik", "Zapisuj dziennik diagnostyczny (dane/dziennik: opóźnienia z API, tablice, zapowiedzi)",
             "bool", 0),
            ("folder_nagran", "Własny folder nagrań (zapowiedzi najpierw z niego; brakujące – z folderu "
             "silnika albo synteza)", "folder_nagran", 0),
            ("nagrania_wszedzie", "Przed syntezą szukaj gotowych nagrań w całym folderze „nagrania” "
             "(podfoldery, inne głosy)", "bool", 0),
            ("moduly_scalaj", "Moduły: łącz krótki stały tekst ze zmienną (np. „na tor drugi”) – mniej plików",
             "bool", 0),
            ("pauza_modul_ms", "Pauza między modułami [ms]", "int", 6),
            ("pauza_przecinek_ms", "Pauza na przecinku [ms]", "int", 6),
            ("pauza_zdanie_ms", "Pauza między zdaniami [ms]", "int", 6),
            ("gong", "Gong przed komunikatem (§3.14)", "bool", 0),
            ("gong_plik", "Plik gongu (WAV, puste = wbudowany)", "plik", 40),
        ]),
        ("Stacja (Ipi-9 §3)", [
            ("wyswietlacze", "Stacja ma wyświetlacze – komunikat 1× (bez: 2×, pierwszy bez zwrotów grzeczn.)",
             "bool", 0),
            ("pauza_powtorzenie_ms", "Pauza między powtórzeniami [ms]", "int", 6),
            ("odstep_zapowiedzi_s", "Odstęp między kolejnymi zapowiedziami z kolejki [s]", "int", 4),
            ("glosnosc_noc_proc", "Głośność 22:00–6:00 [%]", "int", 5),
            ("jeden_peron", "Stacja z jednym peronem (bez numeru peronu)", "bool", 0),
            ("jeden_tor", "Peron z jednym torem (bez numeru toru)", "bool", 0),
            ("sektory", "Perony z sektorami (dopisek o sektorach)", "bool", 0),
            ("miejsce_ochrony", "Gdzie jest ochrona dworca (do komunikatu o bagażu)", "str", 40),
        ]),
        ("Treść", [
            ("przez_ile", "Ile stacji „przez”", "int", 4),
            ("wazne_stacje", "Stacje ważne – fragmenty nazw (po przecinku)", "str", 50),
            ("przewoznik", "Nazwa przewoźnika", ("auto", "zawsze", "nigdy"), 0),
            ("rezerwacja", "Dopisek o rezerwacji miejsc", "bool", 0),
            ("krok_opoznienia", "Zaokrąglanie opóźnienia [min]", "int", 4),
        ]),
        ("Automat (Ipi-9 §3 ust. 10, 15–17)", [
            ("auto_wjazd_min", "Wjazd: ile minut przed przyjazdem (2–5)", "int", 4),
            ("auto_poczatkowa_min", "Stacja początkowa: wjazd ile minut przed odjazdem", "int", 4),
            ("peron_wczesniej_min", "Tablice krawędziowe: pociąg przyjeżdżający – pokazuj do tylu minut "
             "przed przyjazdem, jeśli tor jest wolny (0 – tylko od zapowiedzi wjazdu)", "int", 4),
            ("peron_wczesniej_pocz_min", "Tablice krawędziowe: pociąg zaczynający bieg – pokazuj do tylu minut "
             "przed odjazdem, jeśli tor jest wolny (0 – tylko od podstawienia)", "int", 4),
            ("auto_odjazd_min", "Odjazd: ile minut przed (0,5–2)", "int", 4),
            ("auto_odjazd_posrednia", "Odjazd na stacji pośredniej (przy postoju ≥ 5 min)", "bool", 0),
            ("auto_postoj_min", "Postój: zapowiadaj, gdy dłuższy niż [min] (0 = nie)", "int", 4),
            ("auto_przejazd_min", "Przejazd: ile minut przed (1–2)", "int", 4),
            ("auto_prog_opoznienia", "Opóźnienie: zapowiadaj powyżej [min]", "int", 4),
            ("auto_waznosc_s", "Ważność zapowiedzi w kolejce [s] (starsze są pomijane)", "int", 4),
            ("auto_odwolania", "Zapowiadaj odwołania", "bool", 0),
            ("auto_przejazdy", "Zapowiadaj przejazdy bez zatrzymania", "bool", 0),
            ("auto_bagaz", "Cyklicznie: bagaż (60/120 min)", "bool", 0),
            ("auto_monitoring", "Cyklicznie: monitoring (60/120 min)", "bool", 0),
            ("auto_palenie", "Cyklicznie: zakaz palenia (120 min)", "bool", 0),
            ("auto_mroz", "Kod pogodowy: mróz / wiatr (co 30 min)", "bool", 0),
            ("auto_upal", "Kod pogodowy: upał (15 min przed każdym wjazdem)", "bool", 0),
            ("godziny_szczytu", "Godziny szczytu (np. 6-9, 14-18)", "str", 16),
            ("odswiezanie_s", "Odświeżanie opóźnień co [s] (Basic: ≥ 120)", "int", 6),
            ("horyzont_min", "Tablica: ile minut do przodu", "int", 6),
        ]),
        ("Tablice odjazdów", [
            ("tablice_port", "Port serwera tablic", "int", 6),
            ("tablice_siec", "Tablice dostępne z innych komputerów w sieci lokalnej", "bool", 0),
            ("nie_wygaszaj", "Nie wygaszaj monitora i nie usypiaj komputera, gdy program działa", "bool", 0),
        ]),
    ]

    def __init__(self, app: App):
        super().__init__(app)
        self.app = app
        self.z = app.z
        self.title("Ustawienia")
        self.geometry("880x700")
        can = tk.Canvas(self, highlightthickness=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=can.yview)
        f = ttk.Frame(can)
        f.bind("<Configure>", lambda e: can.configure(scrollregion=can.bbox("all")))
        okno_f = can.create_window((0, 0), window=f, anchor="nw")
        f.columnconfigure(0, weight=1)
        can.bind("<Configure>", lambda e: can.itemconfigure(okno_f, width=max(e.width, f.winfo_reqwidth())))
        can.configure(yscrollcommand=sb.set)
        dol = ttk.Frame(self)
        dol.pack(side="bottom", fill="x", padx=8, pady=8)
        can.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        can.bind("<Enter>", lambda e: can.bind_all("<MouseWheel>", lambda ev: can.yview_scroll(
            int(-ev.delta / 120) or (-1 if ev.delta > 0 else 1), "units")))
        can.bind("<Leave>", lambda e: can.unbind_all("<MouseWheel>"))

        self.uv = {}
        for r, (sekcja, pola) in enumerate(self.POLA):
            lf = ttk.LabelFrame(f, text=sekcja)
            lf.grid(row=r, column=0, sticky="we", padx=8, pady=6)
            lf.columnconfigure(1, weight=1)
            if sekcja == "Synteza mowy":
                # zalecana konfiguracja do współpracy z wbudowanym modelem Piper i paczką nagrań CSDIP
                ram = tk.Frame(lf, bg="#eef4fb", highlightbackground="#9fbbe0", highlightthickness=1)
                ram.grid(row=0, column=0, columnspan=3, sticky="we", padx=4, pady=(4, 8))
                tk.Label(ram, bg="#eef4fb", justify="left", anchor="w", wraplength=560, text=(
                    "Zalecana konfiguracja (głos CSDIP – model Piper dołączony do programu):\n"
                    "• Silnik: Piper – własny model offline\n"
                    "• Tryb syntezy: moduły\n"
                    "• Włączone „Przed syntezą szukaj gotowych nagrań…”\n"
                    "• Własny folder nagrań: CSDIP (rozpakowana paczka CSDIP_paczka_nagran do dane\\nagrania)")
                         ).pack(side="left", padx=6, pady=4, fill="x", expand=True)
                ttk.Button(ram, text="Ustaw zalecane", command=self.zalecane).pack(side="right", padx=6)
            for i, (k, etyk, typ, szer) in enumerate(pola, start=1 if sekcja == "Synteza mowy" else 0):
                val = self.z.cfg.get(k, E.DOMYSLNA_KONFIG.get(k))
                if typ == "bool":
                    # pole wyboru z opisem po prawej – długie opisy nie rozpychają kolumny etykiet
                    v = tk.BooleanVar(value=bool(val))
                    tk.Checkbutton(lf, variable=v, text=etyk, anchor="w", justify="left", wraplength=430) \
                        .grid(row=i, column=1, columnspan=2, sticky="w", pady=1)
                    self.uv[k] = (v, typ)
                    continue
                ttk.Label(lf, text=etyk, wraplength=300, justify="right", anchor="e").grid(
                    row=i, column=0, sticky="e", padx=(8, 4), pady=2)
                if typ == "tts":
                    v = tk.StringVar(value=T.OPISY.get(val, val))
                    cb = ttk.Combobox(lf, textvariable=v, values=list(T.OPISY.values()), state="readonly",
                                      width=38)
                    cb.grid(row=i, column=1, sticky="w")
                    cb.bind("<<ComboboxSelected>>", lambda e: self.zmiana_silnika())
                elif typ == "glos":
                    v = tk.StringVar(value=val)
                    self.cb_glos = ttk.Combobox(lf, textvariable=v, width=szer)
                    self.cb_glos.grid(row=i, column=1, sticky="w")
                    ttk.Button(lf, text="Wykryj głosy", command=self.wykryj).grid(row=i, column=2, padx=4)
                elif typ == "folder_nagran":
                    v = tk.StringVar(value=val or "(brak – folder silnika)")
                    cb = ttk.Combobox(lf, textvariable=v, state="readonly", width=38,
                                      postcommand=lambda: None)
                    cb.configure(postcommand=lambda c=cb: c.configure(
                        values=["(brak – folder silnika)"] + self.app.lektor.foldery_nagran()))
                    cb.grid(row=i, column=1, sticky="w")
                    ttk.Button(lf, text="Otwórz", command=lambda: otworz(T.NAGRANIA)).grid(row=i, column=2, padx=4)
                elif isinstance(typ, tuple):
                    v = tk.StringVar(value=val)
                    ttk.Combobox(lf, textvariable=v, values=typ, width=24,
                                 state="normal" if k == "eleven_model" else "readonly").grid(
                        row=i, column=1, sticky="w")
                else:
                    v = tk.StringVar(value="" if val is None else str(val))
                    ttk.Entry(lf, textvariable=v, width=szer, show="•" if typ == "haslo" else "").grid(
                        row=i, column=1, sticky="w")
                    if typ == "plik":
                        ttk.Button(lf, text="…", width=3, command=lambda vv=v: vv.set(
                            filedialog.askopenfilename(filetypes=[("WAV", "*.wav")], parent=self) or vv.get())
                        ).grid(row=i, column=2, sticky="w")
                    if k == "api_klucz":
                        ttk.Button(lf, text="Załóż darmowy klucz…",
                                   command=lambda: webbrowser.open("https://pdp-api.plk-sa.pl/")).grid(
                            row=i, column=2, padx=4)
                self.uv[k] = (v, typ)
        ttk.Button(dol, text="Zapisz", command=self.zapisz).pack(side="right")
        ttk.Button(dol, text="Anuluj", command=self.destroy).pack(side="right", padx=6)
        ttk.Button(dol, text="▶ Test głosu", command=self.test).pack(side="left")

    def _silnik_id(self):
        odw = {v: k for k, v in T.OPISY.items()}
        v = self.uv["tts"][0].get()
        return odw.get(v, v)

    def zmiana_silnika(self):
        """Każdy silnik ma własny głos – przełączenie silnika podstawia jego głos."""
        stary = getattr(self, "_ost_silnik", self.z.cfg.get("tts"))
        g = self.uv["glos"][0]
        self.z.cfg["glos_" + str(stary)] = g.get()
        nowy = self._silnik_id()
        g.set(self.z.cfg.get("glos_" + nowy, ""))
        self.cb_glos["values"] = []
        self._ost_silnik = nowy

    def odczytaj(self):
        odw = {v: k for k, v in T.OPISY.items()}
        for k, (v, typ) in self.uv.items():
            val = v.get()
            if typ == "int":
                try:
                    val = int(str(val).strip() or 0)
                except ValueError:
                    val = E.DOMYSLNA_KONFIG.get(k, 0)
            elif typ == "float":
                try:
                    val = float(str(val).strip().replace(",", ".") or 0)
                except ValueError:
                    val = E.DOMYSLNA_KONFIG.get(k, 0.0)
            elif typ == "tts":
                val = odw.get(val, val)
            elif typ == "folder_nagran":
                val = "" if str(val).startswith("(brak") else str(val).strip()
            elif typ != "bool":
                val = str(val).strip()
            self.z.cfg[k] = val
        self.z.cfg["glos_" + str(self.z.cfg.get("tts"))] = self.z.cfg.get("glos", "")
        self._ost_silnik = self.z.cfg.get("tts")

    def zalecane(self):
        """Wypełnia pola zalecaną konfiguracją (zapis dopiero po „Zapisz”)."""
        ust = {"tts": T.OPISY["piper"], "tryb": "moduly", "nagrania_wszedzie": True, "moduly_scalaj": True,
               "folder_nagran": "CSDIP"}
        for k, w in ust.items():
            if k in self.uv:
                self.uv[k][0].set(w)
        if "glos" in self.uv:
            self.uv["glos"][0].set(T.PIPER_DOMYSLNY)
        if not os.path.isdir(os.path.join(T.NAGRANIA, "CSDIP")):
            messagebox.showinfo(TYTUL, "Ustawione. Folderu dane\\nagrania\\CSDIP jeszcze nie ma – rozpakuj tam paczkę "
                                "CSDIP_paczka_nagran (z wydania na GitHubie). Do tego czasu brakujące frazy "
                                "wygeneruje model Piper.", parent=self)

    def zapisz(self):
        self.odczytaj()
        self.z.zapisz_cfg()
        self.app.po_zmianie_ustawien()
        self.app.status("Zapisano ustawienia")
        self.destroy()

    def wykryj(self):
        self.odczytaj()
        s = self.app.lektor.silnik()

        def praca():
            try:
                gl = s.glosy()
            except Exception as e:
                self.app.ui(lambda m=str(e): messagebox.showerror(TYTUL, m, parent=self))
                return

            def po():
                self.cb_glos["values"] = gl
                pl = [g for g in gl if any(x in g.lower() for x in ("pl", "ewa", "ivona", "franek"))]
                if pl and not self.uv["glos"][0].get():
                    self.uv["glos"][0].set(next((g for g in pl if "franek" in g.lower()),
                                                next((g for g in pl if "ewa" in g.lower()), pl[0])))
                msg = "Znalezione głosy:\n" + ("\n".join(gl) if gl else "(brak)")
                silnik = self.app.z.cfg.get("tts")
                if silnik in ("sapi", "sapi32") and not any("ivona" in g.lower() for g in gl):
                    msg += ("\n\nNie ma tu IVONY – SAPI ma tylko głosy Microsoftu, więc to nie będzie Ewa.\n"
                            "Ewa (IVONA) jest dostępna w silniku „Amazon Polly – Ewa” (silnik standard).")
                    if silnik == "sapi":
                        msg += "\nJeśli IVONA jest zainstalowana, spróbuj silnika 32-bit."
                messagebox.showinfo(TYTUL, msg, parent=self)
            self.app.ui(po)
        threading.Thread(target=praca, daemon=True).start()

    def test(self):
        self.odczytaj()
        zp = E.Zapowiedz(typ="wjazd_posrednia", kategoria="IC", przewoznik="IC", nazwa="Sobieski",
                         ze="Gdynia Główna", do="Kraków Główny", przez=["Warszawa Centralna", "Kielce"],
                         tor="4", peron="II")
        self.app.glosnik.dodaj("test głosu", lambda: self.app.audio(zp, True))


def pamiec_mb():
    """Pamięć procesu (Windows: working set, inne: maks. RSS) w MB."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(c)
            ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c),
                                                     c.cb)
            return c.WorkingSetSize // 1048576
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    except Exception:
        return -1


def zglos_wyjatek(skad, info=None):
    """Pełny ślad wyjątku do dziennika i dane/dziennik/bledy.txt."""
    import traceback
    info = info or sys.exc_info()
    slad = "".join(traceback.format_exception(*info))
    print(slad, file=sys.stderr)
    try:
        import live
        live.dziennik(f"BŁĄD ({skad}): {info[1]}")
        os.makedirs(live.DZIENNIK, exist_ok=True)
        with open(os.path.join(live.DZIENNIK, "bledy.txt"), "a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} – {skad}\n{slad}")
    except Exception:
        pass


def wlacz_diagnostyke():
    """Twarde awarie (np. błąd w bibliotece C, Tk, audio) – zrzut stosów wszystkich wątków do
    dane/dziennik/awaria.txt (faulthandler); nieobsłużone wyjątki w wątkach i głównym – do bledy.txt."""
    import faulthandler
    import live
    try:
        os.makedirs(live.DZIENNIK, exist_ok=True)
        f = open(os.path.join(live.DZIENNIK, "awaria.txt"), "a", encoding="utf-8")
        f.write(f"\n===== start {datetime.now():%Y-%m-%d %H:%M:%S}, wersja {WERSJA}\n")
        f.flush()
        faulthandler.enable(f, all_threads=True)
        wlacz_diagnostyke.plik = f                    # nie zamykać – faulthandler pisze do niego przy awarii
    except Exception:
        pass
    sys.excepthook = lambda *e: zglos_wyjatek("wątek główny", e)
    threading.excepthook = lambda a: zglos_wyjatek(f"wątek {a.thread.name if a.thread else '?'}",
                                                  (a.exc_type, a.exc_value, a.exc_traceback))


def main():
    wlacz_diagnostyke()
    import live
    live.dziennik(f"START CSDIP Sim {WERSJA}")
    try:
        a = App()
        a.after(60_000, a._monitor_zasobow)
        a.mainloop()
    except Exception:
        zglos_wyjatek("main")
        raise
    finally:
        live.dziennik("KONIEC programu (mainloop zakończony)")


if __name__ == "__main__":
    main()
