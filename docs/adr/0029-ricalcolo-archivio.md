# ADR-0029: ricalcolo dell'archivio quando cambiano le regole

**Stato:** accettata dal pilota, 30/12/2026.

## Decisione
`RULES` in `storage/db.py` numera le regole che decidono quali giri contano; ogni sessione ricorda con quali è stata analizzata. All'avvio, `refresh.py` rianalizza dalla registrazione la prima sessione con regole vecchie e tutte le successive, in ordine di data, perché ognuna si confronta con le precedenti.

- Prima copia l'archivio in `coach-prima-delle-regole-N.db`. Se la copia fallisce non tocca nulla. Una copia già fatta non viene sovrascritta.
- I giri che non contano più escono dall'archivio; le registrazioni non cambiano. Senza registrazione la sessione resta com'è.
- Se parte il coach o si chiude l'app, si ferma tra una sessione e l'altra e riprende al prossimo avvio.
- Diario, assetti e nomi delle curve non vengono toccati.

## Per tornare indietro
Chiudere l'app e rinominare la copia in `coach.db`. Con la versione nuova il ricalcolo ripartirebbe.
