# ADR-0025 — Il coach parte e si ferma da solo

Stato: accettata (0.18.0), richiesta dall'utente.

## Contesto
Avviando e fermando il coach a mano, l'utente ha perso giri: registrazioni spezzate, riscaldamento ricominciato, una sessione non salvata.

## Decisione
- Con l'app aperta, una volta al secondo un lettore separato (`sources/lmu_watch.py`) apre LMU_Data in sola lettura e richiude subito: tenerlo aperto terrebbe in vita i dati di un gioco chiuso.
- La regola (`core/autopilot.py`, pura) avvia quando l'auto si muove, guidata dal giocatore (`mInRealtime`, `mControl` = 0) e con l'orologio del gioco che avanza. Nelle registrazioni reali la corsia box dura circa 38 s: il giro di uscita viene riconosciuto.
- Ferma dopo 20 s da fermo ai box (non in gara, `mSession` 10-13), 5 s fuori dall'auto o 120 s di gioco in pausa o chiuso. Soglie in `[auto]`.
- Decide sempre l'utente: se termina lui in pista, il coach non riparte fino al rientro. Se avvia lui da fermo, la regola aspetta che si muova.
- Ogni uscita è una registrazione; l'ingegnere le unisce (ADR-0022).
- Le registrazioni con giri assenti dal database si aggiungono solo con il consenso dell'utente e con la data del file.

## Conseguenze
L'app deve restare aperta. Non parte con Windows: non richiesto.
