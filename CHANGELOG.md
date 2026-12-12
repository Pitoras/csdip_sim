# Zmiany w CSDIP Sim

Numeracja: MAJOR.MINOR.PATCH – MINOR to nowe funkcje, PATCH to same poprawki.
Każda wersja w zakładce **Releases** na GitHubie: paczka `_exe.zip` (gotowy program) i `_kod.zip` (kod źródłowy).

## 1.5.0 – w przygotowaniu

### Nowe
- Na żywo: **filtr kategorii** – „Ukryj zaznaczone” albo „Pokaż tylko zaznaczone” (kategorie i przewoźnicy
  z rozkładu stacji, np. bez SKM albo tylko SKM). Odfiltrowane pociągi nie trafiają na tablice ani do
  automatu zapowiedzi; na liście zostają wyszarzone z dopiskiem „(filtr)”, więc ręcznie dalej można je
  zapowiedzieć. Ustawienie jest zapamiętywane.
- **Własny rozkład jazdy (dane lokalne)**: okno główne ma teraz zakładki „Zapowiedzi” i **„Tablice”**.
  W „Tablicach” wpisujesz pociągi (przyjazd/odjazd, kategoria, numer, nazwa, przewoźnik, relacja, przez,
  peron, tor, opóźnienie, odwołanie) – na tej podstawie działają tablice odjazdów, przyjazdów,
  krawędziowe i szachownica. Cykl dobowy: rozkład powtarza się codziennie i tablice same przechodzą
  przez północ. Zapis/odczyt do osobnego pliku (JSON), roboczy rozkład zapisuje się sam. AUTOMAT
  zapowiedzi na danych lokalnych, kolumna „Propozycja”, ręczne zapowiedzi dla zaznaczonego pociągu
  (▶ wygłoś teraz, ▶… wygłoś jako) i przeniesienie do formularza. Przyciski z ikonkami i podpowiedziami.
  Nazwa stacji obowiązuje po Enter / wyjściu z pola (szachownica nie reaguje na każdą literę).
- Tablice z menu głównego („Tablice”) korzystają z własnego rozkładu; tablice na danych z API otwiera
  się przyciskiem „🖥 Tablice” w oknie „Na żywo”.
- **Własny głos CSDIP**: nowy silnik mowy **Piper** – lokalny neuronowy TTS offline, bez kluczy i internetu.
  Model `pl_PL-plk-medium` (wersja finalna) jest dołączony do programu (folder `piper` obok exe); własne modele – pary
  `NAZWA.onnx` + `NAZWA.onnx.json` – można dorzucać do `dane/piper`. Wybór modelu przez „Wykryj głosy”,
  tempo jak w SAPI.
- Ustawienia → Synteza mowy: ramka z zalecaną konfiguracją i przyciskiem „Ustaw zalecane” (Piper, tryb
  modułów, szukanie gotowych nagrań, własny folder nagrań CSDIP).
- Zapowiedzi: pociąg kategorii R przewoźnika PolRegio (Przewozy Regionalne, PR) zapowiadany jako „pociąg Regio” (bez nazwy przewoźnika) zamiast „pociąg osobowy”; generator fraz tworzy też „pociąg Regio”.
- Okno „O programie”: klikalny link do strony projektu na GitHubie (nowe wersje, kod, paczki nagrań).

### Zmiany
- Słownik wymowy pod głos Piper: PKM, Intercity/InterCity → „Intersiti”, EuroCity → „Eurositi”, Express →
  „Ekspres”; nowe wpisy domyślne dochodzą też do istniejących `wymowa.json` (własne zostają).
- Domyślna konfiguracja (pierwsze uruchomienie, bez `konfiguracja.json`): silnik Piper z głosem CSDIP,
  tryb modułów, szukanie gotowych nagrań, własny folder nagrań `CSDIP`. Istniejące ustawienia bez zmian.
- Wydanie: paczka `_exe.zip` zawiera folder `piper` z modelem głosu CSDIP.

### Poprawki
- Program wyłączał się po kilku godzinach pracy: pamięć podręczna obrazków klapek (tablice klapkowe,
  także w szachownicy) rosła bez końca – każda nowa stacja, godzina, opóźnienie dokładały obrazy Tk.
  Teraz jest ograniczona (najdawniej używane wypadają), wyświetlane obrazy trzyma sama klapka.
- Diagnostyka awarii: twarde awarie (biblioteki C, Tk, audio) zapisują stosy wszystkich wątków do
  `dane/dziennik/awaria.txt`, nieobsłużone wyjątki (też w wątkach i zdarzeniach okna) – do `bledy.txt`;
  co 10 min w dzienniku linia „ZASOBY” (pamięć, wątki, obrazy Tk, elementy płócien, kolejki). Błąd
  w jednym zadaniu z wątku nie zatrzymuje już przekazywania kolejnych do okna.
- Gong z pliku spoza folderu programu był zastępowany wbudowanym: ścieżka jest teraz rozwijana
  (cudzysłowy, %USERPROFILE%, ~, ścieżki względne liczone od folderu programu, nie od bieżącego katalogu),
  plik może być też MP3/FLAC/OGG, a powód, dla którego gra wbudowany gong, trafia do dziennika.

## 1.2.0 – 2026-12-10

### Hotfix (10.12.2026, wieczór)
#### Nowe
- Ustawienia → „Własny folder nagrań”: wybór podfolderu `dane/nagrania` (np. rozpakowanej paczki
  zapowiedzi), z którego zapowiedzi są składane w pierwszej kolejności. Brakujące frazy – z folderu
  wybranego silnika, a gdy i tam ich nie ma – synteza (zapis do folderu silnika).

#### Zmiany
- Domyślna konfiguracja (pierwsze uruchomienie, bez `konfiguracja.json`): synteza z modułów ze scalaniem
  i szukaniem gotowych nagrań we wszystkich folderach `dane/nagrania`. Istniejące ustawienia bez zmian.

#### Poprawki
- Biblioteka nagrań pokazuje faktyczny stan dysku: wszystkie pliki .wav z `dane/nagrania`, pogrupowane
  wg folderów (własne, własny folder nagrań, folder bieżącego silnika, inne paczki), z datą pliku.
  Odświeża się po powrocie do okna i przyciskiem „Odśwież”; wpisy po usuniętych plikach znikają.
  „Odtwórz” gra dokładnie zaznaczone pliki, „Usuń zaznaczone pliki…” usuwa je z dysku.

### Nowe
- Krawędziowa LCD 2W: zegar analogowy w miejscu jednego panelu górnego rzędu (po prawej, po lewej albo bez – domyślnie bez); w auto generowaniu szachownicy zegary symetrycznie jak przy innych krawędziowych.
- Tablice krawędziowe: najbliższy pociąg z wolnego toru pojawia się wcześniej – przyjeżdżający do 5 min
  przed przyjazdem, zaczynający bieg (skład czekający na podstawienie) do 30 min przed odjazdem (oba
  w ustawieniach). Nigdy przed odjazdem poprzedniego pociągu z tego toru.
- Szachownica: siatka do 10 × 10 i „Auto generowanie” układu dla stacji. Do wyboru zawartość (odjazdy,
  przyjazdy i wszystkie perony / odjazdy i perony / tylko odjazdy i przyjazdy / tylko perony) i styl
  (CSDIP: LED + TFT, Modernizacja: LCD + krawędziowe LCD 1W lub 2W, Klapki, FlipDot + Led-Matrix).
  Krawędziowe wg peronów rosnąco, tablice jednego peronu obok siebie, zegary symetrycznie (lewa połowa
  peronu – po lewej, prawa – po prawej); odjazdy i przyjazdy obok siebie albo jedna nad drugą, tym wyższe, im więcej peronów. Dla nowej
  stacji bez układu generowanie proponowane samo (można odmówić – więcej nie pyta o tę stację).
- Lista na żywo: wiersz pociągu, którego zapowiedź właśnie leci z głośnika, jest lekko podświetlony i pisany kursywą.
- Led-Matrix (tablica peronowa): wybór formy pola „przez”. „Oryginalna” (domyślna) – stała, jak na
  prawdziwym wyświetlaczu: `- POZNAŃ, ŁÓDŹ   "NAZWA"`, same miejscowości (bez Główny, Zachodni…),
  2–3 najważniejsze, tyle ile zmieści się na matrycy. „Rozszerzona” – przewijana, do 6 najważniejszych
  stacji pełnymi nazwami.
- Dziennik diagnostyczny `dane/dziennik/RRRR-MM-DD.txt` (14 dni, wyłączany w ustawieniach): każda zmiana
  opóźnienia z API (z surowymi polami odpowiedzi), potwierdzenia tablic peronowych i zapowiedzi wjazdu,
  wejście/zejście pociągu z tablic odjazdów/przyjazdów, kolejka i wygłoszenie zapowiedzi, pominięcia.
- Generator fraz, zakres „wszystkie” i „bez nazw stacji”: opcja pobrania rozkładu całego kraju z API
  (raz dziennie, zapisywany w `dane/rozklad`), więc nazwy pociągów, symbole linii, kategorie, przewoźnicy
  oraz tory i perony trafiają na listę bez wybierania konkretnej stacji. W pytaniu przed startem widać,
  z jakich rozkładów wzięto pociągi.
- Tablica odjazdów i przyjazdów **FlipDot**: obrotowe kropki, własna czcionka kropkowa 5×7 z polskimi znakami,
  fala zmiany treści od lewej do prawej (najwyżej 4 wiersze naraz), kropkowy zegar, odjazdy żółtozielone,
  przyjazdy białe.
- Tablice peronowe **LCD 1W** (jednowierszowa, z zegarem analogowym) i **Led-Matrix** (czerwone diody).
- FlipDot: każda kolumna to osobna matryca o wysokości dopasowanej do czcionki – godzina dużymi cyframi
  z dwukropkiem i minutami małą czcionką przy górnej krawędzi, stacja czcionką z arkusza Pixel, „przez”
  i pociąg czcionką 5×7 (pociąg białymi kropkami także na odjazdach), peron dużymi cyframi.
- FlipDot: dźwięk przekładania kropek z nagrań prawdziwych matryc (wiersz i zegar), fala w tempie
  nagrania (prędkość 0 = tempo dźwięku), przełącznik „dźwięk” i głośność. Własne nagrania o tych samych
  nazwach w `dane/dzwieki` mają pierwszeństwo.
- Led-Matrix przerobiona wg zdjęć z Krakowa Głównego (policzona kropka w kropkę): obudowa z oknem
  (śruby, zawiasy), osobne matryce – w górnym rzędzie trzy (godzina │ stacja │ kategoria), środkowy pas
  ze stacjami pośrednimi i nazwą pociągu (gdy się mieści – stoi przy lewej krawędzi, gdy nie – cała treść przewijana), dolne pola minut opóźnienia i zegara (migający dwukropek).
  Czcionki: górny rząd – 12 kropek z arkusza Pixel Bydgoszcz (z polskimi znakami), środkowy pas –
  podstawowa kropkowa 5×7, dolne pola – cyfry z arkusza Pixel TML IBIS.
- Na obudowie każdej tablicy peronowej numer peronu i toru („peron 1 / platform”, „tor 11 / track”).
- Szachownica: pole **zegar** (klapkowy Pragotron albo analogowy) i przenoszenie tablic – przeciąganiem
  myszą albo strzałkami w okienku pola.
- Tablica klapkowa: opcja wyłączenia zegara.
- Peronowa klapkowa: liczba klapek kierunku dopasowana do proporcji okna (szersze okno – więcej klapek,
  „przez” i uwagi rosną razem z tablicą) albo ustawiona ręcznie („klapki kierunku”, 0 = auto).
- Peronowa klapkowa: zegar po lewej, po prawej albo bez – pola przesuwają się, bez zegara „przez”
  i uwagi są szersze (też w szachownicy).
- LCD 1W: zegar po lewej, po prawej albo bez (pasek okna i szachownica).

### Zmiany
- Tablica LED odjazdów/przyjazdów: bez kolumny toru (peron przy prawej krawędzi), opóźnienie w czerwonej
  „pigułce” z półkolami po bokach, numer i nazwa pociągu w dwóch linijkach.
- Krawędziowe LED i TFT: stacje pośrednie najpierw zawijane na kilka linijek (ile zmieści się nad
  przewoźnikiem), przewija się tylko ostatnia linijka, gdy reszta się nie mieści. Pociąg kończący bieg
  w odwróconej kolorystyce (jasny ekran, granatowy napis) z dopiskiem „Stacja początkowa / Starting station”.
- Krawędziowe LCD, LCD 1W, LED i TFT: gdy przy torze nie ma pociągu, podświetlenie ekranu jest wygaszone
  (czarno-szary ekran, obudowa, napisy peron/tor i zegar zostają).
- Tło pod wszystkimi tablicami czarne (okna tablic, szachownica, strony w przeglądarce); obudowa tablicy
  zostaje w swoim kolorze.
- Kolejka zapowiedzi: 3 s ciszy między kolejnymi zapowiedziami (ustawienie „Odstęp między kolejnymi zapowiedziami”); czas syntezy wlicza się w odstęp, „Stop” i wyłączenie automatu działają też w trakcie odstępu.
- Szachownica: profile układów dla stacji – „Zapisz”, „Zapisz jako…”, „Usuń profil”; lista pokazuje tylko
  profile bieżącej stacji. Zmiany na ekranie (siatka, pola, przenoszenie, auto generowanie) nie zapisują się
  same – tytuł okna i nazwa profilu dostają „*”; przy zmianie profilu i zamknięciu okna program pyta
  o zapis. Zmiana stacji nigdy nie jest blokowana: niezapisany układ czeka w pamięci i wraca po powrocie
  na tamtą stację. Stare układy przenoszone do profilu „Podstawowy”.
- Tryb modułów ze scalaniem: moduły kanoniczne. Każda zmienna zawsze w tej samej frazie, niezależnie od
  wzoru: „na tor drugi”, „na torze drugim”, „z toru drugiego”, „przy peronie pierwszym”, „na peron
  trzeci”, „o godzinie szesnastej” (+ minuty osobno), „około piętnastu minut”, „pociąg osobowy” /
  „pociąg S9”. Słowa wzoru („wjedzie”, „planowy przyjazd”, „Opóźniony”), przewoźnik, stacje i nazwy
  pociągów – osobne moduły. Koniec doklejania słów wzoru („wjedzie na tor drugi”, „odjedzie o godzinie
  szesnastej dwadzieścia”) i rozbijania na drobne kawałki, gdy takiej sklejki nie było w pamięci.
  Generator fraz tworzy dokładnie te moduły.
- Tablice LCD (główna, peronowa, LCD 1W, w przeglądarce): domyślne przewijanie 150 ms/px (było 250).
- Tablica LED: przyjazdy na zielonym tle (odjazdy na niebieskim), bez widocznych styków modułów i przerw
  między rzędami, wiersze naprzemiennie jaśniejsze i ciemniejsze.
- Klapki „przez”: jedna stacja (najważniejsza albo środkowa trasy), długa nazwa zawinięta na drugą linijkę.
- Klapki: zawiasy tylko na dużych klapkach i znacznie mniejsze – nie nachodzą już na litery.

### Poprawki
- Po zmianie (wczytaniu) stacji tablice peronowe i automat od razu ufają pierwszej odpowiedzi realizacji – treść pojawia się natychmiast, bez czekania na kolejne odświeżenie.
- Wyłączenie AUTOMATU (albo zamknięcie okna na żywo) czyści z kolejki zapowiedzi automatu i ucisza tę, która właśnie leci; ręczne zapowiedzi zostają.
- Tablice peronowe: lista peronów i torów do wyboru obejmuje wszystkie perony stacji z całego wczytanego rozkładu, a nie tylko te, przy których w najbliższych godzinach stanie pociąg.
- Tablice peronowe i zapowiedź wjazdu potwierdzane dwiema odpowiedziami API: pociąg pojawia się na tablicy
  (a automat zapowiada wjazd), gdy dwie ostatnie odpowiedzi realizacji zgodnie wskazują, że jest w oknie
  wjazdu; tak samo znika przed czasem i zmienia etap „wjeżdża” → „stoi”. Gdy opóźnienie jest stabilne –
  bez czekania na kolejne odświeżenie; pojedynczy skok opóźnienia niczego nie przełącza. Po odjeździe
  znika od razu.
- Tablice odjazdów/przyjazdów: pociąg znika w chwili rzeczywistego odjazdu (przyjazdu), razem z tablicą
  peronową – bez dodatkowej minuty.
- Brak liczby opóźnienia w kolejnej odpowiedzi API nie kasuje już znanego opóźnienia pociągu.
- Skróty nazw stacji zamieniają całe wyrazy ze wszystkimi końcówkami: „Wielkopolskie” → „Wlkp.” (nie
  „WLKP.E”), także Mazowiecka/ie, Główna/e, Wschodnie itd.; wielkość liter skrótu jak w nazwie.
- LCD 1W: przy pociągu kończącym bieg napis „ze stacji / from” przed nazwą stacji.
- LCD peronowa (2 rzędy modułów): obie linijki stacji pośrednich przewijają się osobno, gdy się nie mieszczą.
- LCD 1W: opóźnienie nie jest już wypisywane w dolnym pasku dwa razy.
- LCD 1W wg zdjęcia z Wieliczki: bez przewoźnika i prawego pola; stacja docelowa na całą szerokość
  (przewijana w kółko, gdy długa), napis „przez/via:” stały, a stacje za nim w dwóch linijkach przewijają
  się osobno, gdy się nie mieszczą; na dole pasek z nazwą
  pociągu / numerem linii i opóźnieniem („SKA 1 Opóźniony/delayed 60 min”).
- Szachownica: zmiana stylu w okienku pola nie przenosi już ustawień poprzedniego stylu (np. prędkości
  przewijania) – nowy styl dostaje swoje domyślne.
- LCD 1W i LCD peronowa: długie napisy (przewoźnik, numer, druga linijka „przez”) przewijają się – szerokość
  liczona z odstępami między znakami, tak jak rysuje matryca.
- LCD 1W: „przez/via” zawija się na dwie linijki bez ucinania końca pierwszej.
- Led-Matrix i FlipDot w małym polu (np. szachownica) nie wychodzą już poza obudowę – przy małej skali
  obraz matrycy jest dokładnie zmniejszany.
- Własne nagrania i próbka klapki w dowolnym formacie WAV: oprócz PCM 8/16/24/32 bit także 32- i 64-bitowy
  float (np. eksport z Audacity), A-law/µ-law, WAV wielokanałowy (EXTENSIBLE), RF64 i pliki z blokami
  metadanych (bext, LIST). Wcześniej moduł `wave` Pythona odrzucał wszystko poza całkowitym PCM.
- Okno ustawień: opisy pól wyboru po prawej stronie i zawijane długie etykiety – nic nie rozpycha się
  w bok, przyciski („Wykryj głosy”, „Załóż darmowy klucz…”) mieszczą się w oknie.

## 1.1.0 – 2026-12-07

### Nowe
- Generator fraz w osobnym wątku, używający wybranego systemu TTS: wszystkie frazy, frazy dla wybranej
  stacji, frazy bez nazw stacji albo same nazwy stacji. Pyta o potwierdzenie (liczba fraz, znaków, głos),
  pokazuje pasek postępu i czas do końca, można przerwać.
- Generator obejmuje wszystko, co pada w zapowiedziach: nazwy pociągów, symbole linii, kategorie z API,
  przewoźników, tory typu „2a” czy „101” (próbne komunikaty automatu dla każdego pociągu z rozkładu),
  zestawienie składu (numery wagonów, sektory), tory 1–60 i perony 1–15.
- Opcja sprawdzania, czy w folderze `nagrania` są już jakiekolwiek lokalne pliki frazy (dowolny podfolder,
  także z innego głosu albo komputera), zanim zostanie wygenerowana przez TTS.
- Numer wersji w tytule okna i w „O programie”, lista zmian, automatyczne wydania: w każdym osobna
  paczka z gotowym exe i osobna z kodem źródłowym.

### Poprawki
- Symbol linii jako osobny moduł („S9”) i litera sektora („B”) wymawiane poprawnie.
- Myślnik („na odcinku Kutno – Łowicz Główny”) to pauza, a nie osobne nagranie.
- Zestawienie składu składane z modułów zamiast osobnego nagrania dla każdego pociągu.

## 1.0.0 – 2026-12-07

Pierwsza publiczna wersja pod nazwą CSDIP Sim.
- Zapowiedzi według wytycznych Ipi-9: formularz, automat „Na żywo” z danymi z API PKP PLK, kolejka
  z ważnością zapowiedzi, opóźnienia zaokrąglane w górę do 5 minut.
- Synteza: SAPI (IVONA), Amazon Polly, Edge TTS, ElevenLabs; tryb zdań i modułów ze scalaniem.
- Tablice odjazdów i przyjazdów (klapkowa, LED, LCD) w oknie programu i w przeglądarce, tryb dzielony,
  tablice peronowe według Ipi-6 (klapkowa, LED, LCD, TFT), szachownica z układami zapisanymi dla stacji.
- Licencja: kod otwarty, bez usuwania danych autora i bez sprzedaży.
