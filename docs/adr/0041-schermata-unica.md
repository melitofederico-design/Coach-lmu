# ADR-0041 · «In pista» come schermata unica

**Stato:** accettata (bozza approvata dall'utente, 1/1/2027), da provare in pista.

## Contesto
Le scelte che si fanno prima e durante la guida erano divise tra «In pista» e «Impostazioni», e mentre si guidava la pagina mostrava solo lo stato. Lo spunto di organizzazione è AiMotor; grafica e testi sono nostri.

## Decisioni
- Tre colonne: comandi, centro, riquadri dell'HUD. Ai lati larghezza fissa e scorrimento proprio, così la finestra può essere bassa. Cambia solo il centro (`LastSession` / `LiveView`).
- **Un comando sta in un posto solo.** In «Impostazioni» restano le regolazioni rare; l'opacità compare solo per i riquadri accesi.
- **La pagina non deve rallentare l'HUD.** A ogni campione prende solo nota; disegna ogni 100 ms, e solo se è visibile. Della pista si ridisegna la macchina, il resto è un'immagine già pronta. Misurato nell'ambiente di prova: 3 µs per campione, meno di 1 ms per disegno.
- `LiveView` ha la stessa interfaccia di `LivePanel`, che resta per la riga di comando.
- Gli indirizzi dei riquadri nella miniatura vengono dalla stessa funzione che li mette sullo schermo (`HudElement.place`).

## Conseguenze
- I consigli non sono più scritti sopra la mappa: sono nell'elenco, che si legge anche con la mappa piccola. L'esercizio è in «Analisi».
- Gli errori dentro uno slot di Qt non fanno fallire un test da soli: la prova della sessione intera ora li raccoglie e fallisce.
