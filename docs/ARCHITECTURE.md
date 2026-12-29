# Coach LMU — Architettura (Fase 0, proposta)

Decisioni motivate in `docs/adr/`. Campi di telemetria in `TELEMETRY_FIELDS.md`. Dubbi in `OPEN_QUESTIONS.md`.

## Principi
1. Sola lettura dalle interfacce previste (shared memory `LMU_Data`; REST locale opzionale ≤ 1 req/s). Mai injection, lettura del processo, input al gioco, modifica di file di gioco.
2. Il core di analisi è puro (numpy, niente I/O né Qt): tutto è testabile su Linux con `SyntheticSource` e `ReplaySource`.
3. "Ottimale" = il meglio che **tu** hai dimostrato (miglior giro valido + giro ideale ricomposto); i margini sono sempre etichettati "stima".
4. Tutte le soglie in `coach_lmu/default_config.toml` (letto con `tomllib`, stdlib), sovrascrivibili in `%APPDATA%\CoachLMU\config.toml`; chiavi sconosciute o di tipo sbagliato sono un errore.

## Pipeline
```
TelemetrySource ─(thread acq.)─┬─ coda limitata ─▶ LiveWorker: LiveTracker + LiveCoach ─segnale Qt─▶ HUD / beep / voce
                               │                      │  ▲ riferimento nuovo (scambio tra due campioni)
                               │                      ▼  │
                               │              AnalysisWorker: analisi completa + coaching (a inizio sessione e a ogni giro)
                               └─ coda illimitata ─▶ Recorder (.clmu, append)
```
Aggiornamento (Fase 5): la pipeline live è in `coach_lmu/live_pipeline.py` (senza Qt) e `ui/live_app.py` (ponte verso il thread grafico). L'analisi di fine giro gira nel suo thread su una copia degli eventi e tiene solo la richiesta più recente; il loop live non la aspetta mai.
- **Code**: `AcquisitionThread` non si blocca mai. Le code limitate (HUD) perdono campioni se piene e li contano; gli eventi di stato non vengono mai persi. La coda del registratore è illimitata (senza perdite).
- **TelemetrySource** (`sources/`): emette `Sample` (telemetria, ~100 Hz), `ScoringSample` (~5 Hz), `SessionInfo`, `SourceStatus`.
  - `LmuNativeSource` (Windows, ADR-0001/2/3), `ReplaySource` (file `.clmu`, tempo reale o massima velocità), `SyntheticSource` (pista e giri generati con curve, staccate, Vmin e rumore noti).
- **LapBuilder** (`core/laps.py`): segmenta i giri, ricostruisce la lap distance a 100 Hz (ADR-0004) e ricampiona a 1 m; `core/lap_filter.py` marca out/in lap, box, invalidità, testacoda, giri incompleti.
- **LiveTracker** (`core/live.py`): per ogni campione calcola delta live e prossima curva contro il riferimento corrente; O(1) per campione.
- **LapAnalyzer** (`core/analysis.py` su `corners.py`, `metrics.py`, `reference.py`): curve, metriche, riferimento, giro ideale, scostamento laterale, larghezza utile, stima di margine, confidenza. Definizioni esatte in [`ANALYSIS.md`](ANALYSIS.md).
- **Coach** (`coaching/`): regole del driver coach, priorità, testi italiani, rinforzo positivo, piano di fine sessione. Definizioni in [`COACHING.md`](COACHING.md).
- **UI** (`ui/`): HUD PySide6 a elementi trasparenti e click-through (`overlay.py`), app a pagine (`main_window.py`, `pages.py`, `charts.py`; ADR-0011), beep `QSoundEffect` e voce `QTextToSpeech` (`audio.py`), modalità solo audio; report HTML autonomo (`ui/report.py`, senza Qt).
- **Storage** (`storage/`): `.clmu` (registrazione grezza) + SQLite (sessioni, giri, giri validi ricampionati per chiave di riferimento, mappa delle curve per pista, consigli dati per sessione).

## Struttura del repository
```
coach_lmu/
  sources/   base.py (TelemetrySource, tipi), runner.py (thread di acquisizione), lmu_layout.py (struct),
             lmu_reader.py (copie coerenti, indipendente dall'OS), win32_shm.py (solo Win32, sola lettura),
             lmu_native.py, replay.py, synthetic.py
  core/      laps.py (giri, lap distance, ricampionamento), lap_filter.py, corners.py, metrics.py,
             reference.py (chiave, giro ideale, traiettoria, stima staccata, confidenza),
             analysis.py (orchestrazione), session_summary.py, live.py (delta, countdown, beep, flash)
  coaching/  kinds.py, rules.py (regole e priorità), messages_it.py (testi), session_plan.py,
             live_rules.py (finestre per i messaggi in guida), live_coach.py (cosa dire e quando)
  storage/   recording.py (.clmu), db.py (SQLite), paths.py (%APPDATA%\CoachLMU)
  ui/        report.py (report HTML), overlay.py, audio.py, live_app.py, live_run.py,
             main_window.py, pages.py, charts.py, widgets.py, live_panel.py (app a pagine),
             gui_gc.py, theme.py (tema scuro, icona)
  gui.py     avvio della finestra principale (CoachLMU.exe)
  live_pipeline.py (thread live e di analisi)  config.py  cli.py  diagnose.py
coach_lmu/default_config.toml
packaging/   CoachLMU.spec, entry point, make_icon.py, installer.iss (ADR-0008, ADR-0009)
.github/workflows/windows-exe.yml   test su Windows, build, installer, prova di installazione
tests/       unit + integrazione su SyntheticSource/ReplaySource, latenza, casi limite
docs/        ARCHITECTURE.md, TELEMETRY_FIELDS.md, OPEN_QUESTIONS.md, SETUP.md (F2), USER_GUIDE.md (F6), adr/
```

## CLI
`coach-lmu record | replay <file> | sessions | analyze <sessione> | report <sessione> | corners list|rename | diagnose | live | gui`

`<sessione>` è il numero mostrato da `sessions` oppure il percorso di un file `.clmu` (viene registrato nel database se nuovo).
(in sviluppo: `python -m coach_lmu …`; `sessions` elenca le sessioni nel database).
- `diagnose`: apre `LMU_Data` in sola lettura, stampa dimensione mappatura vs attesa, presenza degli eventi di frame, `gameVersion`, frequenze misurate di telemetria e scoring (orologio PC e orologio di gioco), ritentativi della lettura testimone, pista/auto/sessione/indici del giocatore, 10 campioni, controlli di plausibilità e le convenzioni degli assi (Q4). Salva il report in un file e, con `--dump`, una copia del buffer ripulita dai dati personali.
- I test di `LmuNativeSource` e `diagnose` girano su qualsiasi OS: `tests/lmu_fake.py` scrive i campioni sintetici nello stesso layout binario di `LMU_Data`.

## Algoritmi principali (sintesi)
- **Curve**: sul giro di riferimento, curvatura da `mPos` (lisciata) + minimi locali di velocità + |sterzo|; unione se < 50 m; numerazione stabile ancorata alla lap distance del centro curva e salvata per pista/layout (rinominabili).
- **Metriche per curva**: staccata (freno > 5% per ≥ 100 ms), picco, distanza e durata frenata, trail braking, inserimento, Vmin e apex, marcia minima, ritorno gas (> 10% stabile), gas pieno, velocità d'uscita a distanza fissa dopo l'apex, tempo del tratto, delta vs riferimento e ideale, deviazione standard su N giri.
- **Giro ideale**: migliori tratti curva-per-curva, raccordo accettato se |Δv| < 3 km/h, altrimenti tratto continuo migliore.
- **Traiettoria**: scostamento laterale con segno rispetto alla linea del riferimento; larghezza utile = inviluppo dei giri.
- **Margine staccata (stima)**: decelerazione max che hai raggiunto in quella curva con quell'auto; spostamento proposto ≤ 5 m.
- **Confidenza**: funzione di numero di giri validi (≥ 3 per consigliare) e dispersione.

## Prestazioni e test
- Latenza campione→stato HUD misurata con `perf_counter_ns` (timestamp di lettura → emissione del segnale Qt); test in replay a 100 Hz, soglia 50 ms.
- Determinismo: report da replay confrontato byte-per-byte (hash) tra due esecuzioni; nessun `random` senza seed, nessuna data corrente nel report da replay.

## Dati
Solo locale: `%APPDATA%\CoachLMU\` (`recordings\*.clmu`, `coach.db`, `reports\*.html`, `config.toml`). Su Linux (sviluppo/test) `~/.local/share/CoachLMU`.
