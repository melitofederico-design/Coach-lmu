# Coach LMU — installazione e prove sul PC Windows

Coach LMU **legge soltanto** la memoria condivisa che LMU pubblica da sé (`LMU_Data`).
Non installa DLL, non legge la memoria del processo del gioco, non invia input,
non modifica file del gioco e non si collega a internet.

## 1. Requisiti
- Windows 10/11 a 64 bit con Le Mans Ultimate.
- **Python 3.12** (64 bit). In PowerShell:

```powershell
winget install -e --id Python.Python.3.12
```

  In alternativa usa l'installatore di python.org (spunta "Add python.exe to PATH").
- Il codice del branch `claude/amazing-pasteur-cjnx1v` del repository GitHub
  `melitofederico-design/Coach-lmu`: con Git, oppure dalla pagina del branch su GitHub
  con *Code → Download ZIP* (poi estrai lo ZIP).

```powershell
git clone -b claude/amazing-pasteur-cjnx1v https://github.com/melitofederico-design/Coach-lmu.git
```

## 2. Ambiente Python (una volta sola)
Dalla cartella del progetto (`cd Coach-lmu`):

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install numpy pytest PySide6
```

PySide6 (circa 200 MB) serve per l'overlay, il beep e la voce di `live`; il resto funziona anche senza.

Per la voce Paola nella versione Python: `pip install piper-tts==1.9.3`, poi `python packaging/fetch_voice.py`. Senza, si usa la voce di Windows.

Verifica che tutto funzioni anche su Windows (deve finire con `passed`):

```powershell
.venv\Scripts\python.exe -m pytest
```

## 3. Impostazioni di LMU
1. *Impostazioni → Gameplay → **Enable Plugins** = ON*. Il nome esatto dell'opzione viene
   da un progetto open source (lmu-pitwall), non da S397: se non la trovi così, dimmi come si chiama da te (Q9).
2. Consigliato: modalità video **finestra senza bordi** (serve per passare al terminale con
   Alt+Tab e, in Fase 5, per vedere l'overlay).
3. Riavvia LMU dopo aver cambiato l'opzione.

## 4. Prova di connessione: `diagnose`
1. Avvia LMU, entra in una **prova libera** e mettiti in pista.
2. Con Alt+Tab passa a PowerShell nella cartella del progetto e lancia (campiona 60 s):

```powershell
.venv\Scripts\python.exe -m coach_lmu diagnose --seconds 60 --dump
```

3. Torna subito in gioco e **guida**: rettilineo, almeno **due frenate forti** e qualche curva.
4. A fine campionamento il report viene stampato e salvato in
   `%APPDATA%\CoachLMU\diagnose-<data>.txt`. Con `--dump` salva anche `diagnose-<data>.bin`,
   una copia del buffer **senza** nomi dei piloti, Steam ID, nome/IP del server e percorsi di Windows.

Facoltativo, utile per Q9: rilancia `diagnose` con *Enable Plugins* disattivato. Ci aspettiamo "NON TROVATO".

## 5. Registrazione reale: `record`
1. In LMU, in prova libera ai box, lancia:

```powershell
.venv\Scripts\python.exe -m coach_lmu record --source lmu --out "$env:USERPROFILE\Desktop\prova-lmu.clmu"
```

2. Torna in gioco e guida:
   - out lap dai box;
   - **almeno 5 giri puliti** (validi);
   - **1 giro invalidato apposta** (taglia una curva o supera i track limits), per Q8;
   - rientro ai box.
3. Torna su PowerShell e premi **Ctrl+C**: la registrazione si chiude e viene stampato il riepilogo dei giri.
4. Controlla che pista, auto e tempi coincidano con quelli che vedi in gioco:

```powershell
.venv\Scripts\python.exe -m coach_lmu replay "$env:USERPROFILE\Desktop\prova-lmu.clmu"
```

Una registrazione occupa circa 65 MB all'ora.

## 6. Coach in tempo reale: `live`
1. In LMU imposta la modalità video **finestra senza bordi**: lo schermo intero esclusivo nasconde l'overlay (il beep si sente comunque).
2. Prima prova senza il gioco, con una sessione sintetica (deve comparire l'overlay e sentirsi il beep):

```powershell
.venv\Scripts\python.exe -m coach_lmu live --source synthetic --laps 3
```

3. Con LMU in pista:

```powershell
.venv\Scripts\python.exe -m coach_lmu live
```

- Si aprono l'HUD e la finestra **Coach LMU**. Premi «Sposta gli elementi dell'HUD» per trascinarli, poi ripremilo: tornano trasparenti ai clic.
- Il primo giro valido diventa il riferimento: da lì compaiono delta, conto alla rovescia della staccata, beep e flash dopo ogni curva. Con le sessioni salvate in precedenza il riferimento c'è già dal primo giro.
- I consigli vocali partono con almeno 3 giri validi (di questa o delle sessioni precedenti), solo sui rettilinei.
- In VR: `live --audio-only` (niente overlay, beep e voce, esito della curva detto a voce).
- Finisci con «Termina sessione e analizza»: la sessione viene registrata e analizzata come con `record` + `analyze`.
- In uscita stampa la latenza misurata dal campione all'HUD.

## 7. Cosa mandarmi
1. Il testo completo di `diagnose-<data>.txt`.
2. Il file `prova-lmu.clmu` (e, se vuoi, `diagnose-<data>.bin`) allegati in chat.
3. Pista, layout, auto e tempi sul giro che hai visto in gioco, per il confronto.
4. Se lo trovi, `InternalsPlugin.hpp` dalla cartella `Support\SharedMemoryInterface` di LMU (Q1).

## Problemi comuni
| Messaggio | Cosa fare |
|---|---|
| `NON TROVATO` / `LMU_Data non trovato` | LMU non è avviato, *Enable Plugins* è disattivato oppure il gioco va riavviato. |
| `LMU_Data esiste ma LMU non sta scrivendo` | Il gioco è chiuso e un altro programma (es. TinyPedal) tiene aperto il buffer: è normale. Avvia LMU ed entra in pista. TinyPedal e Coach LMU possono restare aperti insieme. |
| `TROPPO PICCOLA` o `ERRORE layout` | La tua versione di LMU ha un layout diverso: mandami il report, non usare le registrazioni. |
| `stato: stale` durante `record` | Sei nei menu, in pausa o il gioco si è chiuso; riprende da solo quando torni in pista. |
| `voce non disponibile` nella finestra Coach LMU | Windows non ha un motore o una voce italiana: Impostazioni → Ora e lingua → Voce → aggiungi la voce italiana. Il beep funziona comunque. |
| L'overlay non si vede in gioco | LMU è in schermo intero esclusivo: passa a «finestra senza bordi». |
| `py` non trovato | Reinstalla Python 3.12 spuntando "Add python.exe to PATH". |
