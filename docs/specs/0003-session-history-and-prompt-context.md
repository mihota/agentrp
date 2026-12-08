# Specyfikacja: historia sesji i kontekst promptu

## Cel i zakres

Specyfikacja opisuje przechowywanie historii pojedynczej sesji oraz budowanie kolejnego kontekstu promptu. Szczegóły kolejnych elementów promptu opisują [specyfikacja 0002](./0002-prompt-directives-and-skills.md), natomiast decyzję architektoniczną opisuje [ADR 0003](../adr/0003-session-history-and-prompt-context.md).

## Historia sesji

- Każda sesja posiada własną, pamięciową historię niezależną od innych sesji.
- Historia zawiera kolejne pary wejścia użytkownika i końcowej odpowiedzi modelu oraz istotne wyniki narzędzi, które są częścią danej iteracji.
- Jedna iteracja to jedno wejście użytkownika i wynikowa odpowiedź modelu; nie są to osobne wpisy dla wewnętrznych etapów, ponownych prób ani pełnych tekstów dołączanych elementów.
- Przy budowaniu kolejnego promptu agent dołącza wcześniejsze iteracje jako historię, a bieżące wejście użytkownika dodaje na końcu.
- Historia nie jest udostępniana między sesjami. Nowa sesja nie otrzymuje dotychczasowej konwersacji ani odwołań do elementów z innej sesji.
- Nieusunięta historia nie może zostać zastąpiona przez zawartość innej sesji, w tym przez treść plików lub skilli.

## Stałe elementy promptu

Stałe elementy to treści wczytywane z identycznego źródła, w szczególności główny plik `AGENTS.md` oraz zawartość skilla. Każdy element ma w obrębie sesji identyfikator stabilny i migawkę treści.

- Pierwsze wystąpienie `AGENTS.md` w sesji dołącza pełną treść pliku do promptu.
- Pierwsze jawne wystąpienie skilla dołącza pełną treść jego `SKILL.md`.
- Kolejne żądania nie dołączają ponownie pełnej treści `AGENTS.md`.
- Kolejne żądania nie dołączają ponownie pełnej treści wcześniej użytego skilla, nawet gdy polecenie `/skill-<name>` zostanie podane ponownie.
- Jeśli użytkownik ponownie wywoła już załadowany skill, bieżące zadanie może odwołać się do niego, np. `skill:<name> (załadowany wcześniej w tej sesji)`, bez ponownego wklejania `SKILL.md`.
- Jeśli ten sam skill nie został wcześniej załadowany w tej sesji, jego pełna treść jest dołączana raz przy tym pierwszym wystąpieniu.
- Pełna treść stałego elementu nie może pojawić się w historii jako kopia przy każdej kolejnej iteracji.

Odniesienie jest wystarczalne, gdy model może zachować wcześniejszy pełny element w kontekście. Nie może być nowym, niepełnym duplikatem treści ani zastępczym zestawem instrukcji.

## Budowanie promptu kolejnej iteracji

Prompt kolejnej iteracji jest budowany w następującej kolejności:

1. Instrukcje systemowe agenta.
2. Stałe elementy, które nie były jeszcze dołączone w tej sesji.
3. Historia wcześniejszych iteracji bez pełnych treści stałych elementów i bez powielonych odwołań.
4. Bieżące wejście użytkownika.

Przykładowo, jeśli w pierwszym promptie dołączono `AGENTS.md`, pierwsza iteracja przechowuje wyłącznie treść zadania i odpowiedź jako historię. W drugiej iteracji prompt zawiera instrukcje systemowe, historię pierwszej iteracji i bieżące zadanie; nie zawiera ponownie pełnego `AGENTS.md`. Jeżeli pierwsza iteracja użyła skilla, druga iteracja może odwołać się do `skill:<name>`, ale nie dołączać ponownie jego `SKILL.md`.

Powtórzone wystąpienie stałego elementu w historii, np. pełny blok tekstu projektu lub skilla, musi zostać zastąpione stabilnym odwołaniem do pierwotnej treści tej sesji.

## Zmiany i błędy

- Odwołanie do elementu obowiązuje do jego zawartości z momentu pierwszego dołączenia w bieżącej sesji.
- Jeżeli treść `AGENTS.md` lub `SKILL.md` zmieni się w trakcie sesji, nowa wersja nie zastępuje cicho wcześniejszej migawki. System może rozpocząć nową migawkę tylko jako jawnie nazwany element, np. `AGENTS.md#<wersja>` lub `skill:<name>#<wersja>`.
- Brak pliku, błąd odczytu lub brak rozpoznanej sesji musi być zgłoszony wprost i nie może skutkować wysłaniem promptu z zfałszowanym lub niekompletnym kontekstem.
- Błąd modelu nie usuwa historii wcześniejszych iteracji. Całkowicie nowa sesja zaczyna się od pustej historii i ponownie dołącza wymagane stałe elementy.

## Polecenie `/clear`

- `/clear` jest składnią sterującą; nie jest wysyłane do modelu jako treść zadania.
- Polecenie jest rozpoznawane, gdy po prostu rozpoczyna wejście użytkownika i nie zawiera dodatkowego tekstu zadania.
- Po zatwierdzeniu polecenia agent usuwa z bieżącej sesji historię wcześniejszych iteracji oraz wszystkie odwołania i migawki wcześniej dołączonych skilli.
- Następne żądanie rozpoczyna nowy kontekst i ponownie dołącza pełną treść podstawowego pliku `AGENTS.md` dokładnie raz.
- Po `/clear` żaden wcześniej użyty skill nie jest automatycznie ponownie dołączany ani nie pozostaje dostępnym jako ciche odwołanie.
- Jeśli kolejne żądanie jawnie wywoła skilla, jego pełna treść `SKILL.md` jest dołączana po raz pierwszy w nowym kontekście.
- Polecenie `/clear` nie usuwa innych sesji ani nie zmienia ich historii.
- Brak możliwości pełnego odczytu `AGENTS.md` po `/clear` zgłaszany jest wprost, a następne żądanie nie jest wysyłane z niepełnym podstawowym kontekstem.
- `/clear` z dodatkowym tekstem nie jest traktowane jako czyste polecenie resetu; tekst może zostać zinterpretowany jako zwykłe zadanie zgodnie z istniejącymi zasadami.

## Scenariusze testowe

- Pierwsze żądanie w sesji zawiera pełną treść `AGENTS.md` dokładnie raz.
- Drugie i każda kolejna iteracja tej sesji zawiera historię poprzednich iteracji, ale nie pełną treść `AGENTS.md`.
- Pierwsze jawne użycie skilla dołącza pełne `SKILL.md` dokładnie raz.
- Kolejne użycie tego samego skilla w tej samej sesji zawiera tylko odwołanie do wcześniej dołączonego skilla.
- Nowy skill użyty po razie pierwszy dołącza własną pełną treść dokładnie raz.
- Pełne treści `AGENTS.md` i skilli nie pojawiają się wielokrotnie w historii promptów ani są dzielone przez wiele iteracji.
- Bieżące zadanie jest zawsze dołączane jako ostatnia część promptu.
- Dwie różne sesje nie dzielą się historią ani odwołaniami do skilli.
- Zmiana treści pliku po pierwszym dołączeniu nie zastępuje cicho starej migawki.
- Błąd odczytu `AGENTS.md` lub `SKILL.md` przerywa budowanie promptu i nie wysyła żądania.
- `/clear` usuwa historię i migawki skilli bieżącej sesji, po czym ponownie dołącza pełne `AGENTS.md` do pierwszego kolejnego żądania.
- `/clear` nie usuwa historii ani kontekstu innych sesji.
