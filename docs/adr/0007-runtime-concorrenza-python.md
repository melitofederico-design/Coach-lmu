# ADR-0007 — Runtime, concorrenza, versione Python

Stato: accettata (Fase 0)

## Decisione
- **Python 3.12** come da brief (`requires-python = ">=3.12,<3.13"` nel `pyproject.toml`). I test girano con `python3.12` (presente in questo ambiente accanto al 3.13).
- Dipendenze: `numpy`, `PySide6`, `pytest` e nient'altro. SQLite, ctypes, struct, zlib, urllib, threading dalla stdlib.
- Un solo processo, thread + `queue.Queue` tra gli stadi: acquisizione (thread dedicato, alta priorità) → costruzione giro → analisi (worker, numpy rilascia il GIL) → coaching → UI (thread Qt, riceve via segnale `QueuedConnection`).
- Il percorso live (campione → stato HUD) è O(1) per campione: ricerca della posizione nella griglia del riferimento con indice monotono, nessuna operazione numpy pesante. L'analisi di fine giro gira nel worker.
- Se il test di latenza in replay (< 50 ms al 100 Hz) fallisse per il GIL, l'analisi passa a `multiprocessing` (stdlib) senza cambiare le interfacce.
- Audio: `QSoundEffect` di PySide6 (QtMultimedia, incluso in PySide6). Sintesi vocale: `QtTextToSpeech` è in PySide6 ma la funzione resta opzionale e la chiedo prima (Q7).
