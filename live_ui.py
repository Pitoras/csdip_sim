"""Okno „Na żywo”: tablica stacji z API PLK + automat zapowiedzi wg Ipi-9."""
import json
import threading
import traceback
import webbrowser
from datetime import datetime, timedelta

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import engine as E
import live as L

TYTUL = "Na żywo – CSDIP Sim"

RODZAJE = [("Wjazd", "wjazd"), ("Postój", "stoi"), ("Odjazd", "odjazd"), ("Opóźnienie", "opoznienie"),
           ("Odwołanie", "odwolanie"), ("Zmiana toru", "zmiana_toru"), ("Przejazd", "przejazd"),
           ("Skończył bieg", "skonczyl_bieg")]


class OknoNaZywo(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.z = app.z
        self.title(TYTUL)
        self.geometry("1220x760")
        self.katalog = app._katalog()
        self.klient = None
        self.tablica = None
        self.planer = L.Planer(self.z.cfg)
        self.pobieranie = False
        self._wiersze = {}
        self._prop = {}
        self._ost_tabela = None

        # --- góra: klucz, stacja
        gora = ttk.Frame(self)
        gora.pack(fill="x", padx=6, pady=6)
        ttk.Label(gora, text="Klucz API:").grid(row=0, column=0, sticky="e")
        self.klucz_v = tk.StringVar(value=self.z.cfg.get("api_klucz", ""))
        ttk.Entry(gora, textvariable=self.klucz_v, width=42, show="•").grid(row=0, column=1, sticky="w")
        ttk.Button(gora, text="Załóż darmowy klucz…",
                   command=lambda: webbrowser.open("https://pdp-api.plk-sa.pl/")).grid(row=0, column=2, padx=4)
        ttk.Label(gora, text="Stacja:").grid(row=1, column=0, sticky="ne", pady=(6, 0))
        self.szukaj_v = tk.StringVar()
        e = ttk.Entry(gora, textvariable=self.szukaj_v, width=42)
        e.grid(row=1, column=1, sticky="w", pady=(6, 0))
        e.bind("<KeyRelease>", lambda ev: self.filtruj())
        self.lb = tk.Listbox(gora, height=4, width=44, exportselection=False)
        self.lb.grid(row=2, column=1, sticky="w")
        self.lb.bind("<Double-Button-1>", lambda ev: self.wczytaj())
        pr = ttk.Frame(gora)
        pr.grid(row=1, column=2, rowspan=2, sticky="nw", padx=4, pady=(6, 0))
        ttk.Button(pr, text="Wczytaj tablicę", command=self.wczytaj).pack(fill="x")
        ttk.Button(pr, text="Pobierz listę stacji", command=self.pobierz_stacje).pack(fill="x", pady=3)
        ttk.Button(pr, text="Odśwież teraz", command=lambda: self.odswiez(rozklad=False)).pack(fill="x")

        info = ttk.Frame(gora)
        info.grid(row=0, column=3, rowspan=3, sticky="nw", padx=16)
        self.stacja_v = tk.StringVar(value=self.z.cfg.get("stacja_nazwa") or "(nie wybrano stacji)")
        ttk.Label(info, textvariable=self.stacja_v, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.api_v = tk.StringVar()
        ttk.Label(info, textvariable=self.api_v, foreground="#555").pack(anchor="w")
        self.auto_v = tk.BooleanVar(value=False)
        self.automat_wl = False
        ttk.Checkbutton(info, text="AUTOMAT – zapowiadaj samodzielnie (Ipi-9 §3)", variable=self.auto_v,
                        command=self.przelacz_auto).pack(anchor="w", pady=(6, 0))
        self.odsw_v = tk.BooleanVar(value=True)
        ttk.Checkbutton(info, text="odświeżaj opóźnienia automatycznie", variable=self.odsw_v).pack(anchor="w")
        ttk.Button(info, text="Zapisz odpowiedź API…", command=self.zapisz_odpowiedz).pack(anchor="w", pady=(4, 0))
        # filtr kategorii: ukryte pociągi nie trafiają na tablice ani do automatu (na liście – szare)
        self.mb_filtr = ttk.Menubutton(info, text=self._opis_filtra())
        self.m_filtr = tk.Menu(self.mb_filtr, tearoff=0, postcommand=self._menu_filtra)
        self.mb_filtr["menu"] = self.m_filtr
        self.mb_filtr.pack(anchor="w", pady=(4, 0))

        # --- tablica
        kol = ("przyj", "odj", "rzecz", "pociag", "relacja", "peron", "opozn", "status", "propozycja")
        nagl = ("Przyjazd", "Odjazd", "Rzecz.", "Pociąg", "Relacja", "Peron/tor", "Opóźn.", "Status", "Propozycja")
        szer = (62, 62, 55, 170, 300, 75, 55, 170, 190)
        ramka = ttk.Frame(self)
        ramka.pack(fill="both", expand=True, padx=6)
        self.tv = ttk.Treeview(ramka, columns=kol, show="headings", selectmode="browse")
        for k, n, s in zip(kol, nagl, szer):
            self.tv.heading(k, text=n)
            self.tv.column(k, width=s, stretch=k == "relacja")
        sb = ttk.Scrollbar(ramka, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tv.tag_configure("op", foreground="#b06000")
        self.tv.tag_configure("op2", foreground="#c00000")
        self.tv.tag_configure("odw", foreground="#c00000", background="#fbe9e9")
        self.tv.tag_configure("skr", foreground="#1050b0")
        self.tv.tag_configure("ukryty", foreground="#9a9a9a")
        # wiersz pociągu, którego zapowiedź właśnie leci (tag skonfigurowany jako ostatni – ma pierwszeństwo)
        import tkinter.font as tkfont
        self._f_mowi = tkfont.nametofont("TkDefaultFont").copy()
        self._f_mowi.configure(slant="italic")
        self.tv.tag_configure("mowi", background="#fff6cc", font=self._f_mowi)
        self.tv.bind("<Double-Button-1>", lambda e: self.do_formularza())

        akc = ttk.Frame(self)
        akc.pack(fill="x", padx=6, pady=4)
        ttk.Button(akc, text="▶ Wygłoś teraz", command=lambda: self.wyglos(None)).pack(side="left")
        mb = ttk.Menubutton(akc, text="albo jako…")
        menu = tk.Menu(mb, tearoff=0)
        for n, r in RODZAJE:
            menu.add_command(label=n, command=lambda r=r: self.wyglos(r))
        mb["menu"] = menu
        mb.pack(side="left", padx=4)
        ttk.Button(akc, text="→ Do formularza", command=self.do_formularza).pack(side="left", padx=10)
        ttk.Button(akc, text="Przygotuj nagrania (najbliższe 2 h)", command=self.przygotuj).pack(side="right")
        # tablice na danych z API (na żywo); tablice z menu głównego korzystają z własnego rozkładu
        self.b_tab = tk.Button(akc, text="🖥  Tablice", font=("Segoe UI", 10, "bold"), bg="#1d4f91", fg="white",
                               activebackground="#2b67b5", activeforeground="white", relief="flat", padx=12,
                               command=lambda: self.app.pokaz_menu_tablic(self.b_tab, "live"))
        self.b_tab.pack(side="right", padx=8)

        self.txt_log = tk.Text(self, height=9, wrap="word", state="disabled", font=("Consolas", 9))
        self.txt_log.pack(fill="both", padx=6, pady=(0, 6))
        self.txt_log.tag_configure("blad", foreground="#c00000")

        self.filtruj()
        if not self.katalog.stacje:
            self.log("Brak listy stacji – wpisz klucz API i kliknij „Pobierz listę stacji” (1 zapytanie).")
        self.protocol("WM_DELETE_WINDOW", self.zamknij)
        if self.z.cfg.get("stacja_id") and self.z.cfg.get("api_klucz"):
            self.after(300, self.wczytaj)
        self.after(1000, self.zegar)

    # --- pomocnicze
    def log(self, s, blad=False):
        L.dziennik(("UI   " if not (blad or s.startswith("BŁĄD")) else "BŁĄD ") + s)
        linia = f"{datetime.now():%H:%M:%S}  {s}\n"
        w = self.txt_log
        w.configure(state="normal")
        w.insert("end", linia, ("blad",) if blad or s.startswith("BŁĄD") else ())
        w.see("end")
        if int(w.index("end").split(".")[0]) > 2000:
            w.delete("1.0", "500.0")
        w.configure(state="disabled")

    def _zapisz_klucz(self):
        k = self.klucz_v.get().strip()
        if k != self.z.cfg.get("api_klucz"):
            self.z.cfg["api_klucz"] = k
            self.z.zapisz_cfg()
        self.klient = L.Klient(k, log=lambda m: self.app.ui(lambda: self.log(m)))
        return self.klient

    def w_tle(self, opis, fn, po=None):
        def praca():
            try:
                w = fn()
                if po:
                    self.app.ui(lambda: po(w))
            except Exception as e:
                traceback.print_exc()
                msg = str(e)
                self.app.ui(lambda: self.log(f"BŁĄD ({opis}): {msg}", blad=True))
            finally:
                self.app.ui(self.pokaz_limity)
        threading.Thread(target=praca, daemon=True).start()

    def pokaz_limity(self):
        k = self.klient
        if k and self.winfo_exists():
            self.api_v.set(f"API: zapytań w tej sesji {k.licznik} · zostało {k.limit_h or '?'}/h, "
                           f"{k.limit_d or '?'}/dobę")

    def filtruj(self):
        self.lb.delete(0, "end")
        self._wyniki = self.katalog.szukaj(self.szukaj_v.get(), 60)
        for s in self._wyniki:
            self.lb.insert("end", f"{s['nazwa']}  [{s['id']}]")

    # --- API
    def pobierz_stacje(self):
        k = self._zapisz_klucz()

        def po(st):
            self.katalog.zapisz(st)
            self.filtruj()
            self.log(f"Pobrano {len(st)} stacji")
        self.w_tle("lista stacji", k.stacje, po)

    def wczytaj(self):
        sel = self.lb.curselection()
        if sel:
            s = self._wyniki[sel[0]]
            self.z.cfg["stacja_id"], self.z.cfg["stacja_nazwa"] = s["id"], s["nazwa"]
            self.z.zapisz_cfg()
        sid = self.z.cfg.get("stacja_id")
        if not sid:
            messagebox.showinfo(TYTUL, "Wybierz stację z listy.", parent=self)
            return
        k = self._zapisz_klucz()
        self.tablica = L.Tablica(k, sid, log=lambda m: self.app.ui(lambda: self.log(m)))
        self.tablica.filtr_cfg = self.z.cfg
        self.planer = L.Planer(self.z.cfg)
        self.app.tablica_aktywna = self.tablica          # dla tablic odjazdów
        self.stacja_v.set(self.z.cfg.get("stacja_nazwa") or str(sid))
        self.odswiez(rozklad=True)

    def odswiez(self, rozklad=False):
        t = self.tablica
        if not t:
            return
        if self.pobieranie:
            # trwa pobieranie (np. dla poprzedniej stacji) – ponów zaraz po nim, zamiast zgubić prośbę
            self._ponow = bool(getattr(self, "_ponow", False)) or rozklad
            return
        self._ponow = None
        self.pobieranie = True

        def praca():
            try:
                if rozklad or t.dzien_rozkladu != datetime.now().date():
                    t.wczytaj_rozklad()
                    typy = sorted({p.typ_postoju for p in t.postoje.values() if p.typ_postoju})
                    if typy:
                        self.app.ui(lambda: self.log("Typy postojów w rozkładzie: " + ", ".join(typy)))
                t.wczytaj_realizacje()
            finally:
                def koniec():
                    self.pobieranie = False
                    self.odswiez_tabele()
                    ponow = getattr(self, "_ponow", None)
                    if ponow is not None or self.tablica is not t:
                        self._ponow = None
                        self.odswiez(rozklad=bool(ponow) or self.tablica is not t)
                self.app.ui(koniec)
        self.w_tle("tablica", praca)

    def zapisz_odpowiedz(self):
        if not self.klient or not self.klient.ostatnie:
            messagebox.showinfo(TYTUL, "Nie ma jeszcze żadnej odpowiedzi z API.", parent=self)
            return
        p = filedialog.asksaveasfilename(defaultextension=".json", initialfile="odpowiedz_api_plk.json",
                                         parent=self)
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self.klient.ostatnie, f, ensure_ascii=False, indent=1)
            self.log(f"Zapisano {p}")

    # --- tablica
    def odswiez_tabele(self):
        t = self.tablica
        if not t or not self.winfo_exists():
            return
        teraz = datetime.now()
        prog = int(self.z.cfg.get("auto_prog_opoznienia", 5) or 5)
        sel = self.tv.selection()
        self.tv.delete(*self.tv.get_children())
        self._wiersze = {}
        self._prop = {}
        # także pociągi, które już stoją na stacji (przyjechały wcześniej, a odjazd mają przed sobą) –
        # tablica odjazdów je pokazuje, więc lista też musi
        for p in t.okno(teraz - timedelta(hours=6),
                        teraz + timedelta(minutes=int(self.z.cfg.get("horyzont_min", 120) or 120)), wszystkie=True):
            if p.techniczny:
                continue
            ostatni = p.rzecz_odj() or p.rzecz_przyj() or p.czas_ref
            if ostatni < teraz - timedelta(minutes=10):
                continue
            # rzeczywisty czas tak jak na tablicy odjazdów: odjazd, a gdy pociąg kończy bieg – przyjazd
            rz = p.rzecz_odj() if p.odj and p.rola != "koncowa" else p.rzecz_przyj()
            relacja = f"{p.skr_od or p.ze} → {p.skr_do or p.do}"
            peron = (p.peron_p or p.peron_o or "–") + " / " + (p.tor_p or p.tor_o or "–")
            op = p.opoznienie
            tag = ""
            if p.odwolany:
                stat, tag, prop = "ODWOŁANY", "odw", L.typ_dla(p, "odwolanie")
            else:
                # etap na NASZEJ stacji (z czasów rzeczywistych), a nie tylko status całego kursu z API
                rp, ro = p.rzecz_przyj(), p.rzecz_odj()
                if p.rola == "poczatkowa":
                    etap = "odjechał" if ro and ro <= teraz else (
                        "podstawiony" if ro and ro - teraz <= timedelta(minutes=int(
                            self.z.cfg.get("auto_poczatkowa_min", 10) or 10)) else "oczekuje")
                elif p.przejazd:
                    etap = "przejechał" if (rp or ro) and (rp or ro) <= teraz else "w drodze"
                elif rp and rp > teraz:
                    etap = "w drodze" if p.status != "S" else "nie wyruszył"
                elif p.rola == "koncowa":
                    etap = "zakończył bieg"
                elif ro and ro > teraz:
                    etap = "stoi na stacji"
                else:
                    etap = "odjechał"
                stat = etap + (" – częściowo odwołany" if p.status == "Q" else "")
                if p.skr_do or p.skr_od:
                    stat += " – skrócony" + (f" do {p.skr_do}" if p.skr_do else "") + \
                        (f" od {p.skr_od}" if p.skr_od else "")
                    tag = "skr"
                if p.przejazd:
                    stat = "przejazd " + stat
                if p.tylko_wysiadanie:
                    stat = "tylko wysiadanie " + stat
                if op >= 20:
                    tag = "op2"
                elif op > prog:
                    tag = tag or "op"
                # propozycja dopasowana do etapu: przed przyjazdem wjazd/opóźnienie, na stacji postój
                # albo opóźnienie odjazdu, tuż przed odjazdem – odjazd
                if etap in ("odjechał", "przejechał", "zakończył bieg"):
                    prop = ""
                elif p.przejazd:
                    prop = "przejazd"
                elif etap == "stoi na stacji" or etap == "podstawiony":
                    if ro and ro - teraz <= timedelta(minutes=max(2, int(self.z.cfg.get("auto_odjazd_min", 1) or 1) + 1)):
                        prop = L.typ_dla(p, "odjazd", prog)
                    elif p.op_odj() > prog and p.rola == "posrednia":
                        prop = "opoznienie_odjazdu"
                    else:
                        prop = "stoi"
                elif p.opozniony(prog) and rp and rp - teraz > timedelta(minutes=int(
                        self.z.cfg.get("auto_wjazd_min", 3) or 3)):
                    prop = L.typ_dla(p, "opoznienie", prog)
                else:
                    prop = L.typ_dla(p, "wjazd", prog)
            iid = "|".join(map(str, p.klucz))
            self._wiersze[iid] = p
            self._prop[iid] = prop
            if not t.widoczny(p):                    # odfiltrowana kategoria – tylko na liście, wyszarzona
                tag, stat = "ukryty", "(filtr) " + stat
            tagi = (tag, "mowi") if p.klucz == getattr(self.app, "mowi_klucz", None) else (tag,)
            self.tv.insert("", "end", iid=iid, tags=tagi, values=(
                f"{p.przyj:%H:%M}" if p.przyj and p.rola != "poczatkowa" else "",
                f"{p.odj:%H:%M}" if p.odj and p.rola != "koncowa" else "",
                f"{rz:%H:%M}" if rz else "", p.etykieta(), relacja, peron,
                f"+{op}" if op else "", stat.strip(),
                self.z.szablony.get(prop, {}).get("nazwa", prop) if prop else "–"))
        if sel and sel[0] in self._wiersze:
            self.tv.selection_set(sel[0])
        self._ost_tabela = teraz

    # --- filtr kategorii
    def _opis_filtra(self):
        tryb = self.z.cfg.get("filtr_kat_tryb", "brak")
        wyb = self.z.cfg.get("filtr_kat") or []
        if tryb == "brak" or not wyb:
            return "Filtr kategorii: wszystkie ▾"
        return ("Bez: " if tryb == "wyklucz" else "Tylko: ") + ", ".join(wyb) + " ▾"

    def _menu_filtra(self):
        m, cfg = self.m_filtr, self.z.cfg
        m.delete(0, "end")
        self._v_tryb = tk.StringVar(value=cfg.get("filtr_kat_tryb", "brak"))
        for k, n in (("brak", "Wszystkie pociągi"), ("wyklucz", "Ukryj zaznaczone"), ("tylko", "Pokaż tylko zaznaczone")):
            m.add_radiobutton(label=n, value=k, variable=self._v_tryb, command=self._zmien_filtr)
        m.add_separator()
        t = self.tablica
        kat = sorted({p.kategoria for p in t.postoje.values() if p.kategoria}) if t else []
        prz = sorted({p.przewoznik for p in t.postoje.values() if p.przewoznik}) if t else []
        wyb = {str(x).upper() for x in (cfg.get("filtr_kat") or [])}
        self._v_kat = {}
        for grupa, el in (("Kategoria", kat), ("Przewoźnik", prz)):
            if el:
                m.add_command(label=grupa, state="disabled")
            for e in el:
                v = tk.BooleanVar(value=e.upper() in wyb)
                self._v_kat[e] = v
                opis = self.z.przewoznicy.get(e, "") if grupa == "Przewoźnik" else ""
                m.add_checkbutton(label=f"  {e}" + (f" – {opis}" if opis else ""), variable=v,
                                  command=self._zmien_filtr)
        for e in sorted(wyb - {x.upper() for x in self._v_kat}):   # zapisane, a nie ma ich w tym rozkładzie
            v = tk.BooleanVar(value=True)
            self._v_kat[e] = v
            m.add_checkbutton(label=f"  {e} (brak w rozkładzie)", variable=v, command=self._zmien_filtr)

    def _zmien_filtr(self):
        cfg = self.z.cfg
        cfg["filtr_kat_tryb"] = self._v_tryb.get()
        cfg["filtr_kat"] = [k for k, v in self._v_kat.items() if v.get()]
        self.z.zapisz_cfg()
        self.mb_filtr.configure(text=self._opis_filtra())
        self.log("Filtr kategorii: " + self._opis_filtra().rstrip(" ▾"))
        self.odswiez_tabele() if hasattr(self, "odswiez_tabele") else None

    def podswietl_mowiony(self):
        """Lekkie tło i kursywa dla wiersza pociągu, którego zapowiedź jest właśnie wygłaszana."""
        k = getattr(self.app, "mowi_klucz", None)
        iid = "|".join(map(str, k)) if k else None
        for i in self.tv.tag_has("mowi"):
            if i != iid:
                self.tv.item(i, tags=tuple(t for t in self.tv.item(i, "tags") if t != "mowi"))
        if iid and self.tv.exists(iid):
            tagi = tuple(self.tv.item(iid, "tags"))
            if "mowi" not in tagi:
                self.tv.item(iid, tags=tagi + ("mowi",))

    def wybrany(self):
        sel = self.tv.selection()
        return self._wiersze.get(sel[0]) if sel else None

    def _wielu(self, p):
        tryb = self.z.cfg.get("przewoznik", "auto")
        return tryb == "zawsze" or (tryb == "auto" and self.tablica is not None
                                    and self.tablica.wielu_przewoznikow(p.kategoria))

    def zapowiedz(self, p, typ, opis="", auto=False):
        prog = int(self.z.cfg.get("auto_prog_opoznienia", 5) or 5)
        if typ in ("wjazd", "odjazd", "opoznienie", "odwolanie"):
            typ = L.typ_dla(p, typ, prog)
        zp = L.do_zapowiedzi(p, typ, self.z.cfg, self._wielu(p))
        nazwa = f"{opis or self.z.szablony.get(typ, {}).get('nazwa', typ)} – {p.etykieta()}"
        self.app.glosnik.dodaj(nazwa, lambda: self.app.audio(zp, None),
                               self._waznosc(p, typ, zp, opis, auto), klucz=p.klucz, auto=auto)

    def _waznosc(self, p, typ, zp, opis, auto):
        """Sprawdzenie, czy zapowiedź czekająca w kolejce jest jeszcze aktualna (gęsty ruch, zmiana stacji).
        Wołane z wątku głośnika tuż przed syntezą i przed odtworzeniem."""
        t0 = datetime.now()
        tablica = self.tablica
        klucz = p.klucz
        stary_tekst = E.tekst_calosci(self.app.bud.buduj(zp))

        def sprawdz():
            teraz = datetime.now()
            if self.tablica is not tablica:
                return "pomin", "zmieniono stację"
            if auto and not self.automat_wl:          # (wątek głośnika – bez sięgania do zmiennych Tk)
                return "pomin", "automat wyłączony"
            if auto:
                limit = int(self.z.cfg.get("auto_waznosc_s", 120) or 120)
                if (teraz - t0).total_seconds() > limit:
                    return "pomin", f"czekała w kolejce ponad {limit} s"
            q = tablica.postoje.get(klucz, p)
            prog = int(self.z.cfg.get("auto_prog_opoznienia", 5) or 5)
            rp, ro = q.rzecz_przyj(), q.rzecz_odj()
            minelo = timedelta(minutes=1)
            # stan pociągu zmienił się tak, że ta zapowiedź straciła sens
            if typ.startswith("odwolanie"):
                if not q.odwolany:
                    return "pomin", "pociąg nie jest już odwołany"
            elif q.odwolany:
                return "pomin", "pociąg odwołany"
            if typ.startswith(("wjazd", "opoznienie")) and q.przyjechal(teraz - minelo):
                return "pomin", "pociąg już przyjechał"
            if typ.startswith(("wjazd", "postoj", "stoi", "odjazd", "opoznienie_odjazdu")) and ro and \
                    ro < teraz - minelo and q.rola != "koncowa":
                return "pomin", "pociąg już odjechał"
            if typ.startswith("opoznienie") and typ != "opoznienie_odjazdu" and not q.opozniony(prog):
                return "pomin", "opóźnienie zmalało poniżej progu"
            if typ == "opoznienie_odjazdu" and q.op_odj() <= prog:
                return "pomin", "pociąg odjedzie o czasie"
            if typ == "przejazd" and (rp or ro) and (rp or ro) < teraz - minelo:
                return "pomin", "pociąg już przejechał"
            # wariant mógł się zmienić (np. wjazd → wjazd opóźnionego), a treść (opóźnienie, tor) się zaktualizować
            nowy_typ = typ
            for rodz in ("wjazd", "odjazd"):
                if typ.startswith(rodz):
                    nowy_typ = L.typ_dla(q, rodz, prog)
            nowy = L.do_zapowiedzi(q, nowy_typ, self.z.cfg, self._wielu(q))
            if nowy_typ != typ or E.tekst_calosci(self.app.bud.buduj(nowy)) != stary_tekst:
                nazwa = f"{opis or self.z.szablony.get(nowy_typ, {}).get('nazwa', nowy_typ)} – {q.etykieta()}"
                return "zmiana", (nazwa, lambda: self.app.audio(nowy, None))
            return "ok", None
        return sprawdz

    def wyglos(self, rodzaj):
        p = self.wybrany()
        if not p:
            return
        if rodzaj is None:          # „Wygłoś teraz” – to, co podpowiada kolumna Propozycja
            sel = self.tv.selection()
            rodzaj = self._prop.get(sel[0]) if sel else None
            rodzaj = rodzaj or ("odwolanie" if p.odwolany else ("przejazd" if p.przejazd else "wjazd"))
        self.zapowiedz(p, rodzaj)

    def do_formularza(self):
        p = self.wybrany()
        if not p:
            return
        sel = self.tv.selection()
        typ = (self._prop.get(sel[0]) if sel else None) or L.typ_dla(
            p, "odwolanie" if p.odwolany else "wjazd", int(self.z.cfg.get("auto_prog_opoznienia", 5) or 5))
        self.app.wypelnij(L.do_zapowiedzi(p, typ, self.z.cfg, self._wielu(p)))
        if hasattr(self.app, "nb"):
            self.app.nb.select(0)
        self.app.lift()

    # --- automat
    def przelacz_auto(self):
        if self.auto_v.get():
            if not self.tablica:
                messagebox.showinfo(TYTUL, "Najpierw wczytaj tablicę stacji.", parent=self)
                self.auto_v.set(False)
                return
            self.planer.cfg = self.z.cfg
            self.automat_wl = True
            self.log("AUTOMAT włączony")
        else:
            self.automat_wl = False
            n = self.app.glosnik.usun_auto()
            self.log("AUTOMAT wyłączony" + (f" – usunięto {n} zapowiedzi automatu z kolejki" if n else ""))

    def zegar(self):
        if not self.winfo_exists():
            return
        try:
            teraz = datetime.now()
            t = self.tablica
            if t:
                odst = int(self.z.cfg.get("odswiezanie_s", 120) or 120)
                if self.odsw_v.get() and not self.pobieranie and t.ostatnie_ops and \
                        (teraz - t.ostatnie_ops).total_seconds() >= max(60, odst):
                    self.odswiez()
                if self.auto_v.get():
                    for zd in self.planer.zadania(t, teraz):
                        self.planer.wykonane(zd)
                        if zd.postoj is None:
                            zp = E.Zapowiedz(typ=zd.typ)
                            t0, tab = teraz, t
                            limit = int(self.z.cfg.get("auto_waznosc_s", 120) or 120)
                            self.app.glosnik.dodaj(
                                f"{zd.opis} – {self.z.szablony.get(zd.typ, {}).get('nazwa')}",
                                lambda zp=zp: self.app.audio(zp, None),
                                lambda t0=t0, tab=tab: ("pomin", "zmieniono stację") if self.tablica is not tab else
                                ("pomin", "automat wyłączony") if not self.automat_wl else
                                (("pomin", f"czekała w kolejce ponad {limit} s")
                                 if (datetime.now() - t0).total_seconds() > limit else ("ok", None)),
                                auto=True)
                        else:
                            self.zapowiedz(zd.postoj, zd.typ, zd.opis, auto=True)
                if self._ost_tabela is None or (teraz - self._ost_tabela).total_seconds() >= 20:
                    self.odswiez_tabele()
        except Exception as e:
            traceback.print_exc()
            self.log(f"BŁĄD automatu: {e}", blad=True)
        self.after(5000, self.zegar)

    def przygotuj(self):
        """Syntezuje z wyprzedzeniem zapowiedzi najbliższych pociągów, żeby automat nie czekał na TTS."""
        t = self.tablica
        if not t:
            return
        teraz = datetime.now()
        lista = [p for p in t.okno(teraz, teraz + timedelta(hours=2)) if not p.techniczny]
        cfg = self.z.cfg
        lektor = self.app.lektor

        def praca():
            bud = E.Budowniczy(self.z)
            teksty = []
            for p in lista:
                for rodzaj in ("wjazd", "stoi", "odjazd"):
                    zp = L.do_zapowiedzi(p, L.typ_dla(p, rodzaj), cfg, self._wielu(p))
                    for c in lektor.czesci(bud, zp):
                        teksty += [x for x, _ in lektor.jednostki(c)]
            teksty = list(dict.fromkeys(teksty))
            self.app.ui(lambda: self.log(f"Przygotowuję {len(teksty)} fragmentów…"))
            lektor.kawalki(teksty)
            return len(teksty)
        self.w_tle("przygotowanie", praca, lambda n: self.log(f"Gotowe – {n} fragmentów w pamięci"))

    def zamknij(self):
        if self.auto_v.get() and not messagebox.askyesno(TYTUL, "Zamknięcie okna wyłączy AUTOMAT. Zamknąć?",
                                                          parent=self):
            return
        self.app.tablica_aktywna = None
        if self.automat_wl:
            self.automat_wl = False
            self.app.glosnik.usun_auto()
        self.destroy()
