# ADR-0039 · Riquadri HUD, profili e scelta dei beep

**Stato:** accettata (31/12/2026), da provare in pista.

## Contesto
L'utente vuole un HUD più ricco e più segnali acustici, prendendo spunto da AiMotor. Del concorrente si riprendono le funzioni, non il marchio né i disegni.

## Decisioni
- **Storico e settori nel tracker** (`core/lapbook.py`, puro, O(1) per campione). Il tempo del giro è quello ufficiale quando arriva dallo scoring. Il delta di un settore è la differenza tra il delta all'uscita e all'ingresso, quindi la somma dei tre è il delta del giro. `mCurrentSector` parte da 0; il bit di segno indica la corsia box. Se il riferimento cambia a metà settore, quel settore non si giudica.
- **Gomme** (`core/tyres_now.py`): stesso criterio di ADR-0038, ottimale di LMU ± `setup.optimal_band_c`. Senza ottimale credibile, nessun colore.
- **Beep del gas:** spento di default. Suona al ritorno sul gas del riferimento meno il tempo di reazione, solo se il pilota non sta già accelerando. Con il riferimento di un altro pilota vale lo stesso limite della staccata: al massimo `braking_margin.max_shift_m` prima della media del pilota.
- **Scelta delle curve:** riguarda solo il suono, il conto alla rovescia resta. Se non c'è nulla da scegliere (nessun giro da confrontare, nessuna curva indicata per quella pista) suonano tutte: un beep mancante sarebbe una sorpresa.
- **Profili** dentro `overlay.json`: i campi attuali sono il profilo attivo, gli altri stanno in `profiles`. I file vecchi restano validi e diventano «Allenamento».

## Conseguenze
Il cambio di profilo è a mano. I riquadri nuovi sono spenti in «Allenamento», così chi aggiorna ritrova l'HUD che aveva.
