# Campi di telemetria — Fase 0

Stato: **verificato su fonti open source, non ancora sul tuo PC**. Ogni riga marcata
`[D]` va confermata dall'output di `diagnose` (Fase 2) prima di essere usata.

## Fonti consultate (ricognizione del 2026-12-19)

| Sigla | Fonte | Versione letta | Note |
|---|---|---|---|
| **H** | `SharedMemoryInterface.hpp` (© 2025 S397) fornito dall'utente; `InternalsPlugin.hpp` **non ancora** | file del 2026-12-19 | **Fonte autorevole.** Non incluso nel repo (licenza: no ridistribuzione). |
| **P** | [TinyPedal/pyLMUSharedMemory](https://github.com/TinyPedal/pyLMUSharedMemory) (MIT), `lmu_data.py` | commit `8d6d46e`, 2026-12-11 | Trascrizione ctypes di H; usata da TinyPedal (overlay mantenuto). |
| **R** | [Swizzjack/lmu-pitwall](https://github.com/Swizzjack/lmu-pitwall), `bridge/src/shared_memory/lmu_data.rs`, `types.rs`, `reader.rs`, `tools/lmu-probe` | commit `a171b80`, 2026-08-03 | Trascrizione Rust di H con `assert` sulle dimensioni; dichiara verifica su LMU 1.4 in esecuzione. |
| **S** | [TheIronWolfModding/rF2SharedMemoryMapPlugin](https://github.com/TheIronWolfModding/rF2SharedMemoryMapPlugin), `README.md`, `Include/rF2State.h` | commit `48aa12d`, 2024-12-31 | Plugin rF2, alternativa. |
| **T** | [TinyPedal/TinyPedal](https://github.com/TinyPedal/TinyPedal), `adapter/lmu_reader.py`, `docs/changelog.txt` | commit `ab13649`, 2026-12-13 | Uso pratico dei campi, endpoint REST. |

Il codice scaricato è stato solo letto, mai eseguito né copiato nel repository.

## Buffer `LMU_Data` (fonte primaria)

- Nome della mappatura Windows: `LMU_Data` (senza `$…$`). [P, R]
- Si abilita in gioco: *Impostazioni → Gameplay → Enable Plugins = ON*. [R] `[D]`
- Struttura radice `SharedMemoryObjectOut` = `generic` + `paths` + `scoring` + `telemetry`, `#pragma pack(4)`. [P, R]
- Dimensioni attese (da `assert` in R, coerenti con la definizione di P):

| Struct | Byte |
|---|---|
| `SharedMemoryObjectOut` (intero buffer) | **324 820** |
| `SharedMemoryGeneric` | 332 |
| `SharedMemoryPathData` | 1 300 |
| `SharedMemoryScoringData` | 126 832 |
| `SharedMemoryTelemtryData` (sic) | 196 356 |
| `ScoringInfoV01` | 548 |
| `VehicleScoringInfoV01` | 584 |
| `TelemInfoV01` | 1 888 |
| `TelemWheelV01` | 260 |

- Slot veicolo: **104** (non 128 come nel plugin). [P, R]
- **Nessun contatore di versione** (`mVersionUpdateBegin/End` esiste solo nel plugin). [H, R, S] Ci sono però eventi di frame `LMU_Data_HoldEvent`/`LMU_Data_DataEvent` e un lock `LMU_SharedMemoryLockData` [H] → ADR-0003.
- **Allineamento** [H]: le struct rF2 (`ScoringInfoV01`, …) sono in `pack(4)` (da `InternalsPlugin.hpp`, da confermare), mentre i contenitori di `SharedMemoryInterface.hpp` usano l'allineamento naturale: `scoringStreamSize` è un `size_t` (8 byte) preceduto da 4 byte di padding, il che spiega i "12 byte" di P ed R. Ne segue che `sizeof(SharedMemoryLayout)` con MSVC x64 dovrebbe essere **324 824** (324 820 + 4 di padding finale): gli offset non cambiano, `diagnose` verificherà la dimensione reale della mappatura. `gameVersion` è `long` (4 byte su Windows).
- Frequenze dichiarate: telemetria ~100 Hz, scoring ~5 Hz. [R] `[D]` (misurate da `diagnose`).
- Versione gioco: `generic.gameVersion` (`int32`). [P, R] `[D]` formato del numero.
- Eventi: `generic.events` è una **coda** di 16 valori `SharedMemoryEvent` (`SME_UPDATE_TELEMETRY`=11, `SME_UPDATE_SCORING`=10, `SME_UNINIT_APPLICATION`=13, …), con gli slot vuoti a `SME_MAX`=16 [H, osservato]. P la modella come 16 flag: interpretazione non coerente con l'header. Coach LMU non la usa per leggere, solo per la diagnostica.
- Indice del giocatore: `telemetry.playerVehicleIdx` (`uint8`), `telemetry.playerHasVehicle` (`bool`); in scoring `vehScoringInfo[i].mIsPlayer`. L'indice di telemetria può differire da quello di scoring: abbinare con `mID`. [P, T]

## Osservato sul PC dell'utente (2026-12-19, LMU chiuso, `diagnose` reale su Windows 11)

- `LMU_Data` apribile in sola lettura anche **a gioco chiuso**: lo teneva in vita TinyPedal, che usa `mmap.mmap(-1, size, "LMU_Data")` e quindi crea/mantiene la mappatura. Con TinyPedal aperto "gioco chiuso" si presenta come buffer fermo, non come buffer assente.
- Regione mappata: 327 680 byte = 80 pagine da 4 KB (compatibile con 324 820 e 324 824; non distingue i due, Q12 resta aperta).
- `gameVersion` = 15000. Coda eventi = `[SME_UNINIT_APPLICATION]`. Eventi di frame `LMU_Data_HoldEvent`/`DataEvent` assenti (normale a gioco chiuso).
- Layout ctypes su Windows reale: dimensioni come attese (test passati con Python 3.12.10 x64, `c_long` = 4 byte).
- **Ancora da verificare con il gioco in pista**: frequenze, campi, assi (Q2–Q4, Q6, Q8).

## Mappatura dei campi richiesti dal brief

`Tel` = `telemetry.telemInfo[player]` (`TelemInfoV01`, ~100 Hz). `VS` = `scoring.vehScoringInfo[player]` (~5 Hz). `SI` = `scoring.scoringInfo` (~5 Hz).

### Per campione

| Campo Coach LMU | Sorgente | Tipo | Note |
|---|---|---|---|
| timestamp | `Tel.mElapsedTime` | double s | clock fisico di sessione. Più `time.perf_counter_ns()` locale per la latenza. |
| numero giro | `Tel.mLapNumber` | int32 | |
| lap distance | `VS.mLapDist` | double m | **solo nello scoring (5 Hz)**: a 100 Hz va ricostruita → ADR-0004. Lunghezza giro: `SI.mLapDist`. |
| posizione mondo x,y,z | `Tel.mPos` | 3×double m | |
| velocità | `Tel.mLocalVel` | 3×double m/s | velocità = modulo del vettore [T]. |
| acc. longitudinale | `Tel.mLocalAccel.z` | double m/s² | **segno da verificare** `[D]` (convenzione rF2: asse z verso il retro). |
| acc. laterale | `Tel.mLocalAccel.x` | double m/s² | **segno da verificare** `[D]`. |
| gas / freno / frizione | `Tel.mUnfilteredThrottle/Brake/Clutch` | double 0–1 | Uso gli *unfiltered* (input del pilota); i *filtered* includono aiuti. |
| sterzo | `Tel.mUnfilteredSteering` | double −1…1 | angolo volante = valore × `mPhysicalSteeringWheelRange`/2 `[D]`. |
| marcia | `Tel.mGear` | int32 | −1 R, 0 N. |
| rpm | `Tel.mEngineRPM` | double | |
| imbardata (testacoda) | `Tel.mLocalRot.y` | double rad/s | per il rilevamento testacoda. |
| settore / pit lane | `Tel.mCurrentSector` | int32 | bit di segno = in pit lane. |
| giro invalidato | `Tel.mLapInvalidated` | bool | campo nativo LMU. `[D]` comportamento al taglio. |

### Per giro

| Campo | Sorgente | Note |
|---|---|---|
| tempo giro | `VS.mLastLapTime` | letto quando cambia `mTotalLaps`. |
| settori | `VS.mLastSector1`, `VS.mLastSector2` (cumulativo S1+S2) | S3 = giro − S2. Ordine indici `mSector`: 0=S3, 1=S1, 2=S2 [T]. |
| validità | `Tel.mLapInvalidated` + `VS.mCountLapFlag` | `[D]` semantica esatta di `mCountLapFlag` in LMU. |
| box | `VS.mInPits`, `VS.mPitState`, `VS.mInGarageStall`, segno di `Tel.mCurrentSector` | |

### Per sessione

| Campo | Sorgente | Note |
|---|---|---|
| pista | `SI.mTrackName` (char[64]) | |
| layout | — | **nessun campo dedicato trovato** → chiave = nome pista + lunghezza giro arrotondata (ADR-0006). `[D]` |
| auto | `Tel.mVehicleName` (char[64]), `Tel.mVehicleModel` (char[30]) | |
| classe | `VS.mVehicleClass` (char[32]) | in `Tel` è un enum `uint8`. |
| meteo | `SI.mRaining`, `SI.mDarkCloud`, `SI.mAmbientTemp`, `SI.mTrackTemp`, `SI.mCloudCoverage` | |
| condizioni pista | `SI.mAvgPathWetness`, `SI.mMinPathWetness`, `SI.mMaxPathWetness`, `SI.mTrackGripLevel` | asciutto/bagnato da `mAvgPathWetness` (soglia in config). Dalla 0.12.0 registrati quando cambiano (record 8), con temperature e pioggia. Livelli del grip: Q15. |
| mescola | `Tel.mFrontTireCompoundName`, `Tel.mRearTireCompoundName` (char[18]) | |
| tipo sessione | `SI.mSession`, `SI.mGamePhase` | cambio sessione = cambio di `mSession` o evento `SME_START_SESSION`. |

## Plugin rF2 (alternativa, non adottata)

Buffer `$rFactor2SMMP_Telemetry$`, `$rFactor2SMMP_Scoring$`, … con `mVersionUpdateBegin/End`;
telemetria a **50 FPS** dichiarati, 128 slot [S]. Ultimo commit dic. 2024. Vedi ADR-0001.

## REST locale `localhost:6397` (solo metadati)

Endpoint osservati in T e R (nessuna documentazione ufficiale): `/rest/sessions`,
`/rest/sessions/weather`, `/rest/race/car`. Dopo l'aggiornamento LMU 1.3.3 `localhost`
può non risolvere e serve il nome host locale [T]. Non necessaria per il v1 → ADR-0005.

## Le altre auto (ADR-0013)
`telemInfo[]` e `vehScoringInfo[]` contengono una riga per ogni auto, abbinate con `mID`. Delle auto con lo stesso `mVehicleModel` del pilota si leggono gli stessi campi usati per la sua. Verificato sui dump di `diagnose` (20 e 29 dicembre 2026): gas, freno, sterzo, marcia, rpm, posizione e mescola sono pubblicati anche per le auto remote (`mControl = 2`). `mDriverName` e Steam ID non vengono letti.

## Stato dell'auto propria (0.6.0)
Registrato a 10 Hz (`[acquisition] car_state_hz`, record 7 del file `.clmu`), così com'è pubblicato: per ruota temperature (superficie, strato interno, carcassa, `mOptimalTemp`), pressione, usura, freno, altezza, corsa, carico, `mLateralPatchVel`, camber; per l'auto altezze, carico aerodinamico, ripartizione di frenata, carburante, energia virtuale, ABS, TC, barre. Non ancora usato nell'analisi: significato e intervalli vanno verificati su registrazioni reali (Q14).
