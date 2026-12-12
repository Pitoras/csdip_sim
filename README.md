# CSDIP Sim

Autor: **Piotr Lenartowicz – Pitoras**. Kod otwarty na licencji z pliku [`LICENSE`](LICENSE): można używać, zmieniać i rozpowszechniać za darmo, pod warunkiem że nie usuwa się danych autora i nie sprzedaje programu. Projekt hobbystyczny, niezwiązany z PKP PLK S.A.

Program do zapowiedzi megafonowych na polskich stacjach. Wzory komunikatów i zasady ich wygłaszania są zgodne z **„Wytycznymi w sprawie informacji głosowej Ipi-9”** (PKP PLK, zał. nr 5 do uchwały 761/2019, załącznik nr 1). Dane o pociągach pochodzą z Otwartych Danych Kolejowych PKP PLK, a mówi **własny głos CSDIP** – neuronowy syntezator Piper dołączony do programu, działający offline – albo inny syntezator do wyboru (IVONA Ewa przez Amazon Polly lub SAPI, Edge, ElevenLabs).

## Pliki

| Plik | Co robi |
|---|---|
| `CSDIP Sim.pyw` | uruchamia program |
| `LICENSE` | licencja (PL + EN) |
| `wersja.py`, `CHANGELOG.md` | numer wersji i lista zmian |
| `app.py` | główne okno: formularz zapowiedzi, menu, Ustawienia, Biblioteka nagrań |
| `engine.py` | wzory Ipi-9, kategorie, przewoźnicy, budowanie tekstu |
| `slowa.py` | liczebniki i godziny („na tor czwarty”, „z toru czwartego”, „o godzinie dwunastej”) |
| `tts.py` | synteza mowy, cache, własne nagrania |
| `audio.py` | WAV, gong, sklejanie, odtwarzanie |
| `live.py` | API PKP PLK, tablica stacji, planer automatu (§3 Ipi-9) |
| `live_ui.py` | okno „Na żywo” |
| `tablice.py` | lokalny serwer tablic odjazdów/przyjazdów + dane JSON |
| `web/` | tablice: `klapki.html` (Solari), `led.html` (LED RGB, moduły 96×64), `lcd.html` (LCD) |

## Uruchomienie

1. Python 3.10+ (Windows: zwykły instalator z python.org, ma tkinter).
2. `pip install -r requirements.txt` (piper-tts to głos CSDIP; boto3, edge-tts i miniaudio są potrzebne tylko do tych silników).
   Model głosu CSDIP jest w repozytorium, w folderze `piper/`.
3. Odpal `CSDIP Sim.pyw`.

Przy pierwszym starcie powstaje folder `dane/` ze wszystkimi plikami do edycji.

## Główne okno

Układ jest taki sam jak w wersji DB:
- **Po lewej** wybierasz wzór, pogrupowany jak w Ipi-9 (z numerem wzoru).
- **W środku** są parametry: tor i peron, godziny, opóźnienie (od razu widać „około … minut”), przyczyna, nowy tor/peron, skrócona relacja, „Uwaga, sprostowanie”.
- **Po prawej** jest pociąg: kategoria, przewoźnik, nazwa, stacja początkowa i docelowa, stacje „przez”.
- **Na dole** jest podgląd tekstu i lista fragmentów do syntezy. Czerwone fragmenty trzeba jeszcze wygenerować, zielone są w pamięci, niebieskie to własne nagrania. Dwuklik odtwarza fragment.
- **Menu Plik:** wczytywanie i zapisywanie zapowiedzi, zapis do WAV, Biblioteka nagrań, Ustawienia.
- **Zakładka Tablice:** własny rozkład jazdy (dane lokalne) – tablice, szachownica i AUTOMAT zapowiedzi bez API.
- **Menu Na żywo** otwiera tablicę z API, automat i filtr kategorii (np. bez SKM albo tylko SKM).

## Klucz API PLK (darmowy)

1. Wejdź na https://pdp-api.plk-sa.pl/ i wypełnij wniosek. Potwierdź e-mail. Klucz działa po akceptacji przez PLK, która przychodzi mailem.
2. W oknie **Na żywo** wpisz klucz, kliknij **Pobierz listę stacji** (1 zapytanie), wybierz stację i kliknij **Wczytaj tablicę**.
3. Limit pakietu Basic to 100 zapytań/h i 1000/dobę. Rozkład pobierany jest raz na dobę (z cache na dysku), opóźnienia co 120 s.
4. **Peron i tor są w API tylko planowe.** Zmianę toru zapowiadasz ręcznie (wzór VI.4 albo VII.1.8).
5. „Zapisz odpowiedź API…” zapisuje surowe dane do diagnozy.

## Automat (Ipi-9 §3)

| Co | Kiedy |
|---|---|
| Wjazd | 2–5 min przed przyjazdem (domyślnie 3); na stacji początkowej 10 min przed odjazdem |
| Postój | gdy trwa dłużej niż 5 min, powtarzany co 5 min |
| Odjazd | 0,5–2 min przed (domyślnie 1); na pośredniej tylko przy postoju ≥ 5 min; na końcowej tylko wjazd |
| Przejazd bez zatrzymania | 1–2 min przed (opcja) |
| Opóźnienie > 5 min | 10 i 5 min przed planowym przyjazdem, o planowej godzinie, o planowym odjeździe przy postoju > 5 min, potem przy zmianie opóźnienia i 5 min przed upływem podanego czasu; zaokrąglenie do 5 min |
| Odwołanie | 10 i 5 min przed oraz o planowej godzinie (wg stacji początkowej, pośredniej albo końcowej) |
| Komunikaty cykliczne (opcje) | bagaż i monitoring co ok. 60 min w szczycie i 120 min poza nim, zakaz palenia co 120 min, mróz co 30 min, upał 15 min przed wjazdem |

Dalej obowiązują te zasady:
- **Wyświetlacze (§3 ust. 18):** jeśli stacja je ma, komunikat leci raz w pełnej treści. Bez wyświetlaczy leci dwa razy, a pierwszy raz bez „Prosimy zachować ostrożność…” i „Życzymy Państwu…”.
- **Priorytety (§3 ust. 30):** wjazd i odjazd mają pierwszeństwo przed resztą.
- **Noc (§3 ust. 9):** między 22:00 a 6:00 jest ciszej, głośność ustawisz w procentach.
- **Przewoźnik (§3 ust. 19 pkt 2):** nazwa pada tylko wtedy, gdy pociągi tej samej kategorii na stacji obsługuje więcej niż jeden przewoźnik.
- **Jeden peron albo tor (§3 ust. 19 pkt 4):** program mówi „wjedzie na stację”, „stoi przy peronie”, „odjedzie ze stacji”.
- **Typy postojów (§3 ust. 27–28):** pociągi z postojem tylko dla wysiadających i tylko dla wsiadających poznaje po nazwie typu postoju z API. Typy z rozkładu zapisują się w dzienniku.

## Głos CSDIP (Piper) – zalecany

Od wersji 1.5.0 program ma **własny głos zapowiedzi – CSDIP**. To neuronowy model syntezy mowy
(Piper, `pl_PL-plk-medium`) przygotowany pod zapowiedzi stacyjne:

- działa **lokalnie i offline** – bez kont, kluczy API, internetu i opłat,
- jest **dołączony do programu** (folder `piper` obok exe / w repozytorium) i włączony domyślnie przy pierwszym uruchomieniu,
- słownik wymowy (`dane/wymowa.json`) ma wpisy dobrane pod ten głos (np. PKM, Intersiti, Eurositi).

**Zalecana konfiguracja** (Ustawienia → Synteza mowy → „Ustaw zalecane”): silnik Piper, tryb modułów,
„Przed syntezą szukaj gotowych nagrań”, własny folder nagrań `CSDIP`. Dzięki temu gotowe nagrania
(np. z [paczek zapowiedzi](#gotowe-paczki-zapowiedzi-stacyjnych)) mają pierwszeństwo, a Piper dogrywa tylko brakujące fragmenty.

Własne modele Piper – pary `NAZWA.onnx` + `NAZWA.onnx.json` – wrzuca się do `dane/piper`
i wybiera przyciskiem „Wykryj głosy”. Ze źródeł potrzebny jest pakiet `piper-tts`.

## Inne silniki mowy (IVONA Ewa i spółka)

Ewa z dworców to głos IVONA. Amazon kupił IVONĘ i ten sam głos udostępnia dziś w Amazon Polly jako „Ewa” (silnik standard).

| Silnik | Co trzeba mieć |
|---|---|
| **Piper – głos CSDIP (zalecany)** | Nic – model jest w zestawie. Opis wyżej. |
| **Amazon Polly – Ewa** | **To jest właściwa IVONA Ewa.** Potrzebne konto AWS i klucz IAM z `polly:SynthesizeSpeech`, silnik `standard`. |
| **Głosy Windows (SAPI)** | Tylko to, co masz zainstalowane w systemie. Zwykle są to głosy Microsoftu (Paulina), a **nie** Ewa. IVONA pojawi się tu tylko wtedy, gdy masz zainstalowany głos IVONA 2 Ewa (SAPI5). |
| **Głosy Windows 32-bit** | To samo, ale przez 32-bitowy PowerShell, bo starsze instalki IVONA rejestrują się tylko dla 32 bitów. |
| **Edge TTS** | Darmowy, online (Zofia/Marek). |
| **ElevenLabs – Franek** | Klucz API ElevenLabs (Ustawienia albo `dane/elevenlabs_klucz.txt`, albo zmienna `ELEVEN_API_KEY`). „Wykryj głosy” pobiera głosy z konta i sam wybiera Franka. Model, stabilność, podobieństwo, styl i seed ustawisz w Ustawieniach. Każdy tekst idzie do API raz, potem leci z cache; zmiana modelu lub ustawień głosu generuje fragmenty od nowa. |
| **Test – piski** | Do sprawdzania programu bez syntezatora. |

Tryby syntezy:
- **zdania:** całe zdania, naturalna intonacja.
- **moduly:** każdy element osobno, potem sklejane. W Bibliotece nagrań jest przycisk do wygenerowania nazw wszystkich stacji naraz.

Każdy fragment generuje się tylko raz i trafia do `dane/nagrania/<głos i ustawienia>/<tekst>.wav` – czytelnie
podpisany, np. `dane/nagrania/eleven – Franek (eleven_v4, …)/do stacji.wav` (stary `dane/cache/` przenosi się sam
przy pierwszym użyciu). Zmiana głosu, modelu czy ustawień = osobny folder. Plik `dane/nagrania/<tekst>.wav` (np. `Kraków Główny.wav`) zastępuje syntezę tego tekstu. Zamiany wymowy są w `dane/wymowa.json` (np. TLK → „te el ka”, telefon SOK słownie).

## Pliki do edycji (`dane/`)

- `szablony.json`: wzory. `{pole}` to dane, `[[ … ]]` to fragment opcjonalny, a `!` na początku zdania oznacza zwrot grzecznościowy/ostrzegawczy. Szablon możesz dopisać pod własnym kluczem, pojawi się w grupie „Własne szablony”.
- `kategorie.json`: wymowa kategorii, przymiotnik („przyśpieszony”), przewoźnik, rezerwacja (`obowiazkowa` dla EIP, `tak`, `1kl`).
- `przewoznicy.json`: kod przewoźnika → forma w dopełniaczu („Kolei Mazowieckich”, „Arrivy”).
- `konfiguracja.json`: ustawienia.

Gdy wyjdzie nowa wersja wzorów w programie, stary `szablony.json` / `kategorie.json` zostaje zachowany jako kopia `*.stare_*.json`.

Nie ma jeszcze wzorów wielogrupowych i z położeniem wagonów (API ich nie podaje), ani wersji angielskiej, niemieckiej i rosyjskiej (załączniki 2–4).

## Tablice odjazdów i przyjazdów

**W oknie programu** (menu *Tablice → Tablica w oknie*, potrzebny `pillow`): klapkowa, LED, LCD albo FlipDot do
wyboru w pasku okna, tam też liczba wierszy, wierszy na moduł, liczba modułów i prędkość.

- **Klapkowa** – „przez” to jedna stacja: najważniejsza (wg „stacji ważnych” z ustawień), a bez ważnych
  środkowa; długa nazwa zawija się na drugą linijkę klapki. Zegar Pragotron można wyłączyć („zegar” w pasku).
- **LED** – jednolita matryca bez widocznych styków modułów; odjazdy na niebieskim, przyjazdy na zielonym,
  wiersze naprzemiennie jaśniejsze i ciemniejsze.
- **FlipDot** – tablica z obrotowych kropek (wzór: Gdańsk, Kraków Główny): kolumny godzina / stacja / przez /
  pociąg, peron, kropkowy zegar, nadruk na obudowie. Każda kolumna to osobna matryca: godzina (duże cyfry,
  minuty małe u góry), stacja (czcionka z arkusza Pixel), „przez” i pociąg (5×7, pociąg biały), peron.
  Zmiana treści idzie falą od lewej do prawej, najwyżej 4 wiersze naraz. Odjazdy żółtozielone, przyjazdy białe;
  opóźnienie w kolumnie „przez” („OPÓŹN. 50 minut”). F11 lub
dwuklik – pełny ekran, Esc – wyjście. Można otworzyć kilka okien (np. odjazdy i przyjazdy na dwóch
monitorach). Ustawienia zapisują się w `dane/tablice_okno.json`.

**Dźwięk klapek** (okno programu): przełącznik „dźwięk” i głośność w pasku tablicy klapkowej. Na Windows gra
przez MCI (nie przerywa zapowiedzi), z zainstalowanym `sounddevice` – przez osobny strumień audio.

**Tryb dzielony** (pasek okna: „Odj.+Przyj.”): odjazdy i przyjazdy w jednym oknie, obok siebie albo jedna
pod drugą (wybór „układ”).

**Tablica peronowa** („Peronowa”) – wyświetlacz krawędziowy dla wybranego peronu i toru:
- **TFT** – Ipi-6 § 10 ust. 14 (Full HD 16:9, zegar analogowy po prawej / lewej / bez),
- **LED** – Ipi-6 § 10 ust. 13 (matryca 512×256 pikseli),
- **LCD** – starsze wyświetlacze z modułów 96×64 (dwa rzędy modułów),
- **LCD 1W** – jednowierszowy wyświetlacz LCD (Kraków Lotnisko, Wieliczka): zegar analogowy, godzina i stacja,
  „przez/via”, numer pociągu, pasek z opóźnieniem, po prawej symbol pociągu albo opóźnienie,
- **Led-Matrix** – wskaźnik z czerwonych diod (Kraków Główny): godzina, stacja i kategoria; stacje pośrednie
  (przewijane) i nazwa pociągu; „Opóźniony … min” i zegar,
- **klapkowa** – wskaźnik peronowy Solari (stacja, kategoria, „przez”, godzina, zegar).
Na obudowie każdej tablicy peronowej: „peron N / platform” i „tor N / track”.
Treść wg rysunków 5 i 6 Ipi-6. „Pokaż: pociąg przy peronie” – pociąg widać, gdy wjeżdża i dopóki stoi;
„kilka najbliższych” – trzy najbliższe odjazdy z toru (wyświetlacze kat. B i B-).

**Szachownica tablic** (menu *Tablice → Szachownica tablic*): okno podzielone na siatkę (wiersze × kolumny).
W trybie „edycja” kliknięcie pola otwiera okienko: rodzaj (odjazdy / przyjazdy / peronowa / **zegar** – klapkowy
Pragotron albo analogowy), styl, ile kolumn i wierszy zajmuje oraz ustawienia. Tablicę przenosi się
przeciągnięciem myszą albo strzałkami w okienku (pole zajęte przez tablicę tej samej wielkości – zamiana). Układy zapisują się w `dane/szachownica.json` – osobno
dla każdej stacji („Zapisz dla stacji”) i jeden domyślny. Z zaznaczonym „zmieniaj razem ze stacją” wybór stacji
w oknie „Na żywo” wczytuje jej układ (stacja bez układu – domyślny).

**Monitor nie gaśnie**, dopóki program działa (Ustawienia → Tablice: „Nie wygaszaj monitora…”).

**Logotypy przewoźników regionalnych** na tablicy klapkowej: pliki `dane/logotypy/<KOD>.png`
(np. `KS.png`, `KM.png`, `PR.png` – szczegóły w `dane/logotypy/CZYTAJ.txt`). Bez pliku – tabliczka z napisem.

**W przeglądarce** (menu *Tablice → W przeglądarce*) – te same tablice jako strony z wbudowanego serwera,
przydatne na innym komputerze w sieci:

Menu **Tablice** otwiera tablice z własnego rozkładu (zakładka „Tablice”), a przycisk „🖥 Tablice” w oknie
Na żywo – tablice z danymi z API. Dwuklik = pełny ekran (np. na drugim monitorze).

| Tablica | Jak działa |
|---|---|
| **Klapkowa (Solari)** | Klapki przewracają się z góry na dół, zawsze w przód alfabetu, 3 znaki/s; wiersze aktualizują się po jednym. Moduły słowne (przewoźnik, „przez”) mają własny pierścień nazw ułożony alfabetycznie. Kliknięcie włącza stukot klapek. |
| **LED** | Matryca RGB z modułów 96×64 px (3 pociągi na moduł), widoczne pojedyncze diody i łączenia modułów; biały tekst na niebieskim, opóźnienie na czerwonym tle (jak w katalogu CSDIP); płynne przewijanie stacji pośrednich. |
| **LCD** | Monochromatyczne panele 96×64 (białe na niebieskim), inna czcionka, bez półtonów; tekst przesuwa się o 1 px co 0,5 s; zegar na obudowie. |

Nagłówek „Odjazdy” jest żółty, „Przyjazdy” biały – jak w Ipi-6 (§9). Parametry w adresie: `panele`, `bloki`, `s`
(wielkość diody), `v` (LED, px/s), `krok` (LCD, ms/px), `wiersze`, `szybkosc` (klapki). Strona `/` ma spis tablic.
Ustawienia → „Tablice dostępne z innych komputerów” pozwala otworzyć tablicę na innym urządzeniu w sieci
(Plik → Tablice → Kopiuj adresy).

## Program jako exe (Windows)

1. Zainstaluj Pythona 3.10+ z python.org (z zaznaczonym „tcl/tk” i „Add python.exe to PATH”).
2. Uruchom `pakuj_exe.bat` – zainstaluje biblioteki i PyInstaller, zbuduje `dist\CSDIP Sim.exe`.
3. Exe można przenieść gdziekolwiek; obok siebie tworzy folder `dane\` (ustawienia, nagrania, logotypy).

Gotowa paczka `_exe.zip` z wydania zawiera folder `piper` z głosem CSDIP – trzymaj go obok exe.
Przy własnym buildzie `pakuj_exe.bat` też kopiuje `piper` do `dist`.

Głos IVONA nie jest wbudowany w exe – program korzysta z głosów zainstalowanych w Windows (SAPI),
więc IVONA 2 Ewa musi być zainstalowana i aktywowana na danym komputerze.

## Generowanie fraz z wyprzedzeniem

*Plik → Generuj frazy…* (albo przycisk w Bibliotece): wszystkie frazy, frazy dla wybranej stacji, frazy bez nazw
stacji albo same nazwy stacji. Celem jest „wygeneruj raz, potem wszystko z dysku”, więc lista obejmuje:

- stałe zwroty ze wszystkich wzorów (każdy wariant fragmentów opcjonalnych),
- „pociąg” + kategorie, symbole linii z `kategorie.json`, przewoźników,
- tory 1–60 i perony 1–15 we wszystkich przypadkach, godziny, minuty, opóźnienia, przyczyny,
- zestawienie składu: stałe zwroty wzorów III i IV, numery wagonów 1–40, sektory A–H,
- wszystko, co padnie w zapowiedziach pociągów z rozkładu: program „na sucho” buduje każdy komunikat
  automatu (wjazd, stoi, odjazd, opóźnienie, odwołanie, przejazd; o czasie i z opóźnieniem) dla każdego
  pociągu i zbiera nazwy pociągów, symbole linii (S9, RL, SKA2…), kategorie z API, tory typu „2a” czy „101”
  i stacje. Dla wybranej stacji to jej rozkład; dla „wszystkie” i „bez nazw stacji” – rozkład całego
  kraju z API (opcja w oknie generatora, pobierany raz dziennie) oraz rozkłady zapisane w `dane/rozklad`.

Gotowe nagrania są szukane w całym `dane/nagrania`: najpierw w folderze bieżącego głosu, potem w folderach
o tej samej nazwie głosu (np. `sapi32 – Ewa` przy `sapi – Ewa`), potem w każdym innym podfolderze
(np. przeniesionym z innego komputera). Nazwa pliku = tekst frazy, wielkość liter bez znaczenia; pliki
dorzucone w trakcie pracy są widoczne od razu. Wyłączysz to w Ustawieniach („Szukaj gotowych nagrań…”).

Symbol linii jako osobny moduł („S9”) i litera sektora („B”) są wymawiane poprawnie („es dziewięć”, „be”).
Przy scalaniu modułów każda zmienna ma zawsze tę samą frazę („na torze drugim”, „przy peronie pierwszym”,
„o godzinie szesnastej”, „około piętnastu minut”, „pociąg osobowy”), a generator tworzy dokładnie te
moduły. Przed startem program pyta o potwierdzenie
(ile fraz i znaków, jakim głosem), w trakcie pokazuje pasek postępu i czas do końca; można przerwać.

## Gotowe paczki zapowiedzi stacyjnych

Nie chcesz generować wszystkiego samodzielnie? W wydaniu
**[v1.2.0 → Assets](https://github.com/Pitoras/csdip_sim/releases/tag/v1.2.0)** są dwie paczki gotowych
plików .wav do składania zapowiedzi:

- `CSDIP_paczka_nagran.7z` – wygenerowana na podstawie TTS PKP PLK,
- `IVONA_paczka_nagran.7z` – wygenerowana programem IVONA.

Rozpakuj **jedną** z nich do `dane/nagrania` (obok programu / exe) i wybierz jej folder w Ustawieniach
→ „Własny folder nagrań”: zapowiedzi będą składane najpierw z paczki, a brakujące frazy – z folderu
wybranego silnika albo dogenerowane jego głosem.

> **Uwaga:** w `dane/nagrania` powinien być tylko jeden folder z paczką zapowiedzi – program szuka gotowych
> nagrań we wszystkich podfolderach, więc przy dwóch paczkach głosy mogą się mieszać. (Można to też wyłączyć
> w Ustawieniach: „Szukaj gotowych nagrań…”).
