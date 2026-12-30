# Analisi: definizioni (Fase 3)

Tutte le soglie sono in `coach_lmu/default_config.toml` (sezione indicata tra parentesi) e si possono cambiare in `%APPDATA%\CoachLMU\config.toml`. Il codice è in `coach_lmu/core/` ed è puro: niente file, database o Qt.

## 1. Giri e lap distance (`core/laps.py`)
- **Giro** = campioni con lo stesso numero di giro della telemetria dentro la stessa sessione di gioco. È **chiuso** solo se il giro successivo è iniziato nella stessa sessione. L'ultimo giro prima di un cambio sessione o della fine della registrazione resta incompleto, perché il gioco non ne ha confermato la fine.
- **Tempo e settori**: dalla riga di scoring che aggiorna il conteggio dei giri; se manca, dal tempo di telemetria.
- **Lap distance a 100 Hz** (ADR-0004): lunghezza del percorso di `mPos`, mappata a tratti sugli ancoraggi di scoring del giro (`mLapDist`, ~5 Hz).
- **Ricampionamento** (`[resample] step_m` = 1 m): ogni canale interpolato sulla griglia 0, 1, 2 … m; la marcia prende l'ultimo valore. Il tempo è relativo al passaggio sul traguardo.

## 2. Giri esclusi dal riferimento (`core/lap_filter.py`, `[lap_filter]`)

| Motivo | Regola |
|---|---|
| non valido (track limits) | il gioco non dà un tempo al giro e `mCountLapFlag` non è 2 sulla linea (ADR-0028), oppure `mLapInvalidated` è alto |
| out lap / in lap | campioni in pit lane nella prima / seconda metà del giro |
| passaggio ai box | pit lane a metà giro, senza partire né finire ai box |
| testacoda o incidente | \|imbardata\| > `spin_yaw_rate_rad_s` per almeno `spin_yaw_min_duration_s`, **oppure** calo di velocità > `spin_speed_drop_kmh` in `spin_speed_drop_window_s` con freno sempre sotto `spin_max_brake` (urto, non frenata) |
| giro incompleto | giro non chiuso, oppure distanza che non copre 2 %–98 % della pista |
| campioni insufficienti | campioni < `min_sample_fraction` (95 %) di tempo giro × frequenza misurata |

I giri esclusi compaiono nel report con le loro metriche, in grigio, ma non diventano mai riferimento né entrano nel giro ideale.

## 3. Chiave, riferimento, giro ideale (`core/reference.py`, `[reference]`)
- **Chiave** = auto (`vehicle_model`) + pista + lunghezza al metro + asciutto/bagnato + mescola (ADR-0006).
- **Riferimento** = il giro valido più veloce della chiave, tra questa sessione e le precedenti (sessioni con numero minore).
- **Giro ideale**: la pista è divisa in tratti, uno per curva, tra i punti di velocità massima che separano le curve sul riferimento. Per ogni tratto prendo il giro più veloce. Un raccordo è accettato solo se le velocità dei due giri scelti, in quel punto, differiscono meno di `ideal_junction_max_dv_kmh` (3 km/h); altrimenti unisco i due tratti e scelgo il giro migliore sul tratto unito. Ripeto finché tutti i raccordi sono accettati: nel caso peggiore il giro ideale coincide con il riferimento.
- **Nessuna priorità né stima** sotto `min_valid_laps` (3) giri validi per la chiave.
- **Confidenza** (0–1) = fattore giri × fattore costanza:
  - fattore giri = min(1, giri validi / `confidence_full_laps`);
  - fattore costanza = 1 / (1 + (σ staccata / `inconsistent_brake_std_m`)²);
  - vale 0 sotto i 3 giri validi.

## 4. Curve (`core/corners.py`, `[corners]`)
Rilevate sul giro di riferimento:
1. curvatura del percorso (posizioni lisciate su `smoothing_m`); regioni con |curvatura| > `min_curvature_1_m` che girano almeno `min_heading_change_deg`;
2. minimi di velocità con prominenza ≥ `speed_min_prominence_kmh` in una finestra di `prominence_window_m`;
3. apice = minimo di velocità entro `apex_search_margin_m` dalla regione;
4. curve con apici più vicini di `merge_distance_m` (50 m) unite.

**Numerazione stabile**: la prima analisi di una pista salva la mappa nel database. Le analisi successive riprendono numero e nome della curva salvata entro `renumber_match_tolerance_m`; una curva nuova prende il primo numero libero e una salvata non sparisce mai. Rinomina con `coach-lmu corners rename <sessione> <numero> "<nome>"`.

**Interno / esterno**: il lato verso cui la traiettoria gira, calcolato solo dalla geometria. Non dipende dall'orientamento degli assi di LMU (Q4), che invece resta da verificare per il disegno della mappa.

## 5. Metriche per curva e per giro (`core/metrics.py`, `[metrics]`)
La finestra di ogni curva va dal punto di velocità massima prima della curva a quello dopo.

| Metrica | Definizione |
|---|---|
| Staccata | primo punto con freno > `brake_on_threshold` (5 %) per almeno `brake_on_min_duration_s` (100 ms), interpolato tra i punti della griglia |
| Pressione max | massimo del freno tra staccata e rilascio |
| Rilascio, distanza e durata della frenata | freno < 5 % per 100 ms; distanza e tempo dalla staccata |
| Inserimento | indietro dall'apice, dove la curvatura **nel verso della curva** scende sotto `turn_in_curvature_fraction` (30 %) del suo picco |
| Trail braking | metri di frenata dopo l'inserimento |
| Vmin e apice | minimo di velocità entro `apex_window_m` dall'apice del riferimento |
| Marcia minima | dalla staccata (o da apice − 50 m) ad apice + 50 m |
| Gas > 10 % | dall'ultimo punto, entro l'apice, con gas < 10 %: primo gas > `throttle_on_threshold` per 100 ms |
| Gas pieno | dopo il gas > 10 %, primo gas ≥ `throttle_full_threshold` (98 %) per 100 ms |
| V uscita | velocità ad apice + `exit_speed_distance_m` (100 m) |
| Tempo del tratto | tempo nella finestra della curva; Δ rispetto al riferimento e al giro ideale |
| Costanza | deviazione standard di staccata e Vmin sugli ultimi `consistency_last_n_laps` (5) giri validi |

## 6. Traiettoria
- **Asse** = linea del giro di riferimento.
- **Scostamento laterale** di ogni giro = distanza con segno dalla linea del riferimento, alla stessa lap distance, nel piano orizzontale.
- **Larghezza utile stimata** = inviluppo (max − min) degli scostamenti dei giri validi. È un limite inferiore: misura solo la parte di pista che hai usato.

## 7. Stima di margine sulla staccata (`[braking_margin]`, sempre etichettata "stima")
- **Decelerazione media** di una frenata = (v_staccata² − v_min²) / (2 × distanza staccata→apice).
- **Migliore dimostrata** = la più alta tra i tuoi giri validi in quella curva con quell'auto.
- **Distanza necessaria** per passare dalla velocità di staccata del riferimento alla sua Vmin con la decelerazione migliore.
- **Margine** = distanza reale − distanza necessaria.
- Si mostra solo se il margine ≥ `min_shift_m` e mai oltre `max_shift_m` (5 m) per volta.
- Se il riferimento è già la tua frenata più decisa, la stima non compare.

## 8. Report (`ui/report.py`, `[report]`)
File HTML autonomo: niente script né risorse esterne, quindi funziona offline.

Contenuto:
- le curve dove perdi più tempo (perdita media rispetto al riferimento);
- la tabella dei giri;
- la mappa colorata per guadagno o perdita (media dei giri validi, a blocchi di `map_bin_m`);
- velocità, delta, freno, gas e sterzo sovrapposti al riferimento, a un giro di confronto (il miglior giro valido della sessione che non è il riferimento) e, tratteggiato, al giro ideale;
- le tabelle per curva e il dettaglio di ogni giro.

È deterministico: niente data corrente, ordine e formati fissi. I consigli, il rinforzo e il piano con gli esercizi sono descritti in [COACHING.md](COACHING.md).

## Limiti noti
- Validato solo su dati sintetici: la registrazione reale (Fase 2) è rimandata.
- Una curva a cavallo del traguardo verrebbe divisa in due: la finestra della prima curva parte dal traguardo.

## Riferimento di un altro pilota (ADR-0013)
Con «Il più veloce con la tua auto» il riferimento è il giro più veloce visto per la stessa chiave, se batte il migliore del pilota. Curve, delta e perdite si calcolano su quel giro; giro ideale, stime, costanza e inviluppo solo sui giri del pilota. Controlli e soglie: sezione `[rivals]` della configurazione.

## Carburante nei giri propri (0.6.0)
Stessa regola degli altri piloti (`[rivals] max_lighter_fuel`): un giro con oltre il 10% di serbatoio in meno della mediana dei giri validi della sessione non diventa riferimento e non entra nel giro ideale. Senza dato di carburante il giro resta confrontabile. Se nessun giro è confrontabile si usano tutti.

## Confronto delle linee (`core/lines.py`)
Scostamento laterale dal riferimento a pari distanza, letto al punto di staccata, all'apice e all'uscita del riferimento; il segno è «verso l'interno» della curva.

## Progressi (`core/progress.py`)
Per chiave, dai giri validi salvati: migliore, mediana, deviazione standard (da 3 giri), carburante mediano. Per curva, mediana del tempo nella finestra della curva, prima e ultima sessione. Le finestre vengono dal giro migliore in assoluto, quindi sono le stesse per tutte le sessioni.
