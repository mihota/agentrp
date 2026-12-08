# ADR 0001: Agent konsolowy obsługiwany przez SSH

## Decyzja

Agent działa bezpośrednio na Raspberry Pi jako aplikacja konsolowa. Można go obsługiwać lokalnie z terminala albo zdalnie przez sesję SSH.

## Konsekwencje

Nie jest wymagana osobna infrastruktura MCP. Dostęp do agenta zapewnia terminal, lokalny lub udostępniony przez SSH. Każde wykonanie komendy powłoki podlega bramce HITL opisanej w [specyfikacji 0001](../specs/0001-hitl-shell-execution.md).
