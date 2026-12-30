# ADR-0020 — Assetti confrontati solo a parità di pista

Stato: accettata (0.12.0)

## Contesto
Fino alla 0.11 si distingueva solo asciutto da bagnato. Grip, temperatura e pioggia cambiano tempi e comportamento dell'auto quanto una modifica di assetto: il confronto poteva dare la colpa, o il merito, alla regolazione sbagliata.

## Decisione
- **Dato:** nuovo record 8 del file `.clmu`, scritto a inizio sessione e quando qualcosa cambia (grip, 0,2 °C, 0,01 di acqua o pioggia). Ogni giro porta le condizioni della sua partenza; acqua e pioggia sono la media del giro.
- **Pista simile:** stesso livello di grip, asfalto entro 5 °C, acqua e pioggia entro 0,05. Le soglie sono in `[setup]` e sono una scelta prudente, non misurata.
- **Uso:** le condizioni di riferimento sono quelle tipiche dell'ultima sessione. Si tengono solo i giri simili, in entrambi i gruppi; se ne restano meno di 3 non si giudica. Per una prova si cerca prima una sessione di base con la stessa pista.
- **Dati mancanti:** un valore non registrato non conta come differenza, ma il giudizio porta un avviso.

## Limiti
Vento e nuvole non sono considerati. Il riferimento live (delta e beep) continua a distinguere solo asciutto e bagnato.
