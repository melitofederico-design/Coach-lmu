# ADR-0001 — Fonte primaria: shared memory nativa `LMU_Data`

Stato: proposta (in attesa di approvazione)

## Contesto
Tre fonti possibili: `LMU_Data` nativa, plugin rF2 (`$rFactor2SMMP_*$`), REST locale.

## Decisione
`LmuNativeSource` legge `LMU_Data` ed è l'unica sorgente live del v1. Il plugin rF2 **non** viene implementato ora: `Rf2PluginSource` resta un punto di estensione dietro `TelemetrySource`, da aggiungere solo se `diagnose` dimostra che `LMU_Data` non basta.

## Motivi
- È pubblicata dal gioco stesso, si attiva con un'opzione (*Enable Plugins*), nessuna DLL da copiare.
- Telemetria dichiarata ~100 Hz contro i 50 FPS del plugin (README del plugin).
- Contiene campi LMU che il plugin non ha (`mLapInvalidated`, mescole per nome, classe).
- I due progetti mantenuti più attivi (TinyPedal, lmu-pitwall) sono passati a `LMU_Data`; lmu-pitwall documenta di aver rimosso il plugin.
- Il plugin ha l'ultimo commit a dicembre 2024 e va ricompilato/aggiornato con il gioco.

## Conseguenze
- Nessun contatore di versione → serve la lettura testimone (ADR-0003).
- Lap distance solo a 5 Hz → ricostruzione (ADR-0004).
- Se in futuro serve il plugin, va aggiunto con i suoi 128 slot e il suo protocollo di versione, senza toccare il resto della pipeline.
