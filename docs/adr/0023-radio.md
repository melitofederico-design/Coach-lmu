# ADR-0023 — La radio dell'ingegnere

Stato: accettata (0.16.0). Frasi e situazioni approvate dall'utente sull'anteprima (ADR-0022).

## Decisione
- La radio esiste solo mentre c'è una prova aperta nel diario per quell'auto, pista e condizioni. Durante la prova i consigli di guida tacciono; beep, traffico e benzina restano.
- **Due fonti:** l'analisi che gira dopo ogni giro dice quanti giri buoni ci sono, se il giro è perso e se la pista è cambiata; il tracker dal vivo dice cosa è successo nella curva della prova. Nessun calcolo nuovo: le regole sono quelle del diario.
- **Promemoria:** sull'ultimo rettilineo prima della curva in cui la frase ci sta con 1 s di margine. Può essere diverse curve prima: a Indianapolis prima della curva 11 è quello prima della 5. Si ripete ogni 2 giri e solo se la prova non è riuscita.
- **Silenzio** in frenata, in curva, sotto 60 km/h, con un'auto entro 30 m, e quando va tutto bene.
- **Tornare indietro:** due tentativi di fila con giro annullato in quella curva, o con almeno 0,5 s persi. Contano solo se la modifica era stata fatta; il primo giro (uscita dai box) non si giudica.
- Ogni frase ha meno di 12 parole; i nomi delle curve scelti dal pilota sono tagliati a 4.

## Conseguenze
- Gas pieno e piede alzato non si misurano dal vivo: lì il promemoria si sente una volta sola e il giudizio arriva nel diario.
- Le soglie sono in `[radio]` e sono convenzioni nostre.
- «Un'auto vicina» si conosce solo con LMU aperto, non rivedendo una registrazione: da provare in pista.
