"""Polska gramatyka liczebników na potrzeby zapowiedzi.

tor czwarty / z toru czwartego / na torze czwartym / przy peronie drugim,
godzina dwunasta trzydzieści / o godzinie dwunastej trzydzieści,
około dwudziestu minut.
"""
import re

JEDN = ["zero", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć",
        "dziesięć", "jedenaście", "dwanaście", "trzynaście", "czternaście", "piętnaście",
        "szesnaście", "siedemnaście", "osiemnaście", "dziewiętnaście"]
DZIES = ["", "", "dwadzieścia", "trzydzieści", "czterdzieści", "pięćdziesiąt", "sześćdziesiąt",
         "siedemdziesiąt", "osiemdziesiąt", "dziewięćdziesiąt"]
SETKI = ["", "sto", "dwieście", "trzysta", "czterysta", "pięćset", "sześćset", "siedemset",
         "osiemset", "dziewięćset"]

JEDN_D = ["zera", "jednej", "dwóch", "trzech", "czterech", "pięciu", "sześciu", "siedmiu", "ośmiu",
          "dziewięciu", "dziesięciu", "jedenastu", "dwunastu", "trzynastu", "czternastu",
          "piętnastu", "szesnastu", "siedemnastu", "osiemnastu", "dziewiętnastu"]
DZIES_D = ["", "", "dwudziestu", "trzydziestu", "czterdziestu", "pięćdziesięciu", "sześćdziesięciu",
           "siedemdziesięciu", "osiemdziesięciu", "dziewięćdziesięciu"]
SETKI_D = ["", "stu", "dwustu", "trzystu", "czterystu", "pięciuset", "sześciuset", "siedmiuset",
           "ośmiuset", "dziewięciuset"]

PORZ = ["zerowy", "pierwszy", "drugi", "trzeci", "czwarty", "piąty", "szósty", "siódmy", "ósmy",
        "dziewiąty", "dziesiąty", "jedenasty", "dwunasty", "trzynasty", "czternasty", "piętnasty",
        "szesnasty", "siedemnasty", "osiemnasty", "dziewiętnasty"]
PORZ_DZ = ["", "", "dwudziesty", "trzydziesty", "czterdziesty", "pięćdziesiąty", "sześćdziesiąty",
           "siedemdziesiąty", "osiemdziesiąty", "dziewięćdziesiąty"]
PORZ_SET = ["", "setny", "dwusetny", "trzechsetny", "czterechsetny", "pięćsetny", "sześćsetny",
            "siedemsetny", "osiemsetny", "dziewięćsetny"]

# przypadki dla przymiotnikowych liczebników porządkowych (rodzaj męski i żeński)
#   m_mian – tor czwarty, m_dop – z toru czwartego, m_msc – przy peronie czwartym,
#   z_mian – godzina czwarta, z_msc – o godzinie czwartej
PRZYPADKI = ("m_mian", "m_dop", "m_msc", "z_mian", "z_msc")

_WYJATKI = {
    "drugi": {"m_dop": "drugiego", "m_msc": "drugim", "z_mian": "druga", "z_msc": "drugiej"},
    "trzeci": {"m_dop": "trzeciego", "m_msc": "trzecim", "z_mian": "trzecia", "z_msc": "trzeciej"},
}


def _odmien(slowo: str, przyp: str) -> str:
    if przyp == "m_mian":
        return slowo
    if slowo in _WYJATKI:
        return _WYJATKI[slowo][przyp]
    if not slowo.endswith("y"):          # część główna liczebnika (np. "sto") – bez odmiany
        return slowo
    t = slowo[:-1]
    return {"m_dop": t + "ego", "m_msc": t + "ym", "z_mian": t + "a", "z_msc": t + "ej"}[przyp]


def glowny(n: int) -> str:
    """Liczebnik główny w mianowniku (0–999 999)."""
    n = int(n)
    if n < 0:
        return "minus " + glowny(-n)
    if n >= 1000:
        t, r = divmod(n, 1000)
        if t == 1:
            tys = "tysiąc"
        else:
            j = t % 10
            nast = t % 100
            forma = "tysiące" if 2 <= j <= 4 and not 12 <= nast <= 14 else "tysięcy"
            tys = f"{glowny(t)} {forma}"
        return tys + (" " + glowny(r) if r else "")
    if n < 20:
        return JEDN[n]
    s, r = divmod(n, 100)
    d, j = divmod(r, 10)
    czesci = []
    if s:
        czesci.append(SETKI[s])
    if r:
        if r < 20:
            czesci.append(JEDN[r])
        else:
            czesci.append(DZIES[d])
            if j:
                czesci.append(JEDN[j])
    return " ".join(czesci)


def glowny_dop(n: int) -> str:
    """Liczebnik główny w dopełniaczu (około dwudziestu, około jednej)."""
    n = int(n)
    if n >= 1000:
        return glowny(n)                 # w zapowiedziach nie występuje
    if n < 20:
        return JEDN_D[n]
    s, r = divmod(n, 100)
    d, j = divmod(r, 10)
    czesci = []
    if s:
        czesci.append(SETKI_D[s])
    if r:
        if r < 20:
            czesci.append(JEDN_D[r] if r != 1 or not s else "jeden")
        else:
            czesci.append(DZIES_D[d])
            if j:
                czesci.append("jeden" if j == 1 else JEDN_D[j])
    return " ".join(czesci)


def porzadkowy(n: int, przyp: str = "m_mian") -> str:
    """Liczebnik porządkowy: porzadkowy(4,'m_dop') -> 'czwartego', porzadkowy(21,'z_msc') -> 'dwudziestej pierwszej'."""
    n = int(n)
    if n < 0:
        raise ValueError(n)
    if n < 20:
        slowa = [PORZ[n]]
    elif n < 100:
        d, j = divmod(n, 10)
        slowa = [PORZ_DZ[d]] + ([PORZ[j]] if j else [])
    elif n < 1000:
        s, r = divmod(n, 100)
        if r == 0:
            slowa = [PORZ_SET[s]]
        else:
            slowa = SETKI[s].split() + porzadkowy(r).split()
    else:
        return glowny(n)
    return " ".join(_odmien(s, przyp) for s in slowa)


_RZYM = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def z_rzymskich(s: str):
    s = s.strip().upper()
    if not s or any(c not in _RZYM for c in s):
        return None
    tot = 0
    for i, c in enumerate(s):
        v = _RZYM[c]
        tot += -v if i + 1 < len(s) and _RZYM[s[i + 1]] > v else v
    return tot


def numer_toru(s, przyp: str = "m_mian") -> str:
    """'4' -> 'czwarty', 'II' -> 'drugi', '2a' -> 'drugi a', '101' -> 'sto pierwszy'."""
    if s is None:
        return ""
    s = str(s).strip()
    if not s:
        return ""
    m = re.fullmatch(r"(\d+)\s*([A-Za-zŁłĄąĘę]?)", s)
    if m:
        txt = porzadkowy(int(m.group(1)), przyp)
        return txt + (" " + m.group(2).lower() if m.group(2) else "")
    r = z_rzymskich(s)
    if r:
        return porzadkowy(r, przyp)
    return s                              # nie wiemy, co to jest – zostawiamy jak jest


def godzina(hh: int, mm: int, przyp: str = "z_mian") -> list:
    """Zwraca [godzina, minuty] słownie: (12, 5, 'z_msc') -> ['dwunastej', 'zero pięć']."""
    h = porzadkowy(hh, przyp) if hh else "zero"
    if mm == 0:
        m = "zero zero"
    elif mm < 10:
        m = "zero " + glowny(mm)
    else:
        m = glowny(mm)
    return [h, m]


def okolo_minut(n: int) -> str:
    """'dwudziestu minut', 'jednej minuty', 'dwudziestu jeden minut'."""
    n = int(n)
    if n == 1:
        return "jednej minuty"
    return f"{glowny_dop(n)} minut"


def zaokraglij_opoznienie(minuty: int, krok: int = 5) -> int:
    """Opóźnienie do zapowiedzi i na tablice: zaokrąglenie W GÓRĘ do pełnego kroku (domyślnie 5 min),
    np. 1–5 → 5, 6–10 → 10, 12 → 15."""
    if minuty <= 0:
        return 0
    if krok <= 1:
        return minuty
    return -(-int(minuty) // krok) * krok


if __name__ == "__main__":
    for n in (1, 2, 3, 4, 12, 21, 100, 101, 112):
        print(n, [porzadkowy(n, p) for p in PRZYPADKI])
    print(godzina(0, 5), godzina(21, 30, "z_msc"), godzina(12, 0))
    print(okolo_minut(20), okolo_minut(1), okolo_minut(21), okolo_minut(125))
    print(numer_toru("II", "m_msc"), numer_toru("2a", "m_dop"))
