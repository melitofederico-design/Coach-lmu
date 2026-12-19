# ADR-0003 — Lettura in sola lettura e coerenza senza contatore di versione

Stato: proposta

## Decisione
1. **Apertura**: `OpenFileMappingW(FILE_MAP_READ, …, "LMU_Data")` + `MapViewOfFile(FILE_MAP_READ)` via `ctypes` (stdlib). Non uso `mmap.mmap(-1, size, tagname)` perché su Windows *crea* la mappatura se assente: non distinguerei "gioco chiuso/opzione disattivata" da "buffer vuoto" e terrei in vita un oggetto con il nome del gioco. Con `OpenFileMappingW` un buffer assente è un errore esplicito.
2. **Copia parziale**: copio solo `generic`, `scoringInfo`, la riga scoring e la riga telemetria del giocatore (~3 KB), non i 325 KB.
3. **Testimone**: prima e dopo la copia leggo `Tel.mElapsedTime` del giocatore, `SI.mCurrentET`, `activeVehicles`, `mNumVehicles`. Se cambiano, ritento (max 5); altrimenti la copia è coerente. È la tecnica documentata da lmu-pitwall (che ha misurato incoerenze solo durante l'ingresso di auto).
4. **Nuovo campione** = `mElapsedTime` cambiato rispetto all'ultimo emesso; polling a 500 Hz su thread dedicato (`time.sleep` + spin breve), nessun duplicato emesso.
5. Gioco chiuso a metà: la vista resta valida ma i clock si fermano → dopo un timeout configurabile la sorgente emette `SourceStatus.STALE` e poi chiude e riprova ad aprire.

## Conseguenze
Garanzia più debole di un contatore di versione (un'intera scrittura dentro la nostra copia non è rilevabile), ma con copia di microsecondi e scritture ogni 10 ms il rischio è trascurabile; i valori fuori range vengono comunque scartati dai controlli di plausibilità.
