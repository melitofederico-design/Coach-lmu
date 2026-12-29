# Domande aperte

Ogni punto è non verificato e **non** verrà usato come fatto finché non lo chiudiamo.

| # | Domanda | Perché serve | Come si chiude |
|---|---|---|---|
| Q1 | ~~`SharedMemoryInterface.hpp`~~ ricevuto. Manca **`InternalsPlugin.hpp`** (stessa cartella): definisce `TelemInfoV01`, `VehicleScoringInfoV01`, `ScoringInfoV01`. | Verificare riga per riga i campi delle struct interne (ADR-0002). | File dal tuo PC. |
| Q2 | ~~Le dimensioni e i campi coincidono con la tua versione di LMU?~~ **Chiusa (diagnose del 20/12/2026, gameVersion 15000)**: mappatura 327 680 byte ≥ 324 820; pista, lunghezza, auto, modello, classe e mescole letti correttamente; indice del giocatore uguale tra telemetria e scoring; 491 letture coerenti su 491; settore con bit di segno in corsia box, come documentato. | — | — |
| Q3 | Esiste un campo che identifica il layout della pista? Due layout dello stesso circuito hanno `mTrackName` diversi? | Chiave dei riferimenti (ADR-0006). | `diagnose` su due layout dello stesso circuito. |
| Q4 | Segno e assi di `mLocalAccel`/`mLocalVel` (longitudinale = z? positivo in avanti o indietro? laterale = x verso sinistra?) | Accelerazioni; orientamento della mappa nel report (la mappa potrebbe uscire specchiata). L'analisi usa solo velocità, posizioni e geometria, quindi non ne dipende. | `diagnose` sezione [7], guidando con frenate forti. |
| Q5 | Schema reale della REST (`/swagger-schema.json`) e host raggiungibile (`localhost` o nome host). | Solo se vorrai la REST opzionale. | Ti darò un comando che salva lo schema su file. |
| Q6 | Frequenze effettive di telemetria e scoring sul tuo PC (dichiarate ~100 Hz / ~5 Hz). | Ricostruzione della lap distance, test di latenza. | Primo diagnose (auto ferma ai box, probabilmente con LMU in secondo piano): telemetria 8,6 Hz, scoring 1 Hz, 16 frame/s segnalati. Non rappresentativo: va ripetuto guidando con il gioco in primo piano. |
| Q7 | ~~Vuoi i consigli vocali?~~ **Chiusa (Fase 5)**: sì. `QtTextToSpeech` di PySide6 con le voci installate in Windows; se manca una voce italiana l'app lo dice e il beep resta. | — | Da verificare sul tuo PC: quale voce italiana trova. |
| Q8 | `mLapInvalidated` e `mCountLapFlag`: quando passano a invalido (taglio, track limits, ingresso box)? | Esclusione giri. | Un giro volutamente invalidato in registrazione. |
| Q9 | LMU espone `LMU_Data` anche con *Enable Plugins* disattivato? | Istruzioni di SETUP.md. | L'utente ha *Enable Plugins* sempre attivo: basta così per il v1. La prova OFF richiederebbe di chiudere TinyPedal, che tiene in vita il buffer. |
| Q10 | ~~Trascrizione propria o vendorizzata?~~ **Chiusa**: trascrizione propria (default, nessuna dipendenza), verificata sugli header ufficiali. | ADR-0002. | — |
| Q11 | Usare anche il lock ufficiale (opzione B di ADR-0003) o restare in sola lettura pura con eventi di frame + lettura testimone (opzione A, raccomandata)? | Il lock richiede di scrivere in una mappatura condivisa con il gioco. | Tua risposta prima della Fase 2. |
| Q12 | La dimensione della mappatura è 324 820 o 324 824 byte? | Padding finale (vedi TELEMETRY_FIELDS). | Regione osservata 327 680 byte (80 pagine): compatibile con entrambi; ininfluente per la lettura, che non va oltre 324 820. |

## Q12 — Voci naturali: traffico di rete (aperta)
NaturalVoiceSAPIAdapter usa lo Speech SDK di Microsoft, che contiene una DLL di telemetria. Con le voci online
disattivate dovrebbe lavorare solo in locale: da verificare sul PC del pilota (per esempio con il firewall di
Windows o Monitoraggio risorse → Rete) mentre la voce parla. Vedi ADR-0010.
