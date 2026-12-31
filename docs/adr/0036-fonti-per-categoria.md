# ADR-0036: fonti verificate e valori per auto

**Stato:** accettata, 31/12/2026. Corregge ADR-0022, 0034 e 0035.

## Contesto
Il pilota chiede di istruire l'app con informazioni verificate prese in rete, e nota che i valori non sono uguali per tutte le auto.

## Decisione
- **Dalle fonti si prendono le direzioni, non i numeri.** Ogni fonte dichiara di quali categorie parla; se quella dell'auto non c'è, il consiglio lo dice.
- **I numeri si misurano sull'auto del pilota.** La finestra della carcassa si ricava dai suoi giri entro lo 0,5% dal migliore (almeno 3), per ogni gomma. La finestra per categoria resta come indicazione.
- **Se le fonti si contraddicono la regolazione esce dai consigli**, anche da quelli dell'ingegnere: «controllo di trazione, angolo di deriva» (Q23) ed estensione lenta posteriore.
- **Bagnato:** ora ha una fonte, che parla solo di Hypercar e non porta misure.

## Fonti lette per intero
| Fonte | Usata per |
|---|---|
| https://lemansultimate.com/?p=3955 (ufficiale, 22/12/2025) | direzioni per le LMP3 |
| https://lemansultimate.com/le-mans-ultimate-releases-v1-2-update-with-huge-feature-list-and-latest-elms-content/ (ufficiale, 04/12/2025) | freni e gomme si scambiano calore, escluse allora le Hypercar |
| https://lemansultimate.com/known-issues/ (ufficiale, 06/2025) | TC molto alto toglie velocità massima |
| https://coachdaveacademy.com/tutorials/the-ultimate-le-mans-ultimate-setup-guide/ (04/12/2026, vende assetti) | direzioni per Hypercar e GT3 |
| https://simgasm.com/blogs/articles/how-do-you-set-up-an-lmu-hypercar-for-rain-in-2026 (17/10/2026, vende postazioni) | bagnato |
| https://configuracion.patagoniasimracing.cl/en/setups/lmu (2026, vende assetti) | confronto delle direzioni; intervalli «stimati», non usati |

## Fonti scartate
- TheTenths: pressioni di 27-29 PSI impossibili per il minimo di 136 kPa della Mustang, valori presi da ACC, pagine su auto assenti da LMU.
- Brook Raceworks: dichiara di non aver provato le auto.
- Note di versione su guide.lemansultimate.com e Overtake: rifiutano la lettura automatica, quindi non verificate.
