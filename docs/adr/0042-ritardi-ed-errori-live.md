# ADR-0042: ritardi ed errori durante la guida

**Stato:** accettata, 1/1/2027. Provata con blocchi ed errori simulati, non ancora con LMU.

## Contesto
L'audit della 0.35.0 ha misurato che, con la finestra ferma per mezzo secondo, il beep suonava 487 ms dopo. Un solo errore di lettura chiudeva l'acquisizione e uno nell'avvio automatico lo spegneva fino al riavvio dell'app.

## Decisione
- **Ogni aggiornamento porta l'ora in cui il campione è stato letto** (`LiveUpdate.born_ns`).
- **Beep più vecchio di 0,1 s: muto** (`late_beep_s`). Con l'anticipo predefinito di 0,2 s, sotto quel limite arriva ancora prima della staccata. Meglio nessun beep che uno nel punto sbagliato.
- **Frasi più vecchie di 0,3 s: non dette** (`late_say_s`). Quelle del muretto e sulla benzina tornano al coach, che le dice al primo momento adatto.
- **HUD:** dopo un blocco i campioni arretrati non vengono disegnati uno per uno, ma almeno uno ogni 0,1 s sì, così su un PC lento l'HUD non si ferma.
- **Lettura:** un errore viene scritto una volta in crash.log e si riprova, da 10 ms fino a 0,5 s tra un tentativo e l'altro. Dopo 30 s di errori continui il coach si ferma (`read_give_up_s`). Se l'errore cade all'inizio di una sessione, l'inizio viene annunciato di nuovo.
- **Avvio automatico:** riprova ogni secondo. Dopo 5 errori di fila la finestra lo dice.

## Conseguenze
- Le soglie sono scelte nostre, da rivedere dopo una prova in pista. «Latenza» in «In pista» conta i segnali scartati.
- I messaggi brevi prima della curva e quelli dell'ingegnere, se scartati, non vengono ripetuti.
