# ADR-0016 — Modalità gara e traffico

Stato: accettata (0.7.0)

## Fonti
Tutte le righe di `vehScoringInfo` a ogni aggiornamento dello scoring (5 Hz), più `mFuel`, `mFuelCapacity`, `mVirtualEnergy` della propria auto. Nessun nome o Steam ID viene letto. I dati servono solo in diretta: non si registrano.
- `mMaxLaps` oltre 999 999 = gara a tempo; `mSession` da 10 a 13 = gara. Stessa lettura di TinyPedal.
- Classi viste nei lettori open source: `Hyper`, `LMP2`, `LMP2_ELMS`, `GT3`. Una classe sconosciuta si annuncia col nome del gioco.
- Assi locali: +x a sinistra dell'auto, +z dietro.

## Decisione
- **Consumo:** media degli ultimi 5 giri senza box né rifornimento, in regime di bandiera verde; nessuna stima prima di 2 giri.
- **Giri all'arrivo (a tempo):** il primo assoluto chiude il giro in cui scade il tempo, poi ognuno finisce il proprio. Con anche un limite di giri vale il minore dei due.
- **Classe più veloce:** ricavata dai migliori giri in sessione (mediana per classe, almeno il 2% più veloce), non da un elenco fisso.
- **Affiancamento:** posizioni dello stesso aggiornamento, quindi coerenti tra loro, ma con fino a 0,2 s di ritardo più quello di rete. Per questo è sperimentale e spento.
- **Voce:** le frasi sul carburante aspettano un rettilineo. Le due parole sull'affiancamento si dicono subito, anche in curva: dopo non servono. Non interrompono una frase in corso.

## Da verificare in pista
`mEndET` nelle gare online, distacchi con auto doppiate, posizione delle auto remote (Q13).
