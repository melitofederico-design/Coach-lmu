# ADR-0035: temperatura della carcassa con finestra indicativa

**Stato:** accettata, 31/12/2026.

## Contesto
LMU pubblica la temperatura della carcassa ma non quella giusta: il campo dell'ottimale vale sempre -181 °C. *(Sbagliato: era un nostro errore di unità, vedi ADR-0038.)* Il pilota ha fornito una tabella per categoria, senza fonti, e ha chiesto di usarne solo le temperature.

## Decisione
- **Finestre in configurazione:** Hypercar 80-90 °C, LMP2 75-90, GT3 70-90, GTE 75-90. Le altre categorie non ne hanno una. Ogni testo le chiama «indicative».
- **Solo riscontro trovato:** UniSim Racing, prove su una GT3, indica circa 80-90 °C all'interno della gomma (https://unisimracing.com/come-scaldare-le-gomme-su-le-mans-ultimate/).
- **Si guarda la carcassa, non la superficie**, come media di ogni giro nello stint più lungo dell'ultima sessione. Uno stint finisce quando le gomme sono più fredde di 10 °C rispetto al giro prima.
- **La finestra informa e non vieta:** accompagna «Gomme troppo calde» e «Gomme fredde», ma non blocca un consiglio e non ne crea uno.
- **Sul bagnato non si usa:** la tabella non dice per quali gomme vale.

## Limiti
Nei giri veri del pilota (Mustang GT3, stint di 10 giri) la carcassa anteriore sinistra era a 89 °C e saliva ancora: dove si fermi in uno stint di gara non è noto.
