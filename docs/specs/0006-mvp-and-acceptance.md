# Specyfikacja: zakres MVP i kryteria odbioru

## Cel i zakres

Ta specyfikacja określa zakres pierwszego działającego wydania agenta oraz minimalne kryteria jego odbioru. Szczegółowe zachowanie poszczególnych funkcji opisują:

- [bramka HITL i wykonywanie komend powłoki](./0001-hitl-shell-execution.md);
- [dyrektywy projektu i skille](./0002-prompt-directives-and-skills.md);
- [historia sesji i kontekst promptu](./0003-session-history-and-prompt-context.md);
- [konfiguracja dostawcy i modelu](./0004-model-provider-configuration.md);
- [wywoływanie narzędzi przez model](./0005-model-tool-calling.md).

## Zakres MVP

### Interfejs i sesja

- Agent jest aplikacją konsolową uruchamianą na Raspberry Pi. Można go obsługiwać z lokalnego terminala albo zdalnie przez SSH.
- Jedno uruchomienie interaktywnego procesu agenta stanowi jedną sesję.
- Historia rozmowy i migawki elementów promptu są przechowywane w pamięci RAM. Nie są zapisywane trwale ani udostępniane innym sesjom.
- Zakończenie procesu kończy sesję. Następne uruchomienie rozpoczyna nową sesję z pustą historią.
- Polecenie `/clear` czyści historię i migawki bieżącej sesji zgodnie ze specyfikacją 0003.

### Konfiguracja i dostawca modelu

- Konfiguracja jest przygotowywana przez użytkownika w pliku YAML przed uruchomieniem agenta. MVP nie zawiera kreatora konfiguracji.
- Agent używa ścieżki konfiguracji i zasad wyboru modelu opisanych w specyfikacji 0004.
- MVP implementuje jeden adapter zgodny z protokołem OpenAI, wskazywany przez `provider: openai-compatible`. Opcjonalny endpoint pozwala wskazać zgodny serwer API.
- Wpis wskazujący dostawcę bez adaptera dostępnego w MVP powoduje czytelny błąd. Agent nie przełącza się automatycznie na inny wpis.
- Brak lub błąd konfiguracji, brak wymaganej zmiennej środowiskowej z kluczem API oraz błąd połączenia są zgłaszane jawnie; agent nie udaje powodzenia i nie wysyła żądania z niepełną konfiguracją.

### Rozmowa, dyrektywy i narzędzia

- rozmowa zaczyna się krótką informacją o wybranym bierzącym dostawcy modelu i samym modelu
- po wypisaniu wstępnej informacji następuje znak zachęty w postaci ">>" gdzie użytkownik wpisuje prompt. ten sam znak zachęty jest wyświelay przed każdym oczekiwaniem na podanie zapytania ale sam znak nie jest doąłczany do promptu. 
- przed każdym promptem i zaraz po nim wstawiana jest pusta linia żeby oddzielić treść pytania od odpowiedzi.
- Użytkownik może prowadzić wieloetapową rozmowę z modelem w ramach bieżącej sesji.
- Agent dołącza `AGENTS.md` i skille zgodnie ze specyfikacją 0002. Skill jest ładowany wyłącznie po jawnym poleceniu użytkownika.
- Agent obsługuje odpowiedź tekstową modelu oraz ustrukturyzowane wywołanie narzędzia `run_shell`.
- Tekst odpowiedzi modelu nigdy nie jest interpretowany jako polecenie powłoki.
- Każde wywołanie `run_shell` podlega walidacji i osobnej decyzji HITL. Szczegóły zatwierdzania, wykonania, limitów i wyników określa specyfikacja 0001.
- W jednej odpowiedzi modelu obsługiwane jest najwyżej jedno wywołanie narzędzia, zgodnie ze specyfikacją 0005.

## Poza zakresem MVP

- Trwałe przechowywanie, wznawianie lub współdzielenie historii sesji.
- Automatyczny wybór lub wyszukiwanie skilli.
- Adaptery dla innych protokołów lub dostawców niż obsługiwany adapter OpenAI-compatible.
- Równoległe wywołania narzędzi.
- Automatyczne zatwierdzanie, ponawianie lub wykonywanie alternatywnych komend po odrzuceniu przez użytkownika.
- Kreator konfiguracji i automatyczny fallback na inny model.

## Kryteria odbioru

MVP jest gotowe do wydania, gdy spełnia wszystkie poniższe warunki:

1. Agent uruchamia się jako aplikacja konsolowa na Raspberry Pi i można go obsługiwać przez SSH.
2. Poprawny plik YAML oraz prawidłowo skonfigurowane środowisko pozwalają wysłać wiadomość do adaptera OpenAI-compatible i wyświetlić odpowiedź modelu.
3. Brak lub błędna konfiguracja oraz brak wymaganego klucza API kończą się czytelnym błędem bez wysłania żądania do modelu.
4. Historia jest dostępna w kolejnych iteracjach tej samej sesji, `/clear` ją usuwa, a nowe uruchomienie procesu nie odzyskuje wcześniejszej historii.
5. `AGENTS.md` jest dołączany zgodnie ze specyfikacją 0002; jawnie wskazany skill jest ładowany, a brak pliku lub błędna nazwa są zgłaszane bez wysłania niepełnego promptu.
6. Polecenie powłoki z ustrukturyzowanego wywołania modelu nie jest wykonywane przed akceptacją użytkownika. Odrzucenie i brak decyzji nie uruchamiają procesu.
7. Po zaakceptowanym wykonaniu wynik narzędzia jest przekazywany modelowi zgodnie ze specyfikacjami 0001 i 0005.
8. Tekst modelu zawierający komendę, wiele wywołań narzędzi w jednej odpowiedzi oraz niepoprawne argumenty narzędzia nie powodują wykonania komendy.
9. Testy jednostkowe i integracyjne pokrywają powyższe zachowania i przechodzą w GitHub Actions bez prawdziwych kluczy API. Testy adaptera używają kontrolowanych odpowiedzi, a nie zewnętrznego konta dostawcy.
10. Przed wydaniem wykonano ręczny test podstawowego przepływu na Raspberry Pi, w tym obsługi przez SSH.

## Zasady obsługi błędów

- Błąd konfiguracji, odczytu pliku, komunikacji z modelem, walidacji odpowiedzi lub wykonania narzędzia jest przedstawiany użytkownikowi jako błąd, a nie jako odpowiedź udająca powodzenie.
- Żaden błąd nie powoduje cichego pominięcia instrukcji projektu, skilla, parametru konfiguracji ani bramki HITL.
- Błędy i ograniczenia narzędzia są przekazywane zgodnie z kontraktem określonym w specyfikacjach 0001 i 0005.
