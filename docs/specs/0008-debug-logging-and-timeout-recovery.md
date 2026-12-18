# Specyfikacja: logi diagnostyczne i odzyskiwanie po timeoutie

## Cel i zakres

Specyfikacja określa bezpieczne logowanie przebiegu żądań modelu oraz sposób
wznowienia niedokończonej iteracji po timeoutie. Szczegóły wykonywania komend
pozostają określone w [specyfikacji 0001](./0001-hitl-shell-execution.md),
a historia sesji w [specyfikacji 0003](./0003-session-history-and-prompt-context.md).

## Konfiguracja

Opcje runtime są umieszczane w głównym pliku `config.yml` przed polem `models`.
Nieznane pola i niepoprawne wartości nadal powodują czytelny błąd konfiguracji.

```yaml
runtime:
  model_timeout_seconds: 60
  debug_logging: false
  debug_log_file: ~/.local/state/agentrp/agent-debug.log
  include_error_excerpt: true
  include_response_excerpt: true
  debug_log_max_bytes: 1048576
  debug_log_backup_count: 3
  retry_after_timeout: manual

models:
  # ...
```

- `model_timeout_seconds` — dodatni, skończony timeout żądania do dostawcy;
  domyślnie 60 sekund.
- `debug_logging` — domyślnie `false`; włącza lub wyłącza plik diagnostyczny.
- `debug_log_file` — ścieżka logu; domyślnie `~/.local/state/agentrp/agent-debug.log`.
  Aplikacja rozwija `~` i tworzy brakujące katalogi nadrzędne.
- `include_error_excerpt` i `include_response_excerpt` — domyślnie `true`;
  włączają krótkie, redagowane fragmenty odpowiedzi błędów dostawcy i odpowiedzi
  tekstowych modelu.
- `debug_log_max_bytes` — maksymalny rozmiar pojedynczego pliku, domyślnie
  1 MiB.
- `debug_log_backup_count` — liczba plików rotowanych, domyślnie 3.
- `retry_after_timeout` — jedyna obsługiwana wartość to `manual`; retry nie jest
  automatyczny.

Ustawienia dotyczące logowania i rozmiaru rotacji muszą mieć poprawny typ;
wartości rozmiaru i liczby kopii są dodatnimi liczbami całkowitymi. Timeout
musi być dodatnią, skończoną liczbą.

## Zawartość i ochrona logów

- Gdy `debug_logging: false`, aplikacja nie tworzy ani nie dopisuje pliku logu.
- Gdy logowanie jest włączone, wpisy są rotowane i ograniczone konfiguracją
  rozmiaru oraz liczbą kopii.
- Log zawiera znaczniki czasu, identyfikator iteracji/żądania, etap, dostawcę,
  model, czas trwania, wynik lub typ wyjątku, status HTTP oraz rodzaj
  znormalizowanej odpowiedzi (tekst albo wywołanie narzędzia).
- Krótkie fragmenty błędów dostawcy lub odpowiedzi tekstowych są zapisywane
  wyłącznie po włączeniu odpowiedniej opcji. Fragment ma limit 512 znaków
  i przechodzi redakcję znanych formatów sekretów, m.in. nagłówków Bearer,
  kluczy API oraz pól `password`, `token` i `api_key`.
- Treść pełnych promptów, żądań HTTP, komend powłoki, argumentów narzędzi,
  `stdout`, `stderr` i wartości kluczy API nie może być zapisywana.
- Redakcja fragmentów jest najlepszym wysiłkiem i nie gwarantuje wykrycia
  każdego sekretu. Włączenie fragmentów może zapisywać dane użytkownika;
  plik należy traktować jako wrażliwy i sprawdzić przed jego udostępnieniem.
- Niedostępność pliku logu jest zgłaszana jawnie; aplikacja nie może po cichu
  wyłączyć żądanego logowania ani udawać, że zapis się powiódł.

## Timeout i ręczne wznowienie

- Timeout obejmuje pojedyncze żądanie do modelu; przy przekroczeniu agent
  pokazuje błąd z informacją o etapie i czasie oczekiwania.
- Po timeoutie interaktywny agent oferuje użytkownikowi ręczne ponowienie
  ostatniego żądania modelu. Odmowa retry wraca do głównej pętli.
- Retry używa tej samej, bieżącej listy wiadomości i nie uruchamia ponownie
  komendy zaakceptowanej wcześniej w tej iteracji.
- Każde nowe wywołanie narzędzia zwrócone po retry nadal przechodzi przez
  bramkę HITL ze specyfikacji 0001.
- Nie wykonuje się automatycznych ponowień. Nie ponawia się automatycznie
  odpowiedzi HTTP innych niż timeout.
- Do czasu uzyskania końcowej odpowiedzi iteracja pozostaje nieukończona i nie
  jest dopisywana do zwykłej historii. Stan wznowienia istnieje tylko w
  aktywnym procesie; zamknięcie procesu usuwa go zgodnie z pamięciowym modelem
  sesji opisanym w specyfikacji 0003.

## Scenariusze testowe

- Nieznane pola oraz niepoprawne typy i zakresy ustawień są zgłaszane przed
  wysłaniem żądania.
- Wyłączone logowanie nie tworzy pliku; włączone zapisuje metadane i rotuje
  pliki zgodnie z limitami.
- Log nie zawiera pełnych promptów, komend, wyników narzędzi ani kluczy API;
  fragmenty odpowiedzi są limitowane i redagowane.
- Błąd zapisu logu jest widoczny dla użytkownika.
- Timeout przed pierwszą odpowiedzią pozwala ręcznie ponowić to samo żądanie.
- Timeout po wykonaniu zaakceptowanej komendy pozwala ponowić wyłącznie
  żądanie modelu; komenda nie jest uruchamiana ponownie.
- Odrzucenie retry nie usuwa wcześniejszych ukończonych iteracji i wraca do
  głównej pętli.
- Każde wywołanie narzędzia zwrócone po retry wymaga nowej decyzji HITL.
