# ADR-0024 — I giri di riscaldamento non contano

Stato: accettata (0.17.0), richiesta dall'utente.

## Contesto
Con gomme e freni freddi si frena prima e si gira più piano. Nei dati dell'utente a Indianapolis i primi due giri dopo l'uscita erano 121,8 s e 103,6 s contro 86 s di passo, e contavano come gli altri.

## Decisione
- Dopo ogni uscita dai box, il giro di uscita e i 4 successivi (`[lap_filter] warmup_laps`) sono esclusi da riferimento, beep, consigli, ingegnere, radio e confronti di assetto. Vale anche dall'inizio di una sessione o di una registrazione senza uscita dai box (partenza in gara).
- «Primi 4 giri» è inteso per ogni uscita, non solo per la prima: dopo una sosta le gomme sono di nuovo fredde. Un giro tagliato nel riscaldamento conta come uno dei quattro.
- Il tempo di quei giri resta salvato (colonna `lap_traces.warm`) e vale come record in «Progressi» e «Assetto del tuo giro migliore».
- I giri salvati prima non si modificano: alla lettura si riconoscono i primi 4 della sessione dal numero. Quelli dopo una sosta si escludono riaprendo la sessione, che la rianalizza.

- (0.17.1) Una registrazione iniziata in pista dopo più di 4 giri della sessione prosegue uno stint già caldo. Limite: se sei uscito dai box in quello stesso giro, prima di avviare il coach, l'app non può saperlo.

## Conseguenze
- Su una combinazione nuova delta e beep arrivano dal sesto giro valido circa, non dal secondo.
- Uno stint di 4 giri o meno non dà nessun dato per i punti di frenata.
