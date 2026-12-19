# Coach LMU — brief di sviluppo

## Obiettivo
Sviluppa "Coach LMU": un'app desktop per Windows che, mentre guido in Le Mans Ultimate (LMU), legge la telemetria in tempo reale e mi fa da coach. Il riferimento è la MIA guida: l'app impara dai miei giri migliori e mi dice, curva per curva, dove staccare, che velocità minima tenere, quando tornare sul gas, come cambia la mia traiettoria e dove perdo tempo. Lo fa sia live durante la guida (HUD + audio) sia con un report a fine sessione.

Definizione di "ottimale" (vincolante): il meglio che ho già dimostrato su quella combinazione auto/pista/condizioni, cioè il miglior giro valido più il giro ideale ricomposto dai miei tratti migliori, a cui si aggiungono stime prudenti di margine marcate come "stima". Non calcolare una traiettoria "perfetta" da zero e non presentarla mai come tale.

## Contesto
- Repository quasi vuoto (solo README.md). Non ci sono decisioni tecniche prese oltre a quelle di questo brief.
- LMU gira solo su Windows ed è basato sul motore di rFactor 2. Molto probabilmente l'ambiente in cui sviluppi NON ha il gioco (e forse non è Windows): tutto ciò che non è lettura live deve essere sviluppabile e testabile senza il gioco.
- Fonti di telemetria note (da verificare in Fase 0, non darle per scontate):
  a) shared memory nativa di LMU ("LMU_Data"), da abilitare nelle impostazioni del gioco; i reader open source riportano circa 100 Hz per la telemetria e 5 Hz per lo scoring;
  b) rFactor 2 Shared Memory Map Plugin (buffer `$rFactor2SMMP_Telemetry$`, `$rFactor2SMMP_Scoring$`), una DLL da copiare nella cartella Plugins del gioco;
  c) REST API locale su localhost:6397 (schema in /swagger-schema.json), non documentata ufficialmente: usala solo per i metadati di sessione, a bassa frequenza.
- Lingua: interfaccia e consigli in italiano; codice, identificatori e commenti in inglese.

## La specifica, scritta dal team
Lavora come questo team. Ogni ruolo possiede la sua sezione: quando una scelta tocca un ruolo, applica i suoi requisiti. A fine di ogni fase compila la checklist di ogni ruolo coinvolto (✅/❌ più una riga di evidenza).

### 1. Telemetry engineer: acquisizione
- Interfaccia unica `TelemetrySource` con tre implementazioni: `LmuNativeSource` (Windows, shared memory), `ReplaySource` (rilegge sessioni registrate), `SyntheticSource` (pista e giri generati per i test). Se in Fase 0 emerge che serve anche `Rf2PluginSource`, aggiungila dietro la stessa interfaccia.
- Layout delle struct: ricavalo SOLO da fonti verificabili (header distribuiti con il gioco o con il plugin, reader open source mantenuti). Non inventare offset o campi. Se non puoi verificarli, scrivi un comando `diagnose` che io lancio sul mio PC e che stampa dimensione dei buffer, versione e 10 campioni; fermati finché non ti incollo l'output.
- Campi minimi per campione: timestamp, numero giro, lap distance, posizione mondo (x, y, z), velocità, accelerazione longitudinale e laterale, gas, freno, frizione, sterzo, marcia, rpm. Per giro: tempo, settori, validità (track limits), ingresso/uscita box. Per sessione: pista, layout, auto, classe, meteo e condizioni pista, mescola gomme.
- Campionamento alla frequenza nativa del buffer (target ≥ 50 Hz), con controllo di versione/consistenza del buffer per non leggere dati a metà scrittura, su un thread dedicato che non blocca mai la UI.
- Registrazione grezza su disco di ogni sessione (formato compatto, in append, recuperabile se l'app crasha), così posso riprodurla con `ReplaySource`.

### 2. Data scientist / dinamica del veicolo: riferimento e confronto
- Allineamento: ricampiona ogni giro su una griglia di distanza fissa (1 m) usando la lap distance; il delta tempo si calcola su questa griglia.
- Giri esclusi dal riferimento: non validi, out lap e in lap, giri con passaggio ai box, giri con testacoda o incidenti (crollo improvviso di velocità o imbardata anomala), giri con meno del 95% dei campioni attesi.
- Riferimenti separati per chiave: auto + pista + layout + condizioni (asciutto/bagnato), più la mescola se disponibile.
- Riferimento = miglior giro valido. Giro ideale = composizione dei miei migliori tratti curva per curva, accettata solo se la velocità al raccordo tra due tratti differisce meno di 3 km/h; altrimenti usa il tratto continuo migliore.
- Traiettoria: usa la linea del giro di riferimento come asse; per ogni giro calcola lo scostamento laterale con segno rispetto a quell'asse; stima la larghezza utile della pista dall'inviluppo dei miei giri.
- Stima di margine sulla staccata (sempre etichettata "stima"): per ogni curva usa la decelerazione massima che ho effettivamente raggiunto in quella curva con quell'auto. Non proporre mai uno spostamento della staccata superiore a 5 m per volta.
- Nessun consiglio finché non ci sono almeno 3 giri validi per la chiave; mostra sempre un indice di confidenza.

### 3. Race engineer: metriche per curva
Rileva le curve automaticamente sul giro di riferimento (curvatura dalla posizione, minimi di velocità, sterzo; unisci curve più vicine di 50 m), numerale in modo stabile tra sessioni sulla stessa pista e permettimi di rinominarle. Per ogni curva e ogni giro calcola:
- punto di staccata (primo campione con freno > 5% sostenuto per ≥ 100 ms), pressione di picco, distanza e durata della frenata, lunghezza del trail braking;
- punto di inserimento, velocità minima e sua posizione (apex), marcia minima;
- punto di ritorno sul gas (> 10% stabile) e di gas pieno; velocità d'uscita misurata a distanza fissa dopo l'apex;
- tempo del tratto e delta rispetto al riferimento e al giro ideale;
- consistenza: deviazione standard del punto di staccata e della velocità minima sugli ultimi N giri.
Tutte le soglie stanno in un file di configurazione, mai scritte nel codice.

### 4. Driver coach sim racing: come si danno i consigli
- Un solo consiglio per curva e un cambiamento alla volta, formulato come azione concreta con un numero. Esempio: "Curva 3: stacca 5 m più tardi, tieni 4 km/h in più a centro curva."
- Priorità = tempo perso nella curva × consistenza. Se sono incostante (deviazione standard della staccata > 8 m), il consiglio riguarda la costanza, non il ritardare la staccata.
- Ordine delle correzioni: prima la frenata (punto e pressione), poi la velocità minima, poi uscita e gas.
- Durante la guida i messaggi testuali o vocali lunghi arrivano solo sui rettilinei, mai in frenata o in curva.
- Rinforzo positivo quando miglioro un punto su cui stavo lavorando.
- A fine sessione: le 3 curve dove perdo più tempo, ognuna con un esercizio per la sessione successiva.

### 5. UX designer HUD: live e report
- Overlay: finestra trasparente, sempre in primo piano, click-through, trascinabile, con opacità e dimensione regolabili. Funziona con il gioco in "finestra senza bordi"; lo schermo intero esclusivo nasconde l'overlay, e la UI lo deve dire.
- Elementi HUD, pochi e leggibili a colpo d'occhio: barra del delta live rispetto al riferimento; pannello "prossima curva" con conto alla rovescia verso il punto di staccata di riferimento, velocità minima obiettivo e marcia; flash di 1,5 s dopo ogni curva con l'esito (es. "Staccata 7 m prima · Vmin −4 km/h") in verde, giallo o rosso.
- Audio: segnale acustico al punto di staccata di riferimento, anticipato di un tempo di reazione configurabile (default 0,2 s, convertito in metri in base alla velocità). Modalità "solo audio" per la guida in VR, dove l'overlay non è visibile. I consigli vocali (sintesi vocale) sono opzionali e richiedono una dipendenza da chiedermi prima.
- Report post-sessione: file HTML autonomo con mappa della pista colorata per guadagno/perdita, grafici di velocità, freno, gas e sterzo sovrapposti al riferimento, tabella per curva e i 3 consigli prioritari.

### 6. Software architect desktop real-time: struttura e qualità
- Stack: Python 3.12, numpy, PySide6 (overlay e UI), SQLite (sessioni e riferimenti), pytest. Qualsiasi altra dipendenza va chiesta prima.
- Pipeline a stadi disaccoppiati (acquisizione → costruzione giro → analisi → coaching → UI) che comunicano tramite code. Il core di analisi è puro (niente I/O, niente Qt), quindi testabile su qualsiasi sistema.
- Struttura: `coach_lmu/sources/`, `coach_lmu/core/`, `coach_lmu/coaching/`, `coach_lmu/storage/`, `coach_lmu/ui/`, `coach_lmu/cli.py`, `tests/`, `docs/`.
- CLI: `record`, `replay <file>`, `analyze <sessione>`, `report <sessione>`, `diagnose`, `live` (avvia l'overlay).
- Dati solo in locale (%APPDATA%\CoachLMU); nessun invio di telemetria in rete.
- Prestazioni: dal campione all'aggiornamento dell'HUD meno di 50 ms; l'analisi di fine giro gira in un worker e non blocca mai il loop live.

### 7. QA engineer: dimostrare che funziona senza il gioco
- `SyntheticSource` genera una pista con curve note e giri con punti di staccata, velocità minime e rumore noti. I test verificano che l'analisi li ritrovi: staccata entro ±5 m, velocità minima entro ±2 km/h, numero di curve trovate uguale a quelle generate.
- Regressione: la stessa registrazione in replay produce sempre lo stesso report (deterministico).
- Test di latenza in replay a 100 Hz.
- Casi limite: giro invalidato, passaggio ai box, testacoda, cambio di sessione, gioco chiuso a metà, buffer assente o di versione diversa.

## Vincoli non negoziabili
- Sola lettura dalle interfacce previste dal gioco o dal plugin. MAI DLL injection, lettura della memoria del processo del gioco, invio di input al gioco o modifica dei file di gioco. Sono io ad abilitare l'opzione o a installare il plugin, seguendo le istruzioni che scrivi in docs/SETUP.md.
- MAI interrogare servizi online di LMU o Studio 397. La REST locale si usa solo per i metadati, al massimo 1 richiesta al secondo.
- Non inventare nomi di campi, offset, frequenze o endpoint: quello che non è verificato va in docs/OPEN_QUESTIONS.md e me lo chiedi.
- Fai solo ciò che è in questo brief. Fuori dal v1: cloud, account, confronto con giri di altri piloti, consigli di setup, chat AI.

## Fasi (ognuna termina con test verdi, un commit e un report breve)
0. **Ricognizione e piano.** Verifica le fonti di telemetria disponibili oggi e i loro campi (cita le fonti), scegli quella primaria, scrivi docs/ARCHITECTURE.md, docs/TELEMETRY_FIELDS.md e una ADR per ogni scelta. **STOP: attendi la mia approvazione.**
1. **Fondamenta.** Scheletro del progetto, `TelemetrySource`, `SyntheticSource`, `ReplaySource`, storage, CLI, test.
2. **Acquisizione live.** `LmuNativeSource` (più il plugin, se deciso in Fase 0), `record`, `diagnose`, docs/SETUP.md. **STOP: dammi i comandi da lanciare sul mio PC Windows con LMU aperto e aspetta l'output e una registrazione reale.**
3. **Analisi.** Ricampionamento, curve, metriche, riferimento, giro ideale, traiettoria; report HTML; validazione sulla mia registrazione reale.
4. **Coaching.** Regole del driver coach, priorità, testi dei consigli.
5. **HUD live e audio.** Overlay, conto alla rovescia della staccata, flash post-curva, segnale audio, modalità solo audio. **STOP: test sul mio PC.**
6. **Packaging.** Eseguibile Windows (chiedimi prima di aggiungere lo strumento di packaging) e docs/USER_GUIDE.md in italiano.

## Criteri di accettazione (v1)
- [ ] `pytest` passa interamente, inclusi i test su dati sintetici con le tolleranze del QA.
- [ ] `diagnose` sul mio PC mostra connessione, pista, auto e campioni coerenti con quello che vedo in gioco.
- [ ] Dopo almeno 3 giri validi, il report HTML elenca tutte le curve con le metriche del race engineer e le 3 curve dove perdo più tempo.
- [ ] In live, il conto alla rovescia e il segnale audio della staccata scattano al punto di riferimento con un errore ≤ 5 m (verificato in replay).
- [ ] Latenza dal campione all'HUD < 50 ms, misurata in replay a 100 Hz.
- [ ] Nessuna funzione del v1 richiede una connessione internet.

## Confini d'azione
- Procedi in autonomia su modifiche reversibili dentro il repository, test e documentazione.
- Fermati e chiedi prima di: aggiungere dipendenze, cancellare file, cambiare lo stack, allargare lo scopo, fare qualsiasi azione fuori dal repository.
- Se lo stesso test fallisce 3 volte di seguito per lo stesso motivo, fermati e riportami diagnosi e opzioni invece di continuare a tentare.
- Usa subagent solo per filoni davvero indipendenti e corposi (es. HUD e core di analisi), ognuno con un deliverable definito.

## Report a fine fase
Al massimo 15 righe: cosa è stato fatto (file principali), output dei test, checklist dei ruoli coinvolti (✅/❌ più evidenza), domande aperte, cosa serve da me. Ogni affermazione di completamento deve poggiare sull'output reale di un comando o su un file esistente.
