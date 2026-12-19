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
