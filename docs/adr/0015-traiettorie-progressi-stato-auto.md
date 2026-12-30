# ADR-0015 — Traiettorie, progressi e stato dell'auto

Stato: accettata (0.6.0)

## Decisione
- **Linea ingrandita:** lo scostamento laterale è disegnato 3 volte più grande, e la schermata lo dice. In scala reale 1 m non si vede.
- **Nessun bordo pista:** la fascia grigia è l'inviluppo dei giri validi, perché non leggiamo i bordi veri.
- **Carburante proprio:** colonna `fuel` in `lap_traces` (migrazione v7), vuota per i giri già salvati, che restano confrontabili.
- **Progressi calcolati al momento** dai giri salvati, senza nuove tabelle.
- **Stato dell'auto come nuovo tipo di record**, non come campi in più nei campioni a 100 Hz: i file vecchi restano leggibili e il peso resta basso. Una versione precedente dell'app non legge le registrazioni nuove.
