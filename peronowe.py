"""Tablice peronowe (wyświetlacze krawędziowe) – jeden wyświetlacz na jeden tor przy krawędzi peronu.

Wzory:
  • TFT – Ipi-6 § 10 ust. 14: Full HD 16:9, opcjonalny zegar analogowy po stronie krawędzi peronu,
    treść wg rysunku 5 (kat. A, B+, C – najbliższy pociąg) albo rysunku 6 (kat. B, B- – kilka najbliższych),
  • LED – Ipi-6 § 10 ust. 13: matryca 512×256 pikseli (pitch 2,5 mm), ta sama treść,
  • LCD – starsze monochromatyczne wyświetlacze z modułów 96×64 (dwa rzędy modułów),
  • klapkowa – wskaźnik peronowy Solari: stacja docelowa, kategoria, „przez”, godzina, zegar.

Pociąg jest pokazywany, gdy wjeżdża i dopóki stoi (dane: tablice.peronowe); tryb „kilka najbliższych”
pokazuje najbliższe odjazdy z toru (wyświetlacze kat. B i B-).
"""
import itertools
import math
import re
import os
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime

import numpy as np
from PIL import Image, ImageDraw, ImageTk

import live as L
import skroty
import tablice_okno as T

ITALIC = ("ariali.ttf", "Arial Italic.ttf", "LiberationSans-Italic.ttf", "DejaVuSans-Oblique.ttf")
GRANAT = (40, 69, 107)                       # tło jak na rysunkach 5 i 6 Ipi-6
PRZEWOZNICY_PELNE = {
    "IC": "PKP Intercity", "KW": "Koleje Wielkopolskie", "KS": "Koleje Śląskie", "KM": "Koleje Mazowieckie",
    "KD": "Koleje Dolnośląskie", "PR": "POLREGIO", "LKA": "Łódzka Kolej Aglomeracyjna",
    "ŁKA": "Łódzka Kolej Aglomeracyjna", "KML": "Koleje Małopolskie", "SKM": "Szybka Kolej Miejska",
    "SKMT": "PKP Szybka Kolej Miejska w Trójmieście", "WKD": "Warszawska Kolej Dojazdowa", "AR": "Arriva",
    "RJ": "RegioJet", "LEO": "Leo Express", "DB": "DB Regio", "ODEG": "ODEG",
}
KATEGORIE_SLOWNIE = {
    "TLK": "TLK", "IC": "INTERCITY", "EIC": "EXPRESS INTERCITY", "EIP": "EXPRESS INTERCITY PREMIUM",
    "EC": "EUROCITY", "EN": "EURONIGHT", "R": "OSOBOWY", "OS": "OSOBOWY", "OSP": "OSOBOWY",
    "RP": "PRZYSPIESZONY", "RE": "REGIOEKSPRES", "KS": "OSOBOWY", "SKM": "SKM", "D": "POSPIESZNY",
    "M": "POSPIESZNY",
}


def przewoznik_pelny(kod):
    return PRZEWOZNICY_PELNE.get((kod or "").upper(), kod or "")


def pociag_toru(dane, peron, tor):
    return next((r for r in dane.get("pociagi", [])
                 if r.get("peron") == peron and (not tor or r.get("tor") == tor)), None)


def nastepne_toru(dane, peron, tor):
    return list(dane.get("nastepne", {}).get(f"{peron}|{tor}", []))[:3]


def numer(r):
    return " ".join(x for x in (r.get("kat"), r.get("numer")) if x)


def szer_kzl(txt, n):
    """Szerokość tekstu czcionką KZŁ tak, jak go rysuje matryca LCD (znak po znaku + 1 px odstępu)."""
    f = T.kzl(n)
    txt = str(txt or "")
    return sum(f.getlength(c) for c in txt) + max(0, len(txt) - 1)


def podziel_przez(stacje, sz1, sz2, n=8):
    """Stacje pośrednie na dwie linijki matrycy LCD: do pierwszej tyle, ile się zmieści w sz1, reszta
    do drugiej. Gdy i tak trzeba przewijać – po połowie. Każdą linijkę przewija się osobno."""
    st_ = list(stacje or [])
    if not st_:
        return "", ""
    n1 = 0
    while n1 < len(st_) and szer_kzl(", ".join(st_[:n1 + 1]) + ("," if n1 + 1 < len(st_) else ""), n) <= sz1:
        n1 += 1
    if n1 == 0 or (len(st_) - n1 and szer_kzl(", ".join(st_[n1:]), n) > sz2):
        n1 = max(1, (len(st_) + 1) // 2)
    return ", ".join(st_[:n1]) + ("," if n1 < len(st_) else ""), ", ".join(st_[n1:])


class MiaraKZL:
    """Udaje czcionkę dla zawin(): szerokość jak na matrycy LCD (z odstępami między znakami)."""

    def __init__(self, n):
        self.n = n

    def getlength(self, txt):
        return szer_kzl(txt, self.n)


def zawin(txt, font, maks, linie=2):
    """Podział nazwy na najwyżej `linie` wierszy mieszczących się w szerokości `maks`."""
    slowa, wyn, akt = (txt or "").split(), [], ""
    for s in slowa:
        prob = (akt + " " + s).strip()
        if font.getlength(prob) <= maks or not akt:
            akt = prob
        else:
            wyn.append(akt)
            akt = s
    if akt:
        wyn.append(akt)
    if len(wyn) > linie:
        wyn = wyn[:linie - 1] + [" ".join(wyn[linie - 1:])]
    return wyn


WYGASZONE = (22, 23, 25)       # ekran bez podświetlenia (brak treści) – czarno-szary
# pociąg kończący bieg (LED, TFT): jasny ekran, ciemny napis
KONCOWA_TLO, KONCOWA_TXT = (222, 226, 230), (18, 28, 72)


class Bazowa:
    """Wspólne: dane, tryb (najbliższy / kilka najbliższych), pętla."""

    def __init__(self, okno, cv, u, peron, tor, tryb):
        self.okno, self.cv, self.u = okno, cv, u
        self.peron, self.tor, self.tryb = peron, tor, tryb
        self.dane = {"perony": [], "pociagi": [], "nastepne": {}}
        self.t0 = time.monotonic()

    def obudowa(self, w, h, tw, th, rama=0.04, pas=0.17, kolor="#1d1f24", obrys="#0d0e11", napisy="#ffffff",
                wnetrze=None):
        """Obudowa z pasem u góry: „peron 1 / platform    tor 11 / track” jak na wyświetlaczach PLK.
        tw×th – wymiary ekranu w umownych jednostkach. Zwraca (skala, x ekranu, y ekranu, wysokość pasa)."""
        r, p = th * rama, th * pas
        cw, ch = tw + 2 * r, th + 2 * r + p
        S = min(w * 0.98 / cw, h * 0.98 / ch)
        x0, y0 = (w - cw * S) / 2, (h - ch * S) / 2
        cv = self.cv
        cv.create_rectangle(x0, y0, x0 + cw * S, y0 + ch * S, fill=kolor, outline=obrys, width=max(2, int(r * S * 0.3)))
        if wnetrze:
            cv.create_rectangle(x0 + r * S * 0.5, y0 + r * S * 0.5, x0 + (cw - r * 0.5) * S, y0 + (ch - r * 0.5) * S,
                                fill=wnetrze, outline="")
        ff = T.rodzina_tk(cv, "Arial", "Liberation Sans", "DejaVu Sans")
        duzy, maly = -max(7, int(p * S * 0.46)), -max(6, int(p * S * 0.22))
        x = x0 + (r + tw * 0.03) * S
        yb = y0 + (r + p * 0.62) * S
        for txt, ang in ((f"peron {self.peron or '–'}", "platform"), (f"tor {self.tor or '–'}", "track")):
            cv.create_text(x, yb, text=txt, anchor="sw", fill=napisy, font=(ff, duzy))
            cv.create_text(x + 2, yb - 1, text=ang, anchor="nw", fill=napisy, font=(ff, maly, "italic"))
            x += max(tkfont.Font(font=(ff, duzy)).measure(txt), tkfont.Font(font=(ff, maly, "italic")).measure(ang)) \
                + tw * 0.07 * S
        return S, x0 + r * S, y0 + (r + p) * S, p * S

    def pociagi(self):
        if self.tryb == "lista":
            return nastepne_toru(self.dane, self.peron, self.tor)
        r = pociag_toru(self.dane, self.peron, self.tor)
        return [r] if r else []

    def ustaw_dane(self, d):
        self.dane = d
        self.odswiez()

    def odswiez(self):
        pass


# ======================================================================== TFT

class TablicaTFT(Bazowa):
    """Wyświetlacz krawędziowy TFT 16:9 (Ipi-6 rys. 5 i 6), opcjonalnie z zegarem analogowym."""

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        zeg = self.okno.u.get("tft_zegar", "prawy")
        A = 16 / 9 + (0.5 if zeg != "brak" else 0)
        S, ex, ey, _ = self.obudowa(w, h, A * 100, 100, rama=0.05, pas=0.16, kolor="#14233c", obrys="#0a1222")
        Hs = int(100 * S)
        Ws = int(Hs * 16 / 9)
        sx = int(ex + (Hs * 0.5 if zeg == "lewy" else 0))
        self.ekran = (sx, int(ey), Ws, Hs)
        self.zegar_xy = None
        if zeg != "brak":
            cx = (ex + Hs * 0.25) if zeg == "lewy" else (sx + Ws + Hs * 0.25)
            self.zegar_xy = (cx, ey + Hs * 0.32, Hs * 0.21)
        self.i_tlo = cv.create_image(sx, int(ey), anchor="nw")
        self.paski = []                          # przewijane pasy: [(item, maska, x, y, w, h, kolor)]
        self._sek = None
        self.odswiez()

    def _f(self, k, styl="b"):
        H = self.ekran[3]
        return T.czcionka(H * k, {"b": T.ARIAL_B, "r": T.ARIAL, "i": ITALIC}[styl])

    def odswiez(self):
        if not hasattr(self, "ekran"):
            return
        sx, sy, W, H = self.ekran
        pp = self.pociagi()
        koncowa = bool(pp) and self.tryb != "lista" and pp[0].get("koncowa")
        self.tlo_ekranu = (KONCOWA_TLO if koncowa else GRANAT) if pp else WYGASZONE   # bez treści – wygaszony
        im = Image.new("RGB", (W, H), self.tlo_ekranu)
        d = ImageDraw.Draw(im)
        for it in getattr(self, "paski", []):
            self.cv.delete(it[0])
        self.paski = []
        bialy = KONCOWA_TXT if koncowa else (255, 255, 255)

        def pasek(txt, x, y, w, h, font, kolor=None):
            kolor = kolor or bialy
            """Tekst: gdy się mieści – na tle, gdy nie – przewijany osobnym obrazkiem."""
            if not txt:
                return
            if font.getlength(txt) <= w:
                d.text((x, y), txt, font=font, fill=kolor)
                return
            jedn = txt + "      "
            tw = int(font.getlength(jedn)) + 1
            mask = Image.new("L", (tw, h), 0)
            ImageDraw.Draw(mask).text((0, 0), jedn, font=font, fill=255)
            it = self.cv.create_image(sx + x, sy + y, anchor="nw")
            self.paski.append([it, mask, x, y, int(w), h, kolor, None])

        if self.tryb == "lista":
            rh = H / 3
            for i, r in enumerate(pp[:3]):
                y = int(i * rh)
                if i:
                    d.rectangle((0, y, W, y + max(1, H // 360)), fill=(210, 220, 235))
                fd = self._f(0.115)
                d.text((W * 0.012, y + rh * 0.04), r.get("godz", ""), font=fd, fill=bialy)
                xd = W * 0.012 + fd.getlength("00:00") + W * 0.02
                fc = fd
                while fc.getlength(r.get("cel", "")) > W - xd - 10 and fc.size > 10:
                    fc = T.czcionka(fc.size - 2, T.ARIAL_B)
                d.text((xd, y + rh * 0.04), r.get("cel", ""), font=fc, fill=bialy)
                fi, fv = self._f(0.036, "i"), self._f(0.052, "r")
                d.text((W * 0.012, y + rh * 0.50), "Pociąg / Train:", font=fi, fill=bialy)
                d.text((xd, y + rh * 0.50), "Stacje pośrednie / Via stations:", font=fi, fill=bialy)
                d.text((W * 0.012, y + rh * 0.66), numer(r), font=fv, fill=bialy)
                if r.get("opozn"):
                    fo = self._f(0.05)
                    t = f"~{r['opozn']}'"
                    bw = fo.getlength(t) + 16
                    d.rectangle((W - bw - 10, y + rh * 0.08, W - 10, y + rh * 0.08 + fo.size * 1.3),
                                fill=(226, 30, 36))
                    d.text((W - bw - 2, y + rh * 0.08 + fo.size * 0.12), t, font=fo, fill=bialy)
                pasek(", ".join(r.get("przez") or []), int(xd), int(y + rh * 0.66), W - xd - 10,
                      int(fv.size * 1.3), fv)
        elif pp:
            r = pp[0]
            ft = self._f(0.19)
            d.text((W * 0.012, H * 0.01), r.get("godz", ""), font=ft, fill=bialy)
            fi, fv = self._f(0.045, "i"), self._f(0.07, "r")
            op = int(r.get("opozn") or 0)
            if op:
                xo = W * 0.012 + ft.getlength("00:00") + W * 0.03
                d.text((xo, H * 0.035), "Opóźniony / Delayed:", font=fi, fill=bialy)
                fo = self._f(0.085)
                t = f"~{op}'"
                d.rectangle((xo, H * 0.1, xo + fo.getlength(t) + 20, H * 0.1 + fo.size * 1.25), fill=(226, 30, 36))
                d.text((xo + 10, H * 0.1 + fo.size * 0.1), t, font=fo, fill=(255, 255, 255))
            xn = W * 0.64
            d.text((xn, H * 0.035), "Numer / Number:", font=fi, fill=bialy)
            d.text((xn, H * 0.095), numer(r), font=fv, fill=bialy)
            if r.get("nazwa"):
                d.text((xn, H * 0.185), r["nazwa"], font=self._f(0.045, "r"), fill=bialy)
            fc = self._f(0.17)
            linie = zawin(r.get("cel", ""), fc, W * 0.97)
            while any(fc.getlength(l) > W * 0.97 for l in linie) and fc.size > 20:
                fc = T.czcionka(fc.size - 4, T.ARIAL_B)
            for n, l in enumerate(linie):
                d.text((W * 0.012, H * (0.24 + n * 0.19)), l, font=fc, fill=bialy)
            # stacje pośrednie: najpierw zawijane na tyle linijek, ile zmieści się nad przewoźnikiem,
            # dopiero ostatnia linijka – przewijana, gdy reszta się nie mieści
            y_et = 0.24 + len(linie) * 0.19 + 0.01
            d.text((W * 0.012, H * y_et), "Stacje pośrednie / Via stations:", font=fi, fill=bialy)
            fp = self._f(0.056, "r")
            krok_l, y0 = 0.064, y_et + 0.055
            n_lin = max(1, int((0.795 - y0) / krok_l + 1e-6))
            for n, l in enumerate(zawin(", ".join(r.get("przez") or []), fp, W * 0.975, n_lin)):
                pasek(l, int(W * 0.012), int(H * (y0 + n * krok_l)), W * 0.975, int(fp.size * 1.3), fp)
            if r.get("koncowa"):                  # nad nazwą: skąd przyjeżdża
                d.text((W * 0.012, H * 0.205), "Stacja początkowa / Starting station  ·  pociąg kończy bieg",
                       font=fi, fill=bialy)
            d.text((W * 0.012, H * 0.80), "Przewoźnik / Operator:", font=fi, fill=bialy)
            d.text((W * 0.012, H * 0.855), przewoznik_pelny(r.get("przew")), font=fv, fill=bialy)
        if self.dane.get("demo"):
            d.text((W * 0.995, H * 0.995), "dane przykładowe", font=self._f(0.025, "r"), fill=(120, 140, 170),
                   anchor="rd")
        self._tlo = ImageTk.PhotoImage(im)
        self.cv.itemconfigure(self.i_tlo, image=self._tlo)
        self.przewin(True)

    def przewin(self, wymus=False):
        p = int((time.monotonic() - self.t0) * self.ekran[3] * 0.12)       # ok. 12 % wysokości na sekundę
        for pas in self.paski:
            it, mask, x, y, w, h, kolor, foto = pas
            tw = mask.width
            off = p % tw
            kaw = Image.new("L", (w, h), 0)
            kaw.paste(mask, (-off, 0))
            kaw.paste(mask, (tw - off, 0))
            im = Image.new("RGB", (w, h), getattr(self, "tlo_ekranu", GRANAT))
            im.paste(kolor, (0, 0, w, h), kaw)
            if foto is None or foto.width() != w:
                pas[7] = foto = ImageTk.PhotoImage(im)
                self.cv.itemconfigure(it, image=foto)
            else:
                foto.paste(im)

    def tik(self):
        s = datetime.now().second
        if s != self._sek:
            self._sek = s
            if self.zegar_xy:
                T.rysuj_zegar(self.cv, *self.zegar_xy, "zegar")
        if self.paski:
            self.przewin()
            return 33
        return 200


# ======================================================================== LED 512×256

class TablicaLEDKraw(Bazowa):
    """Wyświetlacz krawędziowy LED 512×256 pikseli (Ipi-6 § 10 ust. 13), treść jak rys. 5 / 6."""
    W, H = 512, 256

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        self.M = T.Matryca(1, 1, 2, "led", rozmiar=(self.W, self.H))
        S, ex, ey, _ = self.obudowa(w, h, self.W, self.H, rama=10 / 256, pas=0.16, kolor="#22252b", obrys="#111")
        self.S = max(0.5, min(12.0, S))
        self.item = cv.create_image(int(ex), int(ey), anchor="nw")
        self.foto = None
        self._p = None
        self.odswiez()

    def f(self, px, styl="b"):
        return T.czcionka(px, {"b": T.ARIAL_B, "r": T.ARIAL, "i": ITALIC}[styl])

    def rysuj(self, p):
        M = self.M
        pp = self.pociagi()
        koncowa = bool(pp) and self.tryb != "lista" and pp[0].get("koncowa")
        M.prostokat(0, 0, M.W, M.H, (KONCOWA_TLO if koncowa else GRANAT) if pp else WYGASZONE)
        B = KONCOWA_TXT if koncowa else (255, 255, 255)
        d = ImageDraw.Draw(M.fb)
        if self.tryb == "lista":
            for i, r in enumerate(pp[:3]):
                y = i * 85
                if i:
                    M.prostokat(0, y - 1, M.W, 1, (200, 210, 225))
                M.tekst(r.get("godz"), 4, y + 2, 100, 40, self.f(38), B)
                op = int(r.get("opozn") or 0)
                M.tekst(r.get("cel"), 108, y + 2, 400 - (64 if op else 0), 40, self.f(38), B, scisk=0.7)
                if op:
                    M.prostokat(448, y + 6, 60, 26, (226, 30, 36))
                    M.tekst(f"~{op}'", 448, y + 6, 60, 26, self.f(20), B, wyr="center")
                M.tekst("Pociąg / Train:", 4, y + 44, 100, 14, self.f(12, "i"), B)
                M.tekst("Stacje pośrednie / Via stations:", 108, y + 44, 400, 14, self.f(12, "i"), B)
                M.tekst(numer(r), 4, y + 58, 100, 24, self.f(18, "r"), B, scisk=0.7)
                M.tekst(", ".join(r.get("przez") or []), 108, y + 58, 400, 24, self.f(18, "r"), B, przes=p,
                        odstep=60)
        elif pp:
            r = pp[0]
            M.tekst(r.get("godz"), 4, 2, 170, 56, self.f(54), B)
            op = int(r.get("opozn") or 0)
            if op:
                M.tekst("Opóźniony / Delayed:", 180, 6, 140, 14, self.f(12, "i"), B)
                M.prostokat(180, 24, 70, 30, (226, 30, 36))
                M.tekst(f"~{op}'", 180, 24, 70, 30, self.f(24), (255, 255, 255), wyr="center")
            M.tekst("Numer / Number:", 330, 6, 180, 14, self.f(12, "i"), B)
            M.tekst(numer(r), 330, 22, 180, 24, self.f(20, "r"), B, scisk=0.7)
            fc = self.f(46)
            linie = zawin(r.get("cel", ""), fc, 504)
            for n, l in enumerate(linie):
                M.tekst(l, 4, 60 + n * 48, 504, 50, fc, B, scisk=0.7)
            # stacje pośrednie: zawijane na kilka linijek, przewija się tylko ostatnia (gdy reszta się nie mieści)
            y_et = 60 + len(linie) * 48 + 2
            M.tekst("Stacje pośrednie / Via stations:", 4, y_et, 504, 14, self.f(12, "i"), B)
            fp = self.f(18, "r")
            y0 = y_et + 15
            n_lin = max(1, (204 - y0) // 20)
            lin = zawin(", ".join(r.get("przez") or []), fp, 500, n_lin)
            for n, l in enumerate(lin):
                M.tekst(l, 4, y0 + n * 20, 504, 20, fp, B,
                        przes=p if n == len(lin) - 1 and fp.getlength(l) > 500 else None, odstep=60)
            if r.get("koncowa"):
                M.tekst("Stacja początkowa / Starting station", 330, 47, 180, 12, self.f(11, "i"), B, scisk=0.7)
            M.tekst("Przewoźnik / Operator:", 4, 206, 504, 14, self.f(12, "i"), B)
            M.tekst(przewoznik_pelny(r.get("przew")), 4, 221, 504, 28, self.f(21, "r"), B)

    def odswiez(self, p=None):
        if not hasattr(self, "M"):
            return
        self.rysuj(p if p is not None else (self._p or 0))
        img = self.M.obraz(self.S, 0, (2, 2, 4))
        if self.foto is None or self.foto.width() != img.width or self.foto.height() != img.height:
            self.foto = ImageTk.PhotoImage(img)
            self.cv.itemconfigure(self.item, image=self.foto)
        else:
            self.foto.paste(img)

    def tik(self):
        v = self.okno.u["led"].get("v", 32)
        p = int((time.monotonic() - self.t0) * v)
        if p != self._p:
            self._p = p
            self.odswiez(p)
        return max(10, int(1000 / v / 2))


# ======================================================================== LCD (moduły 96×64)

class TablicaLCDKraw(Bazowa):
    """Starszy wyświetlacz krawędziowy LCD: dwa rzędy modułów 96×64, białe na niebieskim.
    Górny rząd: godzina i numer pociągu │ („ze stacji”) stacja docelowa, przewoźnik.
    Dolny rząd: sektory │ „przez/via:” stacje pośrednie, na dole przewijana informacja / nazwa pociągu."""
    TLO_LCD, TXT_LCD = (34, 52, 235), (245, 245, 255)

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        n = max(3, min(8, int(self.u.get("panele_peron", 4))))
        self.M = T.Matryca(n, 4, 2, "lcd")
        self.przerwa = 8
        th = 2 * T.MODUL_H + self.przerwa
        S, ex, ey, _ = self.obudowa(w, h, self.M.W, th, rama=8 / th, pas=0.17, kolor="#3a3d44", obrys="#1c1d21")
        self.S = max(0.5, min(12.0, S))
        self.item = cv.create_image(int(ex), int(ey), anchor="nw")
        self.foto = None
        # zegar analogowy w miejscu jednego panelu górnego rzędu (jak na peronach w Poznaniu)
        self.zegar_str = self.okno.u.get("lcd_zegar", "brak")
        self.zegar_xy = None
        if self.zegar_str in ("lewy", "prawy"):
            S_ = self.S
            pw, ph = T.MODUL_W * S_, T.MODUL_H * S_
            x0 = ex + (0 if self.zegar_str == "lewy" else (n - 1) * pw)
            cv.create_rectangle(x0, ey, x0 + pw, ey + ph, fill="#3a3d44", outline="")
            self.zegar_xy = (x0 + pw / 2, ey + ph / 2, ph * 0.40)
        self.krok, self.t_kroku = 0, time.monotonic()
        self.odswiez()

    def _t(self, txt, x, y, w, h, kzl, kolor=(255, 255, 255), przes=None, wyr="left"):
        k = T.KZL[kzl]
        baza = (h - k["asc"] - k["desc"]) // 2 + k["asc"]
        self.M.tekst(txt, x, y, w, h, T.kzl(kzl), kolor, przes=przes, baza=baza, wyr=wyr, odstep=30, rozstaw=1,
                     ostre=True)

    def rysuj(self):
        M = self.M
        M.prostokat(0, 0, M.W, M.H, (0, 0, 0))
        pp = self.pociagi()
        if pp:
            r = pp[0]
            kr = self.krok
            zeg = getattr(self, "zegar_str", "brak")
            g0 = T.MODUL_W if zeg == "lewy" else 0           # górny rząd: panel zegara wypada z treści
            self._t(r.get("godz"), g0 + 1, 0, 94, 34, 26)
            self._t(numer(r), g0 + 1, 36, 94, 26, 16, przes=kr)
            x = T.MODUL_W + 4
            Wp = M.W - x - 2
            xg = x + g0
            Wg = Wp - (T.MODUL_W if zeg in ("lewy", "prawy") else 0)
            if r.get("koncowa"):
                self._t("ze stacji", xg, 2, 60, 12, 8)
            self._t(r.get("cel"), xg + (62 if r.get("koncowa") else 0), 0, Wg - (62 if r.get("koncowa") else 0),
                    36, 26, przes=kr)
            self._t(r.get("przew"), xg, 38, Wg, 24, 16)
            y2 = T.MODUL_H
            self._t("przez/via:", x, y2 + 1, 80, 12, 8)
            for n, l in enumerate(podziel_przez(r.get("przez"), Wp - 4, Wp - 4)):
                if l:
                    self._t(l, x, y2 + 13 + n * 12, Wp, 12, 8, przes=kr if szer_kzl(l, 8) > Wp - 4 else None)
            dol = "   ".join(list(r.get("uwagi") or []) + (["Pociąg kończy bieg"] if r.get("koncowa") else []))
            if dol:
                M.prostokat(x, y2 + 44, Wp, 18, (255, 255, 255))
                self._t(dol, x + 2, y2 + 44, Wp - 4, 18, 8, kolor=(0, 0, 0), przes=kr)
            elif r.get("nazwa"):
                self._t(r["nazwa"].upper(), x, y2 + 44, Wp, 18, 8, wyr="center")
        a = np.asarray(M.fb.convert("L")) > 115
        out = np.empty(a.shape + (3,), np.uint8)
        M.wygaszona = not self.pociagi()          # brak treści – podświetlenie wygaszone
        out[:] = WYGASZONE if M.wygaszona else self.TLO_LCD
        out[a] = self.TXT_LCD
        M.fb = Image.fromarray(out)

    def odswiez(self):
        if not hasattr(self, "M"):
            return
        self.rysuj()
        img = self.M.obraz(self.S, self.przerwa, (58, 61, 68))
        if self.foto is None or self.foto.width() != img.width or self.foto.height() != img.height:
            self.foto = ImageTk.PhotoImage(img)
            self.cv.itemconfigure(self.item, image=self.foto)
        else:
            self.foto.paste(img)

    def tik(self):
        t = time.monotonic()
        if self.zegar_xy and datetime.now().second != getattr(self, "_sek", None):
            self._sek = datetime.now().second
            T.rysuj_zegar(self.cv, *self.zegar_xy, "zegar")
        ks = self.okno.u["lcd"].get("krok_ms", 150) / 1000
        if t - self.t_kroku >= ks:
            n = int((t - self.t_kroku) / ks)
            self.krok += n
            self.t_kroku += n * ks
            self.odswiez()
        return max(10, int((self.t_kroku + ks - t) * 1000))


# ======================================================================== klapkowa (Solari)

class TablicaKlapkiKraw(Bazowa):
    """Wskaźnik peronowy klapkowy w stylu Solari (ciemny, jak duża tablica klapkowa).
    U góry stacja docelowa, niżej zegar, kategoria, „PRZEZ” (dwie linijki), „GODZ.”.
    Liczba klapek stacji: ustawiona ręcznie albo (0) dopasowana do proporcji okna – szersza tablica ma
    więcej klapek, a pola „przez” i uwag rosną razem z nią."""
    VW0, VH = 1180, 400
    KROK_KL = 55.5                                    # rozstaw klapek stacji

    def liczba_klapek(self, w, h):
        n = int(self.u.get("cel_peron", 0) or 0)
        if n:
            return max(8, min(40, n))
        # wysokość obudowy z pasem peronu = VH·1,15; szerokość, jaką da okno przy tej wysokości
        vw = w / max(1, h) * self.VH * 1.15 / 0.98 * 0.98
        return max(20, min(40, int((vw - 68) // self.KROK_KL)))

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        self.n_cel = n = self.liczba_klapek(w, h)
        self.VW = max(self.VW0, int(68 + n * self.KROK_KL))
        s, ox, oy, _ = self.obudowa(w, h, self.VW, self.VH, rama=0, pas=0.15, kolor="#101010", obrys="#2a2a2a")
        self.s = s
        X = lambda v: ox + v * s
        Y = lambda v: oy + v * s
        cv.create_rectangle(X(0), Y(0), X(self.VW), Y(self.VH), fill="#101010", outline="#2a2a2a", width=2)
        cv.create_rectangle(X(14), Y(14), X(self.VW - 14), Y(self.VH - 14), fill="#161616", outline="#262626")
        ff = T.rodzina_tk(cv, "Arial", "Liberation Sans", "DejaVu Sans")
        ob = self.ob = T.Obrazy({})
        ob.jasne = True
        self.klapki = []
        # stacja docelowa
        self.cel = [T.Klapka(cv, ob, X(34 + j * self.KROK_KL), Y(30), 52 * s, 86 * s, T.ALF_ZNAKI, "znak")
                    for j in range(n)]
        # zegar: po lewej (jak na wskaźnikach Solari), po prawej albo bez – pola przesuwają się / poszerzają
        zeg = self.okno.u.get("klapki_zegar", "lewy")
        dx = 0 if zeg == "lewy" else -256            # bez zegara po lewej pola zaczynają się od krawędzi
        ext = (256 if zeg == "brak" else 0) + (self.VW - self.VW0)   # szersza tablica – szersze „przez” i uwagi
        self.zegar_xy = {"lewy": (X(150), Y(278), 92 * s), "prawy": (X(self.VW - 150), Y(278), 92 * s)}.get(zeg)
        # kategoria, PRZEZ, godzina, uwagi
        self.p_kat, self.p_przez, self.p_uw = T.Pierscien(), T.Pierscien(), T.Pierscien()
        self.kat = T.Klapka(cv, ob, X(290 + dx), Y(150), 360 * s, 92 * s, self.p_kat.lista, "kat")
        cv.create_text(X(735 + dx), Y(196), text="PRZEZ", fill="#f7d93a", font=(ff, -int(40 * s), "bold"))
        self.przez = T.Klapka(cv, ob, X(820 + dx), Y(150), (330 + ext) * s, 92 * s, self.p_przez.lista, "przez")
        cv.create_text(X(345 + dx), Y(312), text="GODZ.", fill="#f7d93a", font=(ff, -int(40 * s), "bold"))
        self.godz = [T.Klapka(cv, ob, X(420 + dx + j * 58 + (16 if j > 1 else 0)), Y(266), 54 * s, 92 * s,
                              T.ALF_CYFRY, "znak") for j in range(4)]
        cv.create_rectangle(X(533 + dx), Y(338), X(541 + dx), Y(346), fill="#f2e9c4", outline="")
        self.uw = T.Klapka(cv, ob, X(820 + dx), Y(266), (330 + ext) * s, 92 * s, self.p_uw.lista, "przez")
        self.klapki = self.cel + [self.kat, self.przez] + self.godz + [self.uw]
        self._sek = None
        self.t_kl = None
        self.wartosci(od_razu=True)
        if self.dane.get("demo"):
            cv.create_text(X(self.VW - 20), Y(self.VH - 2), anchor="se", text="dane przykładowe", fill="#666666",
                           font=(ff, -max(8, int(14 * s))))

    def wartosci(self, od_razu=False):
        pp = self.pociagi()
        r = pp[0] if pp else None
        kat = KATEGORIE_SLOWNIE.get((r.get("kat") or "").upper(), (r.get("kat") or "").upper()) if r else ""
        przez = T.przez_jedna(r, self.okno).upper() if r else ""
        uw = ""
        if r and r.get("koncowa"):
            uw = "KOŃCZY BIEG"
        elif r and r.get("opozn"):
            uw = f"OPÓŹNIENIE {r['opozn']} MIN"
        slowne = [self.kat, self.przez, self.uw]
        pam = [(k.alfabet[k.idx], k.alfabet[k.cel], k.alfabet[k.od]) for k in slowne]
        self.p_kat.dodaj([kat])
        self.p_przez.dodaj([przez])
        self.p_uw.dodaj([uw])
        for k, (a, c, o) in zip(slowne, pam):
            k.idx, k.cel, k.od = (k.alfabet.index(v) if v in k.alfabet else 0 for v in (a, c, o))
            k._stan = None
        n = len(self.cel)
        cel = T.skroc((r.get("cel") or "").upper(), n).ljust(n) if r else " " * n
        for k, z in zip(self.cel, cel):
            k.ustaw(z)
        g = (r.get("godz") or "").replace(":", "").rjust(4) if r else "    "
        for k, z in zip(self.godz, g):
            k.ustaw(z)
        self.kat.ustaw(kat)
        self.przez.ustaw(przez)
        self.uw.ustaw(uw)
        if od_razu:
            for k in self.klapki:
                k.idx, k.faza, k._stan = k.cel, 0, None
                k.narysuj()

    def ustaw_dane(self, d):
        self.dane = d
        if hasattr(self, "klapki"):
            self.wartosci()

    def tik(self):
        s = datetime.now().second
        if s != self._sek:
            self._sek = s
            if self.zegar_xy:
                T.rysuj_zegar(self.cv, *self.zegar_xy, "zegar")
        t = time.monotonic()
        zn = max(1, int(self.okno.u["klapki"].get("szybkosc", 9)))
        fr = 1 / (zn * 4)
        if self.t_kl is None or t - self.t_kl > 0.25:
            self.t_kl, n = t, 1
        else:
            n = min(4, int((t - self.t_kl) / fr))
            self.t_kl += n * fr
        aktywne = [k for k in self.klapki if not k.gotowa()]
        if not aktywne:
            self.t_kl = None
            return 100
        for _ in range(n):
            start = sum(1 for k in aktywne if k.klatka())
            if start and self.okno.u["klapki"].get("dzwiek", 1):
                dz = self.okno.daj_dzwiek()
                if dz:
                    dz.glosnosc = self.okno.u["klapki"].get("glosnosc", 60) / 100
                    dz.klik(start)
        for k in aktywne:
            k.narysuj()
        return max(5, int((self.t_kl + fr - time.monotonic()) * 1000))


# ======================================================================== LCD jednowierszowy (1W)

class TablicaLCD1W(Bazowa):
    """Jednowierszowy wyświetlacz krawędziowy LCD (Kraków Lotnisko, Wieliczka) – wg zdjęcia: niebieska
    obudowa, zegar analogowy (po lewej, po prawej albo bez), ekran 448×64 z modułów:
      • u góry duża godzina i stacja docelowa – przewijana w kółko, gdy się nie mieści,
      • pod godziną numer pociągu w odwróconym polu („Os 33723”),
      • obok dwie linijki „przez/via” – każda przewija się osobno, gdy się nie mieści,
      • na samym dole odwrócony pasek: nazwa pociągu / numer linii i opóźnienie
        („SKA 1 Opóźniony/delayed 60 min”), też przewijany. Bez przewoźnika, jak na wyświetlaczu."""
    LW, LH = 448, 64
    TLO_LCD, TXT_LCD = (34, 60, 228), (246, 248, 255)
    STYK = 344                                    # styk modułów LCD (widoczna przerwa)

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        self.M = T.Matryca(1, 1, 2, "lcd", rozmiar=(self.LW, self.LH))
        strona = self.okno.u.get("lcd1w_zegar", "lewy")          # zegar po lewej, po prawej albo bez
        zeg = 0 if strona == "brak" else self.LH + 8
        S, ex, ey, _ = self.obudowa(w, h, zeg + self.LW, self.LH, rama=0.12, pas=0.42, kolor="#2462b8",
                                    obrys="#123a78", wnetrze="#15171b")
        self.S = max(0.5, min(12.0, S))
        r = self.LH * S * 0.44
        self.zegar_xy = None
        if strona != "brak":
            zx = ex if strona == "lewy" else ex + (self.LW + 8) * S
            cv.create_rectangle(zx, ey, zx + self.LH * S, ey + self.LH * S, fill="#202329", outline="#3a3e46")
            self.zegar_xy = (zx + self.LH * S / 2, ey + self.LH * S / 2, r)
        self.item = cv.create_image(int(ex + (zeg if strona == "lewy" else 0) * S), int(ey), anchor="nw")
        self.foto = None
        self._sek = None
        self.krok, self.t_kroku = 0, time.monotonic()
        self.odswiez()

    def _t(self, txt, x, y, w, h, kzl, kolor=(255, 255, 255), przes=None, wyr="left"):
        k = T.KZL[kzl]
        baza = (h - k["asc"] - k["desc"]) // 2 + k["asc"]
        self.M.tekst(txt, x, y, w, h, T.kzl(kzl), kolor, przes=przes, baza=baza, wyr=wyr, odstep=30, rozstaw=1,
                     ostre=True)

    def rysuj(self):
        import re
        M, kr = self.M, self.krok
        M.prostokat(0, 0, M.W, M.H, (0, 0, 0))
        W = M.W
        pp = self.pociagi()
        if pp:
            r = pp[0]
            self._t(r.get("godz"), 1, 0, 92, 31, 26)
            cel = r.get("cel") or ""
            xc = 96
            if r.get("koncowa"):                       # pociąg kończy bieg: „ze stacji / from” przed nazwą
                wz = int(max(szer_kzl("ze stacji", 8), szer_kzl("from", 8))) + 4
                self._t("ze stacji", 96, 3, wz, 11, 8)
                self._t("from", 96, 15, wz, 11, 8)
                xc = 96 + wz
            sz = W - xc - 2
            self._t(cel, xc, 0, sz, 31, 26, przes=kr if szer_kzl(cel, 26) > sz else None)
            nr = numer(r)
            M.prostokat(0, 33, 92, 11, (255, 255, 255))
            self._t(nr, 2, 33, 88, 11, 8, kolor=(0, 0, 0), przes=kr if szer_kzl(nr, 8) > 88 else None)
            # „przez/via”: napis stały, za nim stacje w dwóch linijkach – każda przewijana osobno, gdy się
            # nie mieści (druga linijka zaczyna się pod napisem, jak na wyświetlaczu)
            sz = W - 96 - 2
            if r.get("koncowa"):
                t = "Pociąg kończy bieg / This train terminates here"
                self._t(t, 96, 33, sz, 10, 8, przes=kr if szer_kzl(t, 8) > sz else None)
            elif r.get("przez"):
                st_ = list(r["przez"])
                et = "przez/via:"
                we = int(szer_kzl(et, 8)) + 4
                self._t(et, 96, 33, we, 10, 8)
                sz1 = sz - we
                l1, l2 = podziel_przez(st_, sz1, sz)
                self._t(l1, 96 + we, 33, sz1, 10, 8, przes=kr if szer_kzl(l1, 8) > sz1 else None)
                if l2:
                    self._t(l2, 96, 43, sz, 10, 8, przes=kr if szer_kzl(l2, 8) > sz else None)
            # dolny pasek: nazwa pociągu / numer linii, opóźnienie, uwagi
            info = []
            kat = (r.get("kat") or "").strip()
            m = re.fullmatch(r"([A-ZŁŚ]{1,4})\s?(\d{1,3})", kat)
            linia = f"{m.group(1)} {m.group(2)}" if m else ""
            ident = r.get("nazwa") or linia
            op = int(r.get("opozn") or 0)
            if op:
                info.append(f"{ident} Opóźniony/delayed {op} min".strip())
            elif ident:
                info.append(ident)
            # uwagi z danych bez informacji o opóźnieniu – ta jest już wyżej
            info += [u for u in (r.get("uwagi") or []) if not (op and "późn" in u.lower())]
            if info:
                t = "   ".join(info)
                sz = W - 96 - 2
                M.prostokat(96, 54, sz, 10, (255, 255, 255))
                self._t(t, 98, 54, sz - 4, 10, 8, kolor=(0, 0, 0), przes=kr if szer_kzl(t, 8) > sz - 4 else None)
        a = np.asarray(M.fb.convert("L")) > 115
        out = np.empty(a.shape + (3,), np.uint8)
        M.wygaszona = not self.pociagi()          # brak treści – podświetlenie wygaszone
        out[:] = WYGASZONE if M.wygaszona else self.TLO_LCD
        out[a] = self.TXT_LCD
        out[:, self.STYK:self.STYK + 1] = (14, 22, 80)   # styk modułów LCD
        M.fb = Image.fromarray(out)

    def odswiez(self):
        if not hasattr(self, "M"):
            return
        self.rysuj()
        img = self.M.obraz(self.S, 0, (21, 23, 27))
        if self.foto is None or self.foto.width() != img.width or self.foto.height() != img.height:
            self.foto = ImageTk.PhotoImage(img)
            self.cv.itemconfigure(self.item, image=self.foto)
        else:
            self.foto.paste(img)

    def tik(self):
        sek = datetime.now().second
        if sek != self._sek:
            self._sek = sek
            if self.zegar_xy:
                T.rysuj_zegar(self.cv, *self.zegar_xy, "zegar")
        t = time.monotonic()
        ks = max(50, int(self.u.get("krok_ms", 150))) / 1000
        if t - self.t_kroku >= ks:
            n = int((t - self.t_kroku) / ks)
            self.krok += n
            self.t_kroku += n * ks
            self.odswiez()
        return max(10, int((self.t_kroku + ks - t) * 1000))


# ======================================================================== LED-Matrix (czerwone diody)

class TablicaLedMatrix(Bazowa):
    """Wskaźnik krawędziowy z czerwonych diod (Kraków Główny, PKP PLK) – wg zdjęć, policzony kropka w kropkę:
    ciemna obudowa z oknem za szybą (śruby u góry, zawiasy u dołu), za szybą osobne matryce (po 15 wierszy):
      • górny rząd – trzy matryce: godzina │ stacja docelowa │ kategoria; czcionka 12 kropek z arkusza
        Pixel Bydgoszcz (z polskimi znakami),
      • środkowy pas: stacje pośrednie (skróty WSCH., CENTR.; przewijane, gdy się nie mieszczą) i nazwa
        pociągu w cudzysłowie po prawej; podstawowa czcionka kropkowa 5×7,
      • dolny rząd: nadruk „Opóźniony” │ matryca minut opóźnienia │ nadruk „min” … matryca zegara
        (migający dwukropek); cyfry z arkusza Pixel TML IBIS.
    Godziny bez zera na początku („8:00”), jak na wyświetlaczu."""
    KOL, WIER = 222, 54
    # matryce: x, y, szerokość, wysokość (w diodach), czcionka
    POLA = {"godz": (9, 0, 35, 15, "srednia"), "cel": (45, 0, 132, 15, "srednia"),
            "kat": (178, 0, 35, 15, "srednia"), "r2": (0, 19, 222, 15, "5x7"),
            "opozn": (50, 39, 34, 15, "ibis_cyfry"), "zegar": (182, 39, 33, 15, "ibis_cyfry")}
    CZERWONY = (255, 36, 44)

    def zbuduj(self, w, h):
        import kropki
        self.K = kropki
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#000000")
        self.R = kropki.Renderer("led", self.CZERWONY, tlo=(7, 8, 8), zgaszona=(64, 60, 58))
        self.cz = {k: kropki.czcionka_pola(p[4]) for k, p in self.POLA.items()}
        # obudowa: (umowne jednostki = diody) okno 232×58 + rama
        rx, ry_g, ry_d = 22, 26, 26
        cw, ch = self.KOL + 2 * rx, self.WIER + ry_g + ry_d
        S = min(w * 0.98 / cw, h * 0.98 / ch)
        x0, y0 = (w - cw * S) / 2, (h - ch * S) / 2
        X = lambda v: x0 + v * S
        Y = lambda v: y0 + v * S

        def zaokr(xa, ya, xb, yb, r, **kw):
            r = min(r, (xb - xa) / 2, (yb - ya) / 2)
            pkt = [xa + r, ya, xb - r, ya, xb, ya, xb, ya + r, xb, yb - r, xb, yb, xb - r, yb, xa + r, yb,
                   xa, yb, xa, yb - r, xa, ya + r, xa, ya]
            return cv.create_polygon(pkt, smooth=True, **kw)
        zaokr(X(0), Y(0), X(cw), Y(ch), 10 * S, fill="#262827", outline="#111", width=max(2, int(S)))
        zaokr(X(6), Y(8), X(cw - 6), Y(ch - 10), 9 * S, fill="#191b1a", outline="#0c0d0d", width=max(1, int(S)))
        zaokr(X(13), Y(18), X(cw - 13), Y(ch - 18), 8 * S, fill="#080909", outline="#2c2f2e", width=max(1, int(S * 0.6)))
        for xs in (0.14, 0.5, 0.86):                                   # śruby
            cx, cy, r = X(cw * xs), Y(12.5), 2.2 * S
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#55585a", outline="#222")
            cv.create_line(cx - r * 0.7, cy, cx + r * 0.7, cy, fill="#222")
        for xs in (0.14, 0.5, 0.86):                                   # zawiasy
            cv.create_rectangle(X(cw * xs - 5), Y(ch - 9), X(cw * xs + 5), Y(ch - 3), fill="#3a3d3e",
                                outline="#151515")
        ff = T.rodzina_tk(cv, "Arial", "Liberation Sans", "DejaVu Sans")
        # numer peronu i toru – nadruk na obudowie, między śrubami
        cv.create_text(X(cw * 0.22), Y(12.5), anchor="w", fill="#e9e9e6",
                       text=f"peron {self.peron or '–'}   tor {self.tor or '–'}", font=(ff, -max(7, int(S * 6))))
        ex, ey = X(rx), Y(ry_g)
        self.S = S
        self.item = cv.create_image(int(ex), int(ey), anchor="nw")
        # nadruki na szybie: „Opóźniony” (duże O) i „min”
        x, y, wp, hp, _ = self.POLA["opozn"]
        yb = ey + (y + hp * 0.78) * S
        cv.create_text(ex + (x - 3) * S, yb, anchor="se", text="późniony", fill="#f4f4f2",
                       font=(ff, -max(6, int(S * 6.5)), "bold"), tags="nadruk")
        szer = tkfont.Font(font=(ff, -max(6, int(S * 6.5)), "bold")).measure("późniony")
        cv.create_text(ex + (x - 3) * S - szer, yb + S * 0.4, anchor="se", text="O", fill="#f4f4f2",
                       font=(ff, -max(7, int(S * 9.5)), "bold"), tags="nadruk")
        cv.create_text(ex + (x + wp + 4) * S, yb, anchor="sw", text="min", fill="#f4f4f2",
                       font=(ff, -max(6, int(S * 6)), "bold"), tags="nadruk")
        K = kropki
        self.tlo = np.full((self.WIER, self.KOL), K.TLO, np.int8)
        for (px, py, pw, ph, _) in self.POLA.values():
            self.tlo[py:py + ph, px:px + pw] = K.ZGASZONA
        self.foto = None
        self._p = None
        self._stan_klucz = None
        self.odswiez(0)

    @staticmethod
    def _godz(g):
        g = (g or "").strip()
        return g[1:] if len(g) == 5 and g[0] == "0" else g

    def _stan(self, p):
        K = self.K
        st = self.tlo.copy()

        def wstaw(pole, t, wyr="left", x=1):
            px, py, pw, ph, _ = self.POLA[pole]
            h = min(ph, t.shape[0])
            y = py + (ph - h) // 2
            w = min(pw - 2, t.shape[1])
            x0 = (pw - w) // 2 if wyr == "center" else (pw - w - 1 if wyr == "right" else x)
            obs = st[y:y + h, px + x0:px + x0 + w]
            obs[t[:h, :w]] = K.ZAPALONA

        def tekst(pole, txt, wyr="left", skroty=True):
            c = self.cz[pole]
            pw = self.POLA[pole][2] - 2
            wstaw(pole, c.tekst(c.dopasuj(txt, pw, T.SKROTY if skroty else ())), wyr)

        # zegar: godzina bez zera, dwukropek miga co sekundę
        teraz = datetime.now()
        c = self.cz["zegar"]
        dw = c.tekst(":")
        if teraz.second % 2:
            dw = np.zeros_like(dw)
        jeden = np.zeros((c.wys, 1), bool)
        wstaw("zegar", np.hstack([c.tekst(str(teraz.hour)), jeden, dw, jeden, c.tekst(f"{teraz.minute:02d}")]),
              "center")
        pp = self.pociagi()
        if pp:
            r = pp[0]
            tekst("godz", self._godz(r.get("godz")), "center")
            tekst("cel", (r.get("cel") or "").upper())
            tekst("kat", (r.get("kat") or "").strip()[:4], "center")
            # środkowy pas: stacje pośrednie ze skrótami i nazwa pociągu – gdy się mieszczą, stoją przy lewej
            # krawędzi; gdy nie – cała treść przewija się (wjeżdża z prawej, wyjeżdża w lewo i wraca)
            f2 = self.cz["r2"]
            px, py, pw, ph, _ = self.POLA["r2"]
            if r.get("koncowa"):
                tresc = "POCIĄG KOŃCZY BIEG"
            elif self.okno.u.get("ledmatrix_przez", "oryginalna") == "rozszerzona":
                # rozszerzona: do 6 najważniejszych stacji pełnymi nazwami (ze skrótami), przewijana
                via = [skroty.wszystkie(st_.upper()) for st_ in L.wybierz_przez(r.get("przez") or [], 6,
                                                                               self._wzorce())]
                tresc = " - ".join(via)
                if r.get("nazwa"):
                    tresc = (tresc + "   " if tresc else "") + f"\"{r['nazwa'].upper()}\""
            else:
                tresc = self._przez_oryginalna(r, pw - 2)
            if tresc:
                t = f2.tekst(tresc)
                if t.shape[1] <= pw - 2:
                    x = 1                                 # mieści się – stoi przy lewej krawędzi
                else:
                    okres = pw + t.shape[1]
                    x = pw - int(p) % okres               # lewa krawędź tekstu w polu
                pas = np.zeros((t.shape[0], pw), bool)
                a0, b0 = max(0, x), min(pw, x + t.shape[1])
                if b0 > a0:
                    pas[:, a0:b0] = t[:, a0 - x:b0 - x]
                y = py + (ph - min(ph, t.shape[0])) // 2
                obs = st[y:y + min(ph, t.shape[0]), px:px + pw]
                obs[pas[:obs.shape[0]]] = K.ZAPALONA
            op = int(r.get("opozn") or 0)
            if op:
                tekst("opozn", str(min(999, op)), "center", False)
        return st

    # słowa wyróżniające stację w obrębie miejscowości – w formie „Oryginalnej” pomijane
    _DOPISKI = re.compile(r"\s+(?:Gł\.?|Główn[ayei]|Centraln[ayei]|Zachodni[ae]?|Wschodni[ae]?|Północn[ayei]|"
                          r"Południow[ayei]|Miasto|Wschód|Zachód|Północ|Południe|Centrum|Osobow[ayei]|"
                          r"Dworzec|Stacja)(?=\s|$)", re.I)

    def _wzorce(self):
        app = getattr(self.okno, "app", None)
        cfg = getattr(getattr(app, "z", None), "cfg", {}) or {}
        return [w.strip() for w in str(cfg.get("wazne_stacje", "")).split(",")]

    @classmethod
    def miejscowosc(cls, nazwa):
        return cls._DOPISKI.sub("", (nazwa or "").strip()).strip()

    def _przez_oryginalna(self, r, szer):
        """Stała (nieprzewijana) forma jak na oryginalnym wyświetlaczu: „- Poznań, Łódź   "NAZWA"” –
        same miejscowości (bez Główny, Zachodni…), bez powtórzeń i bez miejscowości docelowej,
        2–3 najważniejsze, tyle ile zmieści się na matrycy."""
        cel = self.miejscowosc(r.get("cel"))
        wz0 = [w for w in self._wzorce() if w]
        # ważność liczona z PEŁNYCH nazw (wzorce typu „Główn”), potem skracamy do miejscowości;
        # ważne miejscowości znaczymy \x00, żeby wybierz_przez() je rozpoznał
        miejsc, wazne = [], set()
        for st_ in r.get("przez") or []:
            m = self.miejscowosc(st_)
            if not m or m == cel:
                continue
            if any(w.lower() in st_.lower() for w in wz0):
                wazne.add(m)
            if m not in miejsc:
                miejsc.append(m)
        miejsc = [m + "\x00" if m in wazne else m for m in miejsc]
        wz = ["\x00"]
        nazwa = f"\"{r['nazwa'].upper()}\"" if r.get("nazwa") else ""
        f2 = self.cz["r2"]

        def tekst(via):
            t = ("- " + ", ".join(v.rstrip("\x00").upper() for v in via)) if via else ""
            return (t + "   " if t and nazwa else t) + nazwa

        # kandydaci: 6 najważniejszych; z nich 3, 2 albo 1 – najpierw wybór „wzorcowy” (ważne stacje rozłożone
        # po trasie), potem inne zestawy: więcej ważnych, szerzej rozłożone po trasie
        kand = L.wybierz_przez(miejsc, 6, wz)
        ważna = lambda m: any(w.lower() in m.lower() for w in wz)
        for n in range(min(3, len(kand)), 0, -1):
            pierwszy = tuple(L.wybierz_przez(kand, n, wz))
            zestawy = sorted(itertools.combinations(range(len(kand)), n),
                             key=lambda c: (-sum(ważna(kand[i]) for i in c), -(c[-1] - c[0]), c))
            for c in [pierwszy] + [tuple(kand[i] for i in c) for c in zestawy]:
                t = tekst(list(c))
                if f2.tekst(t).shape[1] <= szer:
                    return t
        if nazwa and f2.tekst(nazwa).shape[1] <= szer:
            return nazwa
        return f2.dopasuj(nazwa, szer, T.SKROTY) if nazwa else ""

    def odswiez(self, p=None):
        if not hasattr(self, "R"):
            return
        p = self._p if p is None else p
        st = self._stan(p or 0)
        klucz = st.tobytes()
        if klucz == self._stan_klucz and self.foto is not None:
            return
        self._stan_klucz = klucz
        img = self.R.obraz(st, self.S, dokladnie=True)
        if self.foto is None or self.foto.width() != img.width or self.foto.height() != img.height:
            self.foto = ImageTk.PhotoImage(img)
            self.cv.itemconfigure(self.item, image=self.foto)
        else:
            self.foto.paste(img)
        self.cv.tag_raise("nadruk")

    def tik(self):
        v = max(5, int(self.u.get("v", 20)))         # kolumn diod na sekundę
        p = int((time.monotonic() - self.t0) * v)
        if p != self._p:
            self._p = p
            self.odswiez(p)
        return max(20, min(250, 1000 // v))


KLASY = {"tft": TablicaTFT, "led": TablicaLEDKraw, "lcd": TablicaLCDKraw, "lcd1w": TablicaLCD1W,
         "ledmatrix": TablicaLedMatrix, "klapki": TablicaKlapkiKraw}
