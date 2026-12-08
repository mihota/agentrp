# Specyfikacja: bramka HITL i wykonywanie komend powłoki

## Cel i zakres

Specyfikacja określa sposób zatwierdzania i uruchamiania komend powłoki przez agenta CLI. Każde uruchomienie wymaga decyzji użytkownika; agent nie może sam zatwierdzać ani ponawiać komendy. Szczegóły decyzji architektonicznej opisuje [ADR 0001](../adr/0001-lightweight-cli-agent-and-hitl.md).

Sposób, w jaki model żąda uruchomienia komendy jako wywołania narzędzia, opisuje [specyfikacja 0005](./0005-model-tool-calling.md). Każde takie żądanie podlega bramce HITL określonej poniżej.

## Przebieg

1. Agent przekazuje komendę jako tekst i opcjonalne uzasadnienie. Pusta komenda jest błędem wejścia i nie może zostać uruchomiona.
2. CLI pokazuje pełną, niezmienioną komendę oraz uzasadnienie. Nie może ukrywać ani skracać komendy w widoku zatwierdzenia.
3. Użytkownik wybiera:
   - **Akceptuj** — uruchom dokładnie wyświetloną komendę.
   - **Odrzuć** — zakończ bez uruchamiania; zwróć wynik `rejected`.
   - **Edytuj** — pobierz zmienioną komendę i pokaż ją ponownie do zatwierdzenia. Edycja sama w sobie nie uruchamia komendy.
4. Brak decyzji (np. EOF lub przerwanie wejścia) oznacza odmowę. Każda zmiana komendy po zatwierdzeniu wymaga nowej akceptacji.
5. Zaakceptowana komenda działa w katalogu roboczym agenta, z limitem czasu **120 sekund**. Po przekroczeniu limitu proces jest przerywany i zwracany jest wynik `timed_out`; nie następuje automatyczne ponowienie.

## Wynik i błędy

Każda próba zwraca obiekt o stałych polach:

```json
{
  "status": "completed",
  "command": "ls -la",
  "exit_code": 0,
  "stdout": "...",
  "stderr": "",
  "duration_ms": 14,
  "timed_out": false,
  "error": null
}
```

`status` przyjmuje `completed`, `rejected` lub `error`. `command` zawiera tekst komendy z ostatniego widoku zatwierdzenia (albo pusty tekst, jeśli wejście było niepoprawne). `exit_code` jest kodem procesu albo `null`, jeśli proces nie wystartował lub został odrzucony. `stdout` i `stderr` są tekstem (puste, gdy brak danych); każdy strumień jest ograniczony do 64 KiB, a obcięcie oznacza się dopiskiem `[output truncated]`. `duration_ms` jest czasem wykonania w milisekundach, `timed_out` informuje o przekroczeniu limitu, a `error` zawiera czytelny opis błędu lub `null`.

Niezerowy kod wyjścia oznacza `completed`, nie błąd infrastruktury; szczegóły są w `exit_code` i `stderr`. Błędy wejścia, uruchomienia procesu i odczytu strumieni zwracają `error` z opisem, bez udawania powodzenia. Odrzucenie zwraca `status: rejected`, `exit_code: null` i `error: null`. Przekroczenie czasu zwraca `status: completed`, `timed_out: true` i dostępny kod wyjścia procesu, jeśli jest znany.


## Scenariusze testowe

- Pusta komenda: błąd wejścia; proces nie zostaje uruchomiony.
- Akceptacja: wyświetlona komenda zostaje wykonana dokładnie raz, a wynik zawiera oba strumienie i kod wyjścia.
- Odrzucenie oraz EOF przy pytaniu o decyzję: brak wykonania, `status: rejected`.
- Edycja: zmieniona komenda jest ponownie prezentowana; bez kolejnej akceptacji nie jest wykonywana.
- Komenda kończąca się kodem różnym od zera: `status: completed`, kod i `stderr` zachowane.
- Komenda przekraczająca 120 sekund: proces zostaje przerwany, `timed_out: true`, bez ponowienia.
- Błąd startu procesu: `status: error`, kod `null` i opis w `error`.
- Wyjście przekraczające 64 KiB na dowolnym strumieniu: wynik jest ograniczony, a obcięcie oznaczone.
