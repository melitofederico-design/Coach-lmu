# ADR-0021 — Causa del tempo perso in curva

Stato: accettata (0.14.0)

## Contesto
L'app diceva quanto si perde in una curva e dava il consiglio nell'ordine fisso frenata → velocità minima → gas. Così poteva consigliare una staccata più tarda anche quando il tempo si perdeva in uscita, e un solo giro con un testacoda falsava la media.

## Decisione
- Il tratto di una curva va dalla fine del rettilineo prima alla fine di quello dopo. Si divide all'apice del riferimento in **ingresso** e **uscita**, sui tempi reali: le quote sommano al tempo perso.
- Chi inizia un tratto più lento perde tempo per tutto il tratto. Questa quota si stima tenendo costante la differenza di v² (stessa accelerazione) e va a chi ha causato la velocità più bassa: l'ingresso per l'uscita, la curva precedente per l'ingresso. La resistenza dell'aria riduce la differenza, quindi la stima non supera mai il tempo davvero perso nel tratto.
- Chi all'inizio del tratto sta già frenando o ha già alzato il piede è più lento per scelta: la colpa non va alla curva precedente.
- Una causa si mostra solo se è almeno metà del tempo perso e si ripete nel 60% dei giri, con almeno 3 giri oltre al riferimento. Un giro che perde 0,5 s più del solito in quella curva è un errore: si conta a parte.
- Il consiglio riguarda solo la fase dove nasce la perdita. Nessun consiglio di guida se nasce nella curva prima, da errori isolati o a gas pieno (scia, benzina).
- La costanza della staccata resta la prima correzione, come nel brief.

## Conseguenze
- Le soglie (`[causes]`) sono convenzioni nostre, non valori di LMU.
- «Nasce in» è una stima: dice dove guardare, non misura quanto si guadagnerà.
- La prima curva del giro può ereditare tempo dall'ultima: si vede come «arrivi già più piano».
