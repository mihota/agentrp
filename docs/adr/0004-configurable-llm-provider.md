# ADR 0004: Konfigurowalny dostawca modelu językowego

## Decyzja

Dostawcę i model językowy konfiguruje się w pliku zamiast wiązać agenta z jednym dostawcą. Konfiguracja wskazuje dostawcę lub protokół API, model, opcjonalny adres endpointu oraz nazwę zmiennej środowiskowej zawierającej klucz API — dane potrzebne do połączenia i uwierzytelnienia.

Agent udostępnia wspólny zestaw parametrów modeli: `temperature`, `top_p`,
`max_tokens`, `stream` i `think`. Wspólny klient formatuje request przy użyciu
funkcji właściwej dla skonfigurowanego dostawcy, zachowując wspólną obsługę
transportu i błędów. Jeśli dostawca lub model nie obsługuje jawnie
skonfigurowanego parametru, agent zgłasza błąd zamiast go po cichu pomijać.
Modele korzystające z innego protokołu API wymagają zgodnego adaptera.

## Konsekwencje

Użytkownicy mogą zmieniać dostawcę lub model bez zmian w kodzie agenta, o ile istnieje zgodny adapter. Wspólne parametry ułatwiają przenoszenie konfiguracji, a adaptery izolują różnice między API dostawców. Szczegóły konfiguracji opisuje [specyfikacja 0004](../specs/0004-model-provider-configuration.md).
