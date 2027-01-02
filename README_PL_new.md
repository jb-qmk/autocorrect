# Własny słownik dla jb-qmk/autocorrect

[English version](README.md) | [jb-qmk/autocorrect](../README.md) | [Przykładowe dane](../samples/)

## Po co własny słownik

Przy automatycznym generowaniu literówek dla języka polskiego i angielskiego z 80 tysięcy
najczęstszych form wyrazowych powstaje ponad 7 milionów reguł korekty.

Nawet na klawiaturze z 256 kB Flash, przy przeznaczeniu 140 kB na słownik, mieści się
zaledwie około 10 tysięcy reguł.

**Nawet tak duża pamięć Flash mieści około 1/700 wygenerowanych reguł autokorekty.**

Nie wystarczy więc wziąć dużego słownika literówek i wkompilować go w firmware.
Trzeba wybrać reguły, które mają największą szansę przydać się konkretnej osobie.
O wyborze decydują dwa czynniki: używane słownictwo i indywidualne wzorce pomyłek.

> **Od autora**
>
> Kiedy czytam dyskusje o tym, kto ma wyższy WPM, myślę sobie, że dla mnie sukcesem jest
> bezbłędnie napisać "koordynacja". Wiem, jak się pisze "jest", a regularnie wychodzi mi `jets`.
> Piszę po polsku i po angielsku, ale o samolotach po angielsku właściwie nigdy.
> U mnie `jets -> jest` to bardzo przydatna reguła.
>
> **Moje pomyłki mają stałe, osobiste wzorce. Najlepszym źródłem wiedzy o nich są moje własne teksty.**
> O przestawianiu liter wiedziałem od dawna. Dopiero w swoich tekstach zauważyłem, że zamieniam
> `a` z `e`, jak w `tamplate` czy `matadata`. Te klawisze nawet ze sobą nie sąsiadują.
>
> Pracuję na kilku komputerach. Kiedy słownik jest w klawiaturze, zabieram swoje poprawki ze sobą.

### Dlaczego osobny moduł?

Narzędzia do generowania reguł są w przykładach ustawione na pisanie po polsku i angielsku.
Obsługują także [inne języki](#inne-języki), których litery wpisuje się klawiszami A-Z, samymi albo z AltGr.
[Autocorrect wbudowany w QMK](https://docs.qmk.fm/features/autocorrect) ma dwa istotne
dla tego zastosowania ograniczenia:

- **Alfabet.** Obsługuje angielskie litery A-Z. Moduł jb-qmk/autocorrect obsługuje
  także język polski, w tym litery `ąćęłńóśźż`.
- **Rozmiar słownika.** Mechanizm wbudowany w QMK wykorzystuje [adresowanie 16-bitowe](https://github.com/qmk/qmk_firmware/blob/master/lib/python/qmk/cli/generate/autocorrect_data.py),
  co ogranicza rozmiar słownika do 64 kB. Kompilator słownika i silnik jb-qmk/autocorrect
  wykorzystują adresowanie 18-bitowe, co pozwala zwiększyć rozmiar słownika do 256 kB.

### Wymagania sprzętowe

Klasyczny Pro Micro z ATmega32U4 ma 32 kB Flash. Tymczasem sam słownik zawierający
5 tysięcy reguł zajmuje w [przykładowych pomiarach](#ile-reguł-się-zmieści) około 66 kB.
Duży słownik wymaga kontrolera z odpowiednio większą pojemnością Flash.

### Jak powstaje słownik?

Maksymalny rozmiar słownika w pamięci Flash ustala się w bajtach, argumentem
`--budget` kompilatora słownika.

Kompilator najpierw umieszcza w słowniku **reguły ręczne**. To zwykle
zaobserwowane literówki. Pozostałe miejsce wypełnia **regułami z rankingu**.
Generator przewiduje literówki na podstawie częstości słów i rodzajów pomyłek
i porządkuje reguły od największego do najmniejszego przewidywanego prawdopodobieństwa. Jeśli ta sama
reguła pojawi się na obu listach, w słowniku zajmie miejsce tylko raz.

```mermaid
flowchart TD
    A["Zaobserwowane literówki"] --> B["Reguły ręczne"]
    C["Częstość słów"] --> D["Ranking propozycji"]
    E["Profil pomyłek"] --> D
    B -->|pierwszeństwo| F["Kompilator"]
    D -->|pozostałe miejsce w słowniku| F
    F --> G["autocorrect_dictionary.h"]
```

## Spis treści

1. [Po co własny słownik](#po-co-własny-słownik)
2. [Pierwszy słownik z przykładowych danych](#pierwszy-słownik-z-przykładowych-danych)
3. [Własne reguły](#własne-reguły)
4. [Jak powstaje ranking](#jak-powstaje-ranking)
5. [Generowanie i przegląd reguł](#generowanie-i-przegląd-reguł)
6. [Kompilacja i podział miejsca](#kompilacja-i-podział-miejsca)
7. [Własne teksty i profil pomyłek](#własne-teksty-i-profil-pomyłek)
8. [Jak czytać raport](#jak-czytać-raport)
9. [Pliki i ustawienia](#pliki-i-ustawienia)
10. [Inne języki](#inne-języki)
11. [Co zrobić, gdy...](#co-zrobić-gdy)

## Pierwszy słownik z przykładowych danych

Do przygotowania słownika wystarczy kompilator `compile_dictionary.py` i lista reguł
autokorekty. Pozostałe skrypty służą do przygotowania i rozbudowy tej listy.

### Katalog roboczy

Repozytorium modułu zawiera dwa interesujące nas katalogi:

- [`tools/`](./) - skrypty do przygotowania słownika.
- [`samples/`](../samples/) - przykładowe dane wejściowe i skrypt `run.sh`.

Dane należy trzymać we własnym katalogu roboczym, poza repozytorium modułu.
Poniższe polecenia, wykonane z katalogu modułu `autocorrect`, tworzą obok niego
katalog roboczy `autocorrect-data` z kopią przykładowych danych:

```bash
cp -R samples ../autocorrect-data
cd ../autocorrect-data
TOOLS=../autocorrect/tools
```

Wszystkie dalsze polecenia wykonuje się z katalogu roboczego. `TOOLS` to ścieżka
do katalogu ze skryptami. Jeśli katalog roboczy znajduje się w innym miejscu,
należy użyć odpowiedniej ścieżki.

### Dane wejściowe

Do pierwszej kompilacji potrzebne są:

| Plik | Zawartość |
|---|---|
| `seed_pl.tsv` | Ręczne reguły polskie, w katalogu roboczym. |
| `seed_en.tsv` | Ręczne reguły angielskie, w katalogu roboczym. |
| `$TOOLS/polish.json` | Mapowanie polskich znaków na kombinacje AltGr z odpowiednimi klawiszami. |

Pliki `seed_*.tsv` zawierają po jednej regule w wierszu: literówka, poprawna forma
i opcjonalnie rodzaj pomyłki. Kolumny rozdzielają tabulatory.

```text
będize	będzie	swap
jesłi	jeśli	shift
```

Bez trzeciej kolumny kompilator przyjmuje rodzaj `manual`. Rodzaj pomyłki można
wykorzystać przy analizie danych; nie wpływa na pierwszeństwo reguły. Rodzaje
pomyłek są opisane [dalej](#rodzaje-pomyłek).

### Kompilacja

```bash
python3 "$TOOLS/compile_dictionary.py" \
    --layout "$TOOLS/polish.json" \
    --seed seed_pl.tsv \
    --seed seed_en.tsv \
    --max-length 20 \
    --output out/autocorrect_dictionary.h \
    --list out/dictionary.tsv
```

`--layout` podaje mapowanie liter, a każde `--seed` wskazuje jeden plik reguł.
`--max-length 20` ustala maksymalną długość literówki obsługiwanej przez słownik.

Dla danych z `samples/` wynik to:

```text
10 rules (10 manual, 0 ranked), 154 bytes, 0 unsupported ranked rules
```

Powstają dwa pliki:

- `out/autocorrect_dictionary.h` - gotowy słownik do wkompilowania w firmware.
- `out/dictionary.tsv` - lista reguł zawartych w słowniku, czytelna dla człowieka.

Moduł oczekuje nagłówka `private/autocorrect_dictionary.h`. W userspace typowa
lokalizacja to `users/<nazwa>/private/autocorrect_dictionary.h`. Tam należy skopiować
wygenerowany plik przed kompilacją firmware.

## Własne reguły

Przykładowe pary w `seed_pl.tsv` i `seed_en.tsv` można zastąpić swoimi.
Reguła dotyczy całego słowa. Na przykład:

```text
jset	jest	swap
mozę	może	shift
jets	jest	swap
```

**Każda reguła z pliku przekazanego przez `--seed` ma zagwarantowane miejsce w słowniku.**
Jeśli zabraknie pamięci na ręczne reguły, kompilator przerwie pracę.

Po zmianie listy wystarczy ponownie uruchomić kompilator. Można na tym zakończyć
przygotowanie słownika i rozbudowywać go ręcznie.

### Import reguł z AutoHotkey lub Espanso

`ahk2espanso.py` przekształca proste reguły "słowo -> słowo" między TSV, AutoHotkey i Espanso.
Po konwersji do TSV można przejrzeć dotychczasowe poprawki przed dodaniem ich do `seed_pl.tsv`.

```bash
python3 "$TOOLS/ahk2espanso.py" --input moje.ahk --output import_ahk.tsv
python3 "$TOOLS/ahk2espanso.py" --input moje.yml --output import_espanso.tsv
```

### Kiedy warto dodać ranking?

Reguła `mozę -> może` obejmuje tylko jeden wariant. Co z `mżoe`, `moze` albo `możę`?
Kolejne warianty można dopisywać w miarę ich występowania. Generator pozwala przewidzieć je
dla tysięcy słów i wybrać najbardziej prawdopodobne. Własne reguły zachowują pierwszeństwo.

## Jak powstaje ranking

`gen.py` zaczyna od poprawnego słowa i odtwarza możliwe pomyłki przy jego wpisywaniu.
Dla "może" już samo przesunięcie momentu naciśnięcia lub zwolnienia AltGr daje kilka wariantów.

| Co się zdarzyło | Wpisany tekst | Rodzaj |
|---|---|---|
| Dwie litery w odwrotnej kolejności | `mżoe` | `swap` |
| Bez AltGr | `moze` | `strip` |
| AltGr na następnej literze | `mozę` | `shift` |
| AltGr przytrzymany o literę za długo | `możę` | `extend` |

Biblioteka `wordfreq` dostarcza informacji o częstości występowania słów w tekstach.
Każda forma wyrazowa ma osobną pozycję,
więc "zmienić", "zmieniła" i "zmienili" mogą mieć zupełnie inne szanse na miejsce w słowniku.
Można dodatkowo zwiększyć znaczenie [własnego słownictwa](#własne-teksty-i-profil-pomyłek).

**Punkty reguły = częstość poprawnej formy * waga rodzaju pomyłki.**
Dlatego `jset -> jest` ma dwie przewagi. Słowo "jest" występuje często, a przestawienie liter
jest typową pomyłką.

Zanim propozycja trafi do rankingu, generator sprawdza, czy wpisany tekst może mieć inne znaczenie.

- `form` może powstać przez przestawienie liter w `from`. Częstość samego `form` przemawia za pozostawieniem go w spokoju.
- `jets` jest możliwą literówką w polskim "jest" i poprawnym słowem angielskim. Generator sprawdza również drugi język.
- `moze` i `jesli` są częste w tekstach bez polskich znaków. Dla pomyłek związanych z AltGr generator stosuje łagodniejszy próg.
- Gdy do literówki pasują dwie poprawki w jednym języku, lepsza musi uzyskać odpowiednio dużą przewagę. Gdy rankingi PL i EN wskazują różne poprawki, generator usuwa konflikt z obu.

To heurystyki. Ręczna reguła `jets -> jest` ma pierwszeństwo przed oceną generatora.

## Generowanie i przegląd reguł

Generator korzysta z plików w bieżącym katalogu roboczym, obok `seed_pl.tsv`, `seed_en.tsv`
i kopii `gen.toml`. Pierwszy przebieg można wykonać bez własnych tekstów i bez kalibracji.
Obliczenia mogą potrwać kilka minut.

```bash
python3 "$TOOLS/gen.py"
```

Przy pierwszym uruchomieniu powstaną lokalny cache częstości słów w `dict/`, listy
`words_pl.txt` i `words_en.txt` (formy, dla których generator przygotowuje literówki),
oraz puste listy `real_pl.txt` i `real_en.txt`, przeznaczone na ręcznie chronione słowa. W `out/` powstają trzy rodzaje wyników.

| Plik | Na jakie pytanie odpowiada? |
|---|---|
| `typos_pl.tsv`, `typos_en.tsv` | Jakie reguły generator proponuje, od najwyżej ocenionych? |
| `real_pl_new.txt`, `real_en_new.txt` | Które z proponowanych literówek mogą być poprawnymi słowami? |
| `report.txt` | Ile zaobserwowanych pomyłek generator przewidział sam i dlaczego pominął pozostałe? |

### Co zrobić z poprawnym słowem, które bywa literówką?

Do przeglądu służą `out/real_pl_new.txt` i `out/real_en_new.txt`. Morfeusz i Hunspell sprawdzają propozycje
obu języków. Na początku listy są słowa najczęstsze. Liczba oznacza wystąpienia na miliard słów.
Po znaku `#` podano proponowaną korektę i mechanizm pomyłki.

```text
chwile	29512	# -> chwilę (strip)
dziki	9550	# -> dzięki (miss)
```

W tekstach o podróżach "chwile" mogą pojawiać się w zwrocie "piękne chwile".
W rozmowach ta sama forma może zwykle oznaczać "poczekaj chwilę" z pominiętym AltGr.
Podobnie "dziki" bywają rzeczownikiem, przymiotnikiem albo literówką w "dzięki".
Słownik stosuje jedną decyzję do wszystkich wystąpień danej formy, bez kontekstu zdania.

| Decyzja | Co zrobić z `chwile` | Skutek |
|---|---|---|
| Zawsze poprawiać | Dodać do `seed_pl.tsv` wiersz z kolumnami `chwile`, `chwilę` i `strip` | Reguła z `--seed` trafi do słownika niezależnie od rankingu. |
| Zawsze zachowywać | Skopiować wiersz do `real_pl.txt` i usunąć ewentualną ręczną korektę `chwile` | Generator wykluczy `chwile` jako literówkę w obu językach. |
| Pozostawić decyzję generatorowi | Bez zmian w plikach wejściowych | Reguła może trafić do słownika, jeśli uzyska odpowiednią pozycję. Propozycja może wrócić przy następnym przeglądzie. |

W trzecim przypadku wpis `#chwile` w `real_pl.txt` pozwala pominąć tę propozycję przy kolejnych
przeglądach. Nie gwarantuje jej miejsca w słowniku.

**Po dodaniu chronionych słów do `real_*.txt` trzeba ponownie uruchomić `gen.py`** przed kompilacją.
Edytowanie samych plików `out/real_*_new.txt` nie ma wpływu na ranking.

## Kompilacja i podział miejsca

Do dotychczasowych reguł ręcznych dochodzą dwa rankingi z poprzedniego kroku.
Limit rozmiaru słownika (`--budget`) należy dobrać do dostępnego miejsca w pamięci
Flash po uwzględnieniu pozostałego kodu firmware. Przykładowy `run.sh` przyjmuje 163 840 bajtów (160 kB).
Dla klawiatury, na której można przeznaczyć na słownik 140 kB, należy użyć `--budget 143360`.

```bash
python3 "$TOOLS/compile_dictionary.py" \
    --layout "$TOOLS/polish.json" \
    --seed seed_pl.tsv \
    --seed seed_en.tsv \
    --ranked out/typos_pl.tsv:3 \
    --ranked out/typos_en.tsv:1 \
    --budget 163840 \
    --max-length 20 \
    --output out/autocorrect_dictionary.h \
    --list out/dictionary.tsv \
    --rest-dir out
```

Kompilator rezerwuje miejsce na wszystkie ręczne reguły. Następnie pobiera po trzy wiersze
z polskiego rankingu i po jednym z angielskiego. Gdy skończy się jedna lista, korzysta z pozostałej.
Pomija duplikaty i pobiera reguły z początku połączonego rankingu, aż wyczerpie
dostępne miejsce w słowniku. Dlatego proporcja `3:1` określa kolejność pobierania, a nie dokładny udział języków
w gotowym słowniku.

Trzy parametry decydują o rozmiarze poszczególnych etapów:

| Decyzja | Gdzie | Wartość w przykładzie |
|---|---|---|
| Dla ilu poprawnych form szukać literówek | `[word_count]` w `gen.toml` | 60 000 PL i 20 000 EN |
| Jak długie rankingi zapisać | `[typo_count]` w `gen.toml` | 32 000 PL i 8 000 EN |
| Ile reguł z rankingów wykorzystać | `--budget` i opcjonalnie `--nwords` | 163 840 bajtów, bez limitu liczby reguł |

Zmiana limitu rozmiaru słownika lub proporcji języków wymaga tylko ponownej kompilacji słownika.
Wynik można sprawdzić w `out/dictionary.tsv`. Kompilator wypisuje też pozycję ostatniej wybranej
reguły z każdego rankingu.

### Ile reguł się zmieści?

Poniższa tabela zawiera wyniki pomiarów dla czterech słowników polsko-angielskich.

| Reguły | Rozmiar słownika w bajtach | Bajty na regułę |
|---:|---:|---:|
| 300 | 4 928 | 16,4 |
| 1 000 | 14 099 | 14,1 |
| 5 000 | 67 984 | 13,6 |
| 11 893 | 163 838 | 13,8 |

Kompilator koduje wspólne końcówki literówek tylko raz i zapisuje tylko zmienianą część poprawki.
Dla `jset -> jest` wystarczy zostawić `j`, skasować trzy litery i dopisać `est`.
Rozmiar zależy więc od konkretnych par. Rozmiar danych w pamięci Flash podaje
kompilator słownika. Tekstowy plik `.h` zajmuje na dysku więcej miejsca.

### Reguły, które nie zmieściły się w słowniku

Opcja `--rest-dir out` zapisuje pozostałe reguły z rankingów w plikach `out/typos_pl_rest.tsv`
i `out/typos_en_rest.tsv`. Można je wykorzystać na komputerze po konwersji do AutoHotkey lub Espanso.

```bash
python3 "$TOOLS/ahk2espanso.py" --input out/typos_pl_rest.tsv --output out/typos_pl.ahk
python3 "$TOOLS/ahk2espanso.py" --input out/typos_pl_rest.tsv --output out/typos_pl.yml
```

### Automatyzacja kolejnych przebiegów

Skopiowany [run.sh](../samples/run.sh) zawiera kolejno wywołania wszystkich skryptów.
Opcjonalne kroki są zakomentowane. Na początek wystarczy dostosować
ścieżkę `TOOLS` do miejsca, w którym znajdują się skrypty. Dla katalogu roboczego
z pierwszego przykładu początek konfiguracji wygląda tak:

```bash
TOOLS=../autocorrect/tools
OUTPUT=out/autocorrect_dictionary.h
```

Po ustawieniu `--budget` odpowiednio do dostępnej pamięci, `bash run.sh` uruchamia
generator i zaraz po nim kompilator. `OUTPUT` określa plik, do którego kompilator
zapisze nagłówek słownika. Po zmianie listy chronionych
słów trzeba powtórzyć przebieg. Przy dopisywaniu pojedynczych reguł ręcznych można
zakomentować wywołanie `gen.py` i korzystać z ostatnio zapisanych rankingów.

## Własne teksty i profil pomyłek

Z własnych tekstów można odczytać dwie rzeczy. **Częstość słów** pozwala dopasować ranking
do używanego słownictwa. **Powtarzające się pomyłki** pomagają wybrać konkretne reguły
i ustalić wagi podobnych błędów w innych słowach.

Własne artykuły, notatki techniczne, dłuższe teksty i wiadomości z komunikatorów są dobrymi
źródłami słownictwa. Do analizy błędów szczególnie przydatne są spontaniczne rozmowy.
W gotowym artykule większość literówek mogła już zniknąć podczas redakcji.
W obu przypadkach istotne jest autorstwo. Cytaty, odpowiedzi rozmówców i wklejony kod
mogą zmienić zarówno listę częstych słów, jak i profil pomyłek.

```mermaid
flowchart TD
    T["Własne teksty"] --> O["own_words.py"]
    O --> V["own_NAME.txt"]
    O --> S["stems_en.txt - przegląd nowych rdzeni"]
    O --> C["out/own_candidates.tsv"]
    C -->|ręczny wybór| R["seed_pl.tsv i seed_en.tsv"]
    R -->|opcjonalnie| K["calibrate.py"]
    K -->|ręczne przeniesienie wag| P["gen.toml"]
    V --> G["gen.py"]
    S --> G
    P --> G
    L["words_*.txt i real_*.txt"] --> G
    R -->|pomiar pokrycia| G
    G --> A["out/report.txt"]
    G --> B["out/real_*_new.txt"]
    B -->|ręczny przegląd| L
    G --> D["out/typos_*.tsv"]
    D -->|ranked| F["compile_dictionary.py"]
    R -->|manual| F
    F --> H["autocorrect_dictionary.h"]
    F --> I["out/dictionary.tsv i out/*_rest.tsv"]
```

### Import tekstów

`own_words.py` ma gotowe importery dla logów Claude Code i rozpakowanego eksportu ChatGPT.
Każdy niezależny zbiór tekstów powinien mieć własną nazwę.

```bash
python3 "$TOOLS/own_words.py" --source claude --name laptop
python3 "$TOOLS/own_words.py" --source chatgpt --name chatgpt --path /path/to/export
```

Importer Claude Code domyślnie czyta `~/.claude/projects/*/*.jsonl`. Opcją `--path` można
wskazać inny katalog projektów. Importer ChatGPT oczekuje w podanym katalogu pliku
`conversations.json`. Oba wybierają wiadomości użytkownika i próbują odfiltrować treści,
których nie wpisywał sam. Licznik słów uwzględnia formy zapisane małymi literami.

Każdy import aktualizuje trzy pliki. **Listę kandydatów trzeba przejrzeć przed kolejnym importem.**

1. **`out/own_candidates.tsv`** zawiera kandydatów na literówki. Wiersz podaje liczbę wystąpień,
   wpisaną formę, proponowaną poprawkę, rodzaj pomyłki, język i logarytm dziesiętny częstości
   proponowanego słowa. Do `seed_pl.tsv` lub `seed_en.tsv` trafiają po ręcznym przeglądzie
   kolumny 2-4 wybranych wierszy. Następny import nadpisze listę kandydatów.
2. **`stems_en.txt`** zawiera angielskie rdzenie rozpoznane w polskich formach. Przeglądu wymagają
   wiersze dopisane na końcu. Wpis `task` chroni np. `tasków` i `taskiem`. Znak `#` przed odrzuconym
   rdzeniem zapobiega ponownej propozycji. Zestaw końcówek definiuje `POLISH_ENDINGS` w `gen.py`.
3. **`own_<nazwa>.txt`** zawiera liczniki słów. Przy ponownym imporcie tego samego źródła skrypt
   bierze większą ze starej i nowej liczby wystąpień każdego słowa. `gen.py` sumuje natomiast
   liczniki z różnych plików. Kolejne eksporty tej samej historii powinny mieć tę samą nazwę,
   żeby nie liczyć wspólnych wiadomości wielokrotnie.

Obsługa innego źródła, np. eksportu Messengera lub katalogu własnych artykułów, wymaga dodania
w [own_words.py](own_words.py) funkcji przyjmującej ścieżkę i zwracającej kolejne fragmenty
własnego tekstu przez `yield`. Wzorem jest `read_claude_messages()`. W słowniku `SOURCES`
nazwie źródła odpowiada para `(funkcja, katalog_domyślny)`. Wartość `None` oznacza, że ścieżkę
trzeba podać przy każdym wywołaniu. Zliczanie słów i wyszukiwanie kandydatów pozostają wspólne.

Po imporcie trzeba ponownie uruchomić generator i kompilator. Własne liczniki zwiększają częstość słów, które występują w ogólnym słowniku
częstości co najmniej `own_word_min_frequency` razy na miliard słów. Jeśli ważnego słowa brakuje w istniejącym
`words_*.txt`, można je tam dopisać. Przygotowaną wcześniej listę słów generator zachowuje.

### Rodzaje pomyłek

Nazwy w tabeli występują w rankingu, raporcie i sekcji `[weight]` w `gen.toml`.

| Nazwa | Mechanizm | Przykładowa korekta |
|---|---|---|
| `swap` | Przestawione sąsiednie litery | `jset -> jest` |
| `miss` | Pominięta litera | `kokretny -> konkretny` |
| `extend` | AltGr objął również sąsiednią literę | `włąśnie -> właśnie` |
| `drop` | Pominięty jeden z kilku znaków diakrytycznych | `równiez -> również` |
| `strip` | Pominięte wszystkie znaki diakrytyczne | `sie -> się` |
| `shift` | AltGr przesunięty na sąsiednią literę | `mozę -> może` |
| `vowel` | Zamiana `a` na `e` lub odwrotnie | `tamplate -> template` |
| `double` | Podwojona litera | `weersji -> wersji` |
| `insert` | Dodatkowe naciśnięcie sąsiedniego klawisza | `froim -> from` |
| `subst` | Sąsiedni klawisz zamiast właściwego | `znowi -> znowu` |

### Kalibracja wag

Kalibracja ma sens po zebraniu większej liczby rzeczywistych literówek w obu językach.

```bash
python3 "$TOOLS/calibrate.py"
```

Skrypt sam próbuje odtworzyć każdą pomyłkę z poprawnej formy. Czyta dwie pierwsze kolumny
plików `seed*_<język>.tsv`. Zmiana samej etykiety w trzeciej kolumnie nie zmieni wyniku.
Pary, których generator nie potrafi odtworzyć, pojawiają się w podsumowaniu jako `not modelled`.
Nadal można je umieścić w słowniku jako reguły ręczne.

Wynik zawiera tabele dla EN, PL i obu języków razem. `made` podaje liczbę zaobserwowanych
par danego rodzaju, `share` ich udział w badanym zbiorze, a `weight` wagę pojedynczego wariantu.

Dlaczego udział i waga się różnią? W przykładowej próbce wystąpiło 10 przestawień liter
i 10 dodatkowych uderzeń w sąsiedni klawisz. Jeśli dla tych samych słów można wygenerować
100 przestawień i 1 000 dodatkowych uderzeń, na pojedynczy wariant przypada odpowiednio
10/100 i 10/1 000. Po przyjęciu `swap = 1` daje to `insert = 0,1`.
Bez tego przeliczenia liczne warianty sąsiednich klawiszy zajęłyby nieproporcjonalnie dużo miejsca.

Wybrane wagi z ostatniej kolumny **wspólnej tabeli** trzeba ręcznie przepisać do `[weight]`
w `gen.toml`. Przy niewielu przykładach danego rodzaju warto zachować dotychczasową wagę.
Po zmianie wag kolejno uruchamia się `gen.py` i `compile_dictionary.py`.

## Jak czytać raport

`out/report.txt` odpowiada na pytanie **ile spośród zapisanych literówek generator
przewidziałby sam?** Dla każdego pliku `seed` porównuje pary z rankingiem odpowiedniego języka
przy kilku progach odcięcia. Liczy się zgodność zarówno literówki, jak i poprawnej formy.

W tym przykładzie pliki `seed` zawierały 405 par.
Generator rozpatrzył 60 000 polskich i 20 000 angielskich form. Po filtrowaniu w rankingach
pozostało 5 607 567 propozycji PL i 1 777 961 EN.

| Długość rankingu PL + EN | Znalezione PL z 252 | Znalezione EN ze 153 | Razem z 405 |
|---|---:|---:|---:|
| 4 000 + 1 000 | 57 | 11 | 68 |
| 8 000 + 2 000 | 65 | 17 | 82 |
| 16 000 + 4 000 | 82 | 27 | 109 |
| **32 000 + 8 000** | **105** | **37** | **142** |
| 64 000 + 16 000 | 122 | 52 | 174 |
| Pełne rankingi | 189 | 119 | 308 |

Wyróżniony wiersz odpowiada listom zapisanym w `out/typos_*.tsv`. Pozostałe wiersze
pozwalają ocenić, co zmieniłoby przesunięcie progu. Podwojenie liczby propozycji z 40 do
80 tysięcy dałoby tu dodatkowe 32 trafienia. Nawet w pełnych rankingach brakuje 97 par.

Dla 263 par brakujących przy wybranym progu raport podaje przyczynę.

| Komunikat | Liczba | Interpretacja |
|---|---:|---|
| `below the typo_count cut` | 166 | Generator znalazł parę. Podana pozycja pokazuje, jak daleko jest od progu. |
| `kind of mistake not modelled` | 47 | Generator nie umiał odtworzyć tej pomyłki przy bieżących ustawieniach. |
| `word not in words file` | 34 | Na liście `words_*.txt` brakuje poprawnej formy. |
| `ambiguous` | 13 | Propozycja odpadła przy rozstrzyganiu konkurencyjnych korekt. |
| `typo is a real word` | 3 | Generator uznał wpisaną formę za wartą ochrony. |

Po przekazaniu obu plików `seed` przez `--seed` wszystkie 405 par trafi do słownika,
również te 263, których nie ma w zapisanych rankingach.

Pokrycie dotyczy **różnych zapisanych par**. Pomyłka popełniana codziennie i taka, która
zdarzyła się raz, liczą się tu jednakowo. Z tych danych nie można wywnioskować, jaki procent
błędów klawiatura poprawi podczas kolejnego dnia pracy. Jeśli te same dane posłużyły do
kalibracji, wynik pokazuje dopasowanie do znanej próbki.

Pierwszy wiersz raportu podsumowuje osobno przegląd poprawnych słów. W tym przebiegu
127 słów było już chronionych, a do oceny pozostało 258 propozycji PL i 101 EN.
To liczby z list przeglądowych, niezależne od pomiaru pokrycia.

## Pliki i ustawienia

### Co zmienić i co potem uruchomić

W tabeli **generator** oznacza `gen.py`, a **kompilator** oznacza `compile_dictionary.py`.

| Cel | Zmiana | Co uruchomić |
|---|---|---|
| Zagwarantować konkretną korektę | `seed_pl.tsv` lub `seed_en.tsv` przekazany przez `--seed` | Kompilator |
| Chronić wpisaną formę przed korektą | Dodać do `real_pl.txt` lub `real_en.txt`; usunąć ręczną korektę, jeśli istnieje | Generator -> kompilator |
| Zakończyć przegląd słowa bez jego ochrony | Dopisać `#słowo` w `real_*.txt` | Przy nowym wpisie wystarczy kolejny planowy przebieg |
| Dodać lub usunąć cel korekty | `words_pl.txt` lub `words_en.txt` | Generator -> kompilator |
| Chronić polskie formy angielskiego rdzenia | `stems_en.txt` | Generator -> kompilator |
| Uwzględnić nowy zbiór tekstów | Import przez `own_words.py` i przegląd wyników | Generator -> kompilator |
| Zmienić ocenę rodzaju pomyłki | `[weight]` w `gen.toml` | Generator -> kompilator |
| Zmienić proporcję PL/EN lub limit rozmiaru słownika | Argumenty kompilatora w `run.sh` | Kompilator |
| Odświeżyć pomiar pokrycia po zmianach w `seed` | Pliki `seed*_<język>.tsv` | Generator |

### Trzy listy słów o różnym znaczeniu

`words_*.txt` określa, **na co** generator może poprawiać. `real_*.txt` określa,
**czego** ma nie poprawiać. `stems_en.txt` pozwala chronić całą rodzinę form.

Każda lista zawiera jedno słowo w wierszu. Można zachować liczbę i opis z pliku
przeglądowego. W tych trzech rodzajach plików skrypty ignorują liczbę i komentarz końcowy.

```text
chwile	29512	# -> chwilę (strip)
#dziki	9550	# -> dzięki (miss)
```

| Plik | Wpis bez `#` | Wpis z `#` na początku |
|---|---|---|
| `words_*.txt` | Uwzględnij słowo jako cel korekt | Wyłącz ten cel |
| `real_*.txt` | Chroń słowo jako poprawne | Pozostaw ocenę generatorowi i pomijaj w kolejnych przeglądach |
| `stems_en.txt` | Chroń rozpoznawane polskie formy rdzenia | Wyłącz rdzeń i nie proponuj go ponownie przy imporcie |

Wiersz z `#` i pojedynczym słowem może więc być decyzją użytkownika, nawet jeśli po `#` jest spacja.

### Co zachować przy przenoszeniu katalogu

Do przeniesienia są `seed*.tsv`, `real_*.txt`, `stems_en.txt`, `own_*.txt`, `gen.toml` i własny `run.sh`.
Warto zachować też `words_*.txt`, zwłaszcza po ręcznej edycji lub gdy ważne jest odtworzenie
tego samego zestawu słów. Generator dopisuje formy po zwiększeniu `word_count`.
Zmniejszenie ustawienia nie skraca istniejącego pliku.

`dict/` jest odtwarzalnym cache. W `out/` znajdują się wyniki obliczeń i listy do przeglądu.
Przed usunięciem tego katalogu warto przenieść ręczne decyzje do plików wejściowych. Kandydatów
z `out/own_candidates.tsv` można odtworzyć tylko z odpowiednich tekstów źródłowych.

Katalog roboczy może zawierać nazwy projektów, osób i inne słownictwo z prywatnych rozmów.
To samo dotyczy `out/dictionary.tsv`, wygenerowanego nagłówka i firmware ze słownikiem.

### Ustawienia generatora

[Przykładowy gen.toml](../samples/gen.toml) zawiera opisane ustawienia. Plik jest opcjonalny.
Dla pominiętych pozycji obowiązują wartości z [gen.py](gen.py). Poniższe wartości pochodzą z przykładowego pliku.

| Ustawienie | Wpływ na wynik |
|---|---|
| `languages` | Języki, dla których powstają rankingi, w przykładzie polski i angielski. Zobacz [Inne języki](#inne-języki). |
| `layout`, `key_rows` | Litery wpisywane z AltGr oraz rzędy klawiszy z literami, czyli sąsiedztwo klawiszy. |
| `[alphabet]` | Litery poszczególnych języków. Forma z inną literą nie dostaje propozycji. |
| `[speller]` | Słowniki ortograficzne używane przy listach do przeglądu, w przykładzie Morfeusz i Hunspell `en_US`. |
| `[word_count]` | Liczba form przy tworzeniu i rozszerzaniu list słów dla poszczególnych języków. |
| `[typo_count]` | Liczba reguł zapisywanych z każdego rankingu. |
| `[weight]` | Wagi wariantów pomyłek wspólne dla wszystkich języków. |
| `min_word_length`, `max_word_length` | Zakres długości form, dla których powstają propozycje, w przykładzie 2-16. |
| `letter_mistake_min_length` | Poniżej 4 liter generator rozważa tylko pomyłki z AltGr. |
| `missing_letter_min_length` | Pominięcie litery jest rozważane od 5 liter. |
| `protected_first_letters` | Chroni początkowe litery przed zwykłymi pomyłkami. W przykładzie chroniona jest pierwsza litera. Pomyłki z AltGr nadal są możliwe. |
| `real_word_ratio`, `real_word_ratio_ralt` | Ochrona wpisanej formy, gdy jej częstość przekracza odpowiednio 2% lub 15% częstości proponowanej poprawki. Drugi próg dotyczy pomyłek z AltGr. |
| `real_word_other_language` | Ochrona formy częstszej w innym języku, jeśli występuje w nim co najmniej 300 razy na miliard słów. |
| `review_min_frequency` | Próg umieszczenia słowa na liście do przeglądu, w przykładzie 300 na miliard. |
| `ambiguity_margin` | Przy dwóch kandydatach w jednym języku pierwszy musi mieć co najmniej 10 razy tyle punktów co drugi. |
| `own_word_min_frequency`, `own_word_bonus` | Od częstości 100 na miliard każde własne wystąpienie zwiększa częstość o 10 000 w języku, w którym dana forma jest częstsza. |
| `report_scales` | Mnożniki `typo_count` używane do porównania długości rankingów w raporcie. |

### Argumenty kompilatora

| Argument | Znaczenie |
|---|---|
| `--layout FILE` | Mapowanie dodatkowych liter, np. [polish.json](polish.json). |
| `--seed FILE` | Obowiązkowe reguły. Opcję można powtarzać, po jednej dla każdego pliku. |
| `--ranked FILE[:SHARE]` | Lista od najwyższego priorytetu. `SHARE` określa liczbę wierszy pobieranych w jednej kolejce z tego pliku. |
| `--budget BYTES` | Maksymalny rozmiar skompilowanego słownika w bajtach. Domyślnie 163 840. |
| `--nwords N` | Opcjonalny limit łącznej liczby reguł, razem z ręcznymi. |
| `--max-length N` | Maksymalna długość wpisanej literówki. Domyślnie 16, w przykładach 20. |
| `--output FILE` | Nagłówek C ze słownikiem. |
| `--list FILE` | Reguły wybrane do słownika w kolejności dodawania. |
| `--rest-dir DIR` | Pozostałe reguły z poszczególnych rankingów. |

## Inne języki

Kompilator obsługuje podstawowe litery `a-z` i dodatkowe litery wpisywane przez AltGr
z jednym z tych klawiszy. W [polish.json](polish.json) wpis `"ą": "a"` oznacza AltGr+A,
a `"ź": "x"` oznacza AltGr+X. Dla samych podstawowych liter wystarczy plik JSON zawierający `{}`.

Jeśli inny język korzysta z liter podstawowych A-Z oraz znaków uzyskiwanych
przez AltGr+A-Z, można przygotować własne mapowanie i podać je w `--layout`. Litery uzyskiwane przez sekwencje z martwymi klawiszami wymagają innego
modelu wprowadzania.

Generator wylicza ranking dla każdego języka wymienionego w `gen.toml` i korzysta z tego samego mapowania
co kompilator. Szwedzki z `å`, `ä`, `ö` wpisywanymi jako AltGr+W, A, O oraz angielski:

```toml
languages = ["sv", "en"]
layout = "swedish.json"    # {"å": "w", "ä": "a", "ö": "o"}

[alphabet]
sv = "abcdefghijklmnopqrstuvwxyzåäö"
en = "abcdefghijklmnopqrstuvwxyz"

[speller]
sv = "hunspell:sv_SE"
en = "hunspell:en_US"
```

- `languages`: kody języków pakietu `wordfreq`. Dla języka, którego `wordfreq` nie ma, częstości trzeba zapisać
  samemu w `dict/<lang>_wordfreq.txt`: linie `słowo liczba`.
- `layout`: plik JSON z literami pisanymi z AltGr i ich klawiszami. Ten sam plik dostaje
  `compile_dictionary.py` jako `--layout`. Gdy takich liter nie ma: `{}`.
- `[alphabet]`: litery każdego języka. Język bez wpisu dostaje wszystkie litery klawiatury.
- `[speller]`: słownik ortograficzny, który skraca `out/real_<lang>_new.txt`: `"morfeusz"` (polski) albo
  `"hunspell:NAME"` (pliki `NAME.aff` i `NAME.dic`; `spylls` ma wbudowane `en_US`, `ru` i `sv_SE`). Bez wpisu
  wypisywana jest tam każda wyliczona literówka używana co najmniej `review_min_frequency` razy na miliard słów.
- `[word_count]`, `[typo_count]`: po jednym wpisie na język. Bez wpisu: 20000 słów i 8000 literówek.
- `key_rows`: rzędy klawiszy z literami, gdy keymapa nie jest QWERTY.

Każdy plik z `pl` albo `en` w nazwie ma odpowiednik: `words_sv.txt`, `real_sv.txt`, `seed_sv.tsv`,
`out/typos_sv.tsv`. W `run.sh` trzeba zmienić nazwy w liniach `--seed` i `--ranked`. `stems_en.txt` działa tylko dla
polskiego razem z angielskim. Wagi w `[weight]` są policzone z polskich i angielskich literówek: gdy w
`seed_<lang>.tsv` będą literówki nowego języka, trzeba je policzyć od nowa (`calibrate.py`).

Nie są obsługiwane:

- litery na własnych klawiszach, jak `ä`, `ö`, `ü`, `ß` w układzie niemieckim i litery narodowe większości układów
  ISO,
- układ ustawiony w systemie operacyjnym, który przenosi litery `a`-`z` na inne klawisze (QWERTZ, AZERTY),
- litery pisane martwymi klawiszami.

Niemiecki pisany na układzie, który ma te litery pod AltGr (np. EurKey), pasuje.

Firmware zna 52 symbole słownika: klawisze A-Z i te same klawisze z AltGr. Pozostałe układy nie są
zaimplementowane ani sprawdzone: moduł powstał na klawiaturach z układem US. Przeróbka powinna być możliwa (symbol
ma 6 bitów, 11 wartości jest wolnych): o przeróbkę kodu można poprosić swojego agenta AI. Do zmiany są: zamiana
klawisza na symbol i z powrotem w `autocorrect.c`, klasa `Alphabet` w `compile_dictionary.py` i sekcja "Keyboard"
w `gen.py`.

## Co zrobić, gdy...

### Brakuje konkretnej korekty

Najpierw warto sprawdzić `out/dictionary.tsv`. Jeśli brakuje tam konkretnej pary,
wystarczy dopisać ją do pliku przekazywanego przez `--seed` i ponownie uruchomić kompilator.
Po kolejnym przebiegu `gen.py` w `out/report.txt` pojawi się też informacja,
czy generator przewidział tę parę samodzielnie.

### Słownik zmienia poprawne słowo, które ma pozostać bez zmian

Warto sprawdzić pierwszą kolumnę plików przekazanych przez `--seed`. Jeśli znajduje się tam
dane słowo, trzeba usunąć ręczną regułę. Przy korzystaniu z rankingu warto też dodać słowo
do `real_pl.txt` lub `real_en.txt`, aby reguła nie wróciła z generatora.
Dla całej rodziny form, np. `tasków` i `taskiem`, można zamiast tego dodać `task` do
`stems_en.txt`. Po zmianie list chronionych słów trzeba ponownie wygenerować rankingi
i skompilować słownik.

### Generator traktuje powtarzającą się literówkę jak poprawne słowo

Forma taka jak `commited` może występować w tekstach na tyle często, że generator zacznie
ją chronić. Własne liczniki mogą jeszcze wzmocnić ten efekt. Jeżeli oczekiwaną formą jest
zawsze `committed`, wystarczy ręczna reguła `commited -> committed`. Wpis `#commited`
w `real_en.txt` sam w sobie nie wymusi korekty.

### Po imporcie dużego zbioru tekstów brakuje ważnych słów

Plik `own_<nazwa>.txt` pokazuje, co importer policzył. Plik `words_*.txt` określa możliwe
cele korekt. Jeśli forma jest tylko w pierwszym, można ją dopisać do drugiego i uruchomić
generator. Wysoka częstość słowa zwiększa szanse jego literówek w rankingu.
Miejsce konkretnej parze zapewnia `--seed`.

### Reguła jest w rankingu, ale brakuje jej w nagłówku

Warto porównać `out/dictionary.tsv`, ostatnią wybraną pozycję z danego rankingu
i `out/typos_*_rest.tsv`. Zmiana udziału w `--ranked` lub limitu rozmiaru słownika przesuwa granicę
dla całego języka. Pojedynczą parę można przenieść do reguł ręcznych.
W obu przypadkach wystarczy ponowna kompilacja słownika.
