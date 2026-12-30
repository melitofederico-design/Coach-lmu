# ADR-0017 — Assetto a prove

Stato: sostituita in parte da ADR-0018 (0.9.0): restano il confronto dei tempi e le gomme solo mostrate

## Contesto
L'utente chiede consigli di assetto. Il significato dei dati (temperature, ripartizione, barre) non è ancora verificato in pista (Q14) e gli intervalli ideali per auto non sono noti.

## Decisione
- **Il sintomo lo dice il pilota.** Da ogni sintomo parte un elenco fisso di modifiche, regole generali di dinamica del veicolo, dalla più facile da annullare. L'app lo dichiara e non indica valori, solo «un passo».
- **Decidono i tempi:** mediana dei giri validi prima e dopo. Una differenza conta oltre 2 errori standard e mai sotto 0,05 s. Con oltre il 10% di serbatoio di differenza non si confronta.
- **Una modifica alla volta:** finché la prova è in corso non se ne propone un'altra. Il ritorno indietro è registrato, così la base della prova seguente è l'assetto davvero in uso.
- **Gomme solo mostrate:** medie dei giri interi; fuori dagli intervalli plausibili il valore non compare. Non influenzano il consiglio.

## Limiti
Il confronto non separa la modifica da pista gommata, gomme usate e apprendimento. Le modifiche fatte nel gioco e non dichiarate non si vedono.
