# ADR-0013 — Il pilota più veloce con la stessa auto come riferimento

Stato: accettata (richiesta e progetto approvati dal pilota). Estende la definizione di «ottimale» del brief, che escludeva il confronto con altri piloti.

## Contesto
Con i soli giri propri il pilota diventa costante ma non scopre dove si può andare più forte. `LMU_Data` pubblica telemetria e scoring di tutte le auto, anche remote (`mControl = 2`), compresi gas, freno, sterzo, marcia e modello: verificato sui dump di `diagnose` del 20 e 29 dicembre 2026.

## Alternative
- **Solo se stessi:** resta disponibile («Me stesso»).
- **File o servizi con giri altrui:** servono altri piloti che li condividano, o un servizio online. Scartata.
- **Le altre auto in sessione:** nessun servizio, sola lettura. Scelta.

## Decisione
- Si seguono fino a 12 auto dello **stesso modello**, a 50 Hz. Un thread dedicato ricostruisce i giri; nella registrazione entra solo un giro completo quando migliora il più veloce visto. Nessun nome o Steam ID viene letto o salvato.
- Un giro altrui vale solo se passa i filtri dei giri propri **e** i controlli sui dati: tempo ufficiale, almeno 20 Hz reali, nessun buco oltre 0,25 s, durata coerente col tempo, freno coerente con la decelerazione. I conteggi (senza nomi) vanno in `rivals.log`.
- Il riferimento diventa il giro più veloce per la stessa chiave (auto, pista, condizioni, mescola), se batte il migliore del pilota. Delta, mappa, grafici e perdite usano quel giro.
- **Beep e velocità obiettivo vanno a passi:** base = mediana degli ultimi 3 giri in cui la curva è riuscita (entro 0,15 s dal proprio meglio lì), più al massimo 5 m e 4 km/h verso l'altro pilota. Un passo fallito non sposta l'obiettivo. Dove l'altro non è più veloce, resta la base del pilota.
- Giro ideale, stime di margine e costanza restano calcolati solo sui giri del pilota.

## Limiti
- Assetto, carburante e gomme dell'altro sono ignoti.
- La precisione dei dati delle auto remote va ancora misurata in pista.
