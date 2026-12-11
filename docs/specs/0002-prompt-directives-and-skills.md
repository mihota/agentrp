# Specyfikacja: dyrektywy projektu i skille w kontekście promptu

## Cel i zakres

Specyfikacja opisuje dołączanie instrukcji projektu do promptu agenta oraz jawne wybieranie skilla przez użytkownika. Nie określa implementacji modelu ani formatu pozostałych narzędzi agenta. Decyzję architektoniczną opisuje [ADR 0002](../adr/0002-prompt-directives-and-skills.md).

## Instrukcje projektu

- Agent dołącza pełną treść głównego pliku `AGENTS.md` z katalogu głównego projektu do kontekstu pierwszego żądania każdej sesji.
- Kolejne żądania tej samej sesji odwołują się do wcześniej dołączonego `AGENTS.md` i nie wklejają ponownie jego pełnej treści; zasady historii i odwołań opisuje [specyfikacja 0003](./0003-session-history-and-prompt-context.md).
- Instrukcje te są kontekstem projektu; nie zastępują ani nie zmieniają instrukcji systemowych agenta ani bieżącej wiadomości użytkownika.
- Jeśli plik nie istnieje lub nie można go odczytać, agent zgłasza błąd wprost i nie wysyła żądania z niepełnym kontekstem. Nie stosuje pustej treści jako cichego zamiennika.
- wygeneruj przykładowy skill który działa w ten sposób że kiedy model ma zadanie wylistowania folderu to uruchamia skrypt pythonowy dla tego skilla który listuje folder  podany jako argument albo bierzący folder jeżeli brakuje argumentu ale zwraca zawartość w postaci tabeli ascii z danymi w kolumnach rodzaj pliku, prawa, nazwa, właśiciel, grupa. plik pythonowy ma być rónież stworzony.

## Jawne dołączanie skilla

- Skille są przechowywane jako osobne foldery bezpośrednio w głównym katalogu `skills/`.
- Nazwa skilla (`<name>`) jest dokładną nazwą folderu. Dopasowanie jest czułe na wielkość liter; składnia nie przyjmuje ścieżek ani nazw folderów zagnieżdżonych.
- Skill jest dołączany wyłącznie po jawnej komendzie użytkownika w postaci `/skill-<name>`. Samo wspomnienie nazwy skilla w zwykłym tekście ani podobieństwo treści do skilla nie powoduje jego załadowania.
- Komenda jest rozpoznawana jako pierwszy element wejścia użytkownika. Pozwala to odróżnić wywołanie od tekstu, który jedynie opisuje składnię. Po komendzie użytkownik może podać właściwe zadanie.
- Instrukcje skilla znajdują się w pliku `skills/<name>/SKILL.md`. Agent dołącza treść tego pliku do kontekstu tylko dla żądania, w którym wskazano dany skill.
- Komenda jest składnią sterującą i nie jest przekazywana modelowi jako część właściwej treści zadania. Pozostały tekst użytkownika jest zachowywany.
- Pełna treść skilla jest dołączana przy pierwszym użyciu w sesji. Ponowne użycie skilla odwołuje się do wcześniej dołączonej treści, zgodnie z [specyfikacją 0003](./0003-session-history-and-prompt-context.md).
- Jeśli wskazany folder lub jego plik `SKILL.md` nie istnieje albo nie można go odczytać, agent zgłasza błąd wprost i nie wysyła żądania do modelu z pominiętym skillem.
- Agent nie wybiera, nie wyszukuje ani nie dołącza innych skilli automatycznie.

## Scenariusze testowe

- Zwykłe żądanie bez komendy `/skill-<name>` w pierwszej iteracji sesji zawiera instrukcje projektu, ale nie zawiera treści żadnego skilla.
- Kolejne zwykłe żądanie tej samej sesji odwołuje się do instrukcji projektu zamiast dołączać je ponownie.
- Wejście zaczynające się od `/skill-<name>` przy pierwszym użyciu skilla dołącza treść z `skills/<name>/SKILL.md` i przekazuje pozostałą część wejścia jako zadanie.
- Kolejne użycie już załadowanego skilla odwołuje się do niego, bez ponownego dołączania treści `SKILL.md`.
- Wzmianka o `/skill-<name>` w dalszej części zwykłego tekstu nie uruchamia skilla.
- Nieistniejąca nazwa, ścieżka zamiast nazwy folderu lub brak `SKILL.md` powodują czytelny błąd; żądanie nie jest wysyłane do modelu.
- Brak lub błąd odczytu `AGENTS.md` powoduje czytelny błąd; żądanie nie jest wysyłane do modelu.
- Treść projektu i skilla jest dołączana tylko przy pierwszym wystąpieniu w sesji i nie zmienia treści innych żądań.
