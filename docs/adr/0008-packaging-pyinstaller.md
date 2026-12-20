# ADR-0008 — Eseguibile Windows con PyInstaller, costruito su GitHub Actions

Stato: accettata (Fase 6; strumento e luogo della build scelti dall'utente). Aggiornata da ADR-0009: ora i programmi sono due (finestra principale + riga di comando) e c'è un installer.

Aggiornamento: i programmi sono diventati due e c'è un installer, vedi ADR-0009.

## Contesto
Il brief chiede un eseguibile Windows e di chiedere prima lo strumento di packaging. Lo sviluppo avviene su Linux, dove non si può costruire un eseguibile Windows.

## Decisione
- **PyInstaller** (≥ 6.10), modalità **una cartella** (`dist\CoachLMU\CoachLMU.exe` + `_internal\`): avvio rapido, niente estrazione in `%TEMP%` a ogni avvio. Spec in `packaging/CoachLMU.spec`; entry point `packaging/coach_lmu_main.py` (doppio clic = `live`, altrimenti i comandi della CLI).
- Console mantenuta: i comandi `analyze`, `report`, `diagnose` scrivono nel terminale.
- PyInstaller serve solo a costruire l'eseguibile (dipendenza opzionale `build` in `pyproject.toml`); chi usa l'exe non installa nulla.
- **Build su GitHub Actions** (`.github/workflows/windows-exe.yml`, runner `windows-latest`): a ogni push esegue `pytest` su Windows, costruisce l'exe, lo prova (`--version`, `live` su sessione sintetica, `report`) e lo pubblica come artifact `CoachLMU-windows` per 30 giorni.

## Conseguenze
- L'exe non è firmato: Windows SmartScreen può mostrare «PC protetto da Windows» al primo avvio (*Ulteriori informazioni → Esegui comunque*).
- Dimensione circa 250 MB (Qt); misurata nella build di prova su Linux (243 MB).
- La build usa i minuti di GitHub Actions dell'account. In alternativa si può costruire sul PC con gli stessi comandi del workflow.
- L'exe non usa la rete: il workflow scarica i pacchetti solo durante la build.
