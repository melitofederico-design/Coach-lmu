# ADR-0002 — Layout delle struct: trascrizione propria verificata

Stato: proposta

## Contesto
Il brief vieta offset inventati. L'header ufficiale (`SharedMemoryInterface.hpp`) è nella cartella del gioco sul tuo PC, non qui. Due trascrizioni indipendenti (pyLMUSharedMemory in Python, lmu-pitwall in Rust) concordano su nomi, tipi, `pack(4)`, 104 slot e dimensione totale 324 820 byte.

## Decisione
- Scrivo in `coach_lmu/sources/lmu_layout.py` le struct `ctypes` (solo stdlib) trascritte dai nomi/tipi delle due fonti, con citazione del commit.
- Test che verificano le dimensioni attese (tabella in TELEMETRY_FIELDS.md): se una sola struct cambia, il test fallisce.
- `diagnose` confronta a runtime la dimensione attesa con quella della mappatura e stampa `gameVersion`; se non coincidono, `LmuNativeSource` si rifiuta di leggere (nessun dato silenziosamente sbagliato).
- Ti chiederò di incollarmi l'header ufficiale dalla tua installazione (domanda aperta Q1): quello resta la fonte autorevole.

## Alternativa scartata
Usare pyLMUSharedMemory come dipendenza: è una dipendenza in più (da chiedere), e il layout deve comunque essere sotto i nostri test. Se preferisci, si può vendorizzare (licenza MIT) con attribuzione.

## Conseguenze
Ad ogni aggiornamento di LMU che cambia il layout, `diagnose` lo segnala e si aggiorna un solo file.
