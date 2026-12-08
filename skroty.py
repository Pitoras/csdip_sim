"""Skróty nazw stacji na wyświetlaczach (Główny → Gł., Wielkopolski → Wlkp. …).

Zamieniane są tylko całe wyrazy, ze wszystkimi końcówkami (Wielkopolski / Wielkopolska / Wielkopolskie),
a wielkość liter skrótu idzie za oryginałem: „WIELKOPOLSKIE” → „WLKP.”, „Wielkopolskie” → „Wlkp.”."""
import re

_LIT = "A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźżÄÖÜäöü"
_WZORY = [
    ("GŁÓWN(?:Y|A|E)", "GŁ."), ("CENTRALN(?:Y|A|E)", "CENTR."), ("WSCHODNI(?:A|E)?", "WSCH."),
    ("ZACHODNI(?:A|E)?", "ZACH."), ("POŁUDNIOW(?:Y|A|E)", "PŁD."), ("PÓŁNOCN(?:Y|A|E)", "PŁN."),
    ("WIELKOPOLSK(?:I|A|IE)", "WLKP."), ("MAZOWIECK(?:I|A|IE)", "MAZ."), ("UZDROWISKO", "UZDR."),
]
SKROTY = [(re.compile(rf"(?<![{_LIT}]){w}(?![{_LIT}])", re.IGNORECASE), s) for w, s in _WZORY]


def _jak(oryg, skrot):
    if oryg.isupper():
        return skrot
    if oryg[:1].isupper():
        return skrot[:1] + skrot[1:].lower()
    return skrot.lower()


def zamien(txt, para):
    wzor, skrot = para
    return wzor.sub(lambda m: _jak(m.group(0), skrot), txt)


def kolejne(txt):
    """Tekst po kolejnych skrótach (po jednym rodzaju naraz) – do skracania „aż się zmieści”."""
    for para in SKROTY:
        nowy = zamien(txt, para)
        if nowy != txt:
            txt = nowy
            yield txt


def wszystkie(txt):
    for para in SKROTY:
        txt = zamien(txt, para)
    return txt
