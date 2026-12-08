# ADR 0002: Dyrektywy projektu i skille w kontekście modelu

## Decyzja

Agent dołącza instrukcje projektu z głównego pliku `AGENTS.md` do kontekstu modelu. Treść skilla dołącza wyłącznie po jego jawnym wybraniu przez użytkownika; agent nie wybiera ani nie dołącza skilli automatycznie.

## Konsekwencje

Model otrzymuje wymagane instrukcje projektu, a kontekst konkretnego skilla tylko wtedy, gdy użytkownik go zażąda. Agent nie ładuje wszystkich skilli do promptu. Zasady dołączania opisuje [specyfikacja 0002](../specs/0002-prompt-directives-and-skills.md).
