# Coaching: regole (Fase 4)

Il codice è in `coach_lmu/coaching/` ed è puro. Le soglie sono nella sezione `[coaching]` di `default_config.toml`, tutti i testi in `messages_it.py`.

## Confronto
Ogni consiglio confronta la **media dei tuoi ultimi giri validi** della sessione (al massimo `consistency_last_n_laps`) con il **tuo giro di riferimento** (il tuo meglio dimostrato, ANALYSIS.md §3). Non esiste un ideale calcolato da zero.

## Un consiglio per curva, una cosa alla volta
Niente consigli sotto i 3 giri validi per la chiave. Per ogni curva vale la prima regola che si applica:

| # | Condizione | Consiglio |
|---|---|---|
| 0 | perdita media < `min_loss_s` e nessuna stima | nessuno |
| 1 | σ staccata > `inconsistent_brake_std_m` (8 m) | **costanza** della staccata, mai "stacca più tardi" |
| 2 | staccata media ≥ `brake_min_diff_m` prima del riferimento | stacca N m più tardi (N ≤ 5 m) |
| 2b | staccata media ≥ `brake_min_diff_m` dopo il riferimento | stacca N m prima (N ≤ 5 m) |
| 3 | picco freno ≥ `pressure_min_diff` sotto il riferimento | frena più forte, fino al X % |
| 4 | Vmin ≥ `vmin_min_diff_kmh` sotto il riferimento | +N km/h a centro curva (N ≤ `max_vmin_step_kmh`) |
| 5 | gas > 10 % ≥ `throttle_min_diff_m` dopo il riferimento | gas N m prima (N ≤ `max_throttle_step_m`) |
| 6 | gas pieno ≥ `throttle_min_diff_m` dopo il riferimento | gas pieno N m prima |
| 7 | nessuna delle precedenti e c'è la stima di margine | stacca N m più tardi, **stima** (N ≤ 5 m) |

- Le regole 2–6 si applicano solo se in quella curva perdi almeno `min_loss_s` a giro.
- L'ordine segue il brief: prima la frenata (punto e pressione), poi la velocità minima, poi uscita e gas.
- La stima viene per ultima: prima si corregge ciò che hai già dimostrato di saper fare.

## Priorità
**priorità = perdita media nella curva (s) × fattore di costanza**, con fattore = 1 / (1 + (σ staccata / 8 m)²).

- I 3 consigli con priorità più alta sono i **consigli prioritari**.
- Il **piano per la prossima sessione** elenca le 3 curve dove perdi più tempo, ognuna con il suo esercizio. Se in una curva perdi tempo ma nessuna metrica si discosta abbastanza dal riferimento, l'esercizio invita a confrontare delta e traiettoria con il giro migliore.

## Rinforzo positivo
I consigli dati vengono salvati per sessione (tabella `advice_history`). All'analisi successiva, per ogni curva che aveva un consiglio, la stessa metrica viene rimisurata. Se è migliorata nella direzione giusta di almeno:
- `reinforcement_min_improvement_m` (3 m) per le distanze,
- `reinforcement_min_improvement_kmh` (2 km/h) per la velocità,
- `reinforcement_min_improvement_pressure` (5 punti) per il freno,

compare un messaggio "bravo / ottimo" con il numero del miglioramento.

## Messaggi durante la guida
`live_rules.py` divide il giro in:
- **zone di silenzio**, da `message_gap_before_brake_m` prima della staccata di riferimento a `message_gap_after_exit_m` dopo il gas pieno;
- **finestre** libere sui rettilinei, anche a cavallo del traguardo.

Un messaggio lungo parte solo se finisce dentro la stessa finestra: la sua durata (caratteri ÷ `voice_chars_per_s`) è convertita in metri alla velocità del momento. Il segnale acustico della staccata non è un messaggio e non segue questa regola.

### Cosa dice la voce (`live_coach.py`, Fase 5)
- **Consiglio della curva**: le `session_plan_corners` curve con priorità più alta, con la frase breve del consiglio resa parlabile (es. «Curva 4: più 3 all'apice.»). Viene detto sul rettilineo prima della curva o, se la frase non ci sta, su quello prima ancora (la curva è sempre nominata). La stessa curva al massimo ogni `voice_repeat_laps` giri.
- **Da dove vengono i consigli**: dal coaching della sessione in corso appena ci sono 3 giri validi (contando le sessioni precedenti), altrimenti dai consigli salvati nella sessione precedente.
- **Promemoria** (`voice_cues`): nei giri in cui il consiglio completo, già sentito, non viene ripetuto, poche parole prima della staccata («più tardi»). Mai in frenata né nella curva precedente, e finisce prima del beep (`cue_max_ahead_s`, `cue_gap_s`).
- **Tema** (`focus`): limita i consigli live a frenata, velocità in curva, uscita o costanza; se non ce ne sono usa quelli automatici e lo dice.
- **Rinforzo**: se in una curva raggiungi l'obiettivo del consiglio (es. Vmin ≥ obiettivo − 1 km/h, staccata entro 1 m dal punto proposto), alla finestra successiva: «Curva 4: bravo, così.».
- **Solo audio (VR)**: l'esito del flash viene detto a voce alla finestra successiva («Curva 3, staccata 7 metri prima, velocità meno 4.»).
- Al massimo 3 messaggi in attesa: quelli vecchi vengono scartati, mai accodati all'infinito.

### Flash dopo la curva
Verde se la staccata non è più di `flash_green_brake_m` prima del riferimento e la Vmin non è più di `flash_green_vmin_kmh` sotto; giallo entro `flash_yellow_*`; rosso oltre. Staccare più tardi o portare più velocità non è un errore: resta verde. Dura `flash_duration_s` (1,5 s).

## Seguire un pilota più veloce (ADR-0013)
Il testo dice il passo da fare e la distanza dall'altro: «Stacca 5 m più tardi: il più veloce stacca 12 m dopo di te.» Beep, conto alla rovescia e velocità obiettivo usano il passo, non il valore dell'altro. Il passo successivo arriva quando la mediana degli ultimi 3 giri riusciti in quella curva si è spostata.

## Causa del tempo perso (ADR-0021)
Quando la causa è chiara, il consiglio riguarda solo la fase dove nasce la perdita (`core/causes.py`, soglie in `[causes]`): niente «stacca più tardi» se perdi con il gas. Se nasce nella curva prima, da errori isolati o a gas pieno, non c'è una correzione per quella curva. La costanza della staccata viene comunque prima.
