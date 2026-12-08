"""Tablica odjazdów / przyjazdów FlipDot (wzór: Gdańsk Główny, Kraków Główny – „ODJAZDY POCIĄGÓW”).

Każda kolumna to osobny pas modułów z obrotowymi kropkami: godzina, stacja docelowa / początkowa,
„przez” (albo „OPÓŹN. 50 minut”, „ODWOŁANY”), pociąg i peron. Jak na prawdziwych tablicach kolumny mają
różne czcionki (proporcjonalne, z arkusza Pixel Bydgoszcz): godzina, stacja i peron – wysoka,
„przez” – gruba i niższa, kategoria pociągu – średnia. Napisy nagłówka są nadrukowane na obudowie,
w prawym górnym rogu kropkowy zegar. Zmiana treści wiersza idzie falą od lewej do prawej (kolumna po
kolumnie, kropki w trakcie obrotu widać z boku), najwyżej 4 wiersze naraz – reszta czeka w kolejce.
Odjazdy – kropki żółtozielone, przyjazdy – białe.
"""
import time
import tkinter.font as tkfont
from datetime import datetime

import numpy as np
from PIL import ImageTk

import kropki as K
import tablice_okno as T

KOLORY = {"odjazdy": (226, 236, 74), "przyjazdy": (240, 240, 230)}
TYTULY = {"odjazdy": ("ODJAZDY POCIĄGÓW", "DEPARTURES"), "przyjazdy": ("PRZYJAZDY POCIĄGÓW", "ARRIVALS")}
WYS_W = 18                 # wiersz w module: czcionka 16 kropek + margines u góry i u dołu
ROZSTAW = WYS_W + 1        # wiersze oddzielone linią styku modułów
PRZERWA = 3                # odstęp między kolumnami modułów
NAGLOWEK = 34              # wysokość nadrukowanego nagłówka (w kropkach)
CZ_KOL = {"godz": "wysoka", "cel": "wysoka", "przez": "gruba", "kat": "srednia", "peron": "wysoka"}
BOK, DOL = 4, 3


def cz(k):
    return K.Czcionka(CZ_KOL[k])


def szer_zegara():
    return cz("godz").szerokosc("00:00") + 3


class TablicaFlipDot:
    WIERSZY_NARAZ = 4

    def __init__(self, okno, cv, typ, u):
        self.okno, self.cv, self.typ, self.u = okno, cv, typ, u
        self.dane = {"wiersze": []}
        self.R = K.Renderer("flip", KOLORY.get(typ, KOLORY["odjazdy"]), tlo=(12, 12, 12))
        self.foto = None
        self.item = None
        self.zegar_txt = None

    # --- układ (szerokości kolumn w kropkach; n_cel – ile mniej więcej znaków stacji)
    def kolumny(self, n_cel):
        przez = max(cz("przez").szerokosc("OPÓŹN. 120 minut") + 3, int(n_cel * 7.2))
        poc = cz("kat").szerokosc("TLK") + 5 + cz("peron").szerokosc("10") + 3
        return [("godz", szer_zegara()), ("cel", n_cel * 10 + 2), ("przez", przez), ("poc", poc)]

    def wymiary(self, n, n_cel):
        x, kol = BOK, {}
        for k, sz in self.kolumny(n_cel):
            kol[k] = (x, sz)
            x += sz + PRZERWA
        return kol, x - PRZERWA + BOK, NAGLOWEK + n * ROZSTAW + DOL

    def dopasuj(self, w, h):
        n_cel = 16
        _, W, _ = self.wymiary(1, n_cel)
        S = w / W
        n = int((h / S - NAGLOWEK - DOL) // ROZSTAW)
        if n < 3:
            n = 3
            S = h / (NAGLOWEK + n * ROZSTAW + DOL)
            _, W0, _ = self.wymiary(n, 0)
            n_cel = int((w / S - W0) // 17.2)                # „przez” rośnie razem z „do stacji”
        return max(1, min(30, n)), max(10, min(30, n_cel))

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#070707")
        if self.u.get("wiersze", 0):
            n, n_cel = int(self.u["wiersze"]), int(self.u.get("cel", 16))
        else:
            n, n_cel = self.dopasuj(w, h)
        self.n, self.n_cel = n, n_cel
        self.kol, W, H = self.wymiary(n, n_cel)
        S = max(2, int(min(w / W, h / H)))
        self.S = S
        ox, oy = int((w - W * S) / 2), int((h - H * S) / 2)
        self.ox, self.oy = ox, oy
        # siatka stanów całej tablicy: tło obudowy, pasy modułów z kropkami
        self.stan = np.full((H, W), K.TLO, np.int8)
        self.wiersze = []
        for i in range(n):
            y = NAGLOWEK + i * ROZSTAW
            for k, (x, z) in self.kol.items():
                self.stan[y:y + WYS_W, x:x + z] = K.ZGASZONA
            self.wiersze.append({"y": y, "cel": np.zeros((WYS_W, W), bool), "maska": None, "poz": None})
        maska = np.zeros((WYS_W, W), bool)
        for k, (x, z) in self.kol.items():
            maska[:, x:x + z] = True
        self.maska_wiersza = maska
        self.akt = np.zeros((H, W), bool)          # aktualne położenie kropek (True = jasna strona)
        # zegar kropkowy w prawym górnym rogu
        zw = szer_zegara()
        self.zegar_xy = (W - BOK - zw, 3)
        zx, zy = self.zegar_xy
        self.stan[zy:zy + WYS_W, zx:zx + zw] = K.ZGASZONA
        self.zegar = {"y": zy, "cel": np.zeros((WYS_W, W), bool), "poz": None}
        self.zegar_maska = np.zeros((WYS_W, W), bool)
        self.zegar_maska[:, zx:zx + zw] = True
        self.kolejka, self.aktywne = [], []
        self.t_kl = None
        self.item = cv.create_image(ox, oy, anchor="nw")
        self.foto = None
        self._napisy(W, S)
        self._nowe(self.dane, od_razu=True)
        self._ustaw_zegar(od_razu=True)
        self.pokaz()

    def _napisy(self, W, S):
        """Nadruk na obudowie: tytuł i podpisy kolumn (biała farba)."""
        cv, ox, oy = self.cv, self.ox, self.oy
        ff = T.rodzina_tk(cv, "Arial", "Liberation Sans", "Helvetica", "DejaVu Sans")
        pl, en = TYTULY.get(self.typ, TYTULY["odjazdy"])
        # tytuł (rozstrzelony) + angielski podpis, wyśrodkowane w miejscu na lewo od zegara
        lewo, prawo = ox + BOK * S, ox + (self.zegar_xy[0] - 4) * S
        px = S * 10
        while True:
            f_t, f_e = (ff, -max(8, int(px)), "bold"), (ff, -max(7, int(px * 0.6)), "italic")
            fm, roz = tkfont.Font(font=f_t), px * 0.12
            szer = sum(fm.measure(c) + roz for c in pl) + px * 0.6 + tkfont.Font(font=f_e).measure(en)
            if szer <= prawo - lewo or px < 9:
                break
            px *= 0.9
        x = lewo + (prawo - lewo - szer) / 2
        for c in pl:
            cv.create_text(x, oy + 14 * S, text=c, anchor="sw", fill="#f2f2ee", font=f_t, tags="nadruk")
            x += fm.measure(c) + roz
        cv.create_text(x + px * 0.6, oy + 13.5 * S, text=en, anchor="sw", fill="#d8d8d2", font=f_e, tags="nadruk")
        odj = self.typ != "przyjazdy"
        podpisy = {"godz": ("ODJAZD" if odj else "PRZYJAZD", "DEPARTURE" if odj else "ARRIVAL"),
                   "cel": ("DO STACJI" if odj else "ZE STACJI", "TO" if odj else "FROM"),
                   "przez": ("PRZEZ", "THROUGH"), "poc": ("POCIĄG  PERON", "TRAIN  PLATFORM")}
        f_p = (ff, -max(6, int(S * 4.2)), "bold")
        f_e = (ff, -max(5, int(S * 3.4)), "italic")
        for k, (pol, ang) in podpisy.items():
            x0 = ox + self.kol[k][0] * S
            cv.create_text(x0 + S, oy + (NAGLOWEK - 6.5) * S, text=pol, anchor="sw", fill="#f2f2ee", font=f_p,
                           tags="nadruk")
            cv.create_text(x0 + S, oy + (NAGLOWEK - 1.5) * S, text=ang, anchor="sw", fill="#bdbdb6", font=f_e,
                           tags="nadruk")
        if self.dane.get("demo"):
            cv.create_text(ox + W * S - S, oy + self.stan.shape[0] * S, anchor="se", fill="#555",
                           text="dane przykładowe – wczytaj tablicę w oknie „Na żywo”",
                           font=(ff, -max(7, int(S * 3))), tags="demo")

    # --- treść
    def _tresc(self, r):
        """Teksty kolumn wiersza (wielkie litery jak na zdjęciach, „minut” małymi)."""
        if not r:
            return {k: "" for k in self.kol}
        op = int(r.get("opozn") or 0)
        if r.get("odwolany"):
            p = "ODWOŁANY"
        elif op > 0:
            p = f"OPÓŹN. {min(999, op)} minut"
        else:
            p = T.przez_jedna(r, self.okno).upper()
        return {"godz": (r.get("godz") or "")[:5], "cel": (r.get("cel") or "").upper(), "przez": p,
                "kat": (r.get("kat") or "").upper()[:4],
                "peron": "".join(str(r.get("peron") or "").split())[:2]}

    def _wstaw(self, out, k, txt, x, szer, wyr="left"):
        """Tekst kolumny w czcionce tej kolumny, skracany do szerokości pola (Główny → Gł. itd.)."""
        c = cz(k)
        t = c.tekst(c.dopasuj(txt, szer, T.SKROTY), szer, wyr)
        y = 1 + c.g0                                   # wspólna linia bazowa wszystkich czcionek
        out[y:y + c.wys, x:x + szer] = t

    def _bity(self, r):
        W = self.stan.shape[1]
        out = np.zeros((WYS_W, W), bool)
        t = self._tresc(r)
        for k in ("godz", "cel", "przez"):
            x, sz = self.kol[k]
            self._wstaw(out, k, t[k], x + 1, sz - 2)
        x, sz = self.kol["poc"]
        sp = cz("peron").szerokosc("10")
        self._wstaw(out, "kat", t["kat"], x + 1, sz - sp - 4)
        self._wstaw(out, "peron", t["peron"], x + sz - sp - 1, sp, "right")
        return out

    def _nowe(self, dane, od_razu=False):
        w = dane.get("wiersze") or []
        for i, wr in enumerate(self.wiersze):
            nowe = self._bity(w[i] if i < len(w) else None)
            if np.array_equal(nowe, wr["cel"]) and wr["poz"] is None:
                continue
            wr["cel"] = nowe
            y = wr["y"]
            if od_razu:
                self.akt[y:y + WYS_W] = nowe
                wr["poz"] = None
            elif not np.array_equal(self.akt[y:y + WYS_W], nowe):
                if wr not in self.kolejka and wr not in self.aktywne:
                    self.kolejka.append(wr)
                elif wr in self.aktywne:
                    wr["poz"] = 0.0                    # treść zmieniła się w trakcie – fala od nowa
        self.kolejka.sort(key=lambda x: x["y"])

    def _ustaw_zegar(self, od_razu=False):
        t = datetime.now().strftime("%H:%M")
        if t == self.zegar_txt:
            return
        self.zegar_txt = t
        zx, zy = self.zegar_xy
        c = np.zeros_like(self.zegar["cel"])
        self._wstaw(c, "godz", t, zx + 1, szer_zegara() - 2, "center")
        self.zegar["cel"] = c
        if od_razu:
            self.akt[zy:zy + WYS_W] = (self.akt[zy:zy + WYS_W] & ~self.zegar_maska) | c
        else:
            self.zegar["poz"] = 0.0

    def ustaw_dane(self, d):
        stare = self.dane.get("demo")
        self.dane = d
        if hasattr(self, "wiersze"):
            self._nowe(d)
            if d.get("demo") != stare:
                self.cv.delete("demo")

    # --- obraz
    def pokaz(self, obrot=None):
        st = self.stan.copy()
        pola = st != K.TLO
        st[pola] = np.where(self.akt[pola], K.ZAPALONA, K.ZGASZONA)
        if obrot is not None:
            st[obrot & pola] = K.OBROT
        img = self.R.obraz(st, self.S)
        if self.foto is None or self.foto.width() != img.width or self.foto.height() != img.height:
            self.foto = ImageTk.PhotoImage(img)
            self.cv.itemconfigure(self.item, image=self.foto)
        else:
            self.foto.paste(img)
        self.cv.tag_raise("nadruk")
        self.cv.tag_raise("demo")

    def _fala(self, wr, maska, dk, obrot):
        """Przesuwa falę obracania w wierszu o dk kolumn. Zwraca True, gdy wiersz skończony."""
        y = wr["y"]
        W = self.stan.shape[1]
        p0 = wr["poz"] or 0.0
        p1 = min(W + 2, p0 + dk)
        a, b = int(p0), int(p1)
        cel = wr["cel"]
        akt = self.akt[y:y + WYS_W]
        if b > a:                                      # te kolumny już się obróciły
            m = maska[:, a:b]
            akt[:, a:b][m] = cel[:, a:b][m]
        wr["poz"] = p1
        # kolumny tuż przed falą: kropki w trakcie obrotu (widziane z boku)
        c0, c1 = b, min(W, b + 2)
        if c1 > c0:
            roz = (akt[:, c0:c1] != cel[:, c0:c1]) & maska[:, c0:c1]
            obrot[y:y + WYS_W, c0:c1] |= roz
        if p1 >= W + 2:
            wr["poz"] = None
            return True
        return False

    def tik(self):
        t = time.monotonic()
        v = max(20, int(self.u.get("v", 160)))           # kolumn na sekundę
        if self.t_kl is None or t - self.t_kl > 0.25:
            dt = 1 / 30
        else:
            dt = t - self.t_kl
        self.t_kl = t
        self._ustaw_zegar()
        self.aktywne = [wr for wr in self.aktywne if wr["poz"] is not None]
        while len(self.aktywne) < self.WIERSZY_NARAZ and self.kolejka:
            wr = self.kolejka.pop(0)
            wr["poz"] = 0.0
            self.aktywne.append(wr)
        if not self.aktywne and self.zegar["poz"] is None:
            self.t_kl = None
            return 100
        obrot = np.zeros(self.akt.shape, bool)
        for wr in list(self.aktywne):
            if self._fala(wr, self.maska_wiersza, v * dt, obrot):
                self.aktywne.remove(wr)
        if self.zegar["poz"] is not None:
            self._fala(self.zegar, self.zegar_maska, v * dt, obrot)
        self.pokaz(obrot)
        return 33
