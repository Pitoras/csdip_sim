"""Budowanie zapowiedzi PKP PLK z szablonów.

Wzory wg „Wytycznych w sprawie informacji głosowej Ipi-9” (PKP PLK, zał. nr 5 do uchwały 761/2019),
Załącznik nr 1. Numery w polu "ipi" odnoszą się do numeracji wzorów w tym załączniku.

Szablon = lista zdań. W zdaniu:
  {nazwa}      – pole wypełniane z danych pociągu,
  [[ ... ]]    – fragment opcjonalny; znika, jeśli którekolwiek pole w środku jest puste,
  ! na początku zdania – zwrot grzecznościowy / ostrzegawczy (Ipi-9 §3 ust. 18 pkt 1:
                 przy dwukrotnym wygłaszaniu nie ma go w PIERWSZYM komunikacie).
  {dopiski}    – skrócona relacja / przejście do sektorów (dodawane automatycznie).

Wynik to lista zdań, a każde zdanie to lista tokenów:
  ("txt", "ze stacji")  – stały tekst,
  ("var", "Kraków Główny") – element zmienny,
  ("p", ",")            – znak interpunkcyjny / pauza.
"""
import copy
import json
import os
import re
import shutil
from dataclasses import dataclass, asdict, field

import slowa as S

import sys

# W exe (PyInstaller): zasoby programu (web/, czcionki) są w katalogu rozpakowania (sys._MEIPASS),
# a dane użytkownika (dane/: ustawienia, nagrania, logotypy) – obok pliku exe, żeby nie znikały.
_TU = os.path.dirname(os.path.abspath(__file__))
_SPAKOWANY = (getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS") or "__compiled__" in globals()
              or os.path.basename(_TU).lower().startswith(("_mei", "onefil")))
if _SPAKOWANY:
    # exe jednoplikowy rozpakowuje się do katalogu tymczasowego, który znika po zamknięciu –
    # dane muszą leżeć obok exe (sys.argv[0] na wypadek, gdyby sys.executable wskazywał na rozpakowany)
    _exe = sys.executable if getattr(sys, "frozen", False) else sys.argv[0]
    KATALOG = os.path.dirname(os.path.abspath(_exe))
    if os.path.basename(KATALOG).lower().startswith(("_mei", "onefil")):
        KATALOG = os.path.dirname(os.path.abspath(sys.argv[0]))
    ZASOBY = getattr(sys, "_MEIPASS", _TU)
else:
    KATALOG = ZASOBY = _TU
DANE = os.path.join(KATALOG, "dane")

WERSJA_SZABLONOW = "ipi9-1"

OSTRZEZENIE = "!Prosimy zachować ostrożność i nie zbliżać się do krawędzi peronu."
PODROZ = "!Życzymy Państwu przyjemnej podróży."

# ---------------------------------------------------------------- szablony (Ipi-9, zał. 1)

DOMYSLNE_SZABLONY = {
    "_wersja": WERSJA_SZABLONOW,
    # --- podstawowe
    "wjazd_poczatkowa": {
        "nazwa": "Wjazd – stacja początkowa", "ipi": "I.1.1 / III–V.1.1",
        "zdania": [
            "{pociag} do stacji {do}[[, przez {przez}]], wjedzie {gdzie_wjazd}.",
            "{rezerwacja}",
            OSTRZEZENIE,
            "[[Planowy odjazd pociągu o godzinie {odj_ms}.]]",
            "{dopiski}",
        ],
    },
    "wjazd_posrednia": {
        "nazwa": "Wjazd – stacja pośrednia", "ipi": "I.2.1 / III–V.2.1",
        "zdania": [
            "{pociag}[[ ze stacji {ze}]] do stacji {do}[[, przez {przez}]], wjedzie {gdzie_wjazd}.",
            "{rezerwacja}",
            OSTRZEZENIE,
            "{dopiski}",
        ],
    },
    "wjazd_koncowa": {
        "nazwa": "Wjazd – stacja końcowa", "ipi": "I.3.1",
        "zdania": [
            "{pociag}[[ ze stacji {ze}]], wjedzie {gdzie_wjazd}. Pociąg kończy bieg.",
            OSTRZEZENIE,
            "{dopiski}",
        ],
    },
    "wjazd_wysiadanie": {
        "nazwa": "Wjazd – postój tylko dla wysiadających", "ipi": "VI.2",
        "zdania": [
            "{pociag}[[ ze stacji {ze}]], wjedzie {gdzie_wjazd}.",
            OSTRZEZENIE,
            "Prosimy nie wsiadać.",
        ],
    },
    "stoi": {
        "nazwa": "Postój", "ipi": "I.1.2 / I.2.2",
        "zdania": [
            "{pociag} do stacji {do}[[, przez {przez}]], stoi {gdzie_stoi}.",
            "{rezerwacja}",
            "[[Planowy odjazd pociągu o godzinie {odj_ms}.]]",
            "{dopiski}",
        ],
    },
    "odjazd": {
        "nazwa": "Odjazd", "ipi": "I.1.3 / I.2.3",
        "zdania": [
            "{pociag} do stacji {do}[[, przez {przez}]], odjedzie {gdzie_odjazd}.",
            OSTRZEZENIE,
            PODROZ,
            "{dopiski}",
        ],
    },
    # --- opóźnienia (VII.1)
    "podstawienie_opoznione": {
        "nazwa": "Będzie podstawiony z opóźnieniem", "ipi": "VII.1.1",
        "zdania": [
            "{pociag} do stacji {do}, odjeżdżający o godzinie {odj_ms}, {przyczyna_lub_techn} zostanie "
            "podstawiony z opóźnieniem około {opozn}.",
            "O wjeździe pociągu zostaną Państwo powiadomieni oddzielnym komunikatem.",
            "Za opóźnienie pociągu przepraszamy.",
        ],
    },
    "opoznienie": {
        "nazwa": "Przyjedzie z opóźnieniem", "ipi": "VII.1.2",
        "zdania": [
            "Uwaga! {pociag}[[ ze stacji {ze}]][[ do stacji {do}]], planowy przyjazd o godzinie {przyj_ms}, "
            "[[z powodu {przyczyna}, ]]przyjedzie z opóźnieniem około {opozn}.",
            "Opóźnienie może ulec zmianie.",
            "Prosimy o zwracanie uwagi na komunikaty.",
            "Za opóźnienie pociągu przepraszamy.",
        ],
    },
    "opoznienie_odjazdu": {
        "nazwa": "Odjedzie z opóźnieniem (pociąg stoi)", "ipi": "VII.1 / §3 ust. 16",
        "zdania": [
            "Uwaga! {pociag} do stacji {do}[[, przez {przez}]], stojący {gdzie_stoi}, planowy odjazd o godzinie "
            "{odj_ms}, [[z powodu {przyczyna}, ]]odjedzie z opóźnieniem około {opozn}.",
            "Opóźnienie może ulec zmianie.",
            "Prosimy o zwracanie uwagi na komunikaty.",
            "Za opóźnienie pociągu przepraszamy.",
        ],
    },
    "opoznienie_skomunikowany": {
        "nazwa": "Odjedzie później – czeka na skomunikowany", "ipi": "VII.1.3",
        "zdania": [
            "Uwaga! {pociag} do stacji {do} odjedzie z opóźnieniem około {opozn}, z powodu oczekiwania na "
            "skomunikowany pociąg ze stacji {kierunek}.",
            "Za opóźnienie pociągu przepraszamy.",
        ],
    },
    "wjazd_opozniony_posrednia": {
        "nazwa": "Wjazd opóźnionego – stacja pośrednia", "ipi": "VII.1.6 / 1.7",
        "zdania": [
            "Opóźniony {pociag}[[ ze stacji {ze}]] do stacji {do}[[, przez {przez}]], planowy przyjazd o godzinie "
            "{przyj_ms}, wjedzie {gdzie_wjazd}.",
            "{rezerwacja}",
            OSTRZEZENIE,
            "Za opóźnienie pociągu przepraszamy.",
            "{dopiski}",
        ],
    },
    "wjazd_opozniony_koncowa": {
        "nazwa": "Wjazd opóźnionego – stacja końcowa", "ipi": "VII.1.9",
        "zdania": [
            "Opóźniony {pociag}[[ ze stacji {ze}]], planowy przyjazd o godzinie {przyj_ms}, wjedzie {gdzie_wjazd}.",
            "Pociąg kończy bieg.",
            OSTRZEZENIE,
            "Za opóźnienie pociągu przepraszamy.",
        ],
    },
    "wjazd_opozniony_inny_peron": {
        "nazwa": "Wjazd opóźnionego na inny peron", "ipi": "VII.1.8",
        "zdania": [
            "Opóźniony {pociag}[[ ze stacji {ze}]][[ do stacji {do}]], planowy przyjazd o godzinie {przyj_ms}, "
            "wjedzie wyjątkowo na tor {nowy_tor_b}[[ przy peronie {nowy_peron_ms}]].",
            "[[Osoby oczekujące na opóźniony {pociag} proszone są o przejście na peron {nowy_peron_b}.]]",
            "Za opóźnienie pociągu i zmianę peronu przepraszamy.",
        ],
    },
    "odjazd_opozniony": {
        "nazwa": "Odjazd opóźnionego", "ipi": "VII.1.11",
        "zdania": [
            "Opóźniony {pociag} do stacji {do}[[, przez {przez}]], planowy odjazd o godzinie {odj_ms}, "
            "odjedzie {gdzie_odjazd}.",
            OSTRZEZENIE,
            "{dopiski}",
        ],
    },
    # --- zmiany, odwołania
    "zmiana_toru": {
        "nazwa": "Wjazd na inny peron", "ipi": "VI.4",
        "zdania": [
            "Uwaga! {pociag}[[ ze stacji {ze}]] do stacji {do}[[, przez {przez}]], wjedzie wyjątkowo na tor "
            "{nowy_tor_b}[[ przy peronie {nowy_peron_ms}]].",
            "[[Osoby oczekujące na ten pociąg proszone są o przejście na peron {nowy_peron_b}.]]",
            "Za zmianę peronu przepraszamy.",
        ],
    },
    "odwolanie": {
        "nazwa": "Odwołanie pociągu", "ipi": "VII.2.1",
        "zdania": [
            "{pociag}[[ ze stacji {ze}]] do stacji {do}, planowy odjazd o godzinie {odj_ms}, został dziś odwołany.",
            "[[{info}]]",
            "Za odwołanie pociągu przepraszamy.",
        ],
    },
    "odwolanie_przyjazdu": {
        "nazwa": "Odwołanie (stacja końcowa)", "ipi": "VII.2.1 (wariant z przyjazdem)",
        "zdania": [
            "{pociag} ze stacji {ze}[[ do stacji {do}]], planowy przyjazd o godzinie {przyj_ms}, "
            "został dziś odwołany.",
            "[[{info}]]",
            "Za odwołanie pociągu przepraszamy.",
        ],
    },
    "skonczyl_bieg": {
        "nazwa": "Skończył bieg z przyczyn technicznych", "ipi": "VII.4.1",
        "zdania": [
            "{pociag}[[ ze stacji {ze}]] do stacji {do}, stojący {gdzie_stoi}, z przyczyn technicznych "
            "skończył bieg.",
            "Podróżni proszeni są o opuszczenie pociągu.",
            "[[{info}]]",
            "Za utrudnienia w podróży przepraszamy.",
        ],
    },
    "przejazd": {
        "nazwa": "Przejazd bez zatrzymania", "ipi": "VII.7.1 / 7.2",
        "zdania": [
            "Uwaga! {gdzie_przejazd} przejedzie pociąg, bez zatrzymania.",
            "Prosimy zachować ostrożność i odsunąć się od krawędzi peronu.",
        ],
    },
    # --- inne (VI, VII.8)
    "przesiadka": {
        "nazwa": "Przesiadki", "ipi": "VI.3",
        "zdania": [
            "{pociag}[[ ze stacji {ze}]] do stacji {do}, wjechał {gdzie_wjazd}.",
            "Podróżnych udających się w kierunku stacji {kierunek} prosimy o przejście na peron {nowy_peron_b} "
            "i zachowanie ostrożności w trakcie przesiadania.",
        ],
    },
    "dodatkowy": {
        "nazwa": "Dodatkowy pociąg", "ipi": "VI.8",
        "zdania": [
            "Informujemy, że dziś o godzinie {odj_ms}, odjedzie dodatkowy {pociag} do stacji {do}[[, przez {przez}]].",
            "Pociąg będzie podstawiony {gdzie_wjazd}.",
        ],
    },
    "najblizszy": {
        "nazwa": "Najbliższy pociąg do…", "ipi": "VII.8.1",
        "zdania": [
            "Informujemy, że najbliższy {pociag} do stacji {do}[[, przez {przez}]], odjedzie o godzinie {odj_ms} "
            "{gdzie_odjazd}.",
        ],
    },
    "kz_odcinek": {
        "nazwa": "Autobus komunikacji zastępczej na odcinku", "ipi": "VII.5.4",
        "zdania": [
            "Informujemy, że[[ z powodu {przyczyna}]] na odcinku {skr_od} – {skr_do} przewóz podróżnych "
            "realizowany jest autobusem komunikacji zastępczej, na podstawie ważnego biletu kolejowego.",
            "Za utrudnienia w podróży przepraszamy.",
        ],
    },
    "brak_gastronomii": {
        "nazwa": "Brak wagonu gastronomicznego", "ipi": "VII.3.3",
        "zdania": ["Informujemy, że dziś z przyczyn technicznych pociąg nie prowadzi wagonu gastronomicznego.",
                   "Za utrudnienia w podróży przepraszamy."],
    },
    "zmiana_zestawienia": {
        "nazwa": "Zmiana zestawienia (klasyczne wagony)", "ipi": "VII.3.4",
        "zdania": ["W dniu dzisiejszym pociąg zestawiony jest z klasycznych wagonów.", "Za utrudnienia przepraszamy."],
    },
    # --- komunikaty cykliczne
    "bagaz": {
        "nazwa": "Bezpieczeństwo – bagaż (cykliczny)", "ipi": "VII.7.4",
        "zdania": [
            "W trosce o swoje bezpieczeństwo, jeśli jesteś świadkiem podejrzanego zachowania lub widzisz "
            "porzucony bagaż, powiadom ochronę dworca[[ {miejsce_ochrony}]] lub Straż Ochrony Kolei – "
            "telefon 22 474 00 00.",
            "Bagaż pozostawiony bez opieki zostanie usunięty i może być zniszczony na koszt właściciela.",
        ],
    },
    "monitoring": {
        "nazwa": "Monitoring, patrole (cykliczny)", "ipi": "VII.7.5",
        "zdania": ["Informujemy, że w trosce o Państwa bezpieczeństwo, teren dworca i peronów może być "
                   "monitorowany lub patrolowany przez funkcjonariuszy Policji, Straży Ochrony Kolei lub "
                   "ochronę dworca."],
    },
    "zakaz_palenia": {
        "nazwa": "Zakaz palenia (cykliczny)", "ipi": "VII.8.4",
        "zdania": ["Szanowni Państwo! Informujemy, że na terenie całej stacji obowiązuje zakaz palenia wyrobów "
                   "tytoniowych i papierosów elektronicznych oraz spożywania alkoholu."],
    },
    "upal": {
        "nazwa": "Zagrożenie pogodowe – upał", "ipi": "VII.8.9",
        "zdania": ["Szanowni Państwo. W związku z wysokimi temperaturami prosimy o zaopatrzenie się w wodę do "
                   "picia przed rozpoczęciem podróży."],
    },
    "mroz": {
        "nazwa": "Zagrożenie pogodowe – mróz / wiatr", "ipi": "VII.8.10",
        "zdania": ["Szanowni Państwo. W związku z niskimi temperaturami prosimy o schronienie się w budynku "
                   "dworca do czasu przyjazdu pociągu."],
    },
    "wlasny": {
        "nazwa": "Własny tekst", "ipi": "",
        "zdania": ["{tekst}"],
    },
    # --- dopiski doklejane w miejscu {dopiski}
    "_skrocona": {"nazwa": "(dopisek) skrócona relacja", "ipi": "VII.5.5",
                  "zdania": ["Informujemy, że {przyczyna_lub_techn} pociąg kursuje w relacji skróconej"
                             "[[ od stacji {skr_od}]][[ do stacji {skr_do}]].",
                             "Za utrudnienia w podróży przepraszamy."]},
    "_sektory": {"nazwa": "(dopisek) sektory", "ipi": "VI.1",
                 "zdania": ["Uprzejmie prosimy o przejście do odpowiednich sektorów."]},
    "_rezerwacja_obowiazkowa": {"nazwa": "(dopisek) rezerwacja EIP", "ipi": "IV",
                                "zdania": ["Pociąg jest objęty obowiązkową rezerwacją miejsc, bilet należy nabyć "
                                           "przed rozpoczęciem podróży."]},
    "_rezerwacja": {"nazwa": "(dopisek) rezerwacja", "ipi": "V",
                    "zdania": ["Pociąg jest objęty rezerwacją miejsc."]},
    "_rezerwacja_1kl": {"nazwa": "(dopisek) rezerwacja 1 klasy", "ipi": "III",
                        "zdania": ["Wagony klasy pierwszej objęte są rezerwacją miejsc."]},
    "_sprostowanie": {"nazwa": "(dopisek) sprostowanie", "ipi": "§3 ust. 29",
                      "zdania": ["Uwaga, sprostowanie."]},
}

PRZYCZYNY = [
    "",
    "kradzieży elementów infrastruktury kolejowej",
    "awarii urządzeń sterowania ruchem",
    "awarii sieci trakcyjnej",
    "interwencji służb porządkowych",
    "interwencji służb medycznych",
    "wypadku z udziałem osoby postronnej",
    "wypadku na przejeździe kolejowym",
    "trudnych warunków atmosferycznych",
    "przyczyn niezależnych od PKP Polskie Linie Kolejowe",
]

WERSJA_KATEGORII = "ipi9-1"

# symbol kategorii handlowej -> jak to powiedzieć
#   mowa        – nazwa kategorii po słowie „pociąg”
#   przed       – przymiotnik przed słowem „pociąg” (Ipi-9: „Przyśpieszony pociąg Kolei Mazowieckich”)
#   regionalny  – można dodać nazwę przewoźnika (gdy na stacji ta kategoria ma >1 przewoźnika)
#   przewoznik_zawsze – nazwa przewoźnika zawsze (przyśpieszone wg wzoru I.1.7)
#   rezerwacja  – "obowiazkowa" (EIP), "tak" (cały skład), "1kl" (tylko 1 klasa), brak = bez dopisku
DOMYSLNE_KATEGORIE = {
    "_wersja": WERSJA_KATEGORII,
    "EIP": {"mowa": "Express InterCity Premium", "rezerwacja": "obowiazkowa"},
    "EIC": {"mowa": "Express InterCity", "rezerwacja": "tak"},
    "EC": {"mowa": "EuroCity", "rezerwacja": "tak"},
    "EN": {"mowa": "EuroNight", "rezerwacja": "tak"},
    "IC": {"mowa": "InterCity", "rezerwacja": "tak"},
    "TLK": {"mowa": "TLK", "rezerwacja": "tak"},
    "EX": {"mowa": "ekspresowy"},
    "MP": {"mowa": "międzynarodowy"},
    "IR": {"mowa": "interREGIO", "regionalny": True},
    "RE": {"mowa": "REGIOekspres", "regionalny": True},
    "RP": {"przed": "przyśpieszony", "mowa": "", "regionalny": True, "przewoznik_zawsze": True},
    "OSP": {"przed": "przyśpieszony", "mowa": "", "regionalny": True, "przewoznik_zawsze": True},
    "R": {"mowa": "osobowy", "regionalny": True},
    "REG": {"mowa": "osobowy", "regionalny": True},
    "OS": {"mowa": "osobowy", "regionalny": True},
    "KS": {"mowa": "osobowy", "regionalny": True},
    "KD": {"mowa": "osobowy", "regionalny": True},
    "KW": {"mowa": "osobowy", "regionalny": True},
    "KM": {"mowa": "osobowy", "regionalny": True},
    "ŁKA": {"mowa": "ŁKA", "regionalny": True},
    "ŁS": {"mowa": "ŁKA Sprinter", "regionalny": True},
    "SKM": {"mowa": "SKM", "regionalny": True},
    "S": {"mowa": "osobowy", "regionalny": True},
}

# symbole linii bez numeru, zapowiadane jak linie („pociąg RL”); linie z numerem (S9, R31, RE12)
# rozpoznawane są automatycznie, można też dodać "linia": true do wpisu w kategorie.json
LINIE_BEZ_NUMERU = {"RL"}

# litery w symbolach linii – jak je przeczytać
LITERY = {"A": "a", "B": "be", "C": "ce", "D": "de", "E": "e", "F": "ef", "G": "gie", "H": "ha", "I": "i",
          "J": "jot", "K": "ka", "L": "el", "Ł": "eł", "M": "em", "N": "en", "O": "o", "P": "pe", "R": "er",
          "S": "es", "Ś": "eś", "T": "te", "U": "u", "W": "wu", "X": "iks", "Y": "igrek", "Z": "zet"}


def wymowa_linii(sym: str) -> str:
    """„S9” → „es dziewięć”, „RE12” → „er e dwanaście”, „RL” → „er el”."""
    m = re.fullmatch(r"([A-ZŁŚ]+)(\d*)([a-zA-Z]?)", sym)
    if not m:
        return sym
    lit = " ".join(LITERY.get(c, c) for c in m.group(1))
    num = S.glowny(int(m.group(2))) if m.group(2) else ""
    suf = LITERY.get(m.group(3).upper(), m.group(3)) if m.group(3) else ""
    return " ".join(x for x in (lit, num, suf) if x)


# kod przewoźnika z API -> forma w dopełniaczu („pociąg osobowy Kolei Mazowieckich”)
DOMYSLNI_PRZEWOZNICY = {
    "IC": "PKP Intercity",
    "PR": "Polregio",
    "KM": "Kolei Mazowieckich",
    "KS": "Kolei Śląskich",
    "KD": "Kolei Dolnośląskich",
    "KW": "Kolei Wielkopolskich",
    "KML": "Kolei Małopolskich",
    "KMŁ": "Kolei Małopolskich",
    "LKA": "ŁKA",
    "ŁKA": "ŁKA",
    "SKM": "SKM",
    "SKMT": "SKM w Trójmieście",
    "WKD": "Warszawskiej Kolei Dojazdowej",
    "AR": "Arrivy",
    "ARV": "Arrivy",
    "RJ": "RegioJet",
    "LE": "Leo Express",
    "SKPL": "SKPL",
}

# zamiany tekstu tylko dla syntezatora (to, co widać w podglądzie, się nie zmienia)
DOMYSLNA_WYMOWA = {
    "TLK": "te el ka",
    "PKP": "pe ka pe",
    "SKM": "es ka em",
    "ŁKA": "eł ka a",
    "WKD": "wu ka de",
    "KZ": "ka zet",
    "PKM": "pe ka em",
    # angielskie nazwy – zapis fonetyczny, żeby Piper (i inne polskie głosy) czytał je jak lektor PKP
    "Intercity": "Intersiti",
    "InterCity": "Intersiti",
    "EuroCity": "Eurositi",
    "Eurocity": "Eurositi",
    "Express": "Ekspres",
    "22 474 00 00": "dwadzieścia dwa, czterysta siedemdziesiąt cztery, zero zero, zero zero",
}

DOMYSLNA_KONFIG = {
    "api_klucz": "",
    "stacja_id": "",
    "stacja_nazwa": "",
    # synteza
    "tts": "piper",                # piper | sapi | sapi32 | polly | edge | eleven | test
    "glos_piper": "pl_PL-plk-medium",
    "glos": "",
    "tempo": 0,
    "polly_region": "eu-central-1",
    "polly_klucz": "",
    "polly_sekret": "",
    "polly_silnik": "standard",    # standard = oryginalna IVONA Ewa
    "eleven_klucz": "",
    "eleven_model": "eleven_multilingual_v2",
    "eleven_stability": 0.35,
    "eleven_similarity": 0.75,
    "eleven_style": 0.0,
    "eleven_seed": "513",
    "tryb": "moduly",              # zdania | moduly (domyślnie moduły – składanie z gotowych nagrań)
    "dziennik": True,              # dane/dziennik/RRRR-MM-DD.txt – diagnostyka API, tablic i zapowiedzi
    "filtr_kat_tryb": "brak",      # Na żywo: brak | wyklucz | tylko – filtr kategorii / przewoźników
    "filtr_kat": [],
    "folder_nagran": "CSDIP",      # własny folder nagrań (podfolder dane/nagrania) – sprawdzany przed silnikiem
    "nagrania_wszedzie": True,     # szukaj nagrania frazy w całym dane/nagrania, nie tylko w folderze głosu
    "moduly_scalaj": True,         # moduły: stały tekst + drobne zmienne w jedną frazę (mniej plików i wywołań)
    "pauza_modul_ms": 60,
    "pauza_przecinek_ms": 180,
    "pauza_zdanie_ms": 450,
    "gong": True,
    "gong_plik": "",
    "wyswietlacze": True,          # Ipi-9 §3.18: z wyświetlaczami 1×, bez – 2× (pierwszy bez zwrotów grzeczn.)
    "pauza_powtorzenie_ms": 1500,
    "odstep_zapowiedzi_s": 3,      # cisza między kolejnymi zapowiedziami z kolejki
    "glosnosc_noc_proc": 60,       # Ipi-9 §3.9: 22:00–6:00 ciszej
    # treść
    "przez_ile": 3,
    "przewoznik": "auto",          # auto (Ipi-9 §3.19.2) | zawsze | nigdy
    "rezerwacja": True,
    "sektory": False,
    "jeden_peron": False,          # Ipi-9 §3.19.4
    "jeden_tor": False,
    "krok_opoznienia": 5,
    "wazne_stacje": "Główn, Centraln, Wschodni, Zachodni, Zdrój, Lotnisko",
    "miejsce_ochrony": "",
    # automat (Ipi-9 §3 ust. 10, 15–17)
    "auto_wjazd_min": 3,
    "auto_poczatkowa_min": 10,
    "peron_wczesniej_min": 5,      # tablice krawędziowe: pociąg przyjeżdżający – do tylu minut przed wjazdem, gdy tor wolny
    "peron_wczesniej_pocz_min": 30,  # … pociąg zaczynający bieg (podstawienie) – do tylu minut przed odjazdem
    "auto_odjazd_min": 1,
    "auto_odjazd_posrednia": True,
    "auto_postoj_min": 5,
    "auto_przejazd_min": 2,
    "auto_prog_opoznienia": 5,     # „powyżej 5 minut”
    "auto_waznosc_s": 120,         # zapowiedź z automatu czekająca w kolejce dłużej – pomijana
    "auto_odwolania": True,
    "auto_przejazdy": False,
    "auto_bagaz": False,
    "auto_monitoring": False,
    "auto_palenie": False,
    "auto_upal": False,
    "auto_mroz": False,
    "godziny_szczytu": "6-9, 14-18",
    "odswiezanie_s": 120,
    "tablice_port": 8513,
    "tablice_siec": False,
    "nie_wygaszaj": True,          # dopóki program działa – monitor nie gaśnie, komputer nie usypia
    "horyzont_min": 120,
}


def _wczytaj_json(nazwa, domyslne, wersja=None):
    os.makedirs(DANE, exist_ok=True)
    p = os.path.join(DANE, nazwa)
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                wynik = json.load(f)
        except Exception as e:                       # zepsuty plik – nie wywalamy programu
            print(f"Błąd w {p}: {e} – używam domyślnych")
            return copy.deepcopy(domyslne)
        if wersja and wynik.get("_wersja") != wersja:
            # stara wersja wzorów – odkładamy kopię i zapisujemy nowe
            kopia = p[:-5] + f".stare_{wynik.get('_wersja', 'v1')}.json"
            shutil.copy(p, kopia)
            print(f"{nazwa}: nowa wersja wzorów, stara kopia w {kopia}")
        else:
            if isinstance(domyslne, dict):
                pelne = copy.deepcopy(domyslne)
                pelne.update(wynik)
                return pelne
            return wynik
    with open(p, "w", encoding="utf-8") as f:
        json.dump(domyslne, f, ensure_ascii=False, indent=2)
    return copy.deepcopy(domyslne)


def zapisz_json(nazwa, dane):
    os.makedirs(DANE, exist_ok=True)
    with open(os.path.join(DANE, nazwa), "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=2)


class Zasoby:
    """Wszystko, co edytowalne: konfiguracja, szablony, kategorie, przewoźnicy, wymowa."""

    def __init__(self):
        self.przeladuj()

    def przeladuj(self):
        self.cfg = _wczytaj_json("konfiguracja.json", DOMYSLNA_KONFIG)
        if self.cfg.get("peron_wczesniej_min") == 30:     # dawna domyślna (liczona od odjazdu) – teraz 5 przed wjazdem
            self.cfg["peron_wczesniej_min"] = 5
        self.szablony = _wczytaj_json("szablony.json", DOMYSLNE_SZABLONY, WERSJA_SZABLONOW)
        self.kategorie = _wczytaj_json("kategorie.json", DOMYSLNE_KATEGORIE, WERSJA_KATEGORII)
        self.przewoznicy = _wczytaj_json("przewoznicy.json", DOMYSLNI_PRZEWOZNICY)
        self.wymowa = _wczytaj_json("wymowa.json", DOMYSLNA_WYMOWA)
        for k, v in DOMYSLNA_WYMOWA.items():          # nowe wpisy domyślne trafiają też do starszych plików
            self.wymowa.setdefault(k, v)

    def zapisz_cfg(self):
        zapisz_json("konfiguracja.json", self.cfg)

    def typy(self):
        return [k for k, v in self.szablony.items() if not k.startswith("_") and isinstance(v, dict)]


# ---------------------------------------------------------------- model zapowiedzi

@dataclass
class Zapowiedz:
    typ: str = "wjazd_posrednia"
    kategoria: str = ""            # symbol, np. IC, TLK, R
    kategoria_nazwa: str = ""      # pełna nazwa z API (gdy symbolu nie ma w kategorie.json)
    przewoznik: str = ""           # kod przewoźnika z API
    nazwa: str = ""                # nazwa pociągu, np. Sobieski
    numer: str = ""
    ze: str = ""
    do: str = ""
    przez: list = field(default_factory=list)
    tor: str = ""
    peron: str = ""
    nowy_tor: str = ""
    nowy_peron: str = ""
    przyjazd: str = ""             # "HH:MM"
    odjazd: str = ""
    opoznienie: int = 0            # minuty (surowe; zaokrągla silnik)
    przyczyna: str = ""
    kierunek: str = ""             # przesiadka / pociąg skomunikowany
    info: str = ""
    skr_od: str = ""
    skr_do: str = ""
    tekst: str = ""
    mow_przewoznika: bool = False
    sprostowanie: bool = False
    # zestawienie składu (Ipi-9 §3 ust. 19 pkt 8–9) – podawane w komunikatach o wjeździe:
    # [{"nr": "1-5", "gdzie": "poczatek|srodek|koniec", "sektor": "", "do": ""}, …]
    wagony: list = field(default_factory=list)
    kl1: str = ""                  # wagony 1. klasy objęte rezerwacją: poczatek / srodek / koniec
    kl1_sektor: str = ""
    przesylki: str = ""            # przesyłki konduktorskie – numer wagonu kierownika pociągu

    def jako_dict(self):
        return asdict(self)

    @classmethod
    def z_dict(cls, d):
        z = cls()
        for k, v in d.items():
            if hasattr(z, k):
                setattr(z, k, v)
        return z


# ---------------------------------------------------------------- zestawienie składu (wagony)

GDZIE_W_SKLADZIE = {"poczatek": "na początku składu pociągu", "srodek": "w środku składu pociągu",
                    "koniec": "na końcu składu pociągu"}


def numery_wagonow(spec: str):
    """„1-5, 8, 11–13, 20 do 22” → [(1, 5), (8, 8), (11, 13), (20, 22)] (posortowane)."""
    wyn = []
    for cz in re.split(r"[,;]+", (spec or "").strip()):
        for kaw in re.findall(r"\d{1,3}\s*(?:[-–]|do)\s*\d{1,3}|\d{1,3}", cz):
            m = re.fullmatch(r"(\d{1,3})\s*(?:[-–]|do)\s*(\d{1,3})", kaw)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                wyn.append((min(a, b), max(a, b)))
            else:
                wyn.append((int(kaw), int(kaw)))
    return sorted(wyn)


def opis_wagonow(spec: str, v=None):
    """(tekst, liczba_mnoga): „wagony od pierwszego do piątego”, „wagony numer osiem i dwanaście”,
    „wagon numer siedem”, „wagony od pierwszego do piątego oraz numer osiem”.
    v – funkcja zamieniająca wartość zmienną na pole wzoru (tryb modułów); bez niej zwykły tekst."""
    v = v or (lambda x: x)
    zak = numery_wagonow(spec)
    if not zak:
        return "", True
    czesci, pojedyncze = [], []

    def domknij():
        if pojedyncze:
            sl = [v(S.glowny(n)) for n in pojedyncze]
            czesci.append("numer " + (", ".join(sl[:-1]) + " i " + sl[-1] if len(sl) > 1 else sl[0]))
            pojedyncze.clear()
    for a, b in zak:
        if b - a >= 2:
            domknij()
            czesci.append(f"od {v(S.porzadkowy(a, 'm_dop'))} do {v(S.porzadkowy(b, 'm_dop'))}")
        else:
            pojedyncze += list(range(a, b + 1))
    if len(czesci) == 0 and len(pojedyncze) == 1:
        return f"wagon numer {v(S.glowny(pojedyncze[0]))}", False
    domknij()
    return "wagony " + " oraz ".join(czesci), True


def zdania_zestawienia(zp):
    """Zdania o zestawieniu składu wg Ipi-9 (wzory III i IV zał. 1) – do komunikatów o wjeździe.

    Zwraca (wzory zdań, pola): numery wagonów, sektory i stacje są polami, więc w trybie modułów
    stałe zwroty („znajdują się na początku składu pociągu”) nagrywa się raz, a nie dla każdego pociągu."""
    pola = {}

    def v(x):
        k = f"_zest{len(pola)}"
        pola[k] = x
        return "{" + k + "}"
    zdania = []
    grupy = []
    for g in zp.wagony or []:
        opis, mn = opis_wagonow(g.get("nr", ""), v)
        if not opis:
            continue
        if (g.get("do") or "").strip():
            opis += " do stacji " + v(g["do"].strip())
        if (g.get("sektor") or "").strip():
            opis += (" zatrzymują się" if mn else " zatrzymuje się") + " w sektorze " + v(g["sektor"].strip().upper())
        elif g.get("gdzie") in GDZIE_W_SKLADZIE:
            opis += (" znajdują się " if mn else " znajduje się ") + GDZIE_W_SKLADZIE[g["gdzie"]]
        else:
            continue
        grupy.append(opis)
    if grupy:
        zdania.append(", ".join(grupy) + ".")
    if (zp.kl1_sektor or "").strip():
        zdania.append("Wagony klasy pierwszej objęte są rezerwacją miejsc i zatrzymują się w sektorze "
                      + v(zp.kl1_sektor.strip().upper()) + ".")
    elif zp.kl1 in GDZIE_W_SKLADZIE:
        zdania.append(f"Wagony klasy pierwszej objęte są rezerwacją miejsc i znajdują się "
                      f"{GDZIE_W_SKLADZIE[zp.kl1]}.")
    nr = numery_wagonow(zp.przesylki)
    if nr:
        czyn = ("wydaje" if "koncowa" in zp.typ else
                "przyjmuje" if "poczatkowa" in zp.typ else "przyjmuje i wydaje")
        zdania.append(f"Przesyłki konduktorskie {czyn} kierownik pociągu, w wagonie numer {v(S.glowny(nr[0][0]))}.")
    return zdania, pola


def _czas(s):
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def jest_polregio(przewoznik):
    """PolRegio / Przewozy Regionalne / kod PR."""
    p = (przewoznik or "").strip().lower()
    return p in ("pr", "polregio", "przewozy regionalne") or "polregio" in p or "przewozy regionalne" in p


class Budowniczy:
    def __init__(self, zasoby: Zasoby):
        self.z = zasoby
        self.uwagi = []

    # --- pola
    def kat(self, zp):
        kat = self.z.kategorie.get(zp.kategoria) or self.z.kategorie.get((zp.kategoria or "").upper()) or {}
        if (zp.kategoria or "").strip().upper() == "R" and jest_polregio(zp.przewoznik):
            kat = dict(kat, mowa="Regio", regionalny=False)   # R Polregio – „pociąg Regio”, bez przewoźnika
        return kat

    def linia(self, zp: Zapowiedz) -> str:
        """Symbol linii zamiast kategorii: S9, R31, RE12, RL… → „pociąg S9”. Pusty, gdy to zwykła kategoria."""
        k = (zp.kategoria or "").strip().upper()
        if not k:
            return ""
        if re.fullmatch(r"[A-ZŁŚ]{1,3}\d{1,3}[a-zA-Z]?", k) or k.upper() in LINIE_BEZ_NUMERU \
                or self.kat(zp).get("linia"):
            return k
        return ""

    def pociag_tokeny(self, zp: Zapowiedz):
        """„pociąg InterCity Sobieski”, „pociąg osobowy Arrivy”, „przyśpieszony pociąg Kolei Mazowieckich”,
        a dla linii „pociąg S9”, „pociąg RL”."""
        lin = self.linia(zp)
        if lin:
            tok = [("txt", "pociąg"), lin]
            if self.z.cfg.get("przewoznik", "auto") == "zawsze" and zp.przewoznik:
                p = self.z.przewoznicy.get(zp.przewoznik, "")
                if p:
                    tok.append(p)
            if zp.nazwa:
                tok.append(zp.nazwa)
            return tok
        kat = self.kat(zp)
        tok = [("txt", (kat.get("przed", "") + " pociąg").strip())]
        mowa = kat.get("mowa", None)
        if mowa is None:
            mowa = zp.kategoria_nazwa or zp.kategoria
        if mowa:
            tok.append(mowa)
        if kat.get("regionalny") and zp.przewoznik:
            tryb = self.z.cfg.get("przewoznik", "auto")
            if tryb == "zawsze" or kat.get("przewoznik_zawsze") or (tryb == "auto" and zp.mow_przewoznika):
                if tryb != "nigdy" or kat.get("przewoznik_zawsze"):
                    p = self.z.przewoznicy.get(zp.przewoznik, "")
                    if p:
                        tok.append(p)
                    else:
                        self.uwagi.append(f"brak formy przewoźnika „{zp.przewoznik}” w przewoznicy.json")
        if zp.nazwa:
            tok.append(zp.nazwa)
        return tok

    @staticmethod
    def lista_stacji(st):
        st = [s for s in st if s]
        out = []
        for i, s in enumerate(st):
            if i:
                out.append(("p", ","))      # Ipi-9: stacje pośrednie po przecinku, bez „i” na końcu
            out.append(s)
        return out

    def gdzie(self, tor, peron):
        """Ipi-9 §3.19.4: przy jednym peronie bez nr peronu, przy jednym torze bez nr toru."""
        cfg = self.z.cfg
        tor = "" if cfg.get("jeden_tor") else tor
        peron = "" if cfg.get("jeden_peron") else peron
        tb, td, tm = (S.numer_toru(tor, p) for p in ("m_mian", "m_dop", "m_msc"))
        pm, pd = S.numer_toru(peron, "m_msc"), S.numer_toru(peron, "m_dop")

        def t(*x):
            return [("txt", e) if i % 2 == 0 else e for i, e in enumerate(x)]
        w = {}
        if tb and pm:
            w["wjazd"] = t("na tor", tb, "przy peronie", pm)
            w["stoi"] = t("na torze", tm, "przy peronie", pm)
            w["odjazd"] = t("z toru", td, "przy peronie", pm)
            w["przejazd"] = t("po torze", tm, "przy peronie", pm)
        elif tb:
            w["wjazd"], w["stoi"] = t("na tor", tb), t("na torze", tm)
            w["odjazd"], w["przejazd"] = t("z toru", td), t("po torze", tm)
        elif pm:
            w["wjazd"], w["stoi"] = t("przy peronie", pm), t("przy peronie", pm)
            w["odjazd"], w["przejazd"] = t("z peronu", pd), t("przy peronie", pm)
        else:                                       # wzory „na stację z jednym peronem i jednym torem”
            w["wjazd"], w["stoi"] = [("txt", "na stację")], [("txt", "przy peronie")]
            w["odjazd"], w["przejazd"] = [("txt", "ze stacji")], [("txt", "przez stację")]
        return w

    def pola(self, zp: Zapowiedz) -> dict:
        cfg = self.z.cfg
        p = {}
        p["pociag"] = self.pociag_tokeny(zp)
        p["ze"] = zp.ze
        p["do"] = zp.skr_do or zp.do
        przez = [x for x in zp.przez[: int(cfg.get("przez_ile", 3))] if x]
        if przez:
            p["przez"] = ([("txt", "stację")] if len(przez) == 1 else [("txt", "stacje"), ("p", ":")]) \
                + self.lista_stacji(przez)
        else:
            p["przez"] = ""
        for k, v in self.gdzie(zp.tor, zp.peron).items():
            p["gdzie_" + k] = v
        for nazwa, war, przyp in (("nowy_tor_b", zp.nowy_tor, "m_mian"), ("nowy_tor_ms", zp.nowy_tor, "m_msc"),
                                  ("nowy_peron_b", zp.nowy_peron, "m_mian"),
                                  ("nowy_peron_ms", zp.nowy_peron, "m_msc")):
            p[nazwa] = S.numer_toru(war, przyp)
        for nazwa, war in (("odj", zp.odjazd), ("przyj", zp.przyjazd)):
            c = _czas(war)
            p[nazwa] = S.godzina(*c, "z_mian") if c else ""
            p[nazwa + "_ms"] = S.godzina(*c, "z_msc") if c else ""
            if war and not c:
                self.uwagi.append(f"nie rozumiem godziny „{war}” (format GG:MM)")
        op = S.zaokraglij_opoznienie(int(zp.opoznienie or 0), int(cfg.get("krok_opoznienia", 5)))
        p["opozn"] = S.okolo_minut(op) if op else ""
        p["przyczyna"] = zp.przyczyna
        p["przyczyna_lub_techn"] = [("txt", "z powodu"), zp.przyczyna] if zp.przyczyna else \
            [("txt", "z przyczyn technicznych")]
        p["kierunek"] = zp.kierunek
        p["info"] = zp.info
        p["tekst"] = zp.tekst
        p["skr_od"] = zp.skr_od
        p["skr_do"] = zp.skr_do
        p["miejsce_ochrony"] = cfg.get("miejsce_ochrony", "")
        rez = self.kat(zp).get("rezerwacja")
        if rez is True:
            rez = "tak"
        klucz = {"obowiazkowa": "_rezerwacja_obowiazkowa", "tak": "_rezerwacja", "1kl": "_rezerwacja_1kl"}.get(rez)
        if cfg.get("rezerwacja") and klucz:
            p["rezerwacja"] = self._stale(" ".join(self.z.szablony.get(klucz, {}).get("zdania", [])))
        else:
            p["rezerwacja"] = ""
        return p

    def dopiski(self, zp: Zapowiedz):
        zdania = []
        if zp.skr_od or zp.skr_do:
            zdania += self.z.szablony.get("_skrocona", {}).get("zdania", [])
        if self.z.cfg.get("sektory") and "wjazd" in zp.typ:
            zdania += self.z.szablony.get("_sektory", {}).get("zdania", [])
        return zdania

    # --- renderowanie
    def buduj(self, zp: Zapowiedz, bez_grzecznosci=False):
        """Lista zdań (lista tokenów). bez_grzecznosci=True – wariant bez zwrotów „!”."""
        self.uwagi = []
        sz = self.z.szablony.get(zp.typ)
        if not isinstance(sz, dict):
            self.uwagi.append(f"brak szablonu „{zp.typ}”")
            return []
        p = self.pola(zp)
        zdania_src = []
        if zp.sprostowanie:
            zdania_src += self.z.szablony.get("_sprostowanie", {}).get("zdania", [])
        for z in sz["zdania"]:
            if z.strip() == "{dopiski}":
                zdania_src += self.dopiski(zp)
            else:
                zdania_src.append(z)
        # zestawienie składu – tylko w komunikatach o wjeździe, przed „Prosimy zachować ostrożność…”
        if "wjazd" in zp.typ:
            zest, pola_zest = zdania_zestawienia(zp)
            p.update(pola_zest)
            if zest:
                i = next((n for n, z in enumerate(zdania_src) if z.lstrip("!").startswith("Prosimy zachować")),
                         len(zdania_src))
                zdania_src[i:i] = zest
        wynik = []
        for z in zdania_src:
            if z.startswith("!"):
                z = z[1:]
                if bez_grzecznosci:
                    continue
            tok = self.renderuj_zdanie(z, p)
            if tok:
                wynik.append(tok)
        return wynik

    def renderuj_zdanie(self, z: str, p: dict):
        def pusty(v):
            return v in ("", None, []) or (isinstance(v, list) and not any(
                (x if isinstance(x, str) else (x[1] if x[0] != "p" else "")) for x in v))

        def opc(m):
            wnetrze = m.group(1)
            for nazwa in re.findall(r"\{(\w+)\}", wnetrze):
                if pusty(p.get(nazwa, "")):
                    return ""
            return wnetrze

        z = re.sub(r"\[\[(.*?)\]\]", opc, z)
        for nazwa in re.findall(r"\{(\w+)\}", z):
            if nazwa not in p:
                self.uwagi.append(f"nieznane pole {{{nazwa}}} w szablonie")
            elif pusty(p[nazwa]) and nazwa not in ("tekst", "rezerwacja"):
                self.uwagi.append(f"puste pole {{{nazwa}}}")
        tokeny = []
        czesci = re.split(r"\{(\w+)\}", z)
        for i, cz in enumerate(czesci):
            if i % 2 == 0:
                tokeny += self._stale(cz)
            else:
                v = p.get(cz, "")
                if isinstance(v, list):
                    for x in v:
                        if isinstance(x, tuple):
                            tokeny.append(x)
                        elif x:
                            tokeny.append(("var", x))
                elif v:
                    if cz in ("tekst", "info"):
                        tokeny += self._stale(v)        # dowolny tekst: dzielimy po interpunkcji
                    else:
                        tokeny.append(("var", v))
        out = []
        for t in tokeny:
            if t[0] == "p" and (not out or out[-1][0] == "p"):
                if out and t[1] in ".!?" and out[-1][1] == ",":
                    out[-1] = t
                continue
            out.append(t)
        if out and not any(t[0] != "p" for t in out):
            return []
        return out

    @staticmethod
    def _stale(tekst: str):
        tok = []
        for kawalek in re.split(r"([,.!?:;]|\s–\s?)", tekst):     # myślnik = pauza, nie osobne nagranie
            if kawalek.strip() == "–":
                tok.append(("p", "–"))
            elif kawalek in (",", ".", "!", "?", ":", ";"):
                tok.append(("p", kawalek))
            elif kawalek.strip():
                tok.append(("txt", kawalek.strip()))
        return tok


def tekst_zdania(tokeny) -> str:
    s = ""
    duza = True
    for typ, t in tokeny:
        if typ == "p":
            s += " –" if t == "–" else t
            duza = t in ".!?"
        else:
            if duza and t:
                t = t[0].upper() + t[1:]
            s += (" " if s else "") + t
            duza = False
    s = s.strip()
    if s and s[-1] not in ".!?":
        s += "."
    return s


def tekst_calosci(zdania) -> str:
    return " ".join(tekst_zdania(z) for z in zdania)


def wymow(tekst: str, wymowa: dict) -> str:
    """Zamiany ze słownika wymowy, tylko całe słowa."""
    for k in sorted(wymowa, key=len, reverse=True):
        v = wymowa[k]
        if not k or k.startswith("_") or not isinstance(v, str):
            continue
        tekst = re.sub(r"(?<![\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ])" + re.escape(k) + r"(?![\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ])", v, tekst)
    # moduł z samym symbolem linii („S9”) albo samą literą sektora („B”)
    if re.fullmatch(r"[A-ZŁŚ]{1,3}\d{1,3}[a-zA-Z]?|" + "|".join(LINIE_BEZ_NUMERU), tekst.strip()):
        return wymowa_linii(tekst.strip())
    if re.fullmatch(r"[A-Z]", tekst.strip()):
        return LITERY.get(tekst.strip(), tekst)
    tekst = re.sub(r"(sektorze\s+)([A-Z])(?![\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ])",
                   lambda m: m.group(1) + LITERY.get(m.group(2), m.group(2)), tekst)
    # symbol linii po słowie „pociąg”: „pociąg S9” → „pociąg es dziewięć”
    tekst = re.sub(r"([Pp]ociąg\s+)([A-ZŁŚ]{1,3}\d{1,3}[a-zA-Z]?|" + "|".join(LINIE_BEZ_NUMERU) +
                   r")(?![\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ])", lambda m: m.group(1) + wymowa_linii(m.group(2)), tekst)
    return tekst


# ---------------------------------------------------------------- moduły kanoniczne (tryb „moduły” + scalanie)
#
# Każda zmienna dostaje STAŁĄ frazę, niezależną od wzoru, w którym stoi: „na tor drugi”, „przy peronie
# pierwszym”, „o godzinie szesnastej”, „około piętnastu minut”, „pociąg osobowy”. Reszta tekstu wzoru
# („wjedzie”, „planowy przyjazd”) to osobne moduły, minuty i przewoźnik – osobne, stacje i nazwy – osobne.
# Dzięki temu ta sama informacja zawsze brzmi z tego samego pliku, a generator fraz zna całą listę.

# kotwica (koniec stałego tekstu) -> przypadek liczebnika (None – dowolna zmienna, np. kategoria)
KOTWICE = {
    "na tor": "m_mian", "na torze": "m_msc", "z toru": "m_dop", "po torze": "m_msc",
    "na peron": "m_mian", "przy peronie": "m_msc", "z peronu": "m_dop",
    "o godzinie": "z_msc", "godzina": "z_mian", "około": None,
}
KOTWICE_TOR = ("na tor", "na torze", "z toru", "po torze")
KOTWICE_PERON = ("na peron", "przy peronie", "z peronu")


def kotwice_pociagu(zasoby=None):
    """„pociąg” i „przyśpieszony pociąg” itp. (z kategorii) – kotwice dla kategorii pociągu."""
    k = {"pociąg"}
    for kat in (zasoby.kategorie.values() if zasoby else ()):
        if isinstance(kat, dict) and kat.get("przed"):
            k.add((kat["przed"] + " pociąg").strip())
    return k


def osobne_zapowiedzi(zp):
    """Elementy, które w trybie modułów zawsze są osobnymi nagraniami (stacje, nazwa pociągu)."""
    return {x.strip().lower() for x in
            [zp.ze, zp.do, zp.skr_od, zp.skr_do, zp.kierunek, zp.nazwa, *(zp.przez or []),
             *[(g or {}).get("do", "") for g in (zp.wagony or [])]] if x}


def moduly_zdania(zd, osobne=(), kotw_poc=("pociąg",)):
    """Zdanie (tokeny) -> [(tekst, rodzaj, pauza_po)]; rodzaj: "txt" (stały tekst wzoru), "zm" (kotwica +
    zmienna albo sama zmienna), "os" (stacja / nazwa – osobno). pauza_po: "m" (między modułami), "," lub "."."""
    out, buf = [], []
    kotw = sorted(list(KOTWICE) + list(kotw_poc), key=len, reverse=True)
    wz = re.compile(r"(?:^|\s)(" + "|".join(re.escape(k) for k in kotw) + r")$", re.I)

    def dodaj(t, rodzaj):
        t = t.strip()
        if t:
            out.append([t, rodzaj, "m"])

    def oproznij():
        if buf:
            dodaj(" ".join(buf), "txt")
            buf.clear()
    for typ, t in zd:
        if typ == "p":
            oproznij()
            if out:
                out[-1][2] = "." if t in ".!?" or out[-1][2] == "." else ","
            continue
        if t.strip().lower() in osobne:
            oproznij()
            dodaj(t, "os")
        elif typ == "txt":
            buf.append(t)
        else:
            tekst = " ".join(buf)
            buf.clear()
            m = wz.search(tekst)
            if m:
                dodaj(tekst[:m.start(1)], "txt")
                dodaj(m.group(1) + " " + t, "zm")
            else:
                dodaj(tekst, "txt")
                dodaj(t, "zm")
    oproznij()
    if out:
        out[-1][2] = "."
    return [tuple(x) for x in out]


# ---------------------------------------------------------------- lista fragmentów (tryb modułowy)

def lista_fragmentow(zasoby: Zasoby, stacje=(), max_tor=60, max_peron=15, max_opozn=300,
                     zapowiedzi=(), pomin=(), max_wagon=40, tory=(), perony=()):
    """Wszystkie fragmenty, z których tryb „moduly” skleja komunikaty: [(grupa, tekst)], bez powtórzeń.

    Grupy: stałe zwroty ze wzorów, pociąg i kategorie, przewoźnicy, tory/perony (wszystkie przypadki),
    godziny, minuty, opóźnienia, przyczyny, zestawienie składu, stacje.
    zapowiedzi – próbne komunikaty (np. ze wszystkich pociągów rozkładu): każdy element, jaki w nich
    wystąpi (nazwy pociągów, symbole linii, tory „2a”, kategorie z API…), trafia na listę.
    pomin – teksty, których nie dodawać (np. nazwy stacji przy „bez nazw stacji”)."""
    b = Budowniczy(zasoby)
    wynik, bylo = [], set()
    scal = zasoby.cfg.get("tryb") == "moduly" and zasoby.cfg.get("moduly_scalaj", True)
    kp = kotwice_pociagu(zasoby)

    pomin = {x.strip().lower() for x in pomin if x}

    def dodaj(grupa, t):
        t = (t or "").strip()
        if t and t not in bylo and t.lower() not in pomin:
            bylo.add(t)
            wynik.append((grupa, t))

    # 1. stałe zwroty: każde zdanie każdego wzoru, pola zastąpione znacznikiem
    zn = ("var", "\x00")
    pola = {k: [zn] for k in b.pola(Zapowiedz(typ="wlasny"))}
    for k, sz in zasoby.szablony.items():
        if not isinstance(sz, dict) or k == "wlasny":
            continue
        for z in sz.get("zdania", []):
            z = z.lstrip("!")
            bloki = re.findall(r"\[\[.*?\]\]", z)
            # każda kombinacja fragmentów opcjonalnych daje inne sąsiedztwo stałych zwrotów
            for maska in range(2 ** len(bloki)):
                w = z
                for i, bl in enumerate(bloki):
                    w = w.replace(bl, bl[2:-2] if maska >> i & 1 else "", 1)
                tok = b.renderuj_zdanie(w, pola)
                if scal:
                    for t, rodzaj, _ in moduly_zdania(tok, (), kp):
                        if rodzaj == "txt" and re.search(r"[^\W\d_]", t):
                            dodaj("zwroty", t)
                    continue
                for typ, t in tok:
                    if typ == "txt" and re.search(r"[^\W\d_]", t):
                        dodaj("zwroty", t)
    # zwroty siedzące w polach (gdzie, przez, przyczyna)
    for tor, peron in (("1", "1"), ("1", ""), ("", "1"), ("", "")):
        for v in b.gdzie(tor, peron).values():
            for x in v:
                if isinstance(x, tuple) and x[0] == "txt" and not (scal and x[1] in KOTWICE):
                    dodaj("zwroty", x[1])
    for t in ("stację", "stacje", "i", "z powodu", "z przyczyn technicznych"):
        dodaj("zwroty", t)

    # 1b. zestawienie składu (wzory III i IV) – stałe zwroty z każdego wariantu
    wz = []
    for gdzie in list(GDZIE_W_SKLADZIE) + [""]:
        for nr in ("1-5", "7", "3, 9", "1-3, 8"):
            for do in ("", "X"):
                wz.append({"nr": nr, "gdzie": gdzie or "poczatek", "sektor": "" if gdzie else "A", "do": do})
    for typ in ("wjazd_poczatkowa", "wjazd_koncowa", "wjazd_posrednia"):
        for kl1, sek in (("poczatek", ""), ("srodek", ""), ("koniec", ""), ("", "B")):
            zp = Zapowiedz(typ=typ, wagony=wz, kl1=kl1, kl1_sektor=sek, przesylki="5")
            zd, pz = zdania_zestawienia(zp)
            for z in zd:
                tok = b.renderuj_zdanie(z, {k: [zn] for k in pz})
                if scal:
                    for t, rodzaj, _ in moduly_zdania(tok, (), kp):
                        if rodzaj == "txt":
                            dodaj("zestawienie składu", t)
                    continue
                for typ_t, t in tok:
                    if typ_t == "txt":
                        dodaj("zestawienie składu", t)
    for n in range(1, max_wagon + 1):
        dodaj("zestawienie składu", S.glowny(n))
        dodaj("zestawienie składu", S.porzadkowy(n, "m_dop"))
    for lit in "ABCDEFGH":
        dodaj("zestawienie składu", lit)

    # 2. pociąg, kategorie, przewoźnicy
    for k, kat in zasoby.kategorie.items():
        if k.startswith("_") or not isinstance(kat, dict):
            continue
        linia = kat.get("linia") or re.fullmatch(r"[A-ZŁŚ]{1,3}\d{1,3}[a-zA-Z]?", k) or k in LINIE_BEZ_NUMERU
        if scal:
            if linia:
                dodaj("pociąg i kategorie", "pociąg " + k)
            elif kat.get("mowa"):
                dodaj("pociąg i kategorie", (kat.get("przed", "") + " pociąg " + kat["mowa"]).strip())
            else:
                dodaj("pociąg i kategorie", (kat.get("przed", "") + " pociąg").strip())
            continue
        if linia:
            dodaj("pociąg i kategorie", k)
        dodaj("pociąg i kategorie", (kat.get("przed", "") + " pociąg").strip())
        dodaj("pociąg i kategorie", kat.get("mowa"))
    dodaj("pociąg i kategorie", "pociąg Regio" if scal else "Regio")      # R Polregio
    for k, p in zasoby.przewoznicy.items():
        if not k.startswith("_"):
            dodaj("przewoźnicy", p)

    # 3. tory i perony we wszystkich przypadkach, w jakich występują we wzorach
    def tor_peron(war, kotwice, grupa="tory i perony"):
        for k in kotwice:
            v = S.numer_toru(war, KOTWICE[k])
            if v:
                dodaj(grupa, f"{k} {v}" if scal else v)
    for n in range(1, max_tor + 1):
        tor_peron(str(n), KOTWICE_TOR)
    for n in range(1, max_peron + 1):
        tor_peron(str(n), KOTWICE_PERON)

    # 4. godziny („o godzinie dwunastej”, „godzina dwunasta”) i minuty
    for h in range(24):
        for k in ("o godzinie", "godzina"):
            g = S.godzina(h, 0, KOTWICE[k])[0]
            dodaj("godziny", f"{k} {g}" if scal else g)
    for m in range(60):
        dodaj("minuty", S.godzina(1, m)[1])

    # 5. opóźnienia „około … minut”
    krok = int(zasoby.cfg.get("krok_opoznienia", 5) or 5)
    for m in range(krok, max_opozn + 1, max(1, krok)):
        dodaj("opóźnienia", ("około " if scal else "") + S.okolo_minut(m))

    # 6. przyczyny, 7. stacje
    for p in PRZYCZYNY:
        dodaj("przyczyny", p)
    for s in stacje:
        dodaj("stacje", s)

    # 7b. tory i perony z rozkładów (np. „2a”, „101”, „IV”) we wszystkich przypadkach
    for war in tory:                     # tory – tylko formy torowe, perony – tylko peronowe
        tor_peron(war, KOTWICE_TOR)
    for war in perony:
        tor_peron(war, KOTWICE_PERON)

    # 8. wszystko, co wystąpi w próbnych komunikatach (pociągi z rozkładu)
    stacje_l = {s.lower() for s in stacje}
    for zp in zapowiedzi:
        try:
            zdania = b.buduj(zp) + b.buduj(zp, bez_grzecznosci=True)
        except Exception:
            continue
        for war in (zp.tor, zp.nowy_tor):     # tor może się zmienić w trakcie dnia
            tor_peron(war, KOTWICE_TOR)
        for war in (zp.peron, zp.nowy_peron):
            tor_peron(war, KOTWICE_PERON)
        nazwy_st = {x.strip().lower() for x in [zp.ze, zp.do, zp.skr_od, zp.skr_do, zp.kierunek, *(zp.przez or [])] if x}
        if scal:
            os_ = osobne_zapowiedzi(zp)
            for zd in zdania:
                for t, rodzaj, _ in moduly_zdania(zd, os_, kp):
                    tl = t.strip().lower()
                    if tl in nazwy_st or tl in stacje_l:
                        dodaj("stacje", t)
                    elif zp.nazwa and tl == zp.nazwa.strip().lower():
                        dodaj("nazwy pociągów", t)
                    elif rodzaj == "txt":
                        dodaj("zwroty", t)
                    else:
                        dodaj("pociągi z rozkładu", t)
            continue
        for zd in zdania:
            for typ_t, t in zd:
                if typ_t == "p":
                    continue
                if t.strip().lower() in nazwy_st or t.strip().lower() in stacje_l:
                    dodaj("stacje", t)
                elif typ_t == "txt":
                    dodaj("zwroty", t)
                elif zp.nazwa and t.strip() == zp.nazwa.strip():
                    dodaj("nazwy pociągów", t)
                else:
                    dodaj("pociągi z rozkładu", t)
    return wynik
