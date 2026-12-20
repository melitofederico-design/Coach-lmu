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

## Aggiornamento (Fase 3)
- **Auto**: uso `vehicle_model` (`mVehicleModel`), e `vehicle_name` solo se vuoto. `mVehicleName` in rFactor 2 è il nome dell'iscrizione (numero, livrea): due livree della stessa auto avrebbero riferimenti separati. Da confermare con `diagnose` (Q2).
- **Lunghezza**: arrotondata al metro, non a 10 m. `mLapDist`/lunghezza pista sono una costante del layout, quindi il metro basta a distinguerlo; l'arrotondamento a 10 m non elimina il problema dei valori al confine. Se due giri della stessa chiave hanno griglie di lunghezza diversa di un punto, l'analisi le taglia alla più corta.
- **Condizioni**: `asciutto` / `bagnato` per giro (media di `mAvgPathWetness` e `mRaining` dello scoring del giro), soglie in `[conditions]`.
- **Tabelle realizzate**: `lap_traces` (giri validi ricampionati a 1 m, BLOB `npz` compresso, float64 per distanza e tempo, float32 per gli altri canali; misurato ~122 KB a giro su una pista di 3,8 km) e `corner_maps` (pista + lunghezza → numero, nome, apice). Riferimento, giro ideale e metriche **non** si salvano: si ricalcolano dai giri salvati, così cambiare una soglia in config non lascia dati vecchi. Per l'analisi della sessione N si usano solo i giri delle sessioni con numero < N: rianalizzare la stessa sessione dà sempre lo stesso report.
