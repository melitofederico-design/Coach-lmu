# ADR-0014 — Aggiornamenti dall'app

Stato: accettata (richiesta dal pilota).

## Decisione
- La build pubblica una **release GitHub** per ogni nuovo numero di versione, dopo i test su Windows. Le note vengono da `CHANGELOG.md`.
- L'app chiede a GitHub l'ultima release all'avvio (si può spegnere) o con «Cerca aggiornamenti». È l'unico accesso alla rete: non invia dati di guida, impostazioni o identificativi, e tutto il resto funziona senza internet.
- Si scarica e si installa **solo al clic**, mai con il coach acceso o durante un'analisi. L'installer parte solo se arriva da questo repository e se dimensione e SHA-256 coincidono con quelli pubblicati da GitHub.
- L'app si chiude, l'installer lavora in silenzio e la riapre. Nessuna nuova dipendenza.

## Conseguenze
- Le release sono pubbliche come il repository. L'installer contiene componenti GPL-3.0: vedi `docs/THIRD_PARTY.md`.
- SHA-256 e file hanno la stessa origine: protegge da file corrotti o sostituiti in transito, non da un account GitHub compromesso.
