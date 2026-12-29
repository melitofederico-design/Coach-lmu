# ADR-0011 — App a pagine, analisi nell'app e HUD a elementi

Stato: accettata (richiesta dell'utente, anteprima approvata). Sostituisce la finestra di ADR-0009; l'installer resta.

## Contesto
L'utente ha bocciato la prima interfaccia e ha chiesto di ispirarsi ad AiMotor. Ne prendiamo l'impostazione (app a sezioni, analisi integrata, conto alla rovescia, coach vocale), non marchio né grafica.

## Decisione
- **Finestra unica con quattro pagine** (`ui/main_window.py`, `ui/pages.py`), sempre aperta anche mentre il coach è acceso. Le pagine mostrano dati ed emettono segnali; il lavoro lo fa `main_window`.
- **Analisi nell'app**, disegnata con `QPainter` (`ui/charts.py`) sugli stessi `KeyAnalysis` e `Coaching` del report: nessuna dipendenza nuova, nessun calcolo doppio. Il report HTML resta come esportazione.
- **HUD a finestre separate**, una per elemento (`ui/overlay.py`): si accendono e si spostano una per una, e ognuna si ridisegna solo quando cambia ciò che mostra.
- **Voce**: frasi intere solo sui rettilinei, come da brief. Vicino alla curva solo un promemoria di poche parole, dopo che il consiglio completo è già stato sentito; finisce prima del beep.
- **Garbage collector solo sul thread della GUI** (`ui/gui_gc.py`): se un thread di analisi raccoglieva gli oggetti Qt di una sessione conclusa, l'app si chiudeva di colpo. Riprodotto e coperto da un test.

## Conseguenze
- `overlay.json` della 0.1.0 si carica ancora; le vecchie coordinate x/y vengono ignorate.
- La larghezza minima della finestra è 1170 px.
