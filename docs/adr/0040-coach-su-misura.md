# ADR-0040 · Coach su misura

**Stato:** accettata (31/12/2026), da provare in pista.

## Contesto
L'utente vuole scegliere quanto, quando e di cosa parla il coach. Lo spunto è AiMotor, che dichiara di parlare prima e dopo ogni curva e di far scegliere gli argomenti.

## Decisioni
- **Dopo la curva** si dice solo quanto manca all'obiettivo del consiglio in corso, non tutto ciò che è diverso dal riferimento: una correzione alla volta. La frase aspetta un rettilineo come le altre.
- **Silenzio** oltre `after_mistake_*` (è un errore, non un'abitudine), con il giro in dubbio per i limiti di pista, nei giri di riscaldamento e sotto `after_min_miss`. Stessa curva al massimo ogni `after_repeat_laps` giri.
- **Elogio** solo per una cosa chiesta davvero a voce e quando comincia a riuscire. La riproduzione di uno stint vero di 23 giri (Indianapolis, 31/12) ne dava 37 con la regola di prima e 7 con questa.
- **Argomenti e numero di curve** si leggono a ogni giro, quindi cambiano con il coach acceso.
- **Prove delle cause:** `Cause` porta quanti giri puliti perdono tempo lì e la ripartizione tra curva prima, ingresso e uscita.

## Fuori
Marce, traiettoria e trail braking come argomenti: servono prima regole verificate sui dati. Nessuna IA: ogni frase viene da un calcolo.
