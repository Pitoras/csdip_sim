"""Tablica odjazdów / przyjazdów FlipDot (wzór: Gdańsk Główny, Kraków Główny – „ODJAZDY POCIĄGÓW”).

Każda kolumna to osobna matryca obrotowych kropek, o wysokości dopasowanej do swojej czcionki:
  • godzina – duże cyfry godzin z dwukropkiem (9 kropek), minuty małą czcionką 5×7 przy górnej krawędzi,
  • stacja docelowa / początkowa – czcionka stacji (12 kropek z akcentami i ogonkami),
  • „przez” (albo „OPÓŹN. 50 minut”, „ODWOŁANY”) – czcionka 5×7, matryca 11 kropek (z ogonkami),
  • pociąg (kategoria) – czcionka 5×7, kropki białe także na tablicy odjazdów,
  • peron – duże cyfry.
Napisy nagłówka są nadrukowane na obudowie, w prawym górnym rogu kropkowy zegar. Zmiana treści wiersza
idzie falą od lewej do prawej (kolumna po kolumnie, kropki w trakcie obrotu widać z boku), najwyżej
4 wiersze naraz – reszta czeka w kolejce. Odjazdy – kropki żółtozielone, przyjazdy – białe.

Dźwięk przekładania kropek – nagrania z prawdziwych matryc (dzwieki/flipdot_stacja.wav dla wiersza,
dzwieki/flipdot_linia.wav dla zegara; własne pliki o tych nazwach w dane/dzwieki mają pierwszeństwo).
Fala w wierszu trwa mniej więcej tyle, co nagranie (przy domyślnej prędkości).
"""
import time
import tkinter.font as tkfont
from datetime import datetime

import numpy as np
from PIL import ImageTk

import kropki as K
import skroty
import tablice_okno as T

KOLORY = {"odjazdy": (226, 236, 74), "przyjazdy": (240, 240, 230)}
BIALY = (240, 240, 230)
TYTULY = {"odjazdy": ("ODJAZDY POCIĄGÓW", "DEPARTURES"), "przyjazdy": ("PRZYJAZDY POCIĄGÓW", "ARRIVALS")}
WYS_W = 13                 # blok wiersza (najwyższa matryca: stacja 12 kropek + 1)
ROZSTAW = WYS_W + 1
PRZERWA = 3                # odstęp między matrycami kolumn
NAGLOWEK = 30              # wysokość nadrukowanego nagłówka (w kropkach)
BOK, DOL = 4, 3
# matryce kolumn: przesunięcie od góry bloku wiersza i wysokość (linie wielkich liter w jednej linii)
MATRYCE = {"godz": (2, 9), "cel": (1, 12), "przez": (0, 11), "poc": (0, 11), "peron": (2, 9)}
BIALE = ("poc",)


def duza():
    return K.Czcionka("flip_godz")


def stacji():
    return K.Czcionka("gruba")


def maly(txt):
    """Tekst czcionką 5×7 w pełnej komórce 11 kropek (akcenty nad literami i ogonki Ą, Ę)."""
    return K.tekst(txt)


def godzina_kropki(g):
    """„14:05” → duże cyfry godzin, dwukropek, minuty małe przy górnej krawędzi (9 wierszy)."""
    d = duza()
    if ":" not in (g or ""):
        return d.tekst(g or "")
    hh, mm = g.split(":", 1)
    a = d.tekst(hh)
    dw = d.tekst(":")
    m = K.tekst(mm)[2:9]                               # same wielkie znaki/cyfry: 7 wierszy
    mm9 = np.zeros((9, m.shape[1]), bool)
    mm9[:7] = m
    p = np.zeros((9, 1), bool)
    return np.hstack([a, p, dw, p, mm9])


def szer_godz():
    return godzina_kropki("00:00").shape[1] + 2


class TablicaFlipDot:
    WIERSZY_NARAZ = 4

    def __init__(self, okno, cv, typ, u):
        self.okno, self.cv, self.typ, self.u = okno, cv, typ, u
        self.dane = {"wiersze": []}
        kol = KOLORY.get(typ, KOLORY["odjazdy"])
        self.R = K.Renderer("flip", kol, tlo=(12, 12, 12), kolor2=BIALY)
        self.foto = None
        self.item = None
        self.zegar_txt = None

    # --- układ (szerokości matryc w kropkach; n_cel – ile mniej więcej znaków stacji)
    def kolumny(self, n_cel):
        przez = max(maly("OPÓŹN. 120 minut").shape[1] + 2, n_cel * 6)
        return [("godz", szer_godz()), ("cel", n_cel * 7 + 2), ("przez", przez), ("poc", 4 * K.KROK + 1),
                ("peron", duza().szerokosc("10") + 2)]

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
            n_cel = int((w / S - W0) // 13)              # „przez” rośnie razem z „do stacji”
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
        S = min(w / W, h / H)
        # duże okno: skala całkowita (ostre kropki); małe pole (np. szachownica) – dokładne zmniejszenie
        self.dokladnie = S < 2
        S = S if self.dokladnie else int(S)
        self.S = S
        ox, oy = int((w - W * S) / 2), int((h - H * S) / 2)
        self.ox, self.oy = ox, oy
        # siatka: tło obudowy i matryce kolumn (każda swojej wysokości)
        self.stan = np.full((H, W), K.TLO, np.int8)
        self.biale = np.zeros((H, W), bool)
        maska = np.zeros((WYS_W, W), bool)
        for k, (x, sz) in self.kol.items():
            dy, hh = MATRYCE[k]
            maska[dy:dy + hh, x:x + sz] = True
        self.maska_wiersza = maska
        self.wiersze = []
        for i in range(n):
            y = NAGLOWEK + i * ROZSTAW
            self.stan[y:y + WYS_W][maska] = K.ZGASZONA
            for k in BIALE:
                x, sz = self.kol[k]
                dy, hh = MATRYCE[k]
                if self.typ != "przyjazdy":
                    self.biale[y + dy:y + dy + hh, x:x + sz] = True
            self.wiersze.append({"y": y, "cel": np.zeros((WYS_W, W), bool), "poz": None})
        self.akt = np.zeros((H, W), bool)          # aktualne położenie kropek (True = jasna strona)
        # zegar kropkowy w prawym górnym rogu (jak godzina w wierszu)
        zw = szer_godz()
        self.zegar_xy = (W - BOK - zw, 4)
        zx, zy = self.zegar_xy
        self.stan[zy:zy + 9, zx:zx + zw] = K.ZGASZONA
        self.zegar = {"y": zy, "cel": np.zeros((WYS_W, W), bool), "poz": None}
        self.zegar_maska = np.zeros((WYS_W, W), bool)
        self.zegar_maska[:9, zx:zx + zw] = True
        self.kolejka, self.aktywne = [], []
        self.t_kl = None
        self.item = cv.create_image(ox, oy, anchor="nw")
        self.foto = None
        self._pred = None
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
                   "przez": ("PRZEZ", "THROUGH"), "poc": ("POCIĄG", "TRAIN"), "peron": ("PERON", "PLATF.")}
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
                "poc": (r.get("kat") or "").upper()[:4], "peron": "".join(str(r.get("peron") or "").split())[:2]}

    def _wstaw(self, out, k, t, wyr="left"):
        """Bitmapę tekstu do matrycy kolumny (z marginesem 1 kropki, przycięta do szerokości)."""
        x, sz = self.kol[k]
        dy, hh = MATRYCE[k]
        h = min(hh, t.shape[0])
        w = min(sz - 2, t.shape[1])
        x0 = sz - 1 - w if wyr == "right" else 1
        out[dy:dy + h, x + x0:x + x0 + w] = t[:h, :w]

    def _bity(self, r):
        W = self.stan.shape[1]
        out = np.zeros((WYS_W, W), bool)
        t = self._tresc(r)
        self._wstaw(out, "godz", godzina_kropki(t["godz"]))
        st = stacji()
        self._wstaw(out, "cel", st.tekst(st.dopasuj(t["cel"], self.kol["cel"][1] - 2, T.SKROTY)))
        prz = t["przez"]
        szer = self.kol["przez"][1] - 2
        if maly(prz).shape[1] > szer:
            for prz in skroty.kolejne(prz):
                if maly(prz).shape[1] <= szer:
                    break
        self._wstaw(out, "przez", maly(prz))
        self._wstaw(out, "poc", maly(t["poc"]))
        self._wstaw(out, "peron", duza().tekst(t["peron"]), "right")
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
        g = godzina_kropki(t)
        c[:9, zx + 1:zx + 1 + g.shape[1]] = g
        self.zegar["cel"] = c
        if od_razu:
            blok = self.akt[zy:zy + WYS_W]
            blok[self.zegar_maska[:blok.shape[0]]] = c[:blok.shape[0]][self.zegar_maska[:blok.shape[0]]]
        else:
            self.zegar["poz"] = 0.0
            self._dzwiek("flipdot_linia.wav", 4)

    def _predkosci(self):
        """Kolumny na sekundę dla wierszy i zegara. 0 w ustawieniach = w tempie nagrań: fala przechodzi
        przez całą szerokość tablicy w czasie nagrania wiersza, przez zegar – w czasie nagrania zegara."""
        v = int(self.u.get("v", 0) or 0)
        if v > 0:
            return max(20, v), max(20, v)
        p = getattr(self, "_pred", None)
        if p is None:
            W = self.stan.shape[1]
            zw = szer_godz()
            dl_w, dl_z = 3.9, 1.25
            dz = self.okno.daj_dzwiek() if self.u.get("dzwiek", 1) else None
            if dz:
                for nazwa, i in (("flipdot_stacja.wav", 0), ("flipdot_linia.wav", 1)):
                    a = dz.nagranie(nazwa)
                    if a is not None:
                        if i == 0:
                            dl_w = len(a) / dz.RATE
                        else:
                            dl_z = len(a) / dz.RATE
            p = self._pred = ((W + 2) / max(0.5, dl_w * 0.95), (zw + 2) / max(0.3, dl_z * 0.95))
        return p

    def _dzwiek(self, plik, kanal):
        if not self.u.get("dzwiek", 1):
            return
        dz = self.okno.daj_dzwiek()
        if dz:
            dz.glosnosc = self.u.get("glosnosc", 60) / 100
            dz.graj(plik, kanal)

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
        st[pola] = np.where(self.akt[pola], np.where(self.biale[pola], K.ZAPALONA2, K.ZAPALONA), K.ZGASZONA)
        if obrot is not None:
            st[obrot & pola] = K.OBROT
        img = self.R.obraz(st, self.S, dokladnie=self.dokladnie)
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
        v, v_zeg = self._predkosci()
        if self.t_kl is None or t - self.t_kl > 0.25:
            dt = 1 / 30
        else:
            dt = t - self.t_kl
        self.t_kl = t
        self._ustaw_zegar()
        self.aktywne = [wr for wr in self.aktywne if wr["poz"] is not None]
        nowe = 0
        while len(self.aktywne) < self.WIERSZY_NARAZ and self.kolejka:
            wr = self.kolejka.pop(0)
            wr["poz"] = 0.0
            self.aktywne.append(wr)
            nowe += 1
        if nowe:                               # wiersze ruszające razem – jedno nagranie
            self._kanal = (getattr(self, "_kanal", 0) + 1) % 4
            self._dzwiek("flipdot_stacja.wav", self._kanal)
        if not self.aktywne and self.zegar["poz"] is None:
            self.t_kl = None
            return 100
        obrot = np.zeros(self.akt.shape, bool)
        for wr in list(self.aktywne):
            if self._fala(wr, self.maska_wiersza, v * dt, obrot):
                self.aktywne.remove(wr)
        if self.zegar["poz"] is not None:
            self._fala(self.zegar, self.zegar_maska, v_zeg * dt, obrot)
        self.pokaz(obrot)
        return 33
