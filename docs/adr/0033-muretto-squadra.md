# ADR-0033: il muretto quando guida un compagno

**Stato:** accettata, 31/12/2026. Provata solo su gare simulate.

## Contesto
Non tutti i compagni avranno l'app, quindi niente scambio di file né di dati in rete. Il pilota vede in LMU i consumi dei compagni e può farseli dire.

## Decisione
- **Ogni pilota ha i suoi numeri** (benzina, energia, tempo sul giro), scritti in «Strategia». A 0 valgono quelli generali. Il piano fa ogni stint lungo quanto permette chi guida; il muretto usa gli stessi numeri per gli stint futuri e quelli misurati per lo stint in corso.
- **Un solo PC segue la gara.** Una volta al secondo `TeamWatch` legge la riga della vostra auto, anche quando la guida un altro. L'auto è quella guidata per ultima da questo PC, altrimenti quella che il gioco indica, altrimenti si sceglie. I nomi dei piloti nel gioco non vengono mai letti.
- **Carico a bordo:** se il valore pubblicato si muove, si usa quello. Altrimenti è una stima: i giri dall'ultima sosta per il consumo del pilota. Dopo almeno 5 s da fermi ai box vale il carico che il muretto aveva chiesto. Si può correggere a mano in ogni momento.
- **Chi guida** è quello del piano, finché non lo si cambia; dopo ogni sosta decide di nuovo il piano.
- Il muretto è lo stesso (ADR-0031): stessi conti, stesse frasi. La voce parla sul PC di chi segue.
- `muretto.log` registra anche i valori pubblicati da LMU, per sapere dopo la prima prova se sono veri.

## Limiti
Se il PC si scollega dalla sessione i giri e il carico si perdono: al ritorno le soste vengono dal gioco, il carico va scritto. Con numeri diversi per pilota il confronto con e senza lico usa la media della squadra.
