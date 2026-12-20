# ADR-0009 — Finestra principale e installer Inno Setup

Stato: accettata (Fase 6, richiesta dell'utente dopo la prima prova dell'exe)

## Contesto
La prima versione (ADR-0008) era una cartella con un solo `CoachLMU.exe` da console: per sessioni, report e diagnosi servivano comandi in PowerShell e non c'era installazione. All'utente è sembrato «uno script», non un'app. La finestra principale e l'installer non erano nel brief: l'utente li ha chiesti esplicitamente.

## Decisione
- **Finestra principale** (`coach_lmu/ui/main_window.py`, PySide6, nessuna dipendenza nuova): avvio del coach live, verifica della connessione (15 s, report salvato), elenco delle sessioni con apertura del report, impostazioni (voce, solo audio, anticipo del beep, opacità e dimensione dell'overlay). Analisi, report e diagnosi girano in thread separati; la finestra non si blocca.
- **Due programmi nella stessa cartella** (`packaging/CoachLMU.spec`, `MERGE` di PyInstaller): `CoachLMU.exe` senza console (la finestra principale, collegato a menu Start e desktop) e `CoachLMU-cli.exe` con console (tutti i comandi di prima).
- **Installer Inno Setup 6** (`packaging/installer.iss`), in italiano: installazione per il solo utente corrente in `%LOCALAPPDATA%\Programs\Coach LMU` senza permessi di amministratore, scorciatoia nel menu Start (e desktop facoltativa), disinstallazione da Impostazioni → App. I dati in `%APPDATA%\CoachLMU` non vengono mai toccati.
- **Icona** disegnata nel codice (`ui/theme.py`), convertita in `.ico` al momento della build (`packaging/make_icon.py`): nessun file binario nel repository.
- Errori non gestiti dell'app senza console: in `%APPDATA%\CoachLMU\crash.log` e in una finestra di messaggio.
- **CI**: oltre a test e build, il workflow installa l'app in modo silenzioso, controlla la scorciatoia, avvia `CoachLMU.exe --selftest` (config, database, moduli audio e voce) e la disinstalla. Artifact: `CoachLMU-Setup` (installer) e `CoachLMU-portable` (cartella).

## Conseguenze
- Inno Setup è usato solo nella build (installato sul runner con `choco`); l'app installata non ne dipende.
- Installer e programmi non sono firmati: SmartScreen avvisa al primo avvio.
- Le impostazioni della finestra principale (`overlay.json`) prevalgono sui valori di `config.toml` per le stesse voci.
