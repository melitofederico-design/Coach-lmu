# ADR-0027: stile «Muretto di notte»

**Stato:** accettata (30 dicembre 2026), scelta dal pilota tra due direzioni mostrate come immagini. Applicata a tutte le pagine, all'HUD e al report HTML nella 0.20.0.

## Decisione
- **Una cosa principale per pagina.** In pista: la mappa con le 3 curve dove si perde di più. Ingegnere: l'argomento attivo. Analisi: la curva scelta.
- **La perdita si disegna sulla strada:** più la traccia è larga, più tempo si perde. La mappa può ruotare di un quarto di giro per usare lo spazio, ma non viene mai specchiata.
- **Colori con un solo significato:** verde guadagno, rosso perdita, giallo avviso, arancione azione, azzurro riferimento. Nei grafici dei pedali verde e rosso sono gas e freno, e il grafico lo scrive. Il colore è sempre accompagnato da segno o testo.
- **Carattere:** Bahnschrift, già presente in Windows; Segoe UI di riserva. Nessun font viene distribuito con l'app.
- **Tutto in `theme.py`:** colori, caratteri e icone disegnate da noi.
- **Pagine vuote:** dicono cosa comparirà e cosa fare.

- **HUD:** riquadri quasi pieni, così si legge anche contro un cielo bianco; nessuna animazione. Il conto alla rovescia si accende in sequenza e «FRENA» è arancione, il colore di ciò che c'è da fare.
- **Strategia:** la gara da sinistra a destra. I colori dei piloti servono solo a seguirli: il nome è sempre scritto.

## Conseguenze
Cambia solo l'aspetto: analisi, consigli e numeri vengono dallo stesso codice. `tests/test_look.py` controlla testi tagliati a 1280 × 680, riquadri sovrapposti, contrasto di almeno 4,5:1 e mappa non specchiata.
