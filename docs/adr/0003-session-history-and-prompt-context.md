# ADR 0003: Historia sesji i kontekst promptu

## Decyzja

Agent przechowuje historię rozmowy w pamięci RAM, oddzielnie dla każdej sesji, i dołącza wcześniejsze iteracje do kolejnych żądań modelu. Pełna treść powtarzających się elementów promptu, takich jak `AGENTS.md` i wcześniej użyte skille, jest dołączana tylko raz w ramach sesji.

## Konsekwencje

Model może korzystać z wcześniejszego kontekstu rozmowy bez niepotrzebnego powielania instrukcji. Historia nie jest trwale zapisywana i nie jest współdzielona między sesjami. Szczegóły opisuje [specyfikacja 0003](../specs/0003-session-history-and-prompt-context.md).
