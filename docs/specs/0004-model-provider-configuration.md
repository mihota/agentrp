# Specyfikacja: konfiguracja dostawcy i modelu

## Cel i zakres

Specyfikacja opisuje konfigurację wielu dostawców i modeli w pliku YAML oraz wybór konfiguracji używanej przez agenta. Nie określa implementacji adapterów dostawców; wymagany kontrakt wywołań narzędzi opisuje [specyfikacja 0005](./0005-model-tool-calling.md). Decyzję architektoniczną opisuje [ADR 0004](../adr/0004-configurable-llm-provider.md).

## Plik konfiguracyjny

- Domyślną lokalizacją pliku jest `config.yml` w katalogu głównym projektu,
  poza katalogiem aplikacji `app/`, aby aktualizacja aplikacji nie nadpisywała
  lokalnej konfiguracji.
- Plik zawiera listę konfiguracji w polu `models`. Każdy wpis opisuje kompletną parę dostawca–model, z którą agent może się połączyć.
- Kolejność wpisów w pliku jest istotna dla wyboru konfiguracji aktywnej.
- Plik jest parsowany jako YAML. Niepoprawny YAML, brak pola `models`, pusta lista, nieznane pola lub błędne typy wartości powodują czytelny błąd konfiguracji; agent nie wysyła żądania do modelu.
- Plik konfiguracji jest stworzony z domyslnymi wartościami działającymi pod darmowy model OpenAI-compatible - OpenRouter z darmowym modelem nvidia/nemotron-3.5-lightning:free

Przykład:

```yaml
models:
  - provider: openai-compatible
    model: example-model
    endpoint: https://api.example.com/v1
    api_key_env: EXAMPLE_API_KEY
    active: true
    parameters:
      temperature: 0.2
      top_p: 0.9
      max_tokens: 2048

  - provider: another-provider
    model: another-model
    api_key_env: ANOTHER_API_KEY
    active: false
```

## Pola konfiguracji

Każdy wpis `models` zawiera:

- `provider` — identyfikator dostawcy lub protokołu API, dla którego dostępny jest adapter.
- `model` — identyfikator modelu przekazywany przez adapter do dostawcy.
- `active` — wymagana wartość logiczna. Wskazuje, czy wpis ma być kandydatem do użycia.
- `api_key_env` — opcjonalna nazwa zmiennej środowiskowej z kluczem API; jest wymagana dla dostawców wymagających uwierzytelnienia.
- `endpoint` — opcjonalny adres API, np. dla własnego endpointu zgodnego z obsługiwanym protokołem.
- `parameters` — opcjonalne parametry wspólne:
  - `temperature` — liczba nieujemna;
  - `top_p` — liczba większa od 0 i nie większa niż 1;
  - `max_tokens` — dodatnia liczba całkowita;
  - `think` — wartość logiczna;
  - `stream` — wartość logiczna.

Wspólny klient formatuje request zależnie od `provider`: dla `openai-compatible`
używa formatu Chat Completions, a dla `ollama` natywnego `/api/chat`. W obu
formatach `stream` jest na głównym poziomie requestu. W Ollama `think` również
jest na głównym poziomie, a parametry numeryczne są umieszczane w `options`.
`max_tokens` jest mapowane na natywne `num_predict`. Jawne ustawienie `think`
dla `openai-compatible` powoduje błąd.

Wartości kluczy API nie mogą być zapisywane w pliku YAML. W konfiguracji podaje się wyłącznie nazwę zmiennej środowiskowej. Jeśli wybrany wpis wymaga klucza, a wskazana zmienna nie jest ustawiona lub jest pusta, agent zgłasza błąd i nie wysyła żądania. Wpisy bez uwierzytelnienia nie wymagają `api_key_env`.

Pominięte parametry nie są jawnie przekazywane przez konfigurację i mogą korzystać z wartości domyślnych adaptera. Jeśli ustawiony parametr nie jest obsługiwany przez wybrany adapter lub model, agent zgłasza błąd zamiast go po cichu pomijać. Adapter odpowiada za przełożenie parametrów wspólnych na API dostawcy.

## Wybór aktywnej konfiguracji

- Agent wybiera pierwszy wpis z `models`, w którym `active: true`, licząc od początku pliku.
- Jeśli kilka wpisów ma `active: true`, używany jest wyłącznie pierwszy. Agent informuje o pozostałych aktywnych wpisach, ale nie zmienia pliku ani ich wartości.
- Jeśli żaden wpis nie ma `active: true`, agent zgłasza błąd konfiguracji; nie wybiera automatycznie pierwszego modelu ani nie korzysta z ukrytej konfiguracji domyślnej.
- Jeśli wybrany wpis wskazuje nieobsługiwanego dostawcę lub nie można go skonfigurować, agent zgłasza błąd. Nie przełącza się automatycznie na następny wpis.
- Zmiana wpisu aktywnego wymaga zmiany pola `active` w pliku. Zmiana dostawcy lub modelu nie zmienia zasad historii sesji opisanych w [specyfikacji 0003](./0003-session-history-and-prompt-context.md).

## Scenariusze testowe

- Poprawny plik z jednym aktywnym wpisem wybiera tę parę dostawca–model i przekazuje jej endpoint, klucz oraz skonfigurowane parametry adapterowi.
- Przy kilku wpisach aktywnych wybierany jest pierwszy w kolejności pliku; późniejsze nie są używane, a użytkownik otrzymuje o nich informację.
- Brak aktywnego wpisu, pusta lista lub błąd składni YAML powodują czytelny błąd; żądanie do modelu nie jest wysyłane.
- Nieprawidłowe typy lub wartości pól oraz nieznane pola powodują czytelny błąd konfiguracji.
- Brak adaptera dla wybranego dostawcy, brak wymaganej zmiennej środowiskowej albo pusty klucz powodują błąd bez przełączenia na inny wpis.
- Klucz API jest pobierany ze wskazanej zmiennej środowiskowej; jego wartość nie jest wymagana ani przechowywana w YAML.
- Niewspierany, jawnie skonfigurowany parametr powoduje błąd zamiast cichego pominięcia.
- Nieaktywny wpis nie jest używany do wysłania żądania.
