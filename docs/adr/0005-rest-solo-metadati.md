# ADR-0005 — REST locale: opzionale, solo metadati, ≤ 1 richiesta/s

Stato: accettata (Fase 0)

## Decisione
Il v1 funziona interamente senza REST: pista, auto, classe, mescola e meteo sono già in `LMU_Data`. Un modulo `rest_metadata` opzionale (disattivato di default) potrà leggere `/rest/sessions` con `urllib` (stdlib), solo verso `localhost`/host locale, con limitatore a 1 req/s e timeout breve; mai in percorso critico. Nessun endpoint viene usato prima che tu ne confermi lo schema da `/swagger-schema.json` sul tuo PC (Q5).

## Motivi
API non documentata; TinyPedal riporta cambiamenti di comportamento (1.3.3: `localhost` non risolve). Meno superficie = meno rotture.
