"""Tablice odjazdów / przyjazdów w oknie programu (Tk + Pillow): klapkowa (Solari), LED i LCD.

Wygląd i zachowanie jak w wersjach przeglądarkowych (web/), ale bez przeglądarki:
  • LED / LCD – treść rysowana w natywnej rozdzielczości matrycy (1 piksel = 1 dioda, moduły 96×64),
    potem powiększana z maską diod (LED: okrągłe z poświatą, płynne przewijanie)
    albo pikseli (LCD: kwadratowe, monochromatyczne, czcionki KZŁ, przewijanie skokowe),
  • klapki – każda klapka to trzy obrazki na płótnie (górna / dolna połówka i opadająca klapka),
    przewracanie zawsze w przód alfabetu, wiersze aktualizowane po jednym.

Dane: App.dane_tablicy(typ) – te same wiersze co dla tablic w przeglądarce (tablice.wiersze()).
"""
import json
import math
import os
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from functools import lru_cache
from tkinter import ttk

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageTk

import engine as E
import tablice

KAT_CZCIONEK = os.path.join(E.ZASOBY, "web", "czcionki")
PLIK_USTAWIEN = "tablice_okno.json"

DOMYSLNE = {
    "styl": "led", "typ": "odjazdy", "uklad": "poziomo", "peron": "", "tor": "",
    "peron_tryb": "najblizszy", "tft_zegar": "prawy", "klapki_zegar": "lewy", "lcd1w_zegar": "lewy", "lcd_zegar": "brak",
    "ledmatrix_przez": "oryginalna", "tft": {},
    "klapki": {"wiersze": 12, "cel": 20, "auto": 1, "szybkosc": 9, "dzwiek": 1, "glosnosc": 60, "zegar": 1,
               "cel_peron": 0},
    "led": {"wiersze": 9, "na_modul": 3, "panele": 8, "v": 32},
    "lcd": {"wiersze": 9, "na_modul": 3, "panele": 8, "krok_ms": 150, "panele_peron": 4},
    "flipdot": {"wiersze": 0, "cel": 16, "v": 0, "dzwiek": 1, "glosnosc": 60},
    "lcd1w": {"krok_ms": 150},
    "ledmatrix": {"v": 20},
}
# pola regulowane w pasku okna: klucz, opis, min, max, krok
POLA = {
    "klapki": [("wiersze", "wiersze", 1, 40, 1), ("cel", "do stacji (znaki)", 12, 40, 1),
               ("szybkosc", "znaki/s", 1, 30, 1),
               ("glosnosc", "głośność %", 0, 100, 10)],
    "led": [("wiersze", "wiersze (0 = auto)", 0, 30, 1), ("na_modul", "na moduł", 2, 4, 1), ("panele", "moduły", 4, 16, 1),
            ("v", "przewijanie px/s", 5, 120, 5)],
    "lcd": [("wiersze", "wiersze (0 = auto)", 0, 30, 1), ("na_modul", "na moduł", 2, 4, 1), ("panele", "moduły", 4, 16, 1),
            ("krok_ms", "ms/px", 50, 2000, 50)],
    "tft": [],
    "flipdot": [("wiersze", "wiersze (0 = auto)", 0, 30, 1), ("cel", "do stacji (znaki)", 10, 30, 1),
                ("v", "kolumny/s (0 = tempo dźwięku)", 0, 600, 20), ("glosnosc", "głośność %", 0, 100, 10)],
    "lcd1w": [("krok_ms", "ms/px", 50, 2000, 50)],
    "ledmatrix": [("v", "przewijanie kol/s", 5, 60, 5)],
}

# Ipi-6 §9: odjazdy żółte (RAL 1018), przyjazdy białe (RAL 9010)
NAGLOWKI = {
    "odjazdy": {"pl": "Odjazdy", "en": "Departures", "de": "Abfahrten", "kolor": "#f7d93a",
                "celPl": "Do stacji", "celEn": "Destination", "celDe": "Zielbahnhof"},
    "przyjazdy": {"pl": "Przyjazdy", "en": "Arrivals", "de": "Ankünfte", "kolor": "#f1ede1",
                  "celPl": "Ze stacji", "celEn": "From", "celDe": "Von"},
}


# ======================================================================== czcionki

_KAT_SYS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            "/usr/share/fonts/truetype/msttcorefonts", "/usr/share/fonts/truetype/liberation",
            "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/dejavu",
            "/Library/Fonts", "/System/Library/Fonts/Supplemental", "/System/Library/Fonts"]
ARIAL = ("arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf")
ARIAL_B = ("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf")
WASKA = ("ARIALN.TTF", "arialn.ttf", "Arial Narrow.ttf", "LiberationSansNarrow-Regular.ttf",
         "DejaVuSansCondensed.ttf") + ARIAL
WASKA_B = ("ARIALNB.TTF", "arialnb.ttf", "Arial Narrow Bold.ttf", "LiberationSansNarrow-Bold.ttf",
           "DejaVuSansCondensed-Bold.ttf") + ARIAL_B
CZARNA = ("ariblk.ttf", "Arial Black.ttf") + ARIAL_B


@lru_cache(maxsize=256)
def czcionka(px, nazwy):
    px = max(4, int(round(px)))
    for n in nazwy:
        for p in ([n] if os.path.isabs(n) else [n] + [os.path.join(k, n) for k in _KAT_SYS]):
            try:
                return ImageFont.truetype(p, px)
            except OSError:
                continue
    return ImageFont.load_default()


# czcionki pikselowe KZŁ (LCD): rozmiar, przy którym kontury trafiają w siatkę, wysokości i szerokość znaku
KZL = {
    8: {"plik": "KZL_8.ttf", "px": 11, "asc": 10, "desc": 1, "szer": 6},
    16: {"plik": "KZL_16.ttf", "px": 19, "asc": 16, "desc": 2, "szer": 12},
    26: {"plik": "KZL_26.ttf", "px": 31, "asc": 26, "desc": 4, "szer": 18},
}


def kzl(n):
    k = KZL[n]
    return czcionka(k["px"], (os.path.join(KAT_CZCIONEK, k["plik"]),) + ARIAL)


def rodzina_tk(root, *nazwy):
    have = {f.lower() for f in tkfont.families(root)}
    for n in nazwy:
        if n.lower() in have:
            return n
    return "TkDefaultFont"


def rysuj_zegar(cv, cx, cy, r, tag):
    """Zegar analogowy na obudowie (Ipi-6 dopuszcza zegar)."""
    t = datetime.now()
    s, m = t.second, t.minute + t.second / 60
    h = t.hour % 12 + m / 60
    cv.delete(tag)
    cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#f4f4f4", outline="#999", width=max(1, r * 0.04), tags=tag)
    for i in range(60):
        a = math.radians(i * 6)
        d = r * (0.13 if i % 5 == 0 else 0.04)
        sz = max(1, r * (0.06 if i % 5 == 0 else 0.025))
        cv.create_line(cx + (r * 0.92) * math.sin(a), cy - (r * 0.92) * math.cos(a),
                       cx + (r * 0.92 - d) * math.sin(a), cy - (r * 0.92 - d) * math.cos(a),
                       width=sz, fill="#222", tags=tag)

    def wsk(kat, dl, gr, kol):
        a = math.radians(kat)
        cv.create_line(cx - dl * 0.18 * math.sin(a), cy + dl * 0.18 * math.cos(a),
                       cx + dl * math.sin(a), cy - dl * math.cos(a), width=max(1, gr), fill=kol, tags=tag)

    wsk(h * 30, r * 0.55, r * 0.08, "#111")
    wsk(m * 6, r * 0.82, r * 0.06, "#111")
    wsk(s * 6, r * 0.85, r * 0.02, "#c4161c")
    rr = r * 0.05
    cv.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill="#c4161c", outline="", tags=tag)


# ======================================================================== matryca (LED / LCD)

MODUL_W, MODUL_H = 96, 64
BEZ_UMLAUTOW = str.maketrans("ÄÖÜäöüß", "AOUaous")
PODZIAL = {2: [0, 32], 3: [0, 21, 42], 4: [0, 16, 32, 48]}


class Matryca:
    """Bufor 1:1 (piksel = dioda) z modułów 96×64 i jego powiększenie z maską diod."""

    def __init__(self, panele, wiersze, na_modul, styl, rozmiar=None):
        self.styl = styl
        self.panele = panele
        self.na_modul = na_modul if na_modul in PODZIAL else 3
        self.wiersze = wiersze
        self.bloki = max(1, -(-wiersze // self.na_modul))
        self.W, self.H = panele * MODUL_W, self.bloki * MODUL_H
        self.HB = MODUL_H                     # wysokość jednego rzędu modułów
        if rozmiar:                           # jednolita matryca (np. wyświetlacz krawędziowy 512×256)
            self.W, self.H = rozmiar
            self.HB, self.bloki, self.panele = rozmiar[1], 1, 1
        self.wys_wiersza = MODUL_H / self.na_modul
        self.fb = Image.new("RGB", (self.W, self.H))
        self._teksty = {}
        self._maski = {}

    def wiersz(self, i):
        n, p = self.na_modul, PODZIAL[self.na_modul]
        blok, w = divmod(i, n)
        y0 = blok * MODUL_H + p[w]
        return y0, (p[w + 1] if w + 1 < n else MODUL_H) - p[w]

    # --- tekst
    def _maska_tekstu(self, txt, font, h, baza, rozstaw, ostre):
        klucz = (txt, id(font), h, baza, rozstaw, ostre)
        m = self._teksty.get(klucz)
        if m is not None:
            return m
        if rozstaw:
            szer = [font.getlength(c) for c in txt]
            tw = sum(szer) + rozstaw * max(0, len(txt) - 1)
        else:
            tw = font.getlength(txt)
        im = Image.new("L", (max(1, int(math.ceil(tw)) + 2), h), 0)
        d = ImageDraw.Draw(im)
        if ostre:
            d.fontmode = "1"
        if baza is not None:
            y, kot = baza, "ls"
        else:
            y, kot = h / 2, "lm"
        if rozstaw:
            x = 0.0
            for c, s in zip(txt, szer):
                d.text((round(x), y), c, fill=255, font=font, anchor=kot)
                x += s + rozstaw
        else:
            d.text((0, y), txt, fill=255, font=font, anchor=kot)
        if len(self._teksty) > 3000:
            self._teksty.clear()
        self._teksty[klucz] = (im, tw)
        return im, tw

    def tekst(self, txt, x, y, w, h, font, kolor, przes=None, baza=None, wyr="left", odstep=40, rozstaw=0,
              scisk=None, ostre=False):
        txt = str(txt or "")
        if ostre:                        # czcionki KZŁ mają polskie znaki, ale nie mają niemieckich umlautów
            txt = txt.translate(BEZ_UMLAUTOW)
        x, y, w, h = int(x), int(y), int(w), int(h)
        if not txt or w <= 0 or h <= 0:
            return
        maska, tw = self._maska_tekstu(txt, font, h, baza, rozstaw, ostre)
        kom = Image.new("L", (w, h), 0)
        if tw <= w or przes is None:
            if tw > w and scisk:
                nw = max(int(tw * scisk), w)
                maska = maska.resize((nw + 2, h), Image.LANCZOS)
                tw = nw
            x0 = (w - tw) / 2 if wyr == "center" else (w - tw if wyr == "right" else 0)
            kom.paste(maska, (int(round(x0)), 0))
        else:
            okres = int(math.ceil(tw)) + odstep
            p = int(przes) % okres
            kom.paste(maska, (-p, 0))
            kom.paste(maska, (okres - p, 0))
        self.fb.paste(kolor, (x, y, x + w, y + h), kom)

    def prostokat(self, x, y, w, h, kolor):
        self.fb.paste(kolor, (int(x), int(y), int(x + w), int(y + h)))

    # --- powiększenie
    def _maska(self, S):
        """Maska diod/pikseli dla jednego bloku modułów (obraz L), z pamięci podręcznej."""
        m = self._maski.get(S)
        if m is not None:
            return m
        male = S <= 3
        if self.styl == "led":
            # okrągła dioda (wygładzona przez nadpróbkowanie 4×)
            n = 4
            yy, xx = np.mgrid[0:S * n, 0:S * n]
            r = max(S * 0.42, 0.9) * n
            c = (S * n) / 2 - 0.5
            kolo = (((xx - c) ** 2 + (yy - c) ** 2) <= r * r).astype(np.float32)
            kaf = np.maximum(kolo.reshape(S, n, S, n).mean(axis=(1, 3)), 0.55 if male else 0.0)
        else:
            p = max(1, round(S * 0.12))
            kaf = np.full((S, S), 0.7 if male else 0.15, np.float32)
            kaf[:S - p, :S - p] = 1.0
        m = Image.fromarray((np.tile(kaf, (self.HB, self.W)) * 255).astype(np.uint8), "L")
        self._maski[S] = m
        return m

    def obraz(self, S, przerwa, tlo):
        """Gotowy obraz wyświetlacza: bloki modułów jeden pod drugim, z przerwami (wszystko w Pillow, w C).
        Skala może być ułamkowa: diody rysujemy w najbliższej większej całkowitej i zmniejszamy (BOX),
        dzięki czemu obraz wypełnia okno, a siatka diod nie robi mory."""
        docel = S
        S = max(1, int(math.ceil(S - 1e-6)))
        maska = self._maska(S)
        led = self.styl == "led"
        off = (18, 18, 24) if led else ((8, 8, 9) if getattr(self, "wygaszona", False) else (10, 14, 40))
        # wygaszone diody nie znikają całkiem – widać ich siatkę
        zapal = ImageChops.add(self.fb, Image.new("RGB", self.fb.size, off))
        pod_kol = (2, 2, 4)
        if led:                                         # poświata pod diodami
            posw = self.fb.filter(ImageFilter.GaussianBlur(0.9)).point(lambda v: int(v * 0.33))
            posw = ImageChops.add(posw, Image.new("RGB", self.fb.size, pod_kol))
        HB = self.HB
        wys = self.bloki * HB * S + (self.bloki - 1) * przerwa * S
        out = Image.new("RGB", (self.W * S, wys), tlo)
        bw, bh = self.W * S, HB * S
        pod_stale = None if led else Image.new("RGB", (bw, bh), pod_kol)
        sz = 1 if S <= 3 else 2
        for b in range(self.bloki):
            pas = (0, b * HB, self.W, (b + 1) * HB)
            gora = zapal.crop(pas).resize((bw, bh), Image.NEAREST)
            spod = posw.crop(pas).resize((bw, bh), Image.BILINEAR) if led else pod_stale
            blok = Image.composite(gora, spod, maska)
            d = ImageDraw.Draw(blok)
            for p in range(1, self.panele if getattr(self, "szwy", True) else 1):   # styki modułów 96×64
                x = p * MODUL_W * S - sz // 2
                d.rectangle((x, 0, x + sz - 1, bh), fill=(4, 4, 8))
            out.paste(blok, (0, b * (HB + przerwa) * S))
        if abs(docel - S) > 1e-6:
            out = out.resize((max(1, round(out.width * docel / S)), max(1, round(out.height * docel / S))),
                             Image.BOX)
        return out


class TablicaMatrycowa:
    """Wspólna część LED i LCD: obudowa na płótnie, wyświetlacz jako jeden obrazek."""
    styl = "led"
    gora, dol, bok, przerwa = 36, 4, 5, 3
    tlo = "#101b4d"

    def __init__(self, okno, cv, typ, u):
        self.okno, self.cv, self.typ, self.u = okno, cv, typ, u
        self.N = NAGLOWKI[typ]
        self.M = Matryca(u["panele"], u["wiersze"] or u["na_modul"] * 3, u["na_modul"], self.styl)
        self.dane = {"wiersze": []}
        self.foto = None
        self.item = None
        self._sek = None

    def zbuduj(self, w, h):
        cv, M = self.cv, self.M
        cv.delete("all")
        cv.configure(bg="#000000")                # pod tablicą czarno; obudowa tablicy w swoim kolorze
        szer = M.W + 2 * self.bok
        if not self.u["wiersze"]:
            # auto: tyle rzędów modułów, ile zmieści się w wysokości okna przy szerokości dopasowanej do okna
            S = w / szer
            bloki = int((h / S - self.gora - self.dol + self.przerwa) // (MODUL_H + self.przerwa))
            self.M = M = Matryca(self.u["panele"], max(1, bloki) * self.u["na_modul"], self.u["na_modul"], self.styl)
        wys = self.gora + M.bloki * (MODUL_H + self.przerwa) - self.przerwa + self.dol
        # skala ułamkowa – wyświetlacz wypełnia okno (z zachowaniem proporcji modułów)
        self.S = S = max(0.5, min(12.0, w / szer, h / wys))
        self.ox = int((w - szer * S) / 2)
        self.oy = int(max(0, (h - wys * S) / 2))
        self.dx, self.dy = self.ox + self.bok * S, self.oy + self.gora * S
        self.szer = szer * S
        self.ff = rodzina_tk(cv, "Arial", "Liberation Sans", "Helvetica", "DejaVu Sans")
        cv.create_rectangle(self.ox, self.oy, self.ox + szer * S, self.oy + wys * S, fill=self.tlo, outline="",
                            tags="tlo")
        self.obudowa()
        self.item = cv.create_image(int(self.dx), int(self.dy), anchor="nw")
        self.foto = None
        self.odswiez_obraz()

    def ustaw_dane(self, d):
        stare_demo = self.dane.get("demo")
        self.dane = d
        if d.get("demo") != stare_demo:
            self.obudowa()

    def tk_font(self, px, styl=""):
        return (self.ff, -max(4, int(round(px)))) + ((styl,) if styl else ())

    def pokaz(self, img):
        if self.foto is None or self.foto.width() != img.width or self.foto.height() != img.height:
            self.foto = ImageTk.PhotoImage(img)
            self.cv.itemconfigure(self.item, image=self.foto)
        else:
            self.foto.paste(img)

    def odswiez_obraz(self):
        self.rysuj()
        self.M.szwy = getattr(self, "szwy", True)
        self.pokaz(self.M.obraz(self.S, self.przerwa, (2, 2, 4)))

    def zegar(self):
        pass

    def tik(self):
        if self._sek != datetime.now().second:
            self._sek = datetime.now().second
            self.zegar()
        return 100

    def notka_demo(self, kolor="#7a86b8"):
        self.cv.delete("demo")
        if self.dane.get("demo"):
            self.cv.create_text(self.ox + self.szer / 2, self.oy + 2 * self.S, anchor="n",
                                text="dane przykładowe – wczytaj tablicę w oknie „Na żywo”", fill=kolor,
                                font=self.tk_font(4 * self.S), tags="demo")


# ------------------------------------------------------------------------ LED

class TablicaLED(TablicaMatrycowa):
    """Tablica LED RGB (styl CSDIP / Portal Pasażera): odjazdy – biały tekst na niebieskim, przyjazdy – na
    zielonym, opóźnienie na czerwonym. Jednolita matryca: bez widocznych styków modułów i przerw między rzędami,
    wiersze naprzemiennie jaśniejsze i ciemniejsze."""
    styl = "led"
    gora = 44
    przerwa = 0
    szwy = False
    NIEBIESKI, CZERWONY, BIALY = (22, 40, 215), (225, 20, 30), (255, 255, 255)
    ROZOWY = (255, 215, 235)
    TLA = {"odjazdy": ((22, 40, 215), (16, 30, 168)), "przyjazdy": ((14, 122, 52), (9, 92, 38))}
    OBUDOWA = {"odjazdy": "#101b4d", "przyjazdy": "#1d2226"}

    def __init__(self, *a):
        super().__init__(*a)
        self.tlo = self.OBUDOWA.get(self.typ, self.tlo)
        self.TLO = self.TLA.get(self.typ, self.TLA["odjazdy"])
        if self.typ == "przyjazdy":
            self.ROZOWY = (225, 255, 225)
        M = self.M
        f = self.f = M.wys_wiersza / 21
        r = lambda v: round(v * f)
        k = {"czas": [2, r(40)]}
        k["op"] = [k["czas"][0] + k["czas"][1] + 2, r(34)]
        k["przew"] = [k["op"][0] + k["op"][1] + 2, r(24)]
        k["nr"] = [k["przew"][0] + k["przew"][1] + 2, r(72)]
        k["cel"] = [k["nr"][0] + k["nr"][1] + 2, r(196)]
        # peron przy prawej krawędzi (bez numeru toru – jak na tablicach CSDIP)
        k["per"] = [M.W - r(26) - 2, r(26)]
        x = k["cel"][0] + k["cel"][1] + 4
        k["via"] = [x, max(40, k["per"][0] - x - 4)]
        self.K = k
        self.fb = lambda v: czcionka(v * f, ARIAL_B)
        self.fr = lambda v: czcionka(v * f, ARIAL)
        self.t0 = time.monotonic()
        self._p = None

    def obudowa(self):
        cv, S, N = self.cv, self.S, self.N
        cv.delete("obud")
        y = self.oy + 21 * S
        cv.create_text(self.dx + 2 * S, y, anchor="sw", text=N["pl"], fill=N["kolor"],
                       font=self.tk_font(18 * S), tags="obud")
        f_it = self.tk_font(15 * S, "italic")
        x = self.dx + 2 * S + tkfont.Font(font=self.tk_font(18 * S)).measure(N["pl"]) + 30 * S
        cv.create_text(x, y, anchor="sw", text=N["en"], fill=N["kolor"], font=f_it, tags="obud")
        x += tkfont.Font(font=f_it).measure(N["en"]) + 26 * S
        cv.create_text(x, y, anchor="sw", text=N["de"], fill=N["kolor"], font=f_it, tags="obud")
        K = self.K
        kol = [(K["czas"], "Czas", "Time", "Zeit"), (K["op"], "Opóźnienie", "Delay", "Verzögerung"),
               (K["przew"], "Pociąg", "Train", "Zug"),
               (K["cel"], "Stacja docelowa" if self.typ == "odjazdy" else N["celPl"], N["celEn"], N["celDe"]),
               (K["via"], "Stacje pośrednie/Informacje dodatkowe", "Via stations/Additional information",
                "Zwischenstationen/Weitere Informationen"),
               (K["per"], "Peron", "Platform", "Bahnsteig")]
        for k, pl, en, de in kol:
            x = self.dx + k[0] * S
            cv.create_text(x, self.oy + 31 * S, anchor="sw", text=pl, fill=N["kolor"],
                           font=self.tk_font(6 * S), tags="obud")
            cv.create_text(x, self.oy + 37 * S, anchor="sw", text=en, fill="#e8e8e8",
                           font=self.tk_font(4.8 * S, "italic"), tags="obud")
            cv.create_text(x, self.oy + 42.5 * S, anchor="sw", text=de, fill="#e8e8e8",
                           font=self.tk_font(4.8 * S, "italic"), tags="obud")
        self.notka_demo()

    def rysuj(self):
        M, K, f = self.M, self.K, self.f
        p = self._p or 0
        M.prostokat(0, 0, M.W, M.H, self.TLO[0])
        w = self.dane.get("wiersze") or []
        for i in range(M.wiersze):
            y, h = M.wiersz(i)
            M.prostokat(0, y, M.W, h, self.TLO[i % 2])
            if i >= len(w):
                continue
            r = w[i]
            odw = r.get("odwolany")
            M.tekst(r.get("godz"), K["czas"][0], y, K["czas"][1], h, self.fb(14), self.BIALY)
            if odw or r.get("opozn", 0) > 0:
                m = max(1, round(3 * f))
                hh = h - 2 * m                      # czerwona „pigułka” – półkola po lewej i prawej
                ImageDraw.Draw(M.fb).rounded_rectangle(
                    (K["op"][0], y + m, K["op"][0] + K["op"][1] - 1, y + m + hh - 1), radius=hh // 2,
                    fill=self.CZERWONY)
                M.tekst("odw." if odw else f"~{r['opozn']}'", K["op"][0], y + m, K["op"][1], hh,
                        self.fb(11), self.BIALY, wyr="center", scisk=0.7)
            prz = (r.get("przew") or r.get("kat") or "").upper()[:3]
            M.tekst(prz, K["przew"][0], y, K["przew"][1], h, self.fb(13), self.BIALY, scisk=0.7)
            nr = " ".join(x for x in (r.get("kat"), r.get("numer")) if x)
            if r.get("nazwa"):                      # numer i nazwa w dwóch linijkach
                h2 = h // 2
                M.tekst(nr, K["nr"][0], y + 1, K["nr"][1], h2, self.fr(8.5), self.BIALY, scisk=0.75)
                nz = r["nazwa"].upper()
                f2 = self.fr(7.5)
                M.tekst(nz, K["nr"][0], y + h2, K["nr"][1], h - h2 - 1, f2, self.BIALY,
                        przes=p * 0.6 if f2.getlength(nz) > K["nr"][1] else None, odstep=24)
            else:
                M.tekst(nr, K["nr"][0], y, K["nr"][1], h, self.fr(9), self.BIALY, scisk=0.75)
            M.tekst(r.get("cel"), K["cel"][0], y, K["cel"][1], h, self.fb(15),
                    (255, 170, 170) if odw else self.ROZOWY, scisk=0.72)
            via = []
            if r.get("przez"):
                via.append(", ".join(r["przez"]))
            via += list(r.get("uwagi") or [])
            M.tekst("   ·   ".join(via), K["via"][0], y, K["via"][1], h, self.fr(13), self.ROZOWY,
                    przes=p, odstep=60)
            M.tekst(r.get("peron"), K["per"][0], y, K["per"][1], h, self.fb(15), self.BIALY, wyr="center",
                    scisk=0.7)

    def ustaw_dane(self, d):
        super().ustaw_dane(d)
        self.odswiez_obraz()

    def tik(self):
        super().tik()
        p = int((time.monotonic() - self.t0) * self.u["v"])
        if p != self._p:
            self._p = p
            self.odswiez_obraz()
        return max(10, int(1000 / self.u["v"] / 2))


# ------------------------------------------------------------------------ LCD

class TablicaLCD(TablicaMatrycowa):
    """Tablica LCD: monochromatyczne panele, białe na niebieskim, czcionki pikselowe KZŁ, przewijanie skokowe."""
    styl = "lcd"
    gora, bok, przerwa = 46, 7, 4
    tlo = "#1e2a5c"
    TLO_LCD, TXT_LCD = (34, 52, 235), (245, 245, 255)

    def __init__(self, *a):
        super().__init__(*a)
        M = self.M
        zestaw = {2: (26, 16), 3: (16, 8), 4: (8, 8)}[M.na_modul]
        self.DUZA, self.MALA = KZL[zestaw[0]], KZL[zestaw[1]]
        self.fD, self.fM = kzl(zestaw[0]), kzl(zestaw[1])
        W, d, m = M.W, self.DUZA["szer"] + 1, self.MALA["szer"] + 1
        k = {"czas": [1, d * 5 - 4]}
        k["poc"] = [k["czas"][0] + k["czas"][1] + 3, m * 15]
        k["cel"] = [k["poc"][0] + k["poc"][1] + 3, round(W * 0.27)]
        uw = round(W * 0.19)
        prawa = W - uw - 2
        k["przew"] = [prawa - d * 2 - 4, d * 2 + 2]
        k["per"] = [k["przew"][0] - d * 2 - 4, d * 2 + 2]
        x = k["cel"][0] + k["cel"][1] + 4
        k["via"] = [x, k["per"][0] - x - 3]
        k["uw"] = [prawa + 1, uw]
        self.K = k
        self.krok = 0
        self.t_kroku = time.monotonic()

    @staticmethod
    def baza(fnt, h):
        return (h - fnt["asc"] - fnt["desc"]) // 2 + fnt["asc"]

    def obudowa(self):
        cv, S, N = self.cv, self.S, self.N
        cv.delete("obud")
        f1 = self.tk_font(20 * S)
        cv.create_text(self.dx, self.oy + 18 * S, anchor="sw", text=N["pl"], fill=N["kolor"], font=f1, tags="obud")
        cv.create_text(self.dx + tkfont.Font(font=f1).measure(N["pl"]) * 1.45 + 10 * S, self.oy + 18 * S,
                       anchor="sw", text=N["en"], fill=N["kolor"], font=self.tk_font(14 * S, "italic"), tags="obud")
        K = self.K
        kol = [(K["czas"], "Czas", "Time"), (K["poc"], "Pociąg", "Train"),
               (K["cel"], "Z" if self.typ == "przyjazdy" else "Do", N["celEn"]), (K["via"], "Przez", "Via"),
               (K["per"], "Peron", "Platform"), (K["przew"], "Przew.", "Operator"), (K["uw"], "Uwagi", "Remarks")]
        for k, pl, en in kol:
            x = self.dx + k[0] * S
            for t, maks, mn, styl, yb in ((pl, 8, 6, "", 33), (en, 6, 4.5, "italic", 41)):
                fnt = self.tk_font(maks * S, styl)
                sz = tkfont.Font(font=fnt).measure(t)
                dost = (k[1] - 2) * S
                if sz > dost:
                    fnt = self.tk_font(max(mn, maks * dost / sz) * S, styl)
                cv.create_text(x, self.oy + yb * S, anchor="sw", text=t, fill=N["kolor"], font=fnt, tags="obud")
        self.zegar()
        self.notka_demo()

    def zegar(self):
        S = self.S
        rysuj_zegar(self.cv, self.ox + self.szer - self.bok * S - 16 * S, self.oy + 16 * S, 14 * S, "zegar")

    def rysuj(self):
        M, K = self.M, self.K
        D, Mm, fD, fM = self.DUZA, self.MALA, self.fD, self.fM
        krok = self.krok
        M.prostokat(0, 0, M.W, M.H, (0, 0, 0))
        bialy, czarny = (255, 255, 255), (0, 0, 0)
        txt = dict(ostre=True, rozstaw=1)
        w = self.dane.get("wiersze") or []
        for i in range(M.wiersze):
            if i >= len(w):
                break
            r = w[i]
            y, h = M.wiersz(i)
            bD, bM = self.baza(D, h), self.baza(Mm, h)
            M.tekst(r.get("godz"), K["czas"][0], y, K["czas"][1], h, fD, bialy, baza=bD, **txt)
            nr = " ".join(x for x in (r.get("kat"), r.get("numer")) if x)
            szer_nr = min(K["poc"][1], (len(nr) + 1) * (Mm["szer"] + 1))
            M.tekst(nr, K["poc"][0], y, szer_nr, h, fM, bialy, baza=bM, **txt)
            if r.get("nazwa"):
                x0, sz = K["poc"][0] + szer_nr, K["poc"][1] - szer_nr
                m = max(1, round((h - Mm["asc"] - Mm["desc"]) / 2) - 1)
                if sz > (Mm["szer"] + 1) * 2:
                    M.prostokat(x0, y + m, sz, h - 2 * m, bialy)
                    M.tekst(r["nazwa"].upper(), x0 + 1, y, sz - 2, h, fM, czarny, przes=krok, baza=bM, odstep=24,
                            **txt)
            M.tekst(r.get("cel"), K["cel"][0], y, K["cel"][1], h, fD, bialy, przes=krok, baza=bD, odstep=30, **txt)
            M.tekst(", ".join(r.get("przez") or []), K["via"][0], y, K["via"][1], h, fM, bialy, przes=krok,
                    baza=bM, odstep=30, **txt)
            # peron i przewoźnik tą samą czcionką co godzina; gdy się nie mieszczą – przewijają się
            M.tekst(r.get("peron"), K["per"][0], y, K["per"][1], h, fD, bialy, przes=krok, baza=bD, wyr="center",
                    odstep=2 * D["szer"], **txt)
            M.tekst(r.get("przew"), K["przew"][0], y, K["przew"][1], h, fD, bialy, przes=krok, baza=bD,
                    wyr="center", odstep=2 * D["szer"], **txt)
            uw = "   ".join(r.get("uwagi") or [])
            if uw:
                m = max(1, round((h - Mm["asc"] - Mm["desc"]) / 2) - 1)
                M.prostokat(K["uw"][0], y + m, K["uw"][1], h - 2 * m, bialy)
                M.tekst(uw, K["uw"][0] + 1, y, K["uw"][1] - 2, h, fM, czarny, przes=krok, baza=bM, odstep=30, **txt)
        # monochromatyczne LCD: każdy piksel zapalony albo tło
        a = np.asarray(M.fb.convert("L")) > 115
        out = np.empty(a.shape + (3,), np.uint8)
        out[:] = self.TLO_LCD
        out[a] = self.TXT_LCD
        M.fb = Image.fromarray(out)

    def odswiez_obraz(self):
        self.rysuj()
        self.pokaz(self.M.obraz(self.S, self.przerwa, (30, 42, 92)))

    def ustaw_dane(self, d):
        super().ustaw_dane(d)
        self.odswiez_obraz()

    def tik(self):
        super().tik()
        t = time.monotonic()
        krok_s = self.u["krok_ms"] / 1000
        if t - self.t_kroku >= krok_s:
            n = int((t - self.t_kroku) / krok_s)
            self.krok += n
            self.t_kroku += n * krok_s
            self.odswiez_obraz()
        return max(10, int((self.t_kroku + krok_s - t) * 1000))


# ======================================================================== dźwięk klapek

class DzwiekKlapek:
    """Terkot klapek. Każdy krok przewracania (wszystkie klapki wiersza naraz) to jeden krótki „trzask”
    złożony z tylu kliknięć, ile klapek się przewróciło – z lekkim rozrzutem w czasie.

    Odtwarzanie nie przeszkadza zapowiedziom:
      • sounddevice – osobny strumień, kliknięcia miksowane na bieżąco,
      • Windows bez sounddevice – MCI (winmm), które gra niezależnie od winsound używanego przez lektora,
      • inaczej – bez dźwięku.
    """
    RATE = 44100
    KOSZYKI = (1, 2, 3, 5, 8, 12, 20, 32)
    WARIANTY = 3

    def __init__(self):
        self.glosnosc = 0.6
        self.tryb = None
        self._rng = np.random.default_rng()
        self._probki = {}
        self._graj = []                   # sounddevice: [bufor, pozycja]
        self._aliasy = {}
        self._kat = None
        try:
            import sounddevice as sd
            self._stream = sd.OutputStream(samplerate=self.RATE, channels=1, dtype="float32",
                                           blocksize=256, callback=self._callback)
            self._stream.start()
            self.tryb = "sd"
        except Exception:
            self._stream = None
            if os.name == "nt":
                try:
                    import ctypes
                    self._mci = ctypes.windll.winmm.mciSendStringW
                    self.tryb = "mci"
                except Exception:
                    self.tryb = None

    # --- synteza
    PLIK_PROBKI = os.path.join(E.DANE, "dzwieki", "klapka.wav")

    def _probka(self):
        """Własne nagranie jednej klapki (dane/dzwieki/klapka.wav), jeśli jest – zamiast syntezy."""
        if hasattr(self, "_wl"):
            return self._wl
        self._wl = None
        try:
            import audio
            a, fr = audio.surowy_wav(self.PLIK_PROBKI)          # PCM 8–32 bit i float 32/64 bit
            if fr != self.RATE:
                a = np.interp(np.arange(0, len(a), fr / self.RATE), np.arange(len(a)), a).astype(np.float32)
            self._wl = a[: int(self.RATE * 0.25)] / max(1e-6, float(np.abs(a).max()))
        except Exception:
            pass
        return self._wl

    def _klik(self):
        """Jedna klapka: krótki suchy trzask zwolnionej klapki i, kilka ms później, plastikowe „tak”
        o przyłożeniu do ogranicznika (rezonans ok. 2–3 kHz), z losowym rozrzutem."""
        r, R = self._rng, self.RATE
        nk = int(R * 0.03)
        t = np.arange(nk) / R
        out = np.zeros(nk, np.float32)
        szum = r.uniform(-1, 1, nk)
        szum = np.diff(szum, prepend=0) * 0.6        # górnoprzepustowy – suchy, „papierowy” trzask
        out += (szum * np.exp(-t / 0.0012)).astype(np.float32)
        o = int(R * r.uniform(0.004, 0.007))
        f = r.uniform(2100, 3200)
        tt = t[: nk - o]
        tak = np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.0025) * 0.7
        tak += np.sin(2 * np.pi * r.uniform(700, 950) * tt) * np.exp(-tt / 0.004) * 0.35
        out[o:] += tak.astype(np.float32)
        return out

    def _trzask(self, n):
        """n klapek naraz, rozrzuconych o 0–20 ms."""
        r = self._rng
        out = np.zeros(int(self.RATE * 0.3), np.float32)
        wl = self._probka()
        for _ in range(n):
            k = wl if wl is not None else self._klik()
            k = k * r.uniform(0.6, 1.0)
            o = int(r.uniform(0, 0.02) * self.RATE)
            m = min(len(k), len(out) - o)
            out[o:o + m] += k[:m]
        out *= 0.9 / math.sqrt(n)                 # głośniej przy wielu klapkach, ale bez przesteru
        nz = np.nonzero(np.abs(out) > 1e-4)[0]
        return np.clip(out[: (nz[-1] + 1) if len(nz) else 1], -1, 1)

    def _wariant(self, n):
        kosz = min(self.KOSZYKI, key=lambda k: abs(k - n))
        lst = self._probki.get(kosz)
        if lst is None:
            lst = self._probki[kosz] = [self._trzask(kosz) for _ in range(self.WARIANTY)]
        i = int(self._rng.integers(len(lst)))
        return kosz, i, lst[i]

    # --- odtwarzanie
    def _callback(self, outdata, frames, czas, status):
        out = np.zeros(frames, np.float32)
        zostaw = []
        for el in self._graj:
            buf, p = el
            n = min(frames, len(buf) - p)
            out[:n] += buf[p:p + n]
            if p + n < len(buf):
                zostaw.append([buf, p + n])
        self._graj = zostaw
        outdata[:, 0] = np.clip(out, -1, 1)

    def _alias(self, kosz, i, a):
        """Windows/MCI: każdy wariant to osobny plik WAV otwarty raz pod własnym aliasem."""
        klucz = (kosz, i, round(self.glosnosc, 2))
        al = self._aliasy.get(klucz)
        if al:
            return al
        import tempfile
        import wave
        if self._kat is None:
            self._kat = tempfile.mkdtemp(prefix="klapki_")
        al = f"klapki{len(self._aliasy)}"
        p = os.path.join(self._kat, al + ".wav")
        pcm = (np.clip(a * self.glosnosc, -1, 1) * 32767).astype("<i2").tobytes()
        with wave.open(p, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.RATE)
            w.writeframes(pcm)
        if self._mci(f'open "{p}" type waveaudio alias {al}', None, 0, 0) != 0:
            self.tryb = None                       # MCI niedostępne – cisza zamiast błędów
            return None
        self._aliasy[klucz] = al
        return al

    # --- nagrania (np. przekładanie kropek FlipDot)
    def nagranie(self, nazwa):
        """Nagranie z dane/dzwieki/<nazwa> (własne) albo dzwieki/<nazwa> (dołączone do programu),
        przeliczone na RATE i znormalizowane; None, gdy nie ma."""
        if nazwa in self._probki:
            return self._probki[nazwa]
        a = None
        for kat in (os.path.join(E.DANE, "dzwieki"), os.path.join(E.ZASOBY, "dzwieki")):
            try:
                import audio
                a, fr = audio.surowy_wav(os.path.join(kat, nazwa))
                if fr != self.RATE:
                    a = np.interp(np.arange(0, len(a), fr / self.RATE), np.arange(len(a)), a).astype(np.float32)
                a = (a * (0.9 / max(1e-6, float(np.abs(a).max())))).astype(np.float32)
                break
            except Exception:
                a = None
        self._probki[nazwa] = a
        return a

    def graj(self, nazwa, kanal=0):
        """Odtwarza nagranie; w trybie MCI każdy `kanal` ma osobny alias, więc kilka nagrań gra naraz."""
        if not self.tryb or self.glosnosc <= 0:
            return
        a = self.nagranie(nazwa)
        if a is None:
            return
        if self.tryb == "sd":
            if len(self._graj) < 16:
                self._graj.append([a * self.glosnosc, 0])
        elif self.tryb == "mci":
            al = self._alias(nazwa, kanal, a)
            if al:
                self._mci(f"play {al} from 0", None, 0, 0)

    def klik(self, n):
        if n <= 0 or not self.tryb or self.glosnosc <= 0:
            return
        kosz, i, a = self._wariant(n)
        if self.tryb == "sd":
            if len(self._graj) < 16:
                self._graj.append([a * self.glosnosc, 0])
        elif self.tryb == "mci":
            al = self._alias(kosz, i, a)
            if al:
                self._mci(f"play {al} from 0", None, 0, 0)

    def zamknij(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
        if self.tryb == "mci" or self._aliasy:
            for al in self._aliasy.values():
                try:
                    self._mci(f"close {al}", None, 0, 0)
                except Exception:
                    pass
        self._aliasy = {}


# ======================================================================== klapki

W_K, H_K = 1920, 1080                    # układ w umownych pikselach, skalowany do okna
ALF_ZNAKI = [" "] + list("AĄBCĆDEĘFGHIJKLŁMNŃOÓPQRSŚTUVWXYZŹŻ0123456789.,-/()'ÄÖÜ")
ALF_CYFRY = [" "] + list("0123456789")
ALF_PERON = [" "] + list("0123456789abcd")
ZEGAR_H = [f"{i:02d}" for i in range(24)]
ZEGAR_M = [f"{i:02d}" for i in range(60)]
KOLOR_ZN, KOLOR_PRZEZ, KOLOR_OP = (242, 233, 196), (246, 209, 58), (255, 176, 58)
TLO_TABLICY = (22, 22, 22)
import skroty
SKROTY = skroty.kolejne                      # skracanie całymi wyrazami (skroty.py)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def tabliczka(r, logo=None):
    """Tabliczka przewoźnika / kategorii: (tekst, tło, kolor, kursywa, obrys, plik_logo).
    Przewoźnicy regionalni dostają logotyp z dane/logotypy/<KOD>.png, jeśli taki plik jest;
    pociągi PKP Intercity zostają przy tabliczkach kategorii (TLK, IC, EIC, EIP…)."""
    k, p = (r.get("kat") or "").upper(), (r.get("przew") or "").upper()
    dalekobiezny = p == "IC" or k in ("TLK", "EIC", "EIP", "IC", "EC", "EN")
    if not dalekobiezny and logo:
        plik = logo.get(p) or logo.get(p.replace("Ł", "L"))
        if plik:
            return (p, "#f4f4f2", "#202020", False, None, os.path.join(tablice.LOGOTYPY, plik))
    if dalekobiezny:
        if k == "TLK":
            return ("TLK", "#f4f4f2", "#d2232a", True, None, None)
        if k == "EIP":
            return ("EIP", "#c8102e", "#ffffff", False, None, None)
        if k == "EIC":
            return ("EIC", "#dcdcdc", "#ffffff", True, "#7d7d7d", None)
        if k in ("EC", "EN"):
            return (k, "#1d3f8a", "#ffffff", True, None, None)
        return ("IC", "#d4202a", "#ffffff", True, None, None)
    prz = {"KS": ("Koleje Śląskie", "#f4f4f2", "#1e3d8f", True, None, None),
           "PR": ("POLREGIO", "#f4f4f2", "#202020", False, None, None),
           "KM": ("Koleje Mazowieckie", "#0b7a3b", "#ffffff", False, None, None),
           "KD": ("Koleje Dolnośląskie", "#f4f4f2", "#c4161c", False, None, None),
           "KW": ("Koleje Wielkopolskie", "#f4f4f2", "#0b4ea2", False, None, None),
           "LKA": ("ŁKA", "#f4f4f2", "#e2001a", False, None, None), "ŁKA": ("ŁKA", "#f4f4f2", "#e2001a", False, None, None),
           "SKM": ("SKM", "#0055a5", "#ffffff", False, None, None),
           "KML": ("Koleje Małopolskie", "#f4f4f2", "#00539f", False, None, None),
           "WKD": ("WKD", "#f4f4f2", "#1d3f8a", False, None, None),
           "AR": ("Arriva", "#00a3b4", "#ffffff", False, None, None)}
    return prz.get(p) or (((k + " " + p).strip() or "?"), "#303030", "#f2e7b0", False, None, None)


def przez_jedna(r, okno=None):
    """Najważniejsza stacja pośrednia (Ipi-9 §3.19.6: wg wzorców „stacji ważnych”, środkowa z nich),
    a gdy żadna nie pasuje – środkowa stacja trasy."""
    przez = list(r.get("przez") or [])
    if not przez:
        return ""
    try:
        import live
        cfg = okno.app.z.cfg
        wzorce = [w.strip() for w in str(cfg.get("wazne_stacje", "")).split(",") if w.strip()]
        wyb = live.wybierz_przez(przez, 1, wzorce)
        if wyb:
            return wyb[0]
    except Exception:
        pass
    return przez[len(przez) // 2]


def skroc(t, n):
    t = t.replace("„", "").replace("”", "").replace('"', "")
    if len(t) > n:
        for t in skroty.kolejne(t):
            if len(t) <= n:
                break
    return "".join(c if c in ALF_ZNAKI else " " for c in t)[:n]


class Obrazy:
    """Gotowe obrazki klapek (pełne, połówki, zgniecione połówki) jako PhotoImage – z pamięcią podręczną."""

    # granice pamięci podręcznej: przy wielogodzinnej pracy (nowe stacje, godziny, opóźnienia) słowniki
    # rosły bez końca – tysiące obrazów Tk aż do wysypania programu. Teraz LRU: najdawniej używane wypadają.
    MAKS_PELNE, MAKS_FOTO = 400, 1200

    def __init__(self, tabl):
        from collections import OrderedDict
        self.tabl = tabl
        self.pelne = OrderedDict()
        self.foto = OrderedDict()

    def twarz(self, w, h):
        k = ("twarz", w, h)
        im = self.pelne.get(k)
        if im is None:
            t = np.linspace(0, 1, h)
            kol = np.where(t < 0.5, 43 - 15 * (t * 2), 34 - 13 * ((t - 0.5) * 2))
            gr = np.repeat(np.repeat(kol[:, None, None], w, 1), 3, 2)
            im = Image.fromarray(gr.astype(np.uint8))
            maska = Image.new("L", (w, h), 0)
            ImageDraw.Draw(maska).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(2, int(w * 0.06)), fill=255)
            tlo = Image.new("RGB", (w, h), TLO_TABLICY)
            tlo.paste(im, (0, 0), maska)
            im = tlo
            self.pelne[k] = im
        return im.copy()

    @staticmethod
    def linia(im):
        w, h = im.size
        d = ImageDraw.Draw(im)
        # szczelina między połówkami – przy małych klapkach 1 px, żeby nie zjadała poprzeczki „G”
        d.rectangle((0, h // 2 - (1 if h >= 50 else 0), w, h // 2), fill=(5, 5, 5))
        # zawiasy: tylko na dużych klapkach i małe – na małych nachodziły na litery
        if w >= 40 and h >= 50:
            zw, zh = max(1, round(w * 0.025)), max(2, round(h * 0.035))
            d.rectangle((0, h // 2 - zh, zw - 1, h // 2 + zh - 1), fill=(48, 48, 48))
            d.rectangle((w - zw, h // 2 - zh, w - 1, h // 2 + zh - 1), fill=(48, 48, 48))

    @staticmethod
    def napis(im, txt, kolor, px, nazwy, kursywa=False, obrys=None, szer=None, yc=None):
        w, h = im.size
        szer = szer or w * 0.9
        f = czcionka(px, nazwy)
        tw = max(1, f.getlength(txt))
        warstwa = Image.new("L", (int(tw) + 8, h), 0)
        ImageDraw.Draw(warstwa).text((4, (h / 2 if yc is None else yc) + px * 0.04), txt, fill=255, font=f,
                                     anchor="lm")
        if kursywa:
            sh = 0.2
            warstwa = warstwa.transform(warstwa.size, Image.AFFINE, (1, sh, -sh * h / 2, 0, 1, 0), Image.BICUBIC)
        if tw > szer:
            warstwa = warstwa.resize((max(1, int(warstwa.width * szer / tw)), h), Image.LANCZOS)
        x = (w - warstwa.width) // 2
        if obrys:
            ob = warstwa.filter(ImageFilter.MaxFilter(3))
            im.paste(_hex(obrys), (x, 0), ob)
        im.paste(kolor if isinstance(kolor, tuple) else _hex(kolor), (x, 0), warstwa)

    @classmethod
    def napis_zawiniety(cls, im, txt, kolor, nazwy):
        """Napis na klapce „przez”: w jednej linijce, a gdy się nie mieści – zawinięty na dwie
        (górna i dolna połówka klapki), z podziałem na słowa możliwie po równo."""
        w, h = im.size
        maks = w * 0.92
        if "|" in txt:
            linie = txt.split("|", 1)
        else:
            f1 = czcionka(h * 0.46, nazwy)
            slowa = txt.replace("-", "- ").split()
            if f1.getlength(txt) <= maks or len(slowa) < 2:
                cls.napis(im, txt, kolor, h * 0.46, nazwy, szer=maks)
                return
            f2 = czcionka(h * 0.36, nazwy)
            naj = None
            for i in range(1, len(slowa)):
                a = " ".join(slowa[:i]).replace("- ", "-")
                b = " ".join(slowa[i:]).replace("- ", "-")
                m = max(f2.getlength(a), f2.getlength(b))
                if naj is None or m < naj[0]:
                    naj = (m, a, b)
            linie = [naj[1], naj[2]]
        cls.napis(im, linie[0], kolor, h * 0.36, nazwy, yc=h * 0.25, szer=maks)
        cls.napis(im, linie[1], kolor, h * 0.36, nazwy, yc=h * 0.75, szer=maks)

    @staticmethod
    def logo(im, plik, ramka):
        """Logotyp wpasowany w tabliczkę z zachowaniem proporcji (przezroczystość respektowana)."""
        try:
            lg = Image.open(plik).convert("RGBA")
        except OSError:
            return False
        bb = lg.getbbox()                       # obcinamy przezroczyste marginesy pliku
        if bb:
            lg = lg.crop(bb)
        x0, y0, x1, y1 = ramka
        mw, mh = (x1 - x0) * 0.92, (y1 - y0) * 0.84
        sk = min(mw / lg.width, mh / lg.height)
        lg = lg.resize((max(1, int(lg.width * sk)), max(1, int(lg.height * sk))), Image.LANCZOS)
        im.paste(lg, (x0 + (x1 - x0 - lg.width) // 2, y0 + (y1 - y0 - lg.height) // 2), lg)
        return True

    def twarz_jasna(self, w, h):
        t = np.linspace(0, 1, h)
        kol = np.where(t < 0.5, 250 - 14 * (t * 2), 238 - 16 * ((t - 0.5) * 2))
        gr = np.repeat(np.repeat(kol[:, None, None], w, 1), 3, 2)
        im = Image.fromarray(gr.astype(np.uint8))
        maska = Image.new("L", (w, h), 0)
        ImageDraw.Draw(maska).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(2, int(w * 0.04)), fill=255)
        tlo = Image.new("RGB", (w, h), (243, 241, 226))
        tlo.paste(im, (0, 0), maska)
        return tlo

    def obraz(self, rodzaj, wart, w, h):
        k = (rodzaj, wart, w, h)
        im = self.pelne.get(k)
        if im is not None:
            return im
        if rodzaj.startswith("j"):            # jasne klapki wskaźnika peronowego (czarny napis)
            im = self.twarz_jasna(w, h)
            czarny = (24, 24, 24)
            if rodzaj == "jznak" and wart.strip():
                self.napis(im, wart, czarny, min(h * 0.74, w * 1.3), WASKA)
            elif rodzaj == "jkat" and wart:
                kol = czarny if wart in ("OSOBOWY", "SKM") else (236, 112, 28)
                self.napis(im, wart, kol, h * 0.52, WASKA, szer=w * 0.92)
            elif rodzaj == "jprzez" and wart:
                self.napis_zawiniety(im, wart, (200, 30, 30) if "OPÓŹ" in wart else czarny, WASKA)
            d = ImageDraw.Draw(im)
            d.rectangle((0, h // 2, w, h // 2), fill=(150, 150, 140))
            self.pelne[k] = im
            return im
        im = self.twarz(w, h)
        if rodzaj == "zegar":                    # Pragotron: białe cyfry na czarnej klapce
            im = Image.eval(im, lambda v: int(v * 0.45))
            self.napis(im, wart, (246, 246, 240), h * 0.82, WASKA_B, szer=w * 0.86)
        elif rodzaj == "kat" and wart:           # kategoria słownie (wskaźnik peronowy)
            kol = KOLOR_ZN if wart in ("OSOBOWY", "SKM") else (255, 150, 50)
            self.napis(im, wart, kol, h * 0.52, WASKA, szer=w * 0.92)
        elif rodzaj in ("znak", "op") and wart.strip():
            self.napis(im, wart, KOLOR_OP if rodzaj == "op" else KOLOR_ZN, min(h * 0.78, w * 1.35), WASKA)
        elif rodzaj == "pociag" and wart:
            txt, tlo, kol, kurs, obrys, logo = self.tabl.get(wart, ("?", "#303030", "#ffffff", False, None, None))
            ramka = (int(w * 0.03), int(h * 0.16), int(w * 0.97), int(h * 0.84))
            ImageDraw.Draw(im).rectangle(ramka, fill=_hex(tlo))
            if not (logo and self.logo(im, logo, ramka)):
                self.napis(im, txt, kol, h * (0.36 if len(txt) > 6 else 0.56), WASKA_B, kurs, obrys, szer=w * 0.86)
        elif rodzaj == "przez" and wart:
            czerw = wart == "ODWOŁANY" or wart.startswith("OPÓŹNIENIE")
            self.napis_zawiniety(im, wart, (255, 90, 74) if czerw else KOLOR_PRZEZ, WASKA)
        self.linia(im)
        self.pelne[k] = im
        while len(self.pelne) > self.MAKS_PELNE:
            self.pelne.popitem(last=False)
        return im

    def czesc(self, rodzaj, wart, w, h, ktora, k=1.0):
        """Połówka klapki ('g' / 'd'), ewentualnie zgnieciona do k wysokości i przyciemniona."""
        klucz = (rodzaj, wart, w, h, ktora, k)
        f = self.foto.get(klucz)
        if f is not None:
            self.foto.move_to_end(klucz)
            return f
        pel = self.obraz(rodzaj, wart, w, h)
        hh = h // 2
        im = pel.crop((0, 0, w, hh)) if ktora == "g" else pel.crop((0, hh, w, h))
        if k < 0.999:
            im = im.resize((w, max(1, int(round(im.height * k)))), Image.BILINEAR)
            im = Image.blend(im, Image.new("RGB", im.size, (0, 0, 0)), 0.28 if ktora == "g" else 0.15)
        f = ImageTk.PhotoImage(im)
        self.foto[klucz] = f
        while len(self.foto) > self.MAKS_FOTO:   # wyświetlane trzyma też sama klapka (Klapka._ref)
            self.foto.popitem(last=False)
        return f


class Klapka:
    """Jedna klapka. Przewrócenie trwa 4 klatki (jak w wersji DB): górna połówka starego znaku opada
    (2 klatki: 66 % i 25 % wysokości), potem dolna połówka nowego się rozkłada (50 %), na koniec leży."""
    KLATKI = {1: ("g", 0.66), 2: ("g", 0.25), 3: ("d", 0.5)}

    def __init__(self, cv, ob, x, y, w, h, alfabet, rodzaj):
        self.cv, self.ob = cv, ob
        self.x, self.y, self.w, self.h = int(x), int(y), max(4, int(w)), max(6, int(h))
        self.alfabet, self.rodzaj = alfabet, rodzaj
        self.idx = self.cel = self.od = 0
        self.faza = 0
        hh = self.h // 2
        self.i_g = cv.create_image(self.x, self.y, anchor="nw")
        self.i_d = cv.create_image(self.x, self.y + hh, anchor="nw")
        self.i_k = cv.create_image(self.x, self.y, anchor="nw", state="hidden")
        self._stan = None
        self.narysuj()

    def ustaw(self, v):
        try:
            self.cel = self.alfabet.index(v)
        except ValueError:
            self.cel = 0

    def gotowa(self):
        return self.faza == 0 and self.idx == self.cel

    def klatka(self):
        """Jedna klatka animacji. Zwraca True, gdy właśnie zaczęło się przewracanie (dla dźwięku)."""
        if self.faza == 0:
            if self.idx == self.cel:
                return False
            n = len(self.alfabet)
            self.od, self.idx, self.faza = self.idx % n, (self.idx + 1) % n, 1
            return True
        self.faza = (self.faza + 1) % 4
        return False

    def narysuj(self):
        ob, r, w, h = self.ob, self.rodzaj, self.w, self.h
        n = len(self.alfabet)
        nowa = self.alfabet[self.idx % n]
        stan = ("s", nowa) if self.faza == 0 else (self.faza, nowa, self.alfabet[self.od % n])
        if stan == self._stan:
            return
        self._stan = stan
        cv = self.cv
        if self.faza == 0:
            fg, fd = ob.czesc(r, nowa, w, h, "g"), ob.czesc(r, nowa, w, h, "d")
            self._ref = (fg, fd)                 # obraz na ekranie nie może zniknąć przy czyszczeniu LRU
            cv.itemconfigure(self.i_g, image=fg)
            cv.itemconfigure(self.i_d, image=fd)
            cv.itemconfigure(self.i_k, state="hidden")
            return
        _, nowa, stara = stan
        hh = h // 2
        # za klapką: górna połowa nowego znaku, dolna połowa starego
        fg, fd = ob.czesc(r, nowa, w, h, "g"), ob.czesc(r, stara, w, h, "d")
        cv.itemconfigure(self.i_g, image=fg)
        cv.itemconfigure(self.i_d, image=fd)
        ktora, k = self.KLATKI[self.faza]
        if ktora == "g":                         # górna połówka starego opada
            f = ob.czesc(r, stara, w, h, "g", k)
            cv.coords(self.i_k, self.x, self.y + hh - f.height())
        else:                                    # dolna połówka nowego się rozkłada
            f = ob.czesc(r, nowa, w, h, "d", k)
            cv.coords(self.i_k, self.x, self.y + hh)
        self._ref = (fg, fd, f)
        cv.itemconfigure(self.i_k, image=f, state="normal")
        cv.tag_raise(self.i_k)


def zegar_pragotron(cv, ob, x, y, zw, zh, s):
    """Zegar klapkowy w stylu Pragotronu: klapka godzin 00–23 i minut 00–59 w czarnej ramce.
    (x, y) – lewy górny róg klapki godzin, zw×zh – wymiary jednej klapki w pikselach ekranu."""
    m = zw / 100
    cv.create_rectangle(x - 12 * m, y - 10 * m, x + 2 * zw + 34 * m, y + zh + 10 * m, fill="#0b0b0b",
                        outline="#3a3a3a", width=max(1, 3 * s))
    kl = [Klapka(cv, ob, x, y, zw, zh, ZEGAR_H, "zegar"),
          Klapka(cv, ob, x + zw + 22 * m, y, zw, zh, ZEGAR_M, "zegar")]
    for kx in (zh * 0.33, zh * 0.62):         # dwukropek
        cv.create_oval(x + zw + 7 * m, y + kx, x + zw + 15 * m, y + kx + 8 * m, fill="#e8e8e0", outline="")
    t = datetime.now()
    kl[0].ustaw(f"{t.hour:02d}")
    kl[1].ustaw(f"{t.minute:02d}")
    for k in kl:
        k.idx, k._stan = k.cel, None
        k.narysuj()
    return kl


class Pierscien:
    """Moduł słownikowy (pociąg, „przez”): wartości ułożone alfabetycznie w kółko."""

    def __init__(self):
        self.lista = [""]

    def dodaj(self, wartosci):
        nowe = [v for v in wartosci if v and v not in self.lista]
        if nowe:
            reszta = sorted(set(self.lista[1:] + nowe), key=lambda s: s.lower())
            self.lista[:] = [""] + reszta
        return bool(nowe)


class TablicaKlapkowa:
    """Układ w umownych pikselach (klapka znaku 38×61, rząd co 71). Szerokość zależy od liczby znaków
    „do stacji”, wysokość od liczby wierszy; całość skalowana do okna z zachowaniem proporcji."""
    KLAPKA_W, KLAPKA_GAP, WYS_W, WYS_K = 38, 3, 71, 61
    Y0 = 205                                  # wysokość nagłówka (tytuł, zegar, podpisy kolumn)

    def uklad(self, n_cel):
        kw, kg = self.KLAPKA_W, self.KLAPKA_GAP
        k = {"godz": (52, 38, 4), "pociag": (250, 225, 0), "przez": (490, 270, 0), "cel": (778, kw, kg)}
        kon_cel = 778 + n_cel * (kw + kg) - kg
        k["peron"] = (kon_cel + 17, kw, kg)
        k["opozn"] = (kon_cel + 17 + 2 * (kw + kg) - kg + 29, kw, kg)
        szer = k["opozn"][0] + 3 * (kw + kg) - kg + 82
        return k, szer

    def wys(self, n):
        return self.Y0 + n * self.WYS_W + 30

    ETYK_PERON = "PERON"

    def wiersze_reczne(self):
        return int(self.u["wiersze"])

    def dopasuj(self, w, h):
        """Autodopasowanie: liczba wierszy i długość „do stacji” tak, żeby tablica wypełniła okno."""
        n_cel = 20
        _, W = self.uklad(n_cel)
        s = w / W
        n = int((h / s - self.wys(0)) // self.WYS_W)
        if n < 3:                             # okno niskie i szerokie – dokładamy znaków stacji
            n = 3
            s = h / self.wys(n)
            _, W0 = self.uklad(0)
            n_cel = int((w / s - W0 + self.KLAPKA_GAP) // (self.KLAPKA_W + self.KLAPKA_GAP))
        return max(1, min(40, n)), max(12, min(40, n_cel))

    def __init__(self, okno, cv, typ, u):
        self.okno, self.cv, self.typ, self.u = okno, cv, typ, u
        self.N = NAGLOWKI[typ]
        self.dane = {"wiersze": []}
        self.tabl = {}
        self.logo = {}
        self.p_pociag, self.p_przez = Pierscien(), Pierscien()
        self.wiersze = []
        self.kolejka = []
        self.aktywne = []
        self.zegar = []
        self.t_kl = None

    # --- budowa
    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        if self.u.get("auto", 1):
            n, self.ZNAKOW_CEL = self.dopasuj(w, h)
        else:
            n, self.ZNAKOW_CEL = self.wiersze_reczne(), int(self.u.get("cel", 20))
        self.KOL, W_K = self.uklad(self.ZNAKOW_CEL)
        H_K = self.wys(n)
        s = self.s = min(w / W_K, h / H_K)
        self.ox, self.oy = (w - W_K * s) / 2, (h - H_K * s) / 2
        X = lambda v: self.ox + v * s
        Y = lambda v: self.oy + v * s
        ff = rodzina_tk(cv, "Arial", "Liberation Sans", "Helvetica", "DejaVu Sans")
        fblack = rodzina_tk(cv, "Arial Black", "Arial", "Liberation Sans", "DejaVu Sans")
        cv.create_rectangle(X(30), Y(30), X(W_K - 30), Y(H_K - 20), fill="#161616", outline="#2a2a2a",
                            width=max(1, 4 * s))
        # tytuł z rozstrzelonymi literami
        tytul = self.N["pl"].upper()
        f_t = (fblack, -int(92 * s), "bold")
        fm = tkfont.Font(font=f_t)
        sz = [fm.measure(c) for c in tytul]
        roz = 10 * s
        x = X(W_K / 2) - (sum(sz) + roz * (len(tytul) - 1)) / 2
        for c, d in zip(tytul, sz):
            cv.create_text(x, Y(125), text=c, anchor="sw", fill=self.N["kolor"], font=f_t)
            x += d + roz
        self.wys_w, self.wys_k = self.WYS_W, self.WYS_K
        K = self.KOL
        sr = lambda k, ile: K[k][0] + (ile * (K[k][1] + K[k][2]) - K[k][2]) / 2
        f_n = (ff, -int(28 * s), "bold")
        yN = self.Y0 - 22
        nag = [("GODZ.", K["godz"][0] + 2 * (K["godz"][1] + K["godz"][2]) + 6, yN),
               ("POCIĄG", K["pociag"][0] + K["pociag"][1] / 2, yN), ("PRZEZ", K["przez"][0] + K["przez"][1] / 2, yN),
               (self.N["celPl"].upper(), sr("cel", self.ZNAKOW_CEL), yN), (self.ETYK_PERON, sr("peron", 2), yN),
               ("OPÓŹN.", sr("opozn", 3), yN - 16)]
        for t, x, y in nag:
            cv.create_text(X(x), Y(y), text=t, anchor="s", fill=self.N["kolor"], font=f_n)
        cv.create_text(X(sr("opozn", 3)), Y(yN + 4), text="[MIN]", anchor="s", fill=self.N["kolor"],
                       font=(ff, -int(20 * s), "bold"))
        for i in range(n + 1):
            yy = self.Y0 + i * self.wys_w - (self.wys_w - self.wys_k) / 2 - 2
            cv.create_rectangle(X(40), Y(yy), X(W_K - 40), Y(yy + 3), fill="#0c0c0c", outline="")
        self.logo = tablice.logotypy()        # pliki czytane przy każdej przebudowie okna
        self.ob = Obrazy(self.tabl)
        self.wiersze = [self._wiersz(i) for i in range(n)]
        self.kolejka = []
        self.aktywne = []
        self.t_kl = None
        # zegar klapkowy w stylu Pragotronu (lewy górny róg): klapka godzin 00–23 i minut 00–59
        self.zegar = []
        if self.u.get("zegar", 1):
            zx, zy, zw, zh = 64, 48, 100, 88
            self.zegar = zegar_pragotron(cv, self.ob, X(zx), Y(zy), zw * s, zh * s, s)
        self._zegar_cel()
        for k in self.zegar:
            k.idx = k.cel
            k._stan = None
            k.narysuj()
        if self.dane.get("wiersze"):
            self._nowe(self.dane, od_razu=True)
        cv.delete("demo")
        if self.dane.get("demo"):
            cv.create_text(X(W_K - 40), Y(H_K - 4), anchor="se", fill="#666",
                           text="dane przykładowe – wczytaj tablicę w oknie „Na żywo”",
                           font=(ff, -max(8, int(16 * s))), tags="demo")

    def _wiersz(self, i):
        s, ox, oy = self.s, self.ox, self.oy
        y = oy + (self.Y0 + i * self.wys_w) * s
        h = self.wys_k * s
        K, cv, ob = self.KOL, self.cv, self.ob

        def rzad(k, ile, alf, rodzaj, przes=lambda j: 0):
            x0, w, gap = K[k]
            return [Klapka(cv, ob, ox + (x0 + j * (w + gap) + przes(j)) * s, y, w * s, h, alf, rodzaj)
                    for j in range(ile)]

        wr = {"y": y}
        wr["godz"] = rzad("godz", 4, ALF_CYFRY, "znak", lambda j: 14 if j > 1 else 0)
        wr["pociag"] = rzad("pociag", 1, self.p_pociag.lista, "pociag")
        wr["przez"] = rzad("przez", 1, self.p_przez.lista, "przez")
        wr["cel"] = rzad("cel", self.ZNAKOW_CEL, ALF_ZNAKI, "znak")
        wr["peron"] = rzad("peron", 2, ALF_PERON, "znak")
        wr["opozn"] = rzad("opozn", 3, ALF_CYFRY, "op")
        wr["klapki"] = wr["godz"] + wr["pociag"] + wr["przez"] + wr["cel"] + wr["peron"] + wr["opozn"]
        kr = 7
        xk = ox + (K["godz"][0] + 2 * (K["godz"][1] + K["godz"][2]) + 7 - kr / 2) * s
        yk = y + self.wys_k * 0.68 * s
        cv.create_rectangle(xk, yk, xk + kr * s, yk + kr * s, fill="#f2e9c4", outline="")
        return wr

    # --- dane
    def _klucz_tabl(self, r):
        t = tabliczka(r, self.logo)
        k = t[0] + "|" + t[1] + "|" + (t[5] or "")
        self.tabl[k] = t
        return k

    def _przez(self, r):
        """Jedna stacja: najważniejsza (wg „stacji ważnych” z ustawień), a bez ważnych – środkowa trasy.
        Długa nazwa zawija się na drugą linijkę klapki."""
        if r.get("odwolany"):
            return "ODWOŁANY"
        return przez_jedna(r, self.okno).upper()

    def _ustaw_wiersz(self, wr, r):
        godz = (r.get("godz") or "").replace(":", "") if r else ""
        for j, k in enumerate(wr["godz"]):
            k.ustaw(godz[j] if j < len(godz) else " ")
        wr["pociag"][0].ustaw(self._klucz_tabl(r) if r else "")
        wr["przez"][0].ustaw(self._przez(r) if r else "")
        cel = skroc((r.get("cel") or "").upper(), self.ZNAKOW_CEL) if r else ""
        cel = cel.ljust(self.ZNAKOW_CEL)
        for j, k in enumerate(wr["cel"]):
            k.ustaw(cel[j])
        per = "".join(str(r.get("peron") or "").split()) if r else ""
        per = per[:2].rjust(2)
        for j, k in enumerate(wr["peron"]):
            k.ustaw(per[j])
        op = str(min(999, r["opozn"])) if r and not r.get("odwolany") and r.get("opozn", 0) > 0 else ""
        op = op.rjust(3)
        for j, k in enumerate(wr["opozn"]):
            k.ustaw(op[j])

    def _nowe(self, dane, od_razu=False):
        w = dane.get("wiersze") or []
        # pierścienie słów mogą się przestawić (sortowanie) – zapamiętujemy wartości, nie numery
        slowne = [k for wr in self.wiersze for k in wr["pociag"] + wr["przez"]]
        pam = [(k.alfabet[k.idx], k.alfabet[k.cel], k.alfabet[k.od]) for k in slowne]
        self.p_pociag.dodaj([self._klucz_tabl(r) for r in w if r])
        self.p_przez.dodaj([self._przez(r) for r in w if r])
        for k, (a, c, o) in zip(slowne, pam):
            k.idx, k.cel, k.od = (max(0, k.alfabet.index(v)) if v in k.alfabet else 0 for v in (a, c, o))
            k._stan = None
        for i, wr in enumerate(self.wiersze):
            cele = [k.cel for k in wr["klapki"]]
            self._ustaw_wiersz(wr, w[i] if i < len(w) else None)
            if od_razu:
                for k in wr["klapki"]:
                    k.idx, k.faza, k._stan = k.cel, 0, None
                    k.narysuj()
            elif any(k.cel != c or not k.gotowa() for k, c in zip(wr["klapki"], cele)) and \
                    wr not in self.kolejka and wr not in self.aktywne:
                self.kolejka.append(wr)
        self.kolejka.sort(key=lambda x: x["y"])

    def ustaw_dane(self, d):
        bylo_demo = self.dane.get("demo")
        self.dane = d
        if self.wiersze:
            self._nowe(d)
            if d.get("demo") != bylo_demo:
                self.cv.delete("demo")

    # --- animacja
    WIERSZY_NARAZ = 4

    def _uzupelnij(self):
        self.aktywne = [wr for wr in self.aktywne if not all(k.gotowa() for k in wr["klapki"])]
        while len(self.aktywne) < self.WIERSZY_NARAZ and self.kolejka:
            wr = self.kolejka.pop(0)
            if wr not in self.aktywne and not all(k.gotowa() for k in wr["klapki"]):
                self.aktywne.append(wr)

    def _zegar_cel(self):
        if self.zegar:
            t = datetime.now()
            self.zegar[0].ustaw(f"{t.hour:02d}")
            self.zegar[1].ustaw(f"{t.minute:02d}")

    def tik(self):
        t = time.monotonic()
        zn = max(1, int(self.u["szybkosc"]))
        fr = 1 / (zn * 4)                        # 4 klatki na jedno przewrócenie
        if self.t_kl is None or t - self.t_kl > 0.25:
            self.t_kl, n = t, 1                  # po przerwie (np. przebudowa) – bez nadrabiania
        else:
            n = min(4, int((t - self.t_kl) / fr))
            self.t_kl += n * fr
        self._zegar_cel()
        brudne = set()
        for _ in range(n):
            self._uzupelnij()
            start = 0
            for wr in self.aktywne:
                for k in wr["klapki"]:
                    if k.klatka():
                        start += 1
                    brudne.add(k)            # narysuj() nic nie robi, gdy obraz się nie zmienił
            for k in self.zegar:
                if not k.gotowa():
                    if k.klatka():
                        start += 1
                    brudne.add(k)
            if start:
                dz = self.okno.daj_dzwiek() if self.u.get("dzwiek", 1) else None
                if dz:
                    dz.glosnosc = self.u.get("glosnosc", 60) / 100
                    dz.klik(start)
        for k in brudne:
            k.narysuj()
        if self.aktywne or self.kolejka or not all(k.gotowa() for k in self.zegar):
            return max(5, int((self.t_kl + fr - time.monotonic()) * 1000))
        self.t_kl = None
        return 100


# ======================================================================== okno

STYLE = [("klapki", "Klapkowa"), ("led", "LED"), ("lcd", "LCD"), ("tft", "TFT"), ("flipdot", "FlipDot"),
         ("lcd1w", "LCD 1W"), ("ledmatrix", "Led-Matrix")]
# style dostępne dla rodzaju tablicy (FlipDot – tylko duże tablice, LCD 1W i Led-Matrix – tylko peronowe)
STYLE_TYPU = {"peron": ["klapki", "led", "lcd", "lcd1w", "ledmatrix", "tft"],
              "inne": ["klapki", "led", "lcd", "flipdot"]}
ZAMIENNIKI = {"flipdot": "klapki", "lcd1w": "lcd", "ledmatrix": "led", "tft": "led"}
# tablice peronowe z zegarem: klucz ustawienia strony zegara (lewy / prawy / brak) i wartość domyślna
ZEGAR_STYLU = {"tft": ("tft_zegar", "prawy"), "klapki": ("klapki_zegar", "lewy"), "lcd1w": ("lcd1w_zegar", "lewy"),
               "lcd": ("lcd_zegar", "brak")}
# forma pola „przez” (tablice peronowe): klucz ustawienia, domyślna, wartości (zapis, napis w oknie)
PRZEZ_STYLU = {"ledmatrix": ("ledmatrix_przez", "oryginalna",
                             (("oryginalna", "Oryginalna"), ("rozszerzona", "Rozszerzona")))}
TYPY = [("odjazdy", "Odjazdy"), ("przyjazdy", "Przyjazdy"), ("dzielona", "Odj.+Przyj."), ("peron", "Peronowa")]


def style_typu(typ):
    return STYLE_TYPU["peron" if typ == "peron" else "inne"]


def styl_dla(typ, styl):
    """Styl dopasowany do rodzaju tablicy (np. FlipDot przy peronowej → klapkowa)."""
    dost = style_typu(typ)
    if styl in dost:
        return styl
    z = ZAMIENNIKI.get(styl)
    return z if z in dost else dost[0]


def _flipdot(*a):
    import flipdot
    return flipdot.TablicaFlipDot(*a)


KLASY = {"klapki": TablicaKlapkowa, "led": TablicaLED, "lcd": TablicaLCD, "tft": TablicaLED, "flipdot": _flipdot}


def wczytaj_ustawienia():
    u = json.loads(json.dumps(DOMYSLNE))
    try:
        with open(os.path.join(E.DANE, PLIK_USTAWIEN), encoding="utf-8") as f:
            z = json.load(f)
        for k, v in z.items():
            if isinstance(v, dict) and isinstance(u.get(k), dict):
                u[k].update(v)
            elif k in u:
                u[k] = v
    except (OSError, ValueError):
        pass
    return u


class OknoTablicy(tk.Toplevel):
    """Okno z tablicą. Można otworzyć kilka (np. odjazdy i przyjazdy na dwóch monitorach)."""

    def __init__(self, app, typ=None, styl=None, zrodlo="lokalne"):
        super().__init__(app)
        self.app = app
        self.zrodlo = zrodlo                    # „lokalne” (własny rozkład) albo „live” (API, okno Na żywo)
        self.u = wczytaj_ustawienia()
        if typ:
            self.u["typ"] = typ
        if styl:
            self.u["styl"] = styl
        self.u["styl"] = styl_dla(self.u["typ"], self.u["styl"])
        self.geometry("1280x720")
        self.configure(bg="#000000")
        self.minsize(480, 300)
        self.pasek = tk.Frame(self, bg="#222")
        self.pasek.pack(fill="x")
        self.v_typ = tk.StringVar(value=self.u["typ"])
        self.v_styl = tk.StringVar(value=self.u["styl"])
        opcje = dict(bg="#222", fg="white", selectcolor="#444", activebackground="#333", activeforeground="white")
        for wart, txt in TYPY:
            tk.Radiobutton(self.pasek, text=txt, value=wart, variable=self.v_typ, command=self.zmiana,
                           **opcje).pack(side="left")
        # opcje zależne od rodzaju: układ podziału albo wybór peronu i toru
        self.ramka_typu = tk.Frame(self.pasek, bg="#222")
        self.ramka_typu.pack(side="left")
        self.v_uklad = tk.StringVar(value=self.u.get("uklad", "poziomo"))
        self.v_peron = tk.StringVar(value=self.u.get("peron", ""))
        self.v_tor = tk.StringVar(value=self.u.get("tor", "wszystkie"))
        tk.Label(self.pasek, text=" │ ", bg="#222", fg="#666").pack(side="left")
        self.ramka_styl = tk.Frame(self.pasek, bg="#222")
        self.ramka_styl.pack(side="left")
        self._opcje_radio = opcje
        tk.Label(self.pasek, text=" │ ", bg="#222", fg="#666").pack(side="left")
        self.ramka_pol = tk.Frame(self.pasek, bg="#222")
        self.ramka_pol.pack(side="left")
        tk.Button(self.pasek, text="Pełny ekran (F11)", command=self.pelny_ekran).pack(side="right", padx=4, pady=2)
        self.kontener = tk.Frame(self, bg="#000000")
        self.kontener.pack(fill="both", expand=True)
        self.plotna = []
        self.bind("<F11>", lambda e: self.pelny_ekran())
        self.bind("<Escape>", lambda e: self.pelny_ekran(False))
        self.kontener.bind("<Configure>", lambda e: self._pozniej_przebuduj())
        self.protocol("WM_DELETE_WINDOW", self.zamknij)
        self._fs, self._fs_tryb, self._geom = False, None, None
        self.tablica = None
        self.panele = []                # [{"cv", "tablica", "zrodlo", "dane_s", "t"}]
        self.dzwiek = None              # tworzony przy pierwszym przewróceniu klapek
        self._po = None
        self._petla = None
        self.pola()
        self.pola_typu()
        self.after(50, self.przebuduj)

    def tytul(self):
        st = dict(STYLE)[self.u["styl"]]
        typ = self.u["typ"]
        opis = {"dzielona": "odjazdy + przyjazdy",
                "peron": f"peron {self.u.get('peron', '')}, tor {self.u.get('tor', '')}"}.get(typ, typ)
        self.title(f"Tablica – {opis} ({st})")

    def style_paska(self):
        for w in self.ramka_styl.winfo_children():
            w.destroy()
        for wart in style_typu(self.u["typ"]):
            tk.Radiobutton(self.ramka_styl, text=dict(STYLE)[wart], value=wart, variable=self.v_styl,
                           command=self.zmiana, **self._opcje_radio).pack(side="left")

    def pola_typu(self):
        for w in self.ramka_typu.winfo_children():
            w.destroy()
        self.style_paska()
        typ = self.u["typ"]
        if typ == "dzielona":
            tk.Label(self.ramka_typu, text="  układ:", bg="#222", fg="white").pack(side="left")
            cb = ttk.Combobox(self.ramka_typu, textvariable=self.v_uklad, values=("poziomo", "pionowo"),
                              width=8, state="readonly")
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda e: self.zmiana())
        elif typ == "peron":
            tk.Label(self.ramka_typu, text="  peron:", bg="#222", fg="white").pack(side="left")
            self.cb_peron = ttk.Combobox(self.ramka_typu, textvariable=self.v_peron, width=5, state="readonly")
            self.cb_peron.pack(side="left")
            self.cb_peron.bind("<<ComboboxSelected>>", lambda e: (self.v_tor.set(""), self.zmiana()))
            tk.Label(self.ramka_typu, text=" tor:", bg="#222", fg="white").pack(side="left")
            self.cb_tor = ttk.Combobox(self.ramka_typu, textvariable=self.v_tor, width=5, state="readonly")
            self.cb_tor.pack(side="left")
            self.cb_tor.bind("<<ComboboxSelected>>", lambda e: self.zmiana())
            tk.Label(self.ramka_typu, text=" pokaż:", bg="#222", fg="white").pack(side="left")
            self.v_ptryb = tk.StringVar(value={"lista": "kilka najbliższych"}.get(self.u.get("peron_tryb"),
                                                                                   "pociąg przy peronie"))
            cb = ttk.Combobox(self.ramka_typu, textvariable=self.v_ptryb, width=18, state="readonly",
                              values=("pociąg przy peronie", "kilka najbliższych"))
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda e: self.zmiana())
            if self.u["styl"] in ZEGAR_STYLU:
                klucz, dom = ZEGAR_STYLU[self.u["styl"]]
                tk.Label(self.ramka_typu, text=" zegar:", bg="#222", fg="white").pack(side="left")
                self.v_zegar = tk.StringVar(value=self.u.get(klucz, dom))
                self._klucz_zegara = klucz
                cb = ttk.Combobox(self.ramka_typu, textvariable=self.v_zegar, width=6, state="readonly",
                                  values=("prawy", "lewy", "brak"))
                cb.pack(side="left")
                cb.bind("<<ComboboxSelected>>", lambda e: self.zmiana())
            if self.u["styl"] in PRZEZ_STYLU:
                klucz, dom, wart = PRZEZ_STYLU[self.u["styl"]]
                tk.Label(self.ramka_typu, text=" przez:", bg="#222", fg="white").pack(side="left")
                self.v_przez = tk.StringVar(value=dict(wart).get(self.u.get(klucz, dom), dict(wart)[dom]))
                cb = ttk.Combobox(self.ramka_typu, textvariable=self.v_przez, width=11, state="readonly",
                                  values=[n for _, n in wart])
                cb.pack(side="left")
                cb.bind("<<ComboboxSelected>>", lambda e: self.zmiana())
            self.uzupelnij_perony()

    def uzupelnij_perony(self, d=None):
        """Lista peronów i torów z danych (perony znane z rozkładu stacji)."""
        if self.u["typ"] != "peron" or not hasattr(self, "cb_peron") or not self.cb_peron.winfo_exists():
            return
        try:
            d = d or self.app.dane_peronow(self.zrodlo)
        except Exception:
            return
        perony = [p["peron"] for p in d.get("perony", [])]
        self.cb_peron["values"] = perony
        if perony and self.v_peron.get() not in perony:
            self.v_peron.set(perony[0])
            self.u["peron"] = perony[0]
            self._pozniej_przebuduj()
        tory = next((p["tory"] for p in d.get("perony", []) if p["peron"] == self.v_peron.get()), [])
        self.cb_tor["values"] = list(tory)
        if tory and self.v_tor.get() not in tory:
            self.v_tor.set(tory[0])
            self.u["tor"] = tory[0]
            self._pozniej_przebuduj()

    def pola(self):
        for w in self.ramka_pol.winfo_children():
            w.destroy()
        st = self.u["styl"]
        self.v_pola = {}
        self.u.setdefault(st, dict(DOMYSLNE.get(st, {})))
        pola = POLA.get(st, [])
        if self.u["typ"] == "peron":          # wyświetlacz krawędziowy: bez wierszy i modułów tablicy głównej
            pola = [p for p in pola if p[0] not in ("wiersze", "na_modul", "panele", "cel")]
            if st == "lcd":
                pola = [("panele_peron", "moduły", 3, 8, 1)] + pola
            if st == "klapki":
                pola = [("cel_peron", "klapki kierunku (0 = auto)", 0, 40, 1)] + pola
        for k, opis, mn, mx, kr in pola:
            tk.Label(self.ramka_pol, text=f" {opis}:", bg="#222", fg="white").pack(side="left")
            v = tk.IntVar(value=int(self.u[st].get(k, DOMYSLNE[st].get(k, mn))))
            sb = tk.Spinbox(self.ramka_pol, from_=mn, to=mx, increment=kr, textvariable=v, width=4,
                            command=self.zmiana)
            sb.bind("<Return>", lambda e: self.zmiana())
            sb.bind("<FocusOut>", lambda e: self.zmiana())
            sb.pack(side="left")
            self.v_pola[k] = (v, mn, mx)
        self.v_auto = None
        self.v_zegar_kl = None
        if st == "klapki" and self.u["typ"] == "peron":
            self.v_dzwiek = tk.IntVar(value=int(self.u["klapki"].get("dzwiek", 1)))
            tk.Checkbutton(self.ramka_pol, text="dźwięk", variable=self.v_dzwiek, command=self.zmiana,
                           bg="#222", fg="white", selectcolor="#444", activebackground="#333",
                           activeforeground="white").pack(side="left", padx=(8, 0))
        elif st == "klapki":
            self.v_auto = tk.IntVar(value=int(self.u["klapki"].get("auto", 1)))
            tk.Checkbutton(self.ramka_pol, text="autodopasowanie", variable=self.v_auto, command=self.zmiana,
                           bg="#222", fg="white", selectcolor="#444", activebackground="#333",
                           activeforeground="white").pack(side="left", padx=(8, 0))
            self.v_dzwiek = tk.IntVar(value=int(self.u["klapki"].get("dzwiek", 1)))
            tk.Checkbutton(self.ramka_pol, text="dźwięk", variable=self.v_dzwiek, command=self.zmiana,
                           bg="#222", fg="white", selectcolor="#444", activebackground="#333",
                           activeforeground="white").pack(side="left", padx=(8, 0))
            self.v_zegar_kl = tk.IntVar(value=int(self.u["klapki"].get("zegar", 1)))
            tk.Checkbutton(self.ramka_pol, text="zegar", variable=self.v_zegar_kl, command=self.zmiana,
                           bg="#222", fg="white", selectcolor="#444", activebackground="#333",
                           activeforeground="white").pack(side="left", padx=(8, 0))
        elif st == "flipdot":
            self.v_dzwiek = tk.IntVar(value=int(self.u["flipdot"].get("dzwiek", 1)))
            tk.Checkbutton(self.ramka_pol, text="dźwięk", variable=self.v_dzwiek, command=self.zmiana,
                           bg="#222", fg="white", selectcolor="#444", activebackground="#333",
                           activeforeground="white").pack(side="left", padx=(8, 0))

    def zmiana(self):
        st_stary = self.u["styl"]
        if st_stary == self.v_styl.get():
            for k, (v, mn, mx) in self.v_pola.items():
                try:
                    self.u[st_stary][k] = max(mn, min(mx, int(v.get())))
                except (tk.TclError, ValueError):
                    pass
            if st_stary == "flipdot" and hasattr(self, "v_dzwiek"):
                try:
                    self.u["flipdot"]["dzwiek"] = int(self.v_dzwiek.get())
                except tk.TclError:
                    pass
            if st_stary == "klapki" and hasattr(self, "v_dzwiek"):
                try:
                    self.u["klapki"]["dzwiek"] = int(self.v_dzwiek.get())
                    if getattr(self, "v_zegar_kl", None) is not None and self.u["typ"] != "peron":
                        self.u["klapki"]["zegar"] = int(self.v_zegar_kl.get())
                except tk.TclError:
                    pass
            if st_stary == "klapki" and self.v_auto is not None:
                auto_byl = self.u["klapki"].get("auto", 1)
                self.u["klapki"]["auto"] = int(self.v_auto.get())
                if auto_byl and self.u["klapki"]["auto"] and getattr(self, "_auto_wart", None) and \
                        self.u["typ"] != "peron":
                    # ręczna zmiana wierszy / znaków przy włączonym auto – wyłącza autodopasowanie
                    if (self.u["klapki"]["wiersze"], self.u["klapki"]["cel"]) != self._auto_wart:
                        self.u["klapki"]["auto"] = 0
                        self.v_auto.set(0)
        typ_stary = self.u["typ"]
        self.u["typ"] = self.v_typ.get()
        self.u["styl"] = styl_dla(self.u["typ"], self.v_styl.get())
        self.v_styl.set(self.u["styl"])
        self.u["uklad"], self.u["peron"], self.u["tor"] = self.v_uklad.get(), self.v_peron.get(), self.v_tor.get()
        if hasattr(self, "v_ptryb"):
            self.u["peron_tryb"] = "lista" if self.v_ptryb.get() == "kilka najbliższych" else "najblizszy"
        if hasattr(self, "v_zegar") and st_stary in ZEGAR_STYLU and self.u["typ"] == "peron":
            self.u[getattr(self, "_klucz_zegara", "tft_zegar")] = self.v_zegar.get()
        if hasattr(self, "v_przez") and st_stary in PRZEZ_STYLU and self.u["typ"] == "peron":
            klucz, _, wart = PRZEZ_STYLU[st_stary]
            self.u[klucz] = {n: k for k, n in wart}.get(self.v_przez.get(), self.u.get(klucz))
        if self.u["styl"] != st_stary or self.u["typ"] != typ_stary:
            self.pola()
            self.pola_typu()
        try:
            E.zapisz_json(PLIK_USTAWIEN, self.u)
        except OSError:
            pass
        self.przebuduj()

    def _monitor(self):
        """Prostokąt monitora, na którym jest okno (Windows: MonitorFromWindow), albo None."""
        if os.name != "nt":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(self.winfo_id()) or self.winfo_id()
            hmon = u32.MonitorFromWindow(hwnd, 2)          # MONITOR_DEFAULTTONEAREST
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if not u32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                return None
            r = mi.rcMonitor
            return r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            return None

    def pelny_ekran(self, wl=None):
        """Pełny ekran na tym monitorze, na którym jest okno (Tk „-fullscreen” na Windows potrafi
        przeskoczyć na monitor główny – dlatego okno bez ramki rozciągnięte na prostokąt monitora)."""
        fs = (not self._fs) if wl is None else wl
        if fs == self._fs:
            return
        if fs:
            mon = self._monitor()
            self._geom = self.geometry()
            self.pasek.pack_forget()
            if mon:
                x, y, w, h = mon
                self._fs_tryb = "ramka"
                self.overrideredirect(True)
                self.geometry(f"{w}x{h}+{x}+{y}")
                self.lift()
                self.after(50, self.focus_force)
            else:
                self._fs_tryb = "tk"
                self.attributes("-fullscreen", True)
        else:
            if self._fs_tryb == "ramka":
                self.overrideredirect(False)
                if self._geom:
                    self.geometry(self._geom)
            else:
                self.attributes("-fullscreen", False)
            if not self.pasek.winfo_ismapped():
                self.pasek.pack(fill="x", before=self.kontener)
            self.after(50, self.focus_force)
        self._fs = fs

    def _pozniej_przebuduj(self):
        if self._po:
            self.after_cancel(self._po)
        self._po = self.after(250, self.przebuduj)

    def _plotna(self, ile, uklad):
        """Jedno albo dwa płótna w kontenerze (tryb dzielony: obok siebie albo jedno pod drugim)."""
        if len(self.plotna) == ile and getattr(self, "_uklad_plocien", None) == uklad:
            return self.plotna
        for cv in self.plotna:
            cv.destroy()
        self.plotna = []
        for i in range(ile):
            cv = tk.Canvas(self.kontener, highlightthickness=0, bg="#000000")
            if ile == 1:
                cv.place(relx=0, rely=0, relwidth=1, relheight=1)
            elif uklad == "pionowo":
                cv.place(relx=0, rely=i / 2, relwidth=1, relheight=0.5)
            else:
                cv.place(relx=i / 2, rely=0, relwidth=0.5, relheight=1)
            cv.bind("<Double-Button-1>", lambda e: self.pelny_ekran())
            self.plotna.append(cv)
        self._uklad_plocien = uklad
        self.update_idletasks()
        return self.plotna

    def przebuduj(self):
        self._po = None
        W, H = self.kontener.winfo_width(), self.kontener.winfo_height()
        if W < 50 or H < 50:
            return
        self.tytul()
        st, typ = self.u["styl"], self.u["typ"]
        zrodla = ["odjazdy", "przyjazdy"] if typ == "dzielona" else [typ]
        plotna = self._plotna(len(zrodla), self.u.get("uklad", "poziomo"))
        self.panele = []
        for cv, zr in zip(plotna, zrodla):
            w, h = cv.winfo_width(), cv.winfo_height()
            if w < 20 or h < 20:
                w, h = (W // 2, H) if len(zrodla) == 2 and self.u.get("uklad") != "pionowo" else \
                    ((W, H // 2) if len(zrodla) == 2 else (W, H))
            if zr == "peron":
                import peronowe
                tab = peronowe.KLASY[st](self, cv, self.u.setdefault(st, {}), self.u.get("peron", ""),
                                         self.u.get("tor", ""), self.u.get("peron_tryb", "najblizszy"))
            else:
                tab = KLASY[st](self, cv, zr, self.u.setdefault(st if st != "tft" else "led", dict(DOMYSLNE.get(st, {}))))
            panel = {"cv": cv, "tablica": tab, "zrodlo": zr, "dane_s": None, "t": 0}
            tab.dane = self.pobierz(panel) or {"wiersze": [], "perony": [], "pociagi": []}
            tab.zbuduj(w, h)
            self.panele.append(panel)
        self.tablica = self.panele[0]["tablica"] if self.panele else None
        self._auto_wart = None
        if st == "klapki" and typ != "peron" and self.u["klapki"].get("auto", 1) and self.tablica:
            # pokaż w pasku, ile wyszło z autodopasowania
            self._auto_wart = (len(self.tablica.wiersze), self.tablica.ZNAKOW_CEL)
            for k, wart in zip(("wiersze", "cel"), self._auto_wart):
                if k in self.v_pola:
                    self.v_pola[k][0].set(wart)
                    self.u["klapki"][k] = wart
        if self._petla is None:
            self.petla()

    def pobierz(self, panel):
        try:
            if panel["zrodlo"] == "peron":
                d = self.app.dane_peronow(self.zrodlo)
                self.uzupelnij_perony(d)
                klucz = json.dumps(d, sort_keys=True, default=str)
            else:
                d = self.app.dane_tablicy(panel["zrodlo"], self.zrodlo)
                klucz = json.dumps(d.get("wiersze"), sort_keys=True, default=str) + str(d.get("demo"))
        except Exception as e:            # dane mają nie wywalać tablicy
            print("tablica:", e)
            return None
        panel["t"] = time.monotonic()
        panel["dane_s"] = klucz
        return d

    def petla(self):
        if not self.winfo_exists():
            return
        opozn = 100
        try:
            for panel in list(self.panele):
                if time.monotonic() - panel["t"] >= 5:
                    stare = panel["dane_s"]
                    d = self.pobierz(panel)
                    if d is not None and panel["dane_s"] != stare:
                        panel["tablica"].ustaw_dane(d)
            opozn = min([p["tablica"].tik() for p in self.panele] or [100])
        except tk.TclError:
            opozn = 250
        except Exception:                     # błąd w danych nie może zatrzymać tablicy na stałe
            import traceback
            traceback.print_exc()
            for panel in self.panele:
                panel["dane_s"] = None        # przy następnym obiegu dane wejdą jeszcze raz
            opozn = 500
        finally:
            if self.winfo_exists():
                self._petla = self.after(max(5, int(opozn)), self.petla)

    def daj_dzwiek(self):
        if self.dzwiek is None:
            try:
                self.dzwiek = DzwiekKlapek()
            except Exception as e:
                print("dźwięk klapek:", e)
                self.dzwiek = False
        return self.dzwiek or None

    def zamknij(self):
        if self._petla:
            self.after_cancel(self._petla)
        if self.dzwiek:
            self.dzwiek.zamknij()
        self.destroy()
