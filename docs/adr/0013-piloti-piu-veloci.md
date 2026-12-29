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

## Carburante (aggiunto nella 0.5.1)
Un giro da scarico è più veloce per il peso, non per la guida. Verificato su 5 dump di `diagnose`:

| Campo delle auto remote | Cosa contiene |
|---|---|
| `mFuel` (telemetria) | Sempre metà serbatoio: segnaposto, inutilizzabile |
| `mWear` (telemetria) | Sempre 1,000: segnaposto |
| `mFuelFraction` (scoring, 0–255) | Valori reali nelle sessioni 5 (qualifica) e 10 (gara); **sempre 0 nella sessione 1** (prova libera) |
| `mVirtualEnergy` | Reale, ma non indica il peso (in qualifica è alta con pochi litri) e la LMP2 non la usa |

- Un giro è confrontabile se l'altra auto aveva al massimo il 10% del serbatoio **in meno** del pilota (mediana dei suoi giri validi; per la propria auto `mFuel / mFuelCapacity`, che coincide con `mFuelFraction`).
- `mFuelFraction = 0` vale «non pubblicato». Un giro così si usa solo se non ce n'è uno confrontabile, con la scritta «carburante non noto».
- Si conserva il giro più veloce per ogni decimo di serbatoio, così uno da scarico non nasconde quelli confrontabili.
- Nessuna correzione del tempo in base al peso: servirebbe un coefficiente che non conosciamo.

## Limiti
- Assetto e usura gomme dell'altro sono ignoti; in prova libera anche il carburante.
- La precisione dei dati delle auto remote va ancora misurata in pista.
