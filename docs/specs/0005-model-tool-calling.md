# Specyfikacja: wywoływanie narzędzi przez model

## Cel i zakres

Specyfikacja określa kontrakt między agentem, adapterem dostawcy modelu i narzędziami agenta. Opisuje, jak model może zażądać wykonania komendy powłoki oraz jak agent obsługuje odpowiedź narzędzia. Nie określa konfiguracji dostawców opisanej w [specyfikacji 0004](./0004-model-provider-configuration.md) ani zasad zatwierdzania i wykonywania komendy opisanych w [specyfikacji 0001](./0001-hitl-shell-execution.md).

Model może zwrócić zwykłą odpowiedź tekstową albo ustrukturyzowane wywołanie narzędzia. Sam tekst modelu, w tym komenda w bloku Markdown, nigdy nie jest podstawą do uruchomienia procesu.

## Kontrakt narzędzia

- Agent udostępnia modelowi narzędzie `run_shell`.
- Narzędzie przyjmuje obiekt argumentów z polami:
  - `command` — wymagany, niepusty tekst komendy powłoki;
  - `reason` — opcjonalny tekst uzasadnienia przeznaczony do pokazania użytkownikowi przy zatwierdzeniu.
- Adapter dostawcy odpowiada za przełożenie tego kontraktu na format wywołań narzędzi obsługiwany przez dostawcę i za normalizację odpowiedzi dostawcy do wewnętrznego, ustrukturyzowanego wyniku agenta.
- Nazwa narzędzia i argumenty muszą pochodzić z ustrukturyzowanego pola wywołania narzędzia w odpowiedzi modelu. Agent nie wyodrębnia ich z treści tekstowej, kodu Markdown ani innych pól odpowiedzi.
- Ustrukturyzowany wynik wywołania zawiera co najmniej nazwę narzędzia, argumenty oraz identyfikator wywołania wymagany do powiązania wyniku narzędzia z żądaniem modelu. Format zewnętrzny może różnić się między dostawcami.

Przykładowy logiczny wynik adaptera:

```json
{
  "type": "tool_call",
  "id": "call_123",
  "name": "run_shell",
  "arguments": {
    "command": "ls -la",
    "reason": "Pokazanie zawartości bieżącego katalogu"
  }
}
```

Jest to przykład kontraktu wewnętrznego, a nie wymagany surowy format odpowiedzi API. Dostawca zgodny z OpenAI może reprezentować żądanie w swoim standardowym polu `tool_calls`; adapter mapuje je na powyższy kontrakt.

## Przebieg obsługi

1. Agent wysyła do adaptera bieżący kontekst rozmowy oraz definicję dostępnego narzędzia.
2. Adapter zwraca odpowiedź tekstową albo ustrukturyzowane wywołanie narzędzia.
3. Dla odpowiedzi tekstowej agent prezentuje tekst użytkownikowi jako odpowiedź modelu. Nie próbuje interpretować tekstu jako komendy.
4. Dla wywołania narzędzia agent sprawdza jego nazwę i argumenty. `run_shell` przekazuje poprawne `command` i opcjonalne `reason` do bramki HITL ze specyfikacji 0001. Nie uruchamia procesu bez jej zatwierdzenia.
5. Po wykonaniu zatwierdzonej komendy agent przekazuje modelowi wynik narzędzia powiązany z identyfikatorem wywołania. Wynik może zawierać status, kod wyjścia, `stdout`, `stderr` i informację o przekroczeniu czasu zgodnie ze specyfikacją 0001.
6. Agent prosi model o dalszą odpowiedź na podstawie wyniku. Model może zwrócić odpowiedź tekstową albo następne wywołanie narzędzia; każde kolejne wywołanie przechodzi od początku przez walidację i bramkę HITL.
7. Jeśli użytkownik odrzuci wywołanie, agent kończy bieżącą obsługę bez wywoływania modelu w celu wygenerowania alternatywnej komendy. Odrzucenie nie powoduje ponowienia ani uruchomienia innego narzędzia.

W jednej odpowiedzi modelu może znajdować się najwyżej jedno wywołanie narzędzia. Jeśli dostawca zwróci więcej niż jedno, agent zgłasza błąd odpowiedzi i nie uruchamia żadnej komendy. Wywołania równoległe nie są obsługiwane.

## Walidacja i błędy

- Nieznana nazwa narzędzia, argumenty niebędące poprawnym obiektem, brak lub pusty `command`, niepoprawne typy pól albo niepoprawne argumenty powodują czytelny błąd; agent nie uruchamia procesu.
- Agent nie uzupełnia brakującej komendy, nie zgaduje intencji na podstawie tekstu i nie stosuje cichych wartości zastępczych.
- Błąd parsowania lub normalizacji odpowiedzi dostawcy jest zgłaszany jako błąd odpowiedzi modelu. Agent nie próbuje odzyskiwać komendy z tekstu odpowiedzi.
- Jeśli wybrany dostawca lub model nie obsługuje wymaganej funkcji wywołań narzędzi, agent zgłasza to wprost. Nie przełącza się na innego dostawcę i nie używa wyjścia tekstowego jako zamiennika.
- Błąd wykonania narzędzia jest przekazywany jako wynik błędu zgodny z jego kontraktem. Nie jest przedstawiany modelowi jako udane wykonanie.
- Wynik narzędzia jest danymi z wykonania, a nie zgodą na kolejne działania. Każda następna komenda wymaga osobnego, poprawnego wywołania narzędzia i osobnej decyzji użytkownika.
- Historia wywołań i wyników narzędzi jest częścią bieżącej iteracji zgodnie z [specyfikacją 0003](./0003-session-history-and-prompt-context.md); nie zmienia zasad izolacji historii między sesjami.

## Scenariusze testowe

- Prośba użytkownika wymagająca informacji z systemu prowadzi do ustrukturyzowanego wywołania `run_shell`; komenda jest przekazana do bramki HITL, a nie uruchomiona bezpośrednio.
- Odpowiedź tekstowa modelu zawierająca np. `ls -la` lub komendę w bloku Markdown nie uruchamia procesu.
- Poprawne wywołanie `run_shell` z `command` i opcjonalnym `reason` jest walidowane i przekazywane do specyfikacji 0001.
- Brak, pusty tekst lub nieprawidłowy typ `command`, błędny obiekt argumentów i nieznana nazwa narzędzia powodują błąd bez uruchomienia procesu.
- Odpowiedź dostawcy, której nie można sparsować lub znormalizować, powoduje błąd; agent nie wyodrębnia komendy z tekstu.
- Brak obsługi wywołań narzędzi przez wybranego dostawcę powoduje czytelny błąd bez zmiany dostawcy i bez wykonania komendy z tekstu.
- Odrzucenie przez użytkownika nie powoduje kolejnego żądania modelu ani alternatywnego wykonania.
- Po zatwierdzonym wykonaniu wynik narzędzia zostaje przekazany modelowi z identyfikatorem wywołania, a odpowiedź końcowa może uwzględnić ten wynik.
- Kolejne wywołanie modelu wymagające komendy ponownie przechodzi przez HITL; wynik poprzedniego narzędzia nie stanowi zgody na następną komendę.
- Więcej niż jedno wywołanie narzędzia w odpowiedzi modelu powoduje błąd i nie uruchamia żadnej komendy.
