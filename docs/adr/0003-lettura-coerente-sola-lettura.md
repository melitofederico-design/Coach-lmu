# ADR-0003 — Sincronizzazione e coerenza della lettura di `LMU_Data`

Stato: accettata per l'opzione A salvo diversa risposta a Q11; **rivista dopo l'header ufficiale** (`SharedMemoryInterface.hpp`, © 2025 S397, fornito dall'utente il 2026-12-19; non incluso nel repository perché la licenza ne vieta la ridistribuzione).

## Cosa dice l'header ufficiale
- `LMU_Data` non ha contatori di versione (confermato).
- Esistono due **eventi Windows con nome** aperti solo con diritto `SYNCHRONIZE`: `LMU_Data_HoldEvent` e `LMU_Data_DataEvent`. `WaitForNextFrame` attende Hold poi Data: segnala un nuovo frame. Se gli eventi non si aprono, il gioco non è avviato o è una build che precede l'interfaccia.
- Esiste un **lock condiviso** `SharedMemoryLock`: mappatura `LMU_SharedMemoryLockData` (8 byte: `waiters`, `busy`) scritta con `InterlockedCompareExchange`, più l'evento `LMU_SharedMemoryLockEvent`. L'esempio ufficiale copia il buffer tra `Lock()` e `Unlock()`.
- `CopySharedMemoryObj` copia scoring/telemetria solo se l'array `generic.events` contiene `SME_UPDATE_SCORING`/`SME_UPDATE_TELEMETRY`.
- L'esempio apre `LMU_Data` con `FILE_MAP_ALL_ACCESS`; a noi basta `FILE_MAP_READ`.

## Decisione proposta (opzione A, raccomandata)
1. Apertura con `OpenFileMappingW(FILE_MAP_READ)` + `MapViewOfFile(FILE_MAP_READ)`: un buffer assente è un errore esplicito, mai creato da noi.
2. Ritmo dei frame con `SharedMemoryUpdateWaiter` (eventi Hold/Data, solo `SYNCHRONIZE`): nessun polling a vuoto, nessuna scrittura. Se gli eventi non esistono si ripiega sul polling a 500 Hz.
3. Coerenza con **lettura testimone**: prima e dopo la copia parziale (generic + scoringInfo + riga scoring + riga telemetria del giocatore) si confrontano `Tel.mElapsedTime`, `SI.mCurrentET`, `activeVehicles`, `mNumVehicles`; se cambiano si ritenta (max 5).
4. **Non** si usa il lock: prenderlo significa scrivere in una mappatura condivisa con il gioco; se Coach LMU si bloccasse o venisse chiuso tenendo `busy=1`, il processo del gioco che usa lo stesso lock potrebbe restare in attesa.

## Opzione B (in attesa della tua scelta, Q11)
Usare anche il lock ufficiale con `TryLockSpin` (mai `Lock` bloccante) e la copia dentro una sola chiamata ctypes. Coerenza garantita dal protocollo ufficiale, al prezzo di scrivere 4 byte di stato di sincronizzazione condiviso con il gioco.

## Conseguenze
Opzione A resta strettamente in sola lettura; la garanzia di coerenza è più debole del lock ma sufficiente (copia di microsecondi, frame ogni ~10 ms) e i valori implausibili vengono scartati.
