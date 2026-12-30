# ADR-0026 — Strategia endurance e lift and coast

Stato: accettata (0.19.0), richiesta dall'utente.

## Contesto
L'utente vuole preparare le endurance di squadra e sapere quando conviene il lift and coast (lico). Nelle sue registrazioni la Mustang LMGT3 consuma 2,39 l e 2,36% di energia virtuale a giro: con il pieno finisce prima l'energia (42 giri contro 43).

## Decisione
- **Consumi** da `mFuel` e `mVirtualEnergy`, già registrati 10 volte al secondo: differenza tra una linea del traguardo e l'altra, esclusi i giri con rifornimento. Mediana degli ultimi 10 giri validi.
- **Piano**: il minor numero di soste che finisce la gara, stint pieni prima e quello corto alla fine. A ogni sosta si carica solo il necessario più la riserva. Il giro in corso allo scadere viene finito.
- **Lico**: vale solo se toglie una sosta. Si confronta il tempo risparmiato ai box con il costo dei giri necessari; sotto 5 s in tutta la gara non si consiglia.
- **Misura del lico**: un giro lo contiene se si va senza pedali per almeno 25 m più del solito in 2 curve e 100 m sul giro. Servono 3 giri con e 3 senza, nella stessa uscita.
- **Pioggia**: giri più lenti e stesso consumo a giro (prudente).
- I tempi di sosta sono scritti dall'utente: non abbiamo una fonte per LMU (Q17).
- Il piano si condivide come testo: niente account né servizi.

## Limiti
Non considera degrado delle gomme, peso della benzina, traffico, distacco dal leader e regole sui tempi minimi di guida. Non si aggiorna durante la gara.
