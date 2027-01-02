# Narzędzia słownika

[English version](README.md)

Firmware klawiatury samo poprawia literówki. Potrzebuje do tego słownika, czyli listy reguł "literówka → poprawne
słowo". W tym katalogu są skrypty, które przygotowują słownik, a ten plik opisuje, jak go przygotować.

Przykłady są dla polskiego i angielskiego, pisanych na układzie "polish programmers" (polskie litery pod prawym AltGr).
Inny język: zobacz [Inne języki](#inne-języki). Do gotowych list literówek wystarczy `compile_dictionary.py`
i [README modułu](../README.md).

Skrypty działają offline: czytają tylko lokalne pliki. Dane, z których powstaje słownik, są osobiste (własne słowa,
własne literówki), więc trzyma się je poza tym repozytorium, we własnym katalogu roboczym. Mały przykład takiego
katalogu to [samples/](../samples/).

## Po co własny słownik

Ile reguł się zmieści, zależy od klawiatury. Autocorrect wbudowany w QMK ogranicza słownik do 64 kB. Kontroler
z 32 kB Flash, taki jak Pro Micro, nie ma na słownik prawie wcale miejsca. Klawiatury, na których powstał ten
moduł, mają 256 kB Flash: na słownik zostaje około 160 kB, a to około 12 tysięcy reguł
(zobacz [Dictionary capacity](../README.md#dictionary-capacity)). To przypadek komfortowy.

Nawet wtedy w słowniku jest mała część tego, co da się pomylić:

- jedno słowo da się pomylić na kilkanaście sposobów,
- polskie słowo ma kilkanaście albo kilkadziesiąt form, a każda forma ma własne literówki,
- do tego dochodzi angielski.

Z 80 tysięcy najczęstszych słów polskich i angielskich `gen.py` robi ponad 7 milionów literówek. Przy 12 tysiącach
reguł regułę dostaje jedna z nich na sześćset. Przy mniejszym Flash jeszcze mniej.

Reguły muszą więc dotyczyć literówek, które naprawdę się zdarzą, a to zależy od człowieka: jakich słów używa
i jakie pomyłki robi. Stąd słownik dopasowany do jednej osoby. Im mniejszy budżet (`--budget`
w `compile_dictionary.py`), tym ważniejszy jest ten wybór.

## Dwa rodzaje literówek

Cały opis opiera się na tym rozróżnieniu:

- **literówka zarejestrowana** zdarzyła się naprawdę i została zapisana,
- **literówka wyliczona** to przewidywanie programu: jeszcze się nie zdarzyła, ale przy tym profilu pomyłek jest
  prawdopodobna.

Do firmware trafiają wszystkie zarejestrowane i tyle wyliczonych, ile się zmieści.

### Literówki zarejestrowane

Są w plikach `seed_pl.tsv` i `seed_en.tsv`. Pochodzą z dwóch źródeł:

- **Lista zbierana ręcznie przez rok**
  w [typing-helpers-dyslexic](https://github.com/jbanaszczyk/typing-helpers-dyslexic):
  kilkadziesiąt literówek. Mało.
- **Logi rozmów z Claude Code.** To zapis tego, co naprawdę zostało wpisane z klawiatury, razem z pomyłkami.
  `own_words.py` wyszukuje w nich słowa, które wyglądają na literówki. Po ręcznym przeglądzie zostaje około stu na
  język.

Kolejnym źródłem może być historia z ChatGPT; na jej eksport czeka się kilka dni.

Razem to kilkaset literówek. Do statystyki z prawdziwego zdarzenia daleko, ale dane są prawdziwe.

Jedna linia pliku to literówka, poprawne słowo i rodzaj pomyłki:

```text
mozę	może	shift
```

Rodzaje pomyłek:

| Nazwa    | Co się stało                         | Przykład               |
|----------|--------------------------------------|------------------------|
| `swap`   | dwie sąsiednie litery przestawione   | `jset` → jest          |
| `miss`   | litera pominięta                     | `kokretny` → konkretny |
| `extend` | AltGr objął też sąsiednią literę     | `włąśnie` → właśnie    |
| `drop`   | jeden ogonek pominięty               | `równiez` → również    |
| `strip`  | wszystkie ogonki pominięte           | `sie` → się            |
| `shift`  | ogonek na sąsiedniej literze         | `mozę` → może          |
| `vowel`  | a zamienione z e                     | `tamplate` → template  |
| `double` | litera podwojona                     | `weersji` → wersji     |
| `insert` | dodatkowo wciśnięty sąsiedni klawisz | `froim` → from         |
| `subst`  | sąsiedni klawisz zamiast właściwego  | `znowi` → znowu        |

Dwie pomyłki w jednym słowie zapisuje się jako `swap,double`. Gdy nie wiadomo, co to za pomyłka: `manual`.

Literówki zarejestrowane mają dwie role:

1. Trafiają do firmware zawsze i wszystkie.
2. Z nich powstaje profil pomyłek: jak często zdarza się każdy rodzaj. Profil to wagi w `gen.toml`. Przy kilkuset
   literówkach wagi częstych pomyłek są wiarygodne, a rzadkich tylko przybliżone.

### Literówki wyliczone

Literówek zarejestrowanych jest za mało, żeby wypełnić słownik. Resztę wylicza `gen.py`:

1. Bierze kilkadziesiąt tysięcy najczęstszych słów polskich i angielskich.
2. W każdym słowie robi każdą pomyłkę z tabeli powyżej, w każdym możliwym miejscu. Ze słowa "może" powstają między
   innymi `mżoe`, `moze`, `mozę` i `możę`.
3. Odrzuca literówki, których nie wolno poprawiać (lista niżej).
4. Każdej pozostałej daje punkty: częstość słowa razy waga rodzaju pomyłki. `jset` dostaje dużo punktów, bo "jest" to
   jedno z najczęstszych słów, a przestawienie liter to częsta pomyłka.
5. Sortuje od największej liczby punktów i zapisuje kilkadziesiąt tysięcy najlepszych do `out/typos_pl.tsv`
   i `out/typos_en.tsv`.

Pierwszej litery słowa program nie zmienia, a w krótkich słowach robi tylko pomyłki z ogonkami.

**Skąd słowa i ich częstość:**

- `wordfreq` to gotowa lista: słowo i jak często się pojawia w Wikipedii, wiadomościach, książkach i na forach. Jest
  ogólna. Nie wie nic o słownictwie programisty.
- `own_*.txt` to własne słowa, policzone z logów rozmów. Słowo, które w nich występuje, dostaje dodatkowe punkty.
  Każde źródło (komputer, inny czat) ma własny plik, a wszystkie się sumują.
- `words_pl.txt` i `words_en.txt` to lista słów, dla których `gen.py` wylicza literówki. Można z niej słowo wykreślić
  albo je dopisać.

**Których literówek nie wolno poprawiać.** Poprawka, która zmienia dobre słowo na inne, jest gorsza niż brak
poprawki. `gen.py` odrzuca wyliczoną literówkę, gdy:

- jest zwykłym słowem: `form` powstaje z przestawienia liter w "from", ale to normalne słowo,
- jest słowem drugiego języka: `jets` powstaje z "jest", ale po angielsku to zwykłe słowo,
- jest polską odmianą angielskiego słowa: "tasków", "commitem". Takie słowa są w `stems_en.txt`, raz, bez odmiany:
  `task` chroni wszystkie formy,
- jest na liście `real_pl.txt` albo `real_en.txt`. To słowa poprawne, które wyglądają jak literówka innego słowa:
  `naprawę` to "naprawdę" bez jednej litery. Listy prowadzi się ręcznie, opis niżej,
- pasuje do kilku słów: `taks` może być pomyłką w "task", "tasks" albo "takes", więc poprawka byłaby zgadywaniem,
- w każdym języku prowadzi do innego słowa: `tylo` to po polsku "tylko", a po angielsku "typo".

Polskie słowa bez ogonków ("moze", "jesli") są traktowane łagodniej. W internecie są częste, więc wyglądają na
zwykłe słowa, a to właśnie je najbardziej trzeba poprawiać. Progi są w `gen.toml`, każdy z komentarzem.

Te reguły są ogólne, a pomyłki osobiste. Kto naprawdę pisze `jets` zamiast "jest" albo `tylo` zamiast "tylko",
zapisuje taką literówkę jako zarejestrowaną w `seed_*.tsv`. Wtedy trafia ona do firmware mimo reguł.

## Schemat

```mermaid
flowchart TD
    AHK["lista zbierana ręcznie"] --> SEED
    LOGS["logi rozmów"] -->|kandydaci, ręczny przegląd| SEED
    LOGS --> OWN["własne słowa<br>own_*.txt"]
    SEED["LITERÓWKI ZAREJESTROWANE<br>seed_*.tsv"] --> PROFILE["profil pomyłek<br>wagi w gen.toml"]
    PROFILE --> GEN
    OWN --> GEN
    WF["częstość słów<br>wordfreq"] --> GEN
    GEN["LITERÓWKI WYLICZONE<br>out/typos_*.tsv"] -->|tyle, ile się zmieści| FW
    SEED -->|wszystkie| FW["słownik w firmware<br>autocorrect_dictionary.h"]
    GEN -->|reszta| REST["AutoHotkey, Espanso<br>out/typos_*_rest.tsv"]
```

## Co trafia do firmware

`compile_dictionary.py` składa słownik w tej kolejności:

1. wszystkie literówki zarejestrowane (opcja `--seed`),
2. literówki wyliczone (opcja `--ranked`), od największej liczby punktów, aż skończy się miejsce. Liczba po
   dwukropku ustala proporcję: w `samples/run.sh` trzy polskie na jedną angielską.

Co po tym zostaje do obejrzenia:

- `out/dictionary.tsv`: co trafiło do firmware, w kolejności dodawania,
- `out/typos_*_rest.tsv`: literówki wyliczone, które się nie zmieściły. `ahk2espanso.py` przerabia je na format
  AutoHotkey albo Espanso,
- `out/report.txt`: sprawdzian. Ile literówek zarejestrowanych `gen.py` wyliczyłby sam i dlaczego nie wyliczył
  reszty.

## Ręczne wpisy i ich skutek

| Plik                           | Wpis                       | Skutek                                                          |
|--------------------------------|----------------------------|-----------------------------------------------------------------|
| `seed_pl.tsv`, `seed_en.tsv`   | `literówka, słowo, rodzaj` | firmware zawsze poprawia `literówka` -> `słowo`                 |
| `real_pl.txt`, `real_en.txt`   | `słowo`                    | `słowo` jest poprawne, `gen.py` nigdy nie klasyfikuje jako `literówka` |
| `real_pl.txt`, `real_en.txt`   | `#słowo`                   | słowo potencjalnie jest zostaje literówką, `gen.py` więcej nie pyta               |
| `stems_en.txt`                 | `word`           | jego polskie formy nigdy nie są literówkami                     |
| `stems_en.txt`                 | `#słowo`                   | wyłączone, `own_words.py` nie dopisuje go ponownie              |
| `words_pl.txt`, `words_en.txt` | słowo                      | `gen.py` wylicza literówki tego słowa                           |
| `words_pl.txt`, `words_en.txt` | usunięta linia, `#słowo`   | żadna wyliczona reguła nie poprawia na to słowo                 |
| `own_NAME.txt`                 | nie edytuje się ręcznie    | częstość słów z własnych tekstów                                |

- **`seed_*.tsv` wygrywa ze wszystkim.** Reguła jest wpisywana do słownika przed wyliczonymi, także wtedy, gdy
  literówka jest wpisana do `real_*.txt`.
- **`real_*.txt`** Słowo nie jest literówką 
- **`stems_en.txt`**: formy powstają z końcówek `POLISH_ENDINGS` w `gen.py` (`task` → `tasków`, `taskiem`). Takie
  formy nie są też wypisywane w `out/own_candidates.tsv`.
- **`own_NAME.txt`** pisze `own_words.py`. Każde użycie słowa podnosi jego częstość o `own_word_bonus`, więc pojedynczy
  ręczny wpis prawie niczego nie zmienia. Znaczenie ma dopiero nowe duże źródło tekstu (logi z innego komputera,
  eksport ChatGPT).

Co uruchomić po zmianie:

- `seed_*.tsv`: `compile_dictionary.py`. Po wielu nowych liniach najpierw `calibrate.py`, bo wagi rodzajów pomyłek
  są liczone tylko z `seed_*.tsv`.
- `real_*.txt`, `stems_en.txt`, `words_*.txt`, `own_NAME.txt`: `gen.py`, potem `compile_dictionary.py`.
- Wpis `#słowo` w `real_*.txt`: nic.

## Co zrobić, gdy...

Kroki są w `run.sh`, w kolejności wykonywania. Zwykle uruchamia się je pojedynczo, więc niepotrzebne są
zakomentowane. Plik służy też za ściągę: widać w nim, co jest po czym.

Skrypty czytają i piszą w bieżącym katalogu, czyli w katalogu roboczym. Ich argumenty opisuje
[Opis skryptów](#opis-skryptów).

### ...firmware nie poprawia literówki, która się zdarza

Trzeba ją dopisać do `seed_pl.tsv` albo `seed_en.tsv` i uruchomić `compile_dictionary.py`. Wyliczanie od nowa nie
jest potrzebne: literówki zarejestrowane trafiają do słownika zawsze.

### ...firmware poprawia dobre słowo

Na bieżąco: Backspace cofa poprawkę. Na stałe: trzeba znaleźć tę regułę w `out/dictionary.tsv` i usunąć przyczynę.

- Angielskie słowo z polską końcówką: dopisać rdzeń do `stems_en.txt`.
- Reguła pochodzi z `seed_*.tsv`: usunąć tę linię.
- Do danego słowa nie ma być żadnych literówek: wykreślić je z `words_*.txt`.
- Poprawiane słowo jest dobrym słowem, tylko podobnym do innego: dopisać je do `real_pl.txt` albo `real_en.txt`.

Potem trzeba wyliczyć literówki od nowa (`gen.py`, kilka minut) i uruchomić `compile_dictionary.py`.

### ...`gen.py` skończył liczyć

Trzeba przejrzeć `out/real_pl_new.txt` i `out/real_en_new.txt`. Są w nich wyliczone literówki, które słownik
ortograficzny (Morfeusz dla polskiego, Hunspell dla angielskiego: `[speller]` w `gen.toml`) zna jako poprawne słowa,
od najczęstszych:

```text
naprawę	4365	# -> naprawdę (miss)
```

Kolumny: słowo, jak często jest używane, do czego firmware by je poprawiło. Każdą linię przenosi się do `real_pl.txt`
albo `real_en.txt`:

- bez zmian, gdy to dobre słowo. `gen.py` przestaje robić z niego literówkę,
- ze znakiem `#` na początku, gdy to jednak literówka (`#tez`). Zostaje literówką, a `gen.py` więcej o nią nie pyta.

Linia, która zostaje w `out`, niczego nie zmienia: słowo dalej jest literówką i wróci na listę przy następnym
uruchomieniu. Słowa rzadsze niż `review_min_frequency` z `gen.toml` na listę nie trafiają. Oba słowniki
sprawdzają literówki obu języków: `cos` (z polskiego "coś") trafia do `out/real_en_new.txt`.

### ...przybyło logów rozmów

Trzeba uruchomić `own_words.py`. Skrypt robi trzy rzeczy, a dwie z nich wymagają ręcznego przeglądu:

- dolicza słowa do `own_*.txt`. Licznik słowa nigdy nie maleje, więc skasowane logi niczego nie psują,
- dopisuje na końcu `stems_en.txt` angielskie słowa znalezione w polskiej odmianie. **Trzeba przejrzeć, co
  `own_words.py` tam dopisał.** Błędne słowo wyłącza się znakiem `#` na początku linii,
- zapisuje `out/own_candidates.tsv`: słowa nieznane, które różnią się jedną literą od znanego. **Trzeba je przejrzeć
  ręcznie.** Prawdziwe literówki przepisuje się do `seed_*.tsv`, reszta to nazwy własne
  i żargon.

Dwie rzeczy, o których łatwo zapomnieć:

- `out/own_candidates.tsv` jest nadpisywany przy każdym uruchomieniu. Notatki wpisane do niego przepadają.
- Claude Code kasuje stare logi rozmów po 30 dniach. Dłużej trzyma je `"cleanupPeriodDays": 3650`
  w `~/.claude/settings.json`.

### ...przybyło dużo literówek zarejestrowanych

Trzeba uruchomić `calibrate.py`. Wypisuje wagi rodzajów pomyłek, które przepisuje się ręcznie do `gen.toml`. Potem
`gen.py` i `compile_dictionary.py`. Przy kilku nowych literówkach nie warto.

### ...zmienia się komputer

Trzeba przenieść `seed_*.tsv`, `own_*.txt`, `stems_en.txt`, `real_*.txt`, `gen.toml`, `run.sh` oraz `words_*.txt`,
jeśli były edytowane ręcznie. Katalogi `dict/` i `out/` powstają od nowa.

## Pułapki

- **Stała literówka wygląda jak słowo.** `commited` to błąd tak powszechny, że jest na liście `wordfreq`. Użyty we
  własnych tekstach dostaje dodatkowe punkty, tak jak każde znane słowo. `gen.py` uznaje go wtedy za prawdziwe słowo
  i nie wylicza poprawki na "committed". Takie literówki trzeba zapisać jako zarejestrowane.
- **Więcej literówek wyliczonych niewiele daje.** Prawdziwe literówki dotyczą rzadkich słów, a te są daleko
  w rankingu. Dlatego literówki zarejestrowane trafiają do firmware zawsze i nie konkurują z wyliczonymi.

## Pliki w katalogu roboczym

| Plik                           | Co to jest                                   | Kto zapisuje                     | Kto czyta                                         |
|--------------------------------|----------------------------------------------|----------------------------------|---------------------------------------------------|
| `seed_pl.tsv`, `seed_en.tsv`   | literówki zarejestrowane                     | ręcznie                          | `compile_dictionary.py`, `gen.py`, `calibrate.py` |
| `own_<NAME>.txt`               | własne słowa z licznikami                    | `own_words.py`                   | `gen.py`                                          |
| `stems_en.txt`                 | angielskie słowa odmieniane po polsku        | `own_words.py` dopisuje, ręcznie | `gen.py`, `own_words.py`                          |
| `real_pl.txt`, `real_en.txt`   | słowa, które nigdy nie są literówkami        | ręcznie                          | `gen.py`                                          |
| `gen.toml`                     | ustawienia                                   | ręcznie                          | `gen.py`                                          |
| `run.sh`                       | kroki w kolejności wykonywania               | ręcznie                          |                                                   |
| `words_pl.txt`, `words_en.txt` | słowa, dla których wyliczane są literówki    | `gen.py` dopisuje, ręcznie       | `gen.py`                                          |
| `dict`                         | częstości słów wyeksportowane z `wordfreq`   | `gen.py`                         | `gen.py`, `own_words.py`                          |
| `out/typos_{pl,en}.tsv`        | literówki wyliczone                          | `gen.py`                         | `compile_dictionary.py`                           |
| `out/real_{pl,en}_new.txt`     | wyliczone literówki, które są słowami        | `gen.py`                         | ręczny przegląd                                   |
| `out/report.txt`               | sprawdzian na literówkach zarejestrowanych   | `gen.py`                         | ręczny przegląd                                   |
| `out/own_candidates.tsv`       | prawdopodobne literówki z własnych tekstów   | `own_words.py`                   | ręczny przegląd                                   |
| `out/dictionary.tsv`           | reguły słownika                              | `compile_dictionary.py`          | ręczny przegląd                                   |
| `out/typos_{pl,en}_rest.tsv`   | literówki wyliczone, które się nie zmieściły | `compile_dictionary.py`          | opcjonalnie `ahk2espanso.py`                      |

`dict`, `out/` i nieedytowane `words_*.txt` można skasować w każdej chwili: skrypty utworzą je od nowa.

## Co jest prywatne

Katalogu roboczego nie należy publikować bez zastanowienia:

- `own_*.txt` i `out/own_candidates.tsv` powstają z prywatnych rozmów. Lista słów zdradza nazwy projektów i ludzi.
- `seed_*.tsv` zwykle pochodzą z tych samych rozmów.
- `autocorrect_dictionary.h` zawiera wszystkie literówki zarejestrowane.

Z modułem rozpowszechniane są tylko małe przykłady w [samples/](samples/).

## Bez prywatnego słownika

Firmware używa `private/autocorrect_dictionary.h` z userspace. Jeśli go nie ma, budowany jest z
`samples/autocorrect_dictionary.h`: to kilkadziesiąt reguł, które pokazują tylko, że moduł działa, a kompilator wypisuje
o tym komunikat. Po zmianie list w `samples/` trzeba go utworzyć ponownie: `samples/make_sample_dictionary.sh`.

`samples/run.sh` generuje z tych samych przykładów słownik pełnej wielkości, w kilka minut.

## Opis skryptów

Pakiety z `requirements.txt` są potrzebne `gen.py` (`wordfreq` tylko do pierwszego eksportu częstości, `morfeusz2`
i `spylls` to słowniki ortograficzne działające offline, potrzebne tylko wtedy, gdy wymienia je `[speller]`
w `gen.toml`) i `ahk2espanso.py` (`pyyaml`).

### `own_words.py`: własne słownictwo

```sh
python3 $TOOLS/own_words.py --name NAME --source claude|chatgpt [--path DIR]
```

Importuje teksty napisane własnoręcznie. Im więcej tekstu, tym lepiej. `--name` określa źródło, na przykład komputer
albo czat: jedno źródło, jeden plik `own_<NAME>.txt`.

| `--source` | Co czyta                                                                          |
|------------|-----------------------------------------------------------------------------------|
| `claude`   | logi Claude Code: `~/.claude/projects/*/*.jsonl`, albo `DIR/*/*.jsonl` z `--path` |
| `chatgpt`  | rozpakowany eksport ChatGPT: `DIR/conversations.json`. `--path` jest wymagany     |

Z obu źródeł czytane są tylko wiadomości użytkownika. Wklejony tekst, kod, ścieżki, wiadomości głosowe i listy słów
są pomijane.

Zapisuje:

- `own_<NAME>.txt`: słowo i ile razy zostało wpisane. Ponowne uruchomienie zostawia większy z dwóch liczników
  słowa, starego i nowego.
- `stems_en.txt`: angielskie słowa znalezione z polskimi końcówkami (`task`, znalezione jako `tasków`). Skrypt tylko
  dopisuje na końcu.
- `out/own_candidates.tsv`: nieznane słowa odległe o jedną pomyłkę od znanego słowa. Kolumny: ile razy wpisane,
  literówka, zgadnięte słowo, rodzaj pomyłki, język zgadniętego słowa, log10 jego częstości. Żaden skrypt tego
  pliku nie czyta.

Inne źródło tekstu (poczta, notatki, inny czat) dopisuje się w `own_words.py`: to funkcja, która zwraca tekst
kolejnych wiadomości, zarejestrowana w `SOURCES`. Wzorem jest `read_claude_messages()`. Tekst musi być napisany
własnoręcznie: cytaty i wklejki dodają słowa i literówki innych ludzi.

### `calibrate.py`: wagi rodzajów pomyłek

```sh
python3 $TOOLS/calibrate.py
```

Czyta `seed*.tsv`. Wypisuje jedną tabelę na język i jedną dla obu języków razem:

```text
seed en + pl (the weights are shared by both languages): 334 typos, not modelled 10%
  kind    made share weight
  miss     103  31%   1.07
  swap      84  25%   1.00
  extend    19   6%   4.05
```

- `made`: ile literówek zarejestrowanych to pomyłki tego rodzaju,
- `weight`: jak prawdopodobna jest jedna literówka tego rodzaju w porównaniu ze `swap`. To `made` podzielone przez
  liczbę literówek tego rodzaju, które `gen.py` robi z tych samych słów, a potem przez taki sam iloraz dla `swap`,
- `not modelled`: literówki zarejestrowane, których `gen.py` nie robi żadnym ze swoich rodzajów pomyłek.

Ostatnią kolumnę ostatniej tabeli przepisuje się ręcznie do `[weight]` w `gen.toml`.

### `gen.py`: literówki wyliczone

```sh
python3 $TOOLS/gen.py          # several minutes
```

Czyta `gen.toml`, `own_*.txt`, `stems_en.txt`, `words_*.txt`, `real_*.txt` i `seed*.tsv`. Pierwsze uruchomienie
eksportuje częstości słów z pakietu `wordfreq` do `dict/`.

Zapisuje:

- `out/typos_pl.tsv`, `out/typos_en.tsv`: literówka, słowo, rodzaj pomyłki, od największej liczby punktów.
- `words_pl.txt`, `words_en.txt`: słowa, dla których wyliczane są literówki. Powstają, gdy ich nie ma. Później
  `gen.py` tylko do nich dopisuje, gdy rośnie `word_count`, więc można je edytować ręcznie.
- `out/real_pl_new.txt`, `out/real_en_new.txt`: wyliczone literówki, które słownik ortograficzny zna jako słowa.
  Słowo obu języków jest zapisywane raz, do pliku tego języka, który używa go częściej.
- `out/report.txt`: sprawdzian wyniku na literówkach zarejestrowanych.

`real_pl.txt` i `real_en.txt` `gen.py` tylko czyta.

Ustawienia są opcjonalne, w `gen.toml` w katalogu roboczym. Brakujące ustawienie ma wartość domyślną zapisaną
w `gen.py`. Błędna nazwa to błąd. [samples/gen.toml](../samples/gen.toml) zawiera wszystkie ustawienia, każde
z komentarzem i przykładem.

| Ustawienie                                 | Znaczenie                                                            |
|--------------------------------------------|----------------------------------------------------------------------|
| `languages`                                | języki, zobacz [Inne języki](#inne-języki)                           |
| `layout`, `key_rows`                       | litery pisane z prawym Altem, rzędy klawiszy z literami              |
| `[alphabet]`                               | litery każdego języka                                                |
| `[speller]`                                | słownik ortograficzny każdego języka                                 |
| `[word_count]`                             | dla ilu najczęstszych słów wyliczane są literówki                    |
| `[typo_count]`                             | ile literówek jest zapisywanych do `out/typos_*.tsv`                 |
| `[weight]`                                 | jak prawdopodobny jest każdy rodzaj pomyłki                          |
| `min_word_length`, `max_word_length`       | długość słów, dla których wyliczane są literówki                     |
| `letter_mistake_min_length`                | w krótszym słowie robione są tylko pomyłki z prawym Altem            |
| `missing_letter_min_length`                | w krótszym słowie litera nie jest pomijana                           |
| `protected_first_letters`                  | ile liter na początku słowa nigdy nie jest zmienianych               |
| `real_word_ratio`, `real_word_ratio_ralt`  | jak częsta musi być literówka, żeby była uznana za słowo             |
| `real_word_other_language`                 | jak częsta musi być, żeby była uznana za słowo innego języka         |
| `review_min_frequency`                     | jak częste musi być słowo, żeby było wypisane w `out/real_*_new.txt` |
| `ambiguity_margin`                         | kiedy literówka pasująca do dwóch słów jest mimo to poprawiana       |
| `own_word_bonus`, `own_word_min_frequency` | ile zyskuje słowo z `own_*.txt`                                      |
| `report_scales`                            | rozmiary list porównywane w `out/report.txt`                         |

### `compile_dictionary.py`: słownik

```sh
python3 $TOOLS/compile_dictionary.py \
    --layout $TOOLS/polish.json \
    --seed seed_pl.tsv --seed seed_en.tsv \
    --ranked out/typos_pl.tsv:3 --ranked out/typos_en.tsv:1 \
    --max-length 20 \
    --output /path/to/userspace/users/<name>/private/autocorrect_dictionary.h \
    --list out/dictionary.tsv \
    --rest-dir out
```

Wszystkie opcje opisuje [README modułu](../README.md#compiler-options).

### `ahk2espanso.py`: listy literówek dla komputera

```sh
python3 $TOOLS/ahk2espanso.py --input out/typos_pl_rest.tsv --output typos_pl.ahk
python3 $TOOLS/ahk2espanso.py --input my_old_list.ahk --output seed_candidates.tsv
```

Przerabia między TSV, hotstringami AutoHotkey (`.ahk`) i regułami Espanso (`.yml`), w każdą stronę. Format wynika
z rozszerzenia pliku. Obsługiwane są tylko zwykłe reguły "słowo → słowo"; wszystko inne w pliku wejściowym to błąd.

## Formaty plików

### Listy literówek

`seed*.tsv` i `out/typos_*.tsv` mają trzy kolumny oddzielone tabulatorami: literówka, poprawne słowo, rodzaj pomyłki.

```text
mozę	może	shift
```

### Listy słów

`words_*.txt`, `real_*.txt` i `stems_en.txt` mają jeden format (`read_word_list()` w `gen.py`). Jedno słowo w linii;
kolumny oddziela dowolna liczba spacji albo tabulatorów:

```text
word
word 1234
word 1234  # comment
#word 1234 # comment
# word
# Any other text
```

Po słowie może być liczba, a linię może kończyć komentarz po `#`; skrypty pomijają jedno i drugie. `#` przed słowem,
ze spacjami albo bez, wyłącza słowo. Co to znaczy, zależy od pliku: dla słowa nie są wyliczane literówki
(`words_*.txt`), słowo zostaje literówką (`real_*.txt`), słowo nie jest proponowane ponownie (`stems_en.txt`). Każda
inna linia zaczynająca się od `#` to komentarz. Linia, która nie jest ani jednym, ani drugim, to błąd.

## Inne języki

`compile_dictionary.py` działa z każdym alfabetem, zobacz
[Define your language alphabet](../README.md#define-your-language-alphabet).

`gen.py` wylicza listę literówek dla każdego języka wymienionego w `gen.toml`. Język pasuje, jeśli każdą jego literę
pisze się jednym z klawiszy `a`-`z`, samym albo z prawym Altem. Szwedzki z `å`, `ä`, `ö` pisanymi jako prawy
Alt+`w`, `a`, `o` oraz angielski:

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
- `layout`: plik JSON z literami pisanymi z prawym Altem i ich klawiszami. Ten sam plik dostaje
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

Niemiecki pisany na układzie, który ma te litery pod prawym Altem (np. EurKey), pasuje.

Firmware zna 52 symbole słownika: klawisze A-Z i te same klawisze z prawym Altem. Pozostałe układy nie są
zaimplementowane ani sprawdzone: moduł powstał na klawiaturach z układem US. Przeróbka powinna być możliwa (symbol
ma 6 bitów, 11 wartości jest wolnych): o przeróbkę kodu można poprosić swojego agenta AI. Do zmiany są: zamiana
klawisza na symbol i z powrotem w `autocorrect.c`, klasa `Alphabet` w `compile_dictionary.py` i sekcja "Keyboard"
w `gen.py`.
