# ADR-0006 — Chiave dei riferimenti, registrazione e storage

Stato: accettata (Fase 0)

## Chiave del riferimento
`(vehicle_name, track_name, track_length_m arrotondata a 10 m, condition, compound)` dove `condition` ∈ {`dry`,`wet`} da `mAvgPathWetness` e `mRaining` (soglie in config), `compound` = nome mescola anteriore/posteriore se disponibile. La lunghezza distingue i layout finché non troviamo un campo layout (Q3).

## Registrazione grezza (`.clmu`)
File binario in append, uno per sessione, in `%APPDATA%\CoachLMU\recordings\`:
- intestazione: magic `CLMU`, versione formato, JSON con metadati sessione e `gameVersion`;
- record incorniciati `[tipo u8][lunghezza u32][crc32 u32][payload]`; tipi: campione telemetria (struct `<`-packed a campi fissi), campione scoring, evento (cambio sessione/stato sorgente);
- `flush` ogni ~1 s; recupero dopo crash = leggere fino all'ultimo record con CRC valido.
Solo `struct`/`zlib` della stdlib. Misurato in Fase 1: 7,3 MB per 410 s di sessione sintetica (~178 byte/campione) → **~64 MB/ora** a 100 Hz.

## SQLite (`coach.db`)
Tabelle `sessions`, `laps` (tempi, settori, validità, motivo esclusione), `references` (chiave → giro, versione), `corners` (pista/layout → curve, nome personalizzato), `lap_metrics`. I campioni restano nei file `.clmu`; i giri ricampionati a 1 m sono salvati come BLOB numpy (`.npy` in memoria) per riferimenti e giro ideale.

## Dati solo locali
Nessuna connessione di rete salvo la REST opzionale su host locale.
