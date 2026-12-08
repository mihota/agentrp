# Instrukcje projektu

## Cel

Budujemy lekkiego agenta CLI w Pythonie, przeznaczonego do pracy na Raspberry Pi i inspirowanego narzędziami konsolowymi, takimi jak OpenCode czy Claude CLI. Agent ma obsługiwać skille, narzędzia i dyrektywy: działające w reżimie HITL. Po przejściu testów w GitHub Actions aplikacja może być pobierana np. do podfolderu `app/`.

## Dokumentacja i struktura

- Wymagania i specyfikacje funkcji zapisuj w `docs/specs/NNNN-nazwa.md`.
- Szczegóły działania bramki HITL i obsługi komend powłoki opisuj w dedykowanej specyfikacji. W innych plikach odwołuj się do niej zamiast powielać opis.
- Decyzje architektoniczne zapisuj w `docs/adr/NNNN-nazwa.md`.
- Kod aplikacji trzymaj w `app/`, testy w `tests/`, a konfigurację CI i testów w plikach konfiguracyjnych repozytorium.
- Nie generuj jeszcze kodu aplikacji; najpierw przygotuj i uzgodnij specyfikacje.

## Zasady pracy

- Wybieraj proste rozwiązania, małe zależności i lekkie narzędzia odpowiednie dla Raspberry Pi.
- Dziel pracę na małe, konkretne zadania. Oszczędzaj tokeny: przekazuj zakres i odwołuj się do właściwej specyfikacji zamiast kopiować jej treść.
- Dodawaj lub aktualizuj testy i konfigurację CI wraz z odpowiednimi zmianami.
