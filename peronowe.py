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
import math
import os
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime

import numpy as np
from PIL import Image, ImageDraw, ImageTk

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


class Bazowa:
    """Wspólne: dane, tryb (najbliższy / kilka najbliższych), pętla."""

    def __init__(self, okno, cv, u, peron, tor, tryb):
        self.okno, self.cv, self.u = okno, cv, u
        self.peron, self.tor, self.tryb = peron, tor, tryb
        self.dane = {"perony": [], "pociagi": [], "nastepne": {}}
        self.t0 = time.monotonic()

    def podpis(self, x, y, px, kolor="#9aa3b5", anchor="sw"):
        """Mały napis na obudowie: którego peronu i toru dotyczy wyświetlacz."""
        t = f"Peron {self.peron or '–'} · tor {self.tor or '–'}"
        ff = T.rodzina_tk(self.cv, "Arial", "Liberation Sans", "DejaVu Sans")
        self.cv.create_text(x, y, text=t, anchor=anchor, fill=kolor, font=(ff, -max(9, int(px)), "bold"))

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
        cv.configure(bg="#0e0f12")
        zeg = self.okno.u.get("tft_zegar", "prawy")
        A = 16 / 9 + (0.5 if zeg != "brak" else 0)
        Hs = int(min(h * 0.9, w * 0.94 / A))
        Ws = int(Hs * 16 / 9)
        ramka = int(Hs * 0.05)
        cal_w = int(Hs * A) + 2 * ramka
        x0 = int((w - cal_w) / 2)
        y0 = int((h - Hs - 2 * ramka) / 2)
        cv.create_rectangle(x0, y0, x0 + cal_w, y0 + Hs + 2 * ramka, fill="#14233c", outline="#0a1222", width=3)
        sx = x0 + ramka + (int(Hs * 0.5) if zeg == "lewy" else 0)
        self.ekran = (sx, y0 + ramka, Ws, Hs)
        self.zegar_xy = None
        if zeg != "brak":
            cx = (x0 + ramka + Hs * 0.25) if zeg == "lewy" else (sx + Ws + Hs * 0.25)
            self.zegar_xy = (cx, y0 + ramka + Hs * 0.32, Hs * 0.21)
        self.i_tlo = cv.create_image(sx, y0 + ramka, anchor="nw")
        self.podpis(x0 + ramka, y0 + Hs + 2 * ramka - ramka * 0.15, ramka * 0.6)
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
        im = Image.new("RGB", (W, H), GRANAT)
        d = ImageDraw.Draw(im)
        for it in getattr(self, "paski", []):
            self.cv.delete(it[0])
        self.paski = []
        pp = self.pociagi()
        bialy = (255, 255, 255)

        def pasek(txt, x, y, w, h, font, kolor=bialy):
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
                d.text((xo + 10, H * 0.1 + fo.size * 0.1), t, font=fo, fill=bialy)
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
            if r.get("koncowa"):
                d.text((W * 0.012, H * 0.63), "Pociąg kończy bieg / This train terminates here", font=fi, fill=bialy)
            else:
                d.text((W * 0.012, H * 0.63), "Stacje pośrednie / Via stations:", font=fi, fill=bialy)
                pasek(", ".join(r.get("przez") or []), int(W * 0.012), int(H * 0.685), W * 0.975,
                      int(fv.size * 1.3), fv)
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
            im = Image.new("RGB", (w, h), GRANAT)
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
        cv.configure(bg="#0e0f12")
        self.M = T.Matryca(1, 1, 2, "led", rozmiar=(self.W, self.H))
        ramka = 10
        self.S = S = max(0.5, min(12.0, w / (self.W + 2 * ramka), h / (self.H + 2 * ramka)))
        x0 = int((w - (self.W + 2 * ramka) * S) / 2)
        y0 = int((h - (self.H + 2 * ramka) * S) / 2)
        cv.create_rectangle(x0, y0, x0 + (self.W + 2 * ramka) * S, y0 + (self.H + 2 * ramka) * S,
                            fill="#22252b", outline="#111", width=3)
        self.item = cv.create_image(int(x0 + ramka * S), int(y0 + ramka * S), anchor="nw")
        self.podpis(x0 + ramka * S, y0 + (self.H + 2 * ramka) * S - 1, ramka * S * 0.85)
        self.foto = None
        self._p = None
        self.odswiez()

    def f(self, px, styl="b"):
        return T.czcionka(px, {"b": T.ARIAL_B, "r": T.ARIAL, "i": ITALIC}[styl])

    def rysuj(self, p):
        M = self.M
        M.prostokat(0, 0, M.W, M.H, GRANAT)
        B = (255, 255, 255)
        pp = self.pociagi()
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
                M.tekst(f"~{op}'", 180, 24, 70, 30, self.f(24), B, wyr="center")
            M.tekst("Numer / Number:", 330, 6, 180, 14, self.f(12, "i"), B)
            M.tekst(numer(r), 330, 22, 180, 24, self.f(20, "r"), B, scisk=0.7)
            fc = self.f(46)
            linie = zawin(r.get("cel", ""), fc, 504)
            for n, l in enumerate(linie):
                M.tekst(l, 4, 60 + n * 48, 504, 50, fc, B, scisk=0.7)
            if r.get("koncowa"):
                M.tekst("Pociąg kończy bieg / This train terminates here", 4, 160, 504, 14, self.f(12, "i"), B)
            else:
                M.tekst("Stacje pośrednie / Via stations:", 4, 160, 504, 14, self.f(12, "i"), B)
                M.tekst(", ".join(r.get("przez") or []), 4, 175, 504, 26, self.f(21, "r"), B, przes=p,
                        odstep=60)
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
        cv.configure(bg="#0e0f12")
        n = max(3, min(8, int(self.u.get("panele_peron", 4))))
        self.M = T.Matryca(n, 4, 2, "lcd")
        self.przerwa = 8
        ramka = 8
        W, H = self.M.W + 2 * ramka, 2 * T.MODUL_H + self.przerwa + 2 * ramka
        self.S = S = max(0.5, min(12.0, w / W, h / H))
        x0, y0 = int((w - W * S) / 2), int((h - H * S) / 2)
        cv.create_rectangle(x0, y0, x0 + W * S, y0 + H * S, fill="#3a3d44", outline="#1c1d21", width=3)
        self.item = cv.create_image(int(x0 + ramka * S), int(y0 + ramka * S), anchor="nw")
        self.podpis(x0 + ramka * S, y0 + H * S - 1, ramka * S * 0.9, kolor="#b8bcc6")
        self.foto = None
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
            self._t(r.get("godz"), 1, 0, 94, 34, 26)
            self._t(numer(r), 1, 36, 94, 26, 16, przes=kr)
            x = T.MODUL_W + 4
            Wp = M.W - x - 2
            if r.get("koncowa"):
                self._t("ze stacji", x, 2, 60, 12, 8)
            self._t(r.get("cel"), x + (62 if r.get("koncowa") else 0), 0, Wp - (62 if r.get("koncowa") else 0),
                    36, 26, przes=kr)
            self._t(r.get("przew"), x, 38, Wp, 24, 16)
            y2 = T.MODUL_H
            self._t("przez/via:", x, y2 + 1, 80, 12, 8)
            przez = ", ".join(r.get("przez") or [])
            fnt = T.kzl(8)
            linie = zawin(przez, fnt, Wp - 4, 2) if przez else []
            if len(linie) == 2 and fnt.getlength(linie[1]) > Wp - 4:
                self._t(linie[0], x, y2 + 13, Wp, 12, 8)
                self._t(linie[1], x, y2 + 25, Wp, 12, 8, przes=kr)
            else:
                for n, l in enumerate(linie):
                    self._t(l, x, y2 + 13 + n * 12, Wp, 12, 8)
            dol = "   ".join(list(r.get("uwagi") or []) + (["Pociąg kończy bieg"] if r.get("koncowa") else []))
            if dol:
                M.prostokat(x, y2 + 44, Wp, 18, (255, 255, 255))
                self._t(dol, x + 2, y2 + 44, Wp - 4, 18, 8, kolor=(0, 0, 0), przes=kr)
            elif r.get("nazwa"):
                self._t(r["nazwa"].upper(), x, y2 + 44, Wp, 18, 8, wyr="center")
        a = np.asarray(M.fb.convert("L")) > 115
        out = np.empty(a.shape + (3,), np.uint8)
        out[:] = self.TLO_LCD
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
        ks = self.okno.u["lcd"].get("krok_ms", 250) / 1000
        if t - self.t_kroku >= ks:
            n = int((t - self.t_kroku) / ks)
            self.krok += n
            self.t_kroku += n * ks
            self.odswiez()
        return max(10, int((self.t_kroku + ks - t) * 1000))


# ======================================================================== klapkowa (Solari)

class TablicaKlapkiKraw(Bazowa):
    """Wskaźnik peronowy klapkowy w stylu Solari (ciemny, jak duża tablica klapkowa).
    U góry stacja docelowa (20 znaków), niżej zegar, kategoria, „PRZEZ” (dwie linijki), „GODZ.”."""
    VW, VH = 1180, 400

    def zbuduj(self, w, h):
        cv = self.cv
        cv.delete("all")
        cv.configure(bg="#0e0f12")
        s = self.s = min(w / self.VW, h / self.VH)
        ox, oy = (w - self.VW * s) / 2, (h - self.VH * s) / 2
        X = lambda v: ox + v * s
        Y = lambda v: oy + v * s
        cv.create_rectangle(X(0), Y(0), X(self.VW), Y(self.VH), fill="#101010", outline="#2a2a2a", width=4)
        cv.create_rectangle(X(14), Y(14), X(self.VW - 14), Y(self.VH - 14), fill="#161616", outline="#262626")
        ff = T.rodzina_tk(cv, "Arial", "Liberation Sans", "DejaVu Sans")
        self.podpis(X(18), Y(self.VH - 1), 12 * s, kolor="#777777")
        ob = self.ob = T.Obrazy({})
        ob.jasne = True
        self.klapki = []
        # stacja docelowa
        self.cel = [T.Klapka(cv, ob, X(34 + j * 55.5), Y(30), 52 * s, 86 * s, T.ALF_ZNAKI, "znak") for j in range(20)]
        # zegar
        self.zegar_xy = (X(150), Y(278), 92 * s)
        # kategoria, PRZEZ, godzina, uwagi
        self.p_kat, self.p_przez, self.p_uw = T.Pierscien(), T.Pierscien(), T.Pierscien()
        self.kat = T.Klapka(cv, ob, X(290), Y(150), 360 * s, 92 * s, self.p_kat.lista, "kat")
        cv.create_text(X(735), Y(196), text="PRZEZ", fill="#f7d93a", font=(ff, -int(40 * s), "bold"))
        self.przez = T.Klapka(cv, ob, X(820), Y(150), 330 * s, 92 * s, self.p_przez.lista, "przez")
        cv.create_text(X(345), Y(312), text="GODZ.", fill="#f7d93a", font=(ff, -int(40 * s), "bold"))
        self.godz = [T.Klapka(cv, ob, X(420 + j * 58 + (16 if j > 1 else 0)), Y(266), 54 * s, 92 * s, T.ALF_CYFRY,
                              "znak") for j in range(4)]
        cv.create_rectangle(X(533), Y(338), X(541), Y(346), fill="#f2e9c4", outline="")
        self.uw = T.Klapka(cv, ob, X(820), Y(266), 330 * s, 92 * s, self.p_uw.lista, "przez")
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
        przez = "|".join(x.upper() for x in (r.get("przez") or [])[:2]) if r else ""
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
        cel = T.skroc((r.get("cel") or "").upper(), 20).ljust(20) if r else " " * 20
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


KLASY = {"tft": TablicaTFT, "led": TablicaLEDKraw, "lcd": TablicaLCDKraw, "klapki": TablicaKlapkiKraw}
