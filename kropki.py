"""Czcionka kropkowa 5×7 (z polskimi znakami) i renderer matryc kropkowych: FlipDot i LED.

Czcionka odtworzona ze zdjęć tablic flip-dot (Gdańsk, Kraków Główny) i peronowych LED: wielkie litery
7 kropek wysokości, małe litery z wydłużeniami górnymi i dolnymi, znak 5 kropek szerokości + 1 odstępu.
Komórka znaku ma 11 wierszy: 0–1 – akcenty nad wielkimi literami, 2–8 – wielkie litery i cyfry
(linia bazowa w wierszu 8), 9–10 – ogonki (Ą, Ę, ą, ę) i wydłużenia dolne (g, j, p, q, y).
"""
import math

import numpy as np
from PIL import Image, ImageFilter

WYS = 11            # wysokość komórki znaku
SZER = 5            # szerokość znaku
KROK = SZER + 1     # znak + odstęp

# wielkie litery, cyfry, znaki – 7 wierszy (wiersze 2–8 komórki)
_DUZE = {
    "A": ".XXX. X...X X...X X...X XXXXX X...X X...X",
    "B": "XXXX. X...X X...X XXXX. X...X X...X XXXX.",
    "C": ".XXX. X...X X.... X.... X.... X...X .XXX.",
    "D": "XXX.. X..X. X...X X...X X...X X..X. XXX..",
    "E": "XXXXX X.... X.... XXXX. X.... X.... XXXXX",
    "F": "XXXXX X.... X.... XXXX. X.... X.... X....",
    "G": ".XXX. X...X X.... X.XXX X...X X...X .XXXX",
    "H": "X...X X...X X...X XXXXX X...X X...X X...X",
    "I": ".XXX. ..X.. ..X.. ..X.. ..X.. ..X.. .XXX.",
    "J": "..XXX ...X. ...X. ...X. ...X. X..X. .XX..",
    "K": "X...X X..X. X.X.. XX... X.X.. X..X. X...X",
    "L": "X.... X.... X.... X.... X.... X.... XXXXX",
    "Ł": ".X... .X... .X.X. .XX.. XX... .X... .XXXX",
    "M": "X...X XX.XX X.X.X X.X.X X...X X...X X...X",
    "N": "X...X X...X XX..X X.X.X X..XX X...X X...X",
    "O": ".XXX. X...X X...X X...X X...X X...X .XXX.",
    "P": "XXXX. X...X X...X XXXX. X.... X.... X....",
    "Q": ".XXX. X...X X...X X...X X.X.X X..X. .XX.X",
    "R": "XXXX. X...X X...X XXXX. X.X.. X..X. X...X",
    "S": ".XXXX X.... X.... .XXX. ....X ....X XXXX.",
    "T": "XXXXX ..X.. ..X.. ..X.. ..X.. ..X.. ..X..",
    "U": "X...X X...X X...X X...X X...X X...X .XXX.",
    "V": "X...X X...X X...X X...X X...X .X.X. ..X..",
    "W": "X...X X...X X...X X.X.X X.X.X X.X.X .X.X.",
    "X": "X...X X...X .X.X. ..X.. .X.X. X...X X...X",
    "Y": "X...X X...X .X.X. ..X.. ..X.. ..X.. ..X..",
    "Z": "XXXXX ....X ...X. ..X.. .X... X.... XXXXX",
    "0": ".XXX. X...X X..XX X.X.X XX..X X...X .XXX.",
    "1": "..X.. .XX.. ..X.. ..X.. ..X.. ..X.. .XXX.",
    "2": ".XXX. X...X ....X ...X. ..X.. .X... XXXXX",
    "3": "XXXXX ...X. ..X.. ...X. ....X X...X .XXX.",
    "4": "...X. ..XX. .X.X. X..X. XXXXX ...X. ...X.",
    "5": "XXXXX X.... XXXX. ....X ....X X...X .XXX.",
    "6": "..XX. .X... X.... XXXX. X...X X...X .XXX.",
    "7": "XXXXX ....X ...X. ..X.. .X... .X... .X...",
    "8": ".XXX. X...X X...X .XXX. X...X X...X .XXX.",
    "9": ".XXX. X...X X...X .XXXX ....X ...X. .XX..",
    " ": "..... ..... ..... ..... ..... ..... .....",
    ".": "..... ..... ..... ..... ..... .XX.. .XX..",
    ",": "..... ..... ..... ..... .XX.. ..X.. .X...",
    "-": "..... ..... ..... .XXX. ..... ..... .....",
    "/": "..... ....X ...X. ..X.. .X... X.... .....",
    ":": "..... .XX.. .XX.. ..... .XX.. .XX.. .....",
    "(": "...X. ..X.. .X... .X... .X... ..X.. ...X.",
    ")": ".X... ..X.. ...X. ...X. ...X. ..X.. .X...",
    "'": "..X.. ..X.. .X... ..... ..... ..... .....",
    "*": "..... ..X.. X.X.X .XXX. X.X.X ..X.. .....",
    "+": "..... ..X.. ..X.. XXXXX ..X.. ..X.. .....",
    "~": "..... ..... .X... X.X.X ...X. ..... .....",
    "?": ".XXX. X...X ....X ...X. ..X.. ..... ..X..",
    "!": "..X.. ..X.. ..X.. ..X.. ..X.. ..... ..X..",
    "×": "..... X...X .X.X. ..X.. .X.X. X...X .....",
    "&": ".XX.. X..X. X.X.. .X... X.X.X X..X. .XX.X",
    "°": ".XX.. X..X. .XX.. ..... ..... ..... .....",
}
# małe litery – 9 wierszy (wiersze 2–10 komórki): 0–1 wydłużenia górne, 2–6 x-wysokość, 7–8 dolne
_MALE = {
    "a": "..... ..... .XXX. ....X .XXXX X...X .XXXX ..... .....",
    "b": "X.... X.... X.XX. XX..X X...X X...X XXXX. ..... .....",
    "c": "..... ..... .XXX. X.... X.... X...X .XXX. ..... .....",
    "d": "....X ....X .XX.X X..XX X...X X...X .XXXX ..... .....",
    "e": "..... ..... .XXX. X...X XXXXX X.... .XXX. ..... .....",
    "f": "..XX. .X..X .X... XXX.. .X... .X... .X... ..... .....",
    "g": "..... ..... .XXXX X...X X...X .XXXX ....X ....X .XXX.",
    "h": "X.... X.... X.XX. XX..X X...X X...X X...X ..... .....",
    "i": "..X.. ..... .XX.. ..X.. ..X.. ..X.. .XXX. ..... .....",
    "j": "...X. ..... ..XX. ...X. ...X. ...X. ...X. X..X. .XX..",
    "k": "X.... X.... X..X. X.X.. XX... X.X.. X..X. ..... .....",
    "l": ".XX.. ..X.. ..X.. ..X.. ..X.. ..X.. .XXX. ..... .....",
    "ł": ".XX.. ..X.. ..X.X ..XX. .XX.. ..X.. .XXX. ..... .....",
    "m": "..... ..... XX.X. X.X.X X.X.X X...X X...X ..... .....",
    "n": "..... ..... X.XX. XX..X X...X X...X X...X ..... .....",
    "o": "..... ..... .XXX. X...X X...X X...X .XXX. ..... .....",
    "p": "..... ..... XXXX. X...X X...X XXXX. X.... X.... X....",
    "q": "..... ..... .XX.X X..XX X...X .XXXX ....X ....X ....X",
    "r": "..... ..... X.XX. XX..X X.... X.... X.... ..... .....",
    "s": "..... ..... .XXX. X.... .XXX. ....X XXXX. ..... .....",
    "t": ".X... .X... XXX.. .X... .X... .X..X ..XX. ..... .....",
    "u": "..... ..... X...X X...X X...X X..XX .XX.X ..... .....",
    "v": "..... ..... X...X X...X X...X .X.X. ..X.. ..... .....",
    "w": "..... ..... X...X X...X X.X.X X.X.X .X.X. ..... .....",
    "x": "..... ..... X...X .X.X. ..X.. .X.X. X...X ..... .....",
    "y": "..... ..... X...X X...X X...X .XXXX ....X ...X. .XX..",
    "z": "..... ..... XXXXX ...X. ..X.. .X... XXXXX ..... .....",
}
# znaki diakrytyczne: (podstawa, [(wiersz komórki, wzór)])
_OSTRY_DUZY = [(0, "...X."), (1, "..X..")]
_OSTRY_MALY = [(2, "...X."), (3, "..X..")]
_DIAKRYTYKI = {
    "Ą": ("A", [(9, "...X."), (10, "....X")]), "Ę": ("E", [(9, "...X."), (10, "....X")]),
    "Ć": ("C", _OSTRY_DUZY), "Ń": ("N", _OSTRY_DUZY), "Ó": ("O", _OSTRY_DUZY), "Ś": ("S", _OSTRY_DUZY),
    "Ź": ("Z", _OSTRY_DUZY), "Ż": ("Z", [(0, "..X..")]),
    "Ä": ("A", [(0, ".X.X.")]), "Ö": ("O", [(0, ".X.X.")]), "Ü": ("U", [(0, ".X.X.")]),
    "ą": ("a", [(9, "...X."), (10, "....X")]), "ę": ("e", [(9, "..X.."), (10, "...X.")]),
    "ć": ("c", _OSTRY_MALY), "ń": ("n", _OSTRY_MALY), "ó": ("o", _OSTRY_MALY), "ś": ("s", _OSTRY_MALY),
    "ź": ("z", _OSTRY_MALY), "ż": ("z", [(2, "..X..")]),
    "ä": ("a", [(2, ".X.X.")]), "ö": ("o", [(2, ".X.X.")]), "ü": ("u", [(2, ".X.X.")]),
}
ZAMIANY = {"„": '"', "”": '"', "“": '"', "–": "-", "—": "-", "ß": "ss", "…": "..."}
_ZNAKI = {}


def _wiersze(wzor):
    return [[c == "X" for c in w] for w in wzor.split()]


def glif(c):
    """Bitmapa znaku (WYS × SZER, bool)."""
    g = _ZNAKI.get(c)
    if g is not None:
        return g
    a = np.zeros((WYS, SZER), bool)
    if c in _DUZE:
        a[2:9] = _wiersze(_DUZE[c])
    elif c in _MALE:
        a[2:11] = _wiersze(_MALE[c])
    elif c in _DIAKRYTYKI:
        baza, dodatki = _DIAKRYTYKI[c]
        a = glif(baza).copy()
        for w, wz in dodatki:
            a[w] |= np.array([x == "X" for x in wz])
    elif c == '"':
        a[2:4] = _wiersze(".X.X. .X.X.")
    elif c.upper() != c and c.upper() in _DUZE:
        a = glif(c.upper())
    else:
        a[2:9] = _wiersze(_DUZE["?"])
    _ZNAKI[c] = a
    return a


def normalizuj(txt):
    txt = str(txt or "")
    for a, b in ZAMIANY.items():
        txt = txt.replace(a, b)
    return txt


def glif_gruby(c):
    """Pogrubiona odmiana (jak „KRAKOW LOTNISKO” na tablicach flip-dot): każda kreska pionowa
    na dwie kropki – znak 6 kropek szerokości."""
    g = glif(c)
    out = np.zeros((WYS, SZER + 1), bool)
    out[:, :SZER] |= g
    out[:, 1:] |= g
    return out


def tekst(txt, znakow=None, wyr="left", gruby=False):
    """Tekst jako tablica kropek (WYS × znakow·krok). znakow=None – szerokość dopasowana do tekstu.
    gruby=True – odmiana pogrubiona (krok 7 kropek zamiast 6)."""
    txt = normalizuj(txt)
    if znakow is not None:
        txt = txt[:znakow]
        pad = znakow - len(txt)
        txt = (" " * pad + txt) if wyr == "right" else (" " * (pad // 2) + txt + " " * (pad - pad // 2)) \
            if wyr == "center" else txt + " " * pad
    krok = KROK + (1 if gruby else 0)
    out = np.zeros((WYS, max(1, len(txt) * krok)), bool)
    for i, c in enumerate(txt):
        g = glif_gruby(c) if gruby else glif(c)
        out[:, i * krok:i * krok + g.shape[1]] = g
    return out


# ======================================================================== czcionki z arkusza

_BEZ_OGONKOW = str.maketrans("ĄĆĘŁŃÓŚŹŻąćęłńóśźżÄÖÜäöü", "ACELNOSZZacelnoszzAOUaou")


class Czcionka:
    """Proporcjonalna czcionka pikselowa z arkusza (kropki_czcionki.py): „wysoka”, „waska”, „srednia”,
    „gruba”. Wiersze przycięte do tego, co faktycznie zajmują znaki (wys, z linią bazową w tym samym
    miejscu dla wszystkich znaków). Między znakami 1 kolumna odstępu."""
    _pamiec = {}

    def __new__(cls, nazwa):
        c = cls._pamiec.get(nazwa)
        if c is None:
            c = super().__new__(cls)
            c._zaladuj(nazwa)
            cls._pamiec[nazwa] = c
        return c

    def _zaladuj(self, nazwa):
        from kropki_czcionki import CZCIONKI
        self.nazwa = nazwa
        surowe = {}
        for ch, g in CZCIONKI[nazwa].items():
            w = g[0]
            surowe[ch] = np.array([[(r >> (w - 1 - x)) & 1 for x in range(w)] for r in g[1:]], bool)
        uzyte = np.any([m.any(1) for m in surowe.values()], axis=0)
        rz = np.where(uzyte)[0]
        self.g0, self.g1 = int(rz.min()), int(rz.max()) + 1
        self.wys = self.g1 - self.g0
        self.znaki = {ch: m[self.g0:self.g1] for ch, m in surowe.items()}
        n = self.znaki.get("n")
        self.spacja = max(2, (n.shape[1] if n is not None else 4) - 1)

    def znak(self, c):
        m = self.znaki.get(c)
        if m is None:
            m = self.znaki.get(c.translate(_BEZ_OGONKOW)) if c != c.translate(_BEZ_OGONKOW) else None
            if m is None and c.upper() != c:
                m = self.znaki.get(c.upper())
            if m is None and c.lower() != c:
                m = self.znaki.get(c.lower())
            if m is None:
                m = self.znaki.get("?")
            if m is None:
                m = np.zeros((self.wys, 1), bool)
        return m

    def szerokosc(self, txt):
        txt = normalizuj(txt)
        if not txt:
            return 0
        return sum(self.spacja if c == " " else self.znak(c).shape[1] for c in txt) + len(txt) - 1

    def tekst(self, txt, szer=None, wyr="left"):
        """Tekst jako tablica kropek (wys × szerokość tekstu albo `szer`, z wyrównaniem)."""
        txt = normalizuj(txt)
        kaw = []
        for i, c in enumerate(txt):
            m = np.zeros((self.wys, self.spacja), bool) if c == " " else self.znak(c)
            kaw.append(m)
            if i < len(txt) - 1:
                kaw.append(np.zeros((self.wys, 1), bool))
        t = np.hstack(kaw) if kaw else np.zeros((self.wys, 0), bool)
        if szer is None:
            return t
        out = np.zeros((self.wys, szer), bool)
        w = min(szer, t.shape[1])
        x = (szer - w) // 2 if wyr == "center" else (szer - w if wyr == "right" else 0)
        out[:, x:x + w] = t[:, :w]
        return out

    def dopasuj(self, txt, szer, skroty=None):
        """Tekst skracany (skroty – funkcja podająca kolejne skrócone wersje, np. skroty.kolejne),
        aż zmieści się w `szer` kropkach; na końcu obcinany."""
        txt = normalizuj(txt)
        if self.szerokosc(txt) <= szer:
            return txt
        for txt in (skroty(txt) if callable(skroty) else ()):
            if self.szerokosc(txt) <= szer:
                return txt
        while txt and self.szerokosc(txt) > szer:
            txt = txt[:-1]
        return txt.rstrip()


class Czcionka57:
    """Podstawowa czcionka kropkowa 5×7 (komórka 11 wierszy z miejscem na akcenty i ogonki) z interfejsem
    jak Czcionka – do pól tekstowych matryc."""
    wys, g0, spacja = WYS, 0, SZER

    def znak(self, c):
        return glif(c)

    szerokosc = None
    tekst = None
    dopasuj = None


# ======================================================================== czcionki matryc LED (własne)

_ZERO_MATRYCY = np.array([[x == "X" for x in w] for w in ".XXX. X...X X...X X...X X...X X...X .XXX.".split()])


class CzcionkaMatrycy:
    """Czcionki wyświetlaczy z czerwonych diod (wskaźnik krawędziowy PKP), wyprowadzone z czcionki 5×7
    i dopasowane do zdjęć z Krakowa Głównego (liczone kropka w kropkę):
      • „m12” – 12 kropek wysokości, pogrubiona (kreski pionowe na dwie kropki), znak 6 szer.: godzina,
        stacja, kategoria,
      • „m8” – standardowa 8-kropkowa, cienka, znak 6 szer.: stacje pośrednie,
      • „m11” – 11 kropek, cienka, znak 6 szer.: cyfry minut opóźnienia i zegara.
    Bez miejsca na akcenty nad wielkimi literami (jak na wyświetlaczu: „KRAKOW”), Ł z kreską zostaje."""
    WZORY = {
        "m12": {"wiersze": [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6], "kolumny": [0, 1, 2, 3, 4], "gruba": True,
                "spacja": 4},
        "m8": {"wiersze": [0, 1, 2, 3, 4, 4, 5, 6], "kolumny": [0, 1, 2, 2, 3, 4], "gruba": False, "spacja": 3},
        "m11": {"wiersze": [0, 1, 1, 2, 2, 3, 4, 4, 5, 5, 6], "kolumny": [0, 1, 2, 2, 3, 4], "gruba": False,
                "spacja": 3},
    }
    _pamiec = {}

    def __new__(cls, nazwa):
        c = cls._pamiec.get(nazwa)
        if c is None:
            c = super().__new__(cls)
            c.nazwa, c.w = nazwa, cls.WZORY[nazwa]
            c.wys = len(c.w["wiersze"])
            c.spacja = c.w["spacja"]
            c.g0 = 0
            c.znaki = {}
            cls._pamiec[nazwa] = c
        return c

    def znak(self, c):
        m = self.znaki.get(c)
        if m is not None:
            return m
        z = c if c in ("Ł", "ł") else c.translate(_BEZ_OGONKOW)
        g = _ZERO_MATRYCY if z == "0" else glif(z)[2:9]     # pole wielkich liter (7 wierszy); 0 bez kreski
        m = g[np.ix_(self.w["wiersze"], self.w["kolumny"])]
        if self.w["gruba"]:
            # pogrubienie tylko kresek pionowych (kropka nad lub pod też świeci) – skosy zostają cienkie
            pion = m & (np.roll(m, 1, 0) | np.roll(m, -1, 0))
            b = np.zeros((m.shape[0], m.shape[1] + 1), bool)
            b[:, :-1] |= m
            b[:, 1:] |= pion
            m = b
        if c in (":", ".", ",", "'", "!", "|"):            # znaki wąskie – bez pustych kolumn
            kol = np.where(m.any(0))[0]
            if len(kol):
                m = m[:, kol.min():kol.max() + 1]
        self.znaki[c] = m
        return m

    szerokosc = Czcionka.szerokosc
    tekst = Czcionka.tekst
    dopasuj = Czcionka.dopasuj


Czcionka57.szerokosc = Czcionka.szerokosc
Czcionka57.tekst = Czcionka.tekst
Czcionka57.dopasuj = Czcionka.dopasuj


def czcionka_pola(nazwa):
    """Czcionka po nazwie: „5x7” – podstawowa kropkowa, „m8/m11/m12” – pochodne matrycy, inne – z arkuszy."""
    if nazwa == "5x7":
        return Czcionka57()
    if nazwa in CzcionkaMatrycy.WZORY:
        return CzcionkaMatrycy(nazwa)
    return Czcionka(nazwa)


# ======================================================================== renderer

TLO, ZGASZONA, ZAPALONA, OBROT, ZAPALONA2 = 0, 1, 2, 3, 4   # stany kropek; ZAPALONA2 – drugi kolor


class Renderer:
    """Siatka stanów (TLO – obudowa między modułami, ZGASZONA, ZAPALONA, OBROT – kropka w trakcie
    obrotu, widziana z boku) → obraz. Kafelki kropek liczone raz dla danej wielkości."""

    def __init__(self, styl, kolor, tlo=(10, 10, 10), zgaszona=None, kolor2=None):
        self.styl, self.kolor, self.tlo = styl, tuple(kolor), tuple(tlo)
        self.kolor2 = tuple(kolor2 or kolor)
        if zgaszona is None:
            zgaszona = (34, 34, 30) if styl == "flip" else tuple(int(v * 0.16) + 6 for v in kolor)
        self.zgaszona = tuple(zgaszona)
        self._kafle = {}

    def kafle(self, S):
        k = self._kafle.get(S)
        if k is not None:
            return k
        n = 4                                         # nadpróbkowanie do wygładzenia krawędzi
        D = S * n
        yy, xx = np.mgrid[0:D, 0:D]
        c = D / 2 - 0.5
        r = D * (0.46 if self.styl == "flip" else 0.40)
        kolo = ((xx - c) ** 2 + (yy - c) ** 2 <= r * r).astype(np.float32)
        bok = ((((xx - c) / (r * 0.22)) ** 2 + ((yy - c) / r) ** 2) <= 1).astype(np.float32)

        def zmniejsz(m):
            return m.reshape(S, n, S, n).mean(axis=(1, 3))[..., None]
        kolo, bok = zmniejsz(kolo), zmniejsz(bok)
        tlo = np.array(self.tlo, np.float32)
        siatka = np.array(self.tlo, np.float32) * 1.6 + 6          # tło matrycy (płytka modułu)
        kafle = np.zeros((5, S, S, 3), np.float32)
        za2 = np.array(self.kolor2, np.float32)
        kafle[TLO] = tlo
        zg, za = np.array(self.zgaszona, np.float32), np.array(self.kolor, np.float32)
        if self.styl == "flip":
            # jasna strona z delikatnym cieniowaniem, ciemna strona matowa
            cien = 1 - 0.18 * np.clip((np.mgrid[0:S, 0:S][0] / max(1, S - 1))[..., None], 0, 1)
            kafle[ZGASZONA] = siatka * (1 - kolo) + zg * kolo
            kafle[ZAPALONA] = siatka * (1 - kolo) + za * cien * kolo
            kafle[OBROT] = siatka * (1 - bok) + (za * 0.45 + zg * 0.55) * bok
            kafle[ZAPALONA2] = siatka * (1 - kolo) + za2 * cien * kolo
        else:
            kafle[ZAPALONA2] = siatka * (1 - kolo) + za2 * kolo
            kafle[ZGASZONA] = siatka * (1 - kolo) + zg * kolo
            kafle[ZAPALONA] = siatka * (1 - kolo) + za * kolo
            kafle[OBROT] = kafle[ZAPALONA]
        k = np.clip(kafle, 0, 255).astype(np.uint8)
        self._kafle[S] = k
        return k

    def obraz(self, stan, S, dokladnie=False):
        """stan: tablica int (wiersze × kolumny) → PIL.Image wielkości kolumny·S × wiersze·S.
        Skala ułamkowa: bez `dokladnie` – zaokrąglona w dół (szybko), z `dokladnie` – przeskalowana."""
        if dokladnie and (abs(S - round(S)) > 1e-3 or S < 2):
            im = self.obraz(stan, max(2, math.ceil(S)))
            return im.resize((max(1, round(stan.shape[1] * S)), max(1, round(stan.shape[0] * S))), Image.BOX)
        S = max(2, int(S))
        k = self.kafle(S)
        R, C = stan.shape
        im = k[stan].transpose(0, 2, 1, 3, 4).reshape(R * S, C * S, 3)
        out = Image.fromarray(im)
        if self.styl == "led":                        # poświata świecących diod
            jasne = Image.fromarray(np.where((stan == ZAPALONA)[:, :, None], np.array(self.kolor, np.uint8),
                                             np.uint8(0)).astype(np.uint8)).resize((C * S, R * S), Image.NEAREST)
            posw = jasne.filter(ImageFilter.GaussianBlur(S * 0.6)).point(lambda v: int(v * 0.35))
            out = Image.fromarray(np.clip(np.asarray(out, np.int16) + np.asarray(posw, np.int16), 0, 255)
                                  .astype(np.uint8))
        return out
