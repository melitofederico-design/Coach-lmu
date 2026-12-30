# ADR-0028: giri cancellati, posizione incerta, mescola

**Stato:** accettata, 30/12/2026. Nasce dall'esame di 20 registrazioni vere.

## Decisioni
1. **Giro cancellato** = il gioco non dà il tempo (`mLastLapTime` ≤ 0) e l'ultimo `mCountLapFlag` prima della linea non è 2. Il valore 1 a metà giro non basta: è il gioco che sta giudicando l'uscita. Per la radio significa comunque «è andato largo». I giri di uscita dai box non hanno tempo per natura e tengono il loro motivo.
2. **Posizione live:** due righe di scoring di fila lontane almeno `position_doubt_m` dalla stima fanno valere quella del gioco, anche all'indietro. Una riga sola può essere vecchia. Finché l'auto è lontana dalla linea di riferimento, o in disaccordo con il gioco, niente beep, delta e conto alla rovescia: meglio nessun segnale che uno sbagliato.
3. **Mescola:** evento `Compound` (record 9) quando il nome cambia. Non apre una sessione nuova, altrimenti un cambio gomme in gara spezzerebbe i giri. Un giro appartiene alle gomme con cui finisce.

## Misure sulle registrazioni
| | Prima | Dopo |
|---|---|---|
| Beep oltre 5 m | 4 su 478 (massimo 84 m) | 0 su 436 |
| Giri cancellati contati come validi | 6 su 69 | 0 su 63 |

I beep misurati sono meno perché i giri cancellati non fanno più parte del confronto.

## Conseguenze
Le versioni fino alla 0.20.0 non leggono oltre il primo record 9 di una registrazione nuova. I giri già in archivio non vengono corretti da soli.
