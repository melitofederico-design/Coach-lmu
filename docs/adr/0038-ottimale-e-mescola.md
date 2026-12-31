# ADR-0038: temperatura ottimale di LMU e mescola montata

**Stato:** accettata, 31/12/2026. Corregge ADR-0034 e ADR-0035.

## Contesto
ADR-0034 e 0035 dicevano che `mOptimalTemp` vale sempre -181 °C. Era un errore nostro: il campo è già in gradi Celsius (così lo descrive anche pyLMUSharedMemory) e noi lo trattavamo come kelvin. Nelle 15 registrazioni con i dati delle gomme vale 92 con le Medium e 50 con le Wet, sulla Mustang LMGT3.

Il valore segue la mescola. Nell'uscita del 30 dicembre alle 10:32 il nome era «Wet», ma il valore è 50 per i primi 16 secondi e 92 per tutto il resto: i giri sono stati fatti con le Medium. Le registrazioni precedenti alla 0.21.0 hanno solo il nome letto all'inizio.

## Decisione
- **«Assetto» confronta la carcassa con l'ottimale di LMU**, anche sul bagnato. La tabella per categoria resta solo se il valore manca o non è credibile (fuori da 30-130 °C).
- **Il margine di 10 °C** per i colori è una scelta dell'app: LMU non dà una finestra.
- **La mescola si corregge** quando il valore non può essere quello del nome scritto e un solo nome gli corrisponde. Quale valore ha ogni nome si impara dalle registrazioni in cui non cambia mai. Se non lo si sa, resta il nome del gioco.
- **L'archivio si ricalcola una volta**, dopo una copia (ADR-0029). L'assetto, il diario e i consigli della sessione seguono i suoi giri.

## Limiti
- LMU non dice se l'ottimale riguarda la carcassa o la superficie, né quanto si perde lontano da quel valore.
- Le registrazioni precedenti alla 0.6.0 non hanno questi dati: il nome non si può controllare.
