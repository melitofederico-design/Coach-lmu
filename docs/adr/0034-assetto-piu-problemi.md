# ADR-0034: più problemi e più alternative in «Assetto»

**Stato:** accettata, 31/12/2026. Estende ADR-0017, 0018, 0019 e 0022.

## Contesto
La pagina copriva 11 situazioni con 17 regolazioni e una proposta alla volta: il pilota la trovava povera. I sensori dell'auto erano registrati ma non usati.

## Decisione
- **25 problemi in 5 temi**, scelti dal pilota: come curva, frenata, trazione, cordoli e fondo, gomme e gara.
- **Fino a tre alternative in ordine**, dalla più facile da annullare. Se ne prova una sola per volta: il giudizio sui tempi vale solo così.
- **Ogni modifica dice cosa può peggiorare e da dove viene la direzione:** il gioco o la guida ufficiale di LMU per le LMP3, guide di piloti, un pilota sul forum, oppure regola generale. Il bagnato è tutto regola generale: le fonti parlano di asciutto.
- **Fuori dai consigli:** campanatura (la guida ufficiale la dice già ottimizzata per quasi tutte le piste), ammortizzatori su cui l'unica fonte non basta, terzo elemento posteriore, blocco del differenziale in tiro e rilascio.
- **I sensori controllano, non propongono.** Quanto intervengono ABS e controllo di trazione, l'usura davanti e dietro, le temperature e l'altezza minima compaiono accanto al problema scelto. Non c'è una soglia che dica «troppo»: non esiste un riferimento. Solo l'usura può sconsigliare la modifica, quando dice il contrario di quello che il pilota sente.
- **L'ingegnere resta prudente:** continua a proporre solo le regolazioni di ADR-0022.

## Fonti
- Guida ufficiale LMU per le LMP3: https://lemansultimate.com/?p=3955. Vale per le LMP3: per le altre classi la direzione è la stessa, l'entità no.
- Coach Dave Academy: https://coachdaveacademy.com/tutorials/the-ultimate-le-mans-ultimate-setup-guide/
- A. Hoekstra: https://arnouthoekstra.substack.com/p/car-setup-solver-3-steps (non cita LMU)
- Forum Steam di LMU: https://steamcommunity.com/app/2399420/discussions/0/4853281047676507449 (contestata da altri, precede l'ultima fisica)

## Limiti
La temperatura ottimale pubblicata da LMU vale sempre -181 °C, quindi non è usabile. *(Sbagliato: era un nostro errore di unità, vedi ADR-0038.)* La guida ufficiale indica 85-95 °C, ma solo per le LMP3: non la applichiamo alle altre classi. Le letture sono 10 al secondo: un bloccaggio breve può sfuggire.
