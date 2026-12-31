# Domande aperte

Ogni punto è non verificato e **non** verrà usato come fatto finché non lo chiudiamo.

| # | Domanda | Perché serve | Come si chiude |
|---|---|---|---|
| Q1 | ~~`SharedMemoryInterface.hpp`~~ ricevuto. Manca **`InternalsPlugin.hpp`** (stessa cartella): definisce `TelemInfoV01`, `VehicleScoringInfoV01`, `ScoringInfoV01`. | Verificare riga per riga i campi delle struct interne (ADR-0002). | File dal tuo PC. |
| Q2 | ~~Le dimensioni e i campi coincidono con la tua versione di LMU?~~ **Chiusa (diagnose del 20/12/2026, gameVersion 15000)**: mappatura 327 680 byte ≥ 324 820; pista, lunghezza, auto, modello, classe e mescole letti correttamente; indice del giocatore uguale tra telemetria e scoring; 491 letture coerenti su 491; settore con bit di segno in corsia box, come documentato. | — | — |
| Q3 | Esiste un campo che identifica il layout della pista? Due layout dello stesso circuito hanno `mTrackName` diversi? | Chiave dei riferimenti (ADR-0006). | `diagnose` su due layout dello stesso circuito. |
| Q4 | ~~Asse e segno longitudinale di `mLocalVel`/`mLocalAccel`~~ **Chiusa**: longitudinale = z, negativa andando avanti; in frenata `mLocalAccel.z` è positiva (+13,79 m/s² in media). Resta da confermare che la mappa non sia specchiata. | Orientamento della mappa. L'analisi non ne dipende. | `diagnose` del 29/12/2026 (Indianapolis). Con x a destra e z in alto Watkins Glen appare nel verso giusto (senso orario): attesa la conferma dell'utente. |
| Q5 | Schema reale della REST (`/swagger-schema.json`) e host raggiungibile (`localhost` o nome host). | Solo se vorrai la REST opzionale. | Ti darò un comando che salva lo schema su file. |
| Q6 | ~~Frequenze effettive di telemetria e scoring~~ **Chiusa**: 100,0 Hz e 5,0 Hz. | — | `diagnose` guidando, 29/12/2026: 1501 campioni in 15 s, nessuna lettura incoerente. |
| Q7 | ~~Vuoi i consigli vocali?~~ **Chiusa (Fase 5)**: sì. `QtTextToSpeech` di PySide6 con le voci installate in Windows; se manca una voce italiana l'app lo dice e il beep resta. | — | Da verificare sul tuo PC: quale voce italiana trova. |
| Q8 | ~~Quando passano a invalido `mLapInvalidated` e `mCountLapFlag`?~~ **Chiusa (registrazioni del 20-30/12/2026)**: `mLapInvalidated` non è mai vero. A ogni uscita larga `mCountLapFlag` passa da 2 a 1 per 2-4 s; poi torna a 2, oppure resta a 1 e il giro non ha tempo. | Esclusione giri (ADR-0028). | — |
| Q9 | LMU espone `LMU_Data` anche con *Enable Plugins* disattivato? | Istruzioni di SETUP.md. | L'utente ha *Enable Plugins* sempre attivo: basta così per il v1. La prova OFF richiederebbe di chiudere TinyPedal, che tiene in vita il buffer. |
| Q10 | ~~Trascrizione propria o vendorizzata?~~ **Chiusa**: trascrizione propria (default, nessuna dipendenza), verificata sugli header ufficiali. | ADR-0002. | — |
| Q11 | Usare anche il lock ufficiale (opzione B di ADR-0003) o restare in sola lettura pura con eventi di frame + lettura testimone (opzione A, raccomandata)? | Il lock richiede di scrivere in una mappatura condivisa con il gioco. | Tua risposta prima della Fase 2. |
| Q12 | La dimensione della mappatura è 324 820 o 324 824 byte? | Padding finale (vedi TELEMETRY_FIELDS). | Regione osservata 327 680 byte (80 pagine): compatibile con entrambi; ininfluente per la lettura, che non va oltre 324 820. |

## Q12 — Voci naturali: traffico di rete (aperta)
NaturalVoiceSAPIAdapter usa lo Speech SDK di Microsoft, che contiene una DLL di telemetria. Con le voci online
disattivate dovrebbe lavorare solo in locale: da verificare sul PC del pilota (per esempio con il firewall di
Windows o Monitoraggio risorse → Rete) mentre la voce parla. Vedi ADR-0010.

## Q13 — Precisione dei dati delle auto online (aperta)
Con che frequenza e fedeltà LMU aggiorna gas, freno e posizione delle auto **remote**? E `mCountLapFlag` è affidabile per loro? I dump hanno un solo istante per auto e non bastano. Si chiude con `rivals.log` dopo una sessione online con altre auto dello stesso modello. Fino ad allora i giri che non superano i controlli vengono scartati e il riferimento resta il pilota.

## Q14 — Dati per l'assetto (aperta)
(`mOptimalTemp` è risolto: gradi Celsius, segue la mescola, vedi ADR-0038. Resta da sapere se vale per la carcassa o la superficie.) Le temperature degli strati, `mRearBrakeBias`, `mFront/RearAntiSway` e `mLateralPatchVel` hanno valori plausibili e unità come da header? Si chiude con una registrazione reale fatta con la 0.6.0 o successiva. Fino ad allora nessun consiglio di assetto si basa su questi campi. Dalla 0.8.0 le gomme sono mostrate, ma i consigli partono dal sintomo dichiarato dal pilota e dal suo file di assetto (ADR-0018).

## Q15 — Livello di grip (aperta)
`mTrackGripLevel` vale 0 verde, 1 basso, 2 medio, 3 alto, 4 saturo secondo due lettori open source (pyLMUSharedMemory, lmu-pitwall). Sul PC dell'utente si sono visti 0 e 3. Da verificare: che corrisponda a quello mostrato nel gioco e che cambi durante la sessione. Un valore oltre 4 è trattato come sconosciuto.

## Q16 — Regolazioni senza una fonte certa (aperta)
Per LMU non abbiamo trovato fonti sull'effetto di convergenza posteriore, ammortizzatori lenti e ala; sul precarico del differenziale le fonti si contraddicono. L'ingegnere non le propone (ADR-0022).

Aggiornamento 31/12/2026: la guida ufficiale per le LMP3 dà una direzione per convergenza, precarico, molle, barre, spessori e prese dei freni. La pagina «Assetto» le propone indicando la fonte (ADR-0034); l'ingegnere ancora no, perché per le GT3 non è confermato. Si chiude con una fonte ufficiale o con prove in pista registrate nel diario.

## Q17 — Soste ai box (aperta)
Quanto dura una sosta in LMU, come cresce il tempo di rifornimento con benzina ed energia, e se il cambio gomme avviene insieme al rifornimento? Fino ad allora la pagina «Strategia» usa valori scritti dall'utente, indicati come esempi. Si chiude con una sosta completa registrata.

## Q18 — Mescola dichiarata in ritardo (aperta)
Il 29 e 30/12/2026 due uscite su asciutto risultano «Wet», ma il 30 usura, temperatura e pressione giro per giro sono uguali a quelle delle Medium. L'app leggeva il nome solo all'inizio della sessione; dalla 0.21.0 lo rilegge a ogni campione. Da verificare in pista: che LMU corregga il nome dopo la partenza. Se non lo fa, serve `mWheels[].mCompoundType`.

## Q19 — Quanto costa stare fermi, oltre al rifornimento (aperta)
Manca una sosta completa registrata: ingresso dalla pista, rifornimento, ripartenza. Senza, l'app conosce solo il tempo per attraversare la corsia. Da verificare anche se il cambio gomme si somma al rifornimento o avviene insieme. `mPitState` = 4 durante il servizio è osservato, non documentato.

## Q20 — Il muretto in una gara vera (aperta)
Mai provato con LMU. Da verificare con `muretto.log`: se `mNumPitstops` conta anche i passaggi senza fermarsi e le penalità, se `mGamePhase` 6 compare con la safety car, che cosa pubblica LMU sul PC del pilota mentre guida un compagno, e se l'energia che LMU chiede di caricare corrisponde al valore consigliato.

## Q21 — Medium o Wet (aperta)
Da quanta acqua in poi le Wet sono più veloci delle Medium con la Mustang a Indianapolis? Servono almeno 3 giri validi per mescola con la stessa acqua, su almeno due livelli. Verificare anche che `mAvgPathWetness` segua quello che si vede in pista e che il nome della mescola sia giusto (Q18).

## Q22 — L'auto mentre guida un compagno (aperta)
Che cosa pubblica LMU sul PC di chi è sceso: la riga della vostra auto resta? Energia e benzina si muovono? `mIsPlayer` resta sulla vostra auto o segue quella che si guarda? Si chiude con `muretto.log` di una sessione di squadra.

## Q23 — Controllo di trazione, angolo di deriva: più alto interviene prima o dopo? (aperta)
Patagonia Sim Racing: un numero più alto lascia slittare di più. SimRacingCockpit e Random Callsign, letti solo nei risultati di ricerca: il contrario. La regolazione è fuori dai consigli. Si chiude in pista: due uscite di 5 giri con tutto uguale e l'angolo spostato di 3 passi, confrontando in «Assetto → Trazione» quanto interviene il controllo di trazione.
