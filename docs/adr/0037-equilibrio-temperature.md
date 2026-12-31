# ADR-0037: equilibrio delle temperature e loro effetto misurato

**Stato:** accettata, 31/12/2026.

## Contesto
Il pilota chiede se l'app può portare tutte le gomme alla temperatura ottimale con l'assetto. Non può calcolarlo: il valore ottimale non è pubblicato e nessuna fonte dice di quanti gradi cambia la gomma per ogni passo.

## Decisione
- **Davanti contro dietro** è ciò su cui l'assetto agisce: sotto gli 8 °C di differenza l'app consiglia di non toccare nulla.
- **Sinistra contro destra** si mostra, ma senza proporre modifiche: di solito viene dalle curve della pista.
- **Dove si ferma la temperatura** è una stima, con una curva di riscaldamento sullo stint più lungo, da 9 giri in su. Sui giri veri, usando i primi 8, prevedeva il decimo con circa 1 °C di errore; il livello finale stimato però cambiava di 4 °C aggiungendo due giri.
- **L'effetto di ogni modifica si misura:** stesso giro dello stint prima e dopo, dal terzo in poi, almeno 3 coppie, partenza entro 5 °C, stesse condizioni di pista. Sotto i 2 °C è rumore: con lo stesso assetto si è visto fino a 1,5 °C.
- **Nell'archivio** ogni sessione conserva le temperature del suo stint più lungo (colonna aggiunta, nessun dato cambiato). Le registrazioni vecchie si leggono due per volta.

## Limiti
Ritmo, scia e benzina scaldano le gomme quanto una regolazione: una prova sola non basta a imparare un numero.
