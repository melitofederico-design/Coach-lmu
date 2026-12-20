# ADR-0004 — Lap distance a frequenza di telemetria

Stato: accettata (Fase 0)

## Contesto
`mLapDist` esiste solo nello scoring (~5 Hz). Il brief chiede griglia a 1 m e staccate entro ±5 m: a 70 m/s, 200 ms di scoring sono 14 m.

## Decisione
- **Live e registrazione**: registro grezzi entrambi gli stream (telemetria + ultimo scoring con il suo `mCurrentET`). La lap distance stimata a 100 Hz = ultimo `mLapDist` di scoring + ∫ velocità dt da `mCurrentET` a `mElapsedTime`, riallineata ad ogni nuovo scoring (correzione morbida, mai all'indietro dentro un giro).
- **Analisi (offline, a fine giro)**: ricalcolo la distanza con la posizione mondo: distanza = ascissa curvilinea della proiezione di `mPos` sulla linea del giro di riferimento; in assenza di riferimento uso la lunghezza d'arco cumulata di `mPos`, scalata perché coincida con gli ancoraggi di scoring.
- I test su `SyntheticSource` generano scoring a 5 Hz e telemetria a 100 Hz proprio per verificare il ±5 m.

## Conseguenze
`ReplaySource` riproduce entrambi gli stream con i loro tempi; il core non dipende dalla frequenza di scoring.

## Aggiornamento (Fase 3)
- In analisi uso per **ogni** giro la stessa calibrazione: lunghezza del percorso di `mPos` mappata a tratti lineari sugli ancoraggi di scoring dello stesso giro (`core/laps.py::rebuild_distance`). Così la distanza è la coordinata di pista del gioco ad ogni aggiornamento di scoring e segue il percorso guidato in mezzo; ogni giro è indipendente dal riferimento (che può cambiare).
- La proiezione sulla linea del riferimento la uso solo per lo **scostamento laterale** (traiettoria), non per la distanza.
- Ancoraggi scartati: fuori dal giro, oppure incoerenti con la posizione (|d/L − s/S| ≥ 0,2, es. una riga di scoring vecchia a cavallo del traguardo). Senza ancoraggi la lunghezza del percorso è scalata sulla lunghezza della pista.
- Verifica: sui dati sintetici (scoring a 5 Hz, traiettoria fino a ±5 m dalla mezzeria) la staccata ricavata cade entro 1,2 m da quella vera (tolleranza QA ±5 m). Da confermare sulla registrazione reale.
