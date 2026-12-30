# ADR-0019 — Il problema di assetto si misura nei giri

Stato: accettata (0.10.0)

## Contesto
L'utente vuole un consiglio mirato e sicuro. Partire solo da ciò che sente non basta: un problema in una curva sola di solito non è l'assetto.

## Decisione
- **Sottosterzo:** sterzo oltre `a·r/v + b·r·v` (r imbardata, v velocità), con a e b stimati sui giri del pilota fra 1 e 9 m/s² e senza freno. Se R² < 0,7 non si misura niente.
- **Posteriore che scappa:** sterzo sotto il 30% del necessario per almeno 0,15 s, dove la curva gira nel suo verso (nelle esse il cambio di direzione dava falsi allarmi).
- **Auto o guida:** un problema è dell'auto se si ripete nel 60% dei giri e in almeno metà delle curve di quel tipo, mai meno di 3. Altrimenti si sconsiglia di toccare l'assetto; il pilota può chiedere lo stesso un consiglio.
- **Conflitti:** si scarta la modifica che alimenta un problema opposto e generale; se è locale si avvisa.
- **Barre:** attaccarle o staccarle è un cambio grande: si propone per ultimo.
- **Verifica:** oltre al tempo, lo sterzo in più prima e dopo, sulle stesse curve e con una formula comune. Sotto 15 punti è rumore.

## Verifica sui dati reali (20 e 29 dicembre 2026)
R² 0,83 (Oreca, Watkins Glen, 20 giri), 0,78 e 0,84 (Mustang, Indianapolis, 11 e 14 giri asciutti). Giri pari e dispari danno valori simili. La stessa sessione divisa in due differisce al massimo di 11 punti. Con pista bagnata o che si asciuga R² sotto soglia in 2 casi su 3: non misurato.

## Limiti
Al limite quasi ogni auto sottosterza un po': la soglia del 35% è una convenzione, non un valore ideale. In tutte le sessioni misurate risulta sottosterzo a centro curva. Un sovrasterzo leggero, senza controsterzo, non si vede. Bloccaggi e cordoli non si misurano. La direzione della modifica resta una regola generale: la conferma viene dalla prova.

## Correzione (0.11.1)
«Più del necessario» era fuorviante: lo sterzo in più a centro curva compare in tutte le sessioni misurate, quindi da solo non distingue un assetto sbagliato. Ora si confronta con la sessione del giro migliore (formula comune, stesse curve) e si parla di assetto solo se è peggiorato o se lo sente il pilota. Per lo stesso motivo un sottosterzo generale ma non peggiorato non esclude più le modifiche contro il sovrasterzo: genera un avviso.
