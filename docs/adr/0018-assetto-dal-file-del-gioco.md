# ADR-0018 — L'assetto si legge dai file salvati in LMU

Stato: accettata (0.9.0), con il consenso dell'utente a leggere i file

## Contesto
I consigli della 0.8.0 non conoscevano l'auto: potevano proporre regolazioni assenti o già a fine corsa. La memoria condivisa non contiene l'assetto. LMU lo salva in `UserData/player/Settings/<pista>/<nome>.svm`, testo con righe `Nome=indice//etichetta`. I nomi coincidono con quelli usati da TinyPedal.

## Decisione
- **Sola lettura** dei file `.svm`. La cartella si trova dal registro di Steam. L'app non ci scrive mai.
- **Non la REST locale:** il brief la limita ai metadati di sessione.
- **Verso dell'indice**, verificato su 70 file di 12 auto: salendo, più freno dietro, più ala, più duro, più alto, più convergenza; vale anche dove il numero mostrato scende. «(soft)» e «(hard)» segnano i fine corsa. Se manca il segno il limite superiore non è noto.
- **Si propone solo ciò che l'auto permette**, con il valore attuale e, se compare in un altro file della stessa auto, quello di arrivo.
- **Mappa ABS:** LMU etichetta la 9 come «Understeer», da cui la direzione. **Controllo di trazione:** la guida ufficiale descrive soglia di slittamento e taglio di potenza; che un numero più alto intervenga di più viene dalle guide della comunità e dallo 0 etichettato «Off».
- **Assetto della sessione:** il gioco non dice quale è caricato. Si suppone quello salvato più di recente per auto e pista, o lo stesso della volta prima; l'utente può correggerlo. Si salva una copia dei valori, così le modifiche successive al file non cambiano la storia.
- **Ogni assetto si confronta con il più simile già guidato**, quindi tornare indietro non falsa la prova seguente.

## Limiti
Le modifiche non salvate nel gioco non si vedono. Gli assetti di terzi restano sul PC: nel repository non c'è nessun file reale.

## Aggiunta (0.11.0): assetto del giro migliore
Per ogni chiave si mostra l'assetto copiato nella sessione del giro valido più veloce, confrontato con l'ultima sessione sul giro tipico e sullo sterzo in più. Non si deduce l'assetto delle sessioni registrate senza: lo indica il pilota, avvisato se il file è stato salvato dopo.

## Aggiunta (0.13.0): il file si può riavere
Con i valori si conserva il file intero, byte per byte, nel database locale. Il pilota lo scarica dove vuole; l'app rifiuta la cartella degli assetti del gioco, dove non scrive mai. Per le sessioni annotate prima, il file viene preso solo se ha ancora gli stessi valori.
