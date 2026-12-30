# ADR-0032: pioggia, gomme da asciutto o Wet

**Stato:** accettata, 30/12/2026. Provata solo su dati simulati: mancano giri veri delle due mescole sullo stesso bagnato.

## Decisione
- **Confronto sui giri del pilota.** I giri validi sono divisi per acqua in traiettoria (`mAvgPathWetness`), a passi del 10%. Due mescole si confrontano solo nello stesso gruppo e con almeno 3 giri ciascuna. Tra due gruppi mai provati non si inventa niente; oltre l'ultimo vale l'ultimo, solo se lì vincevano già le Wet.
- Sotto il 10% d'acqua non si confronta. Le uscite prima del 31/12/2026 non contano, perché il nome della mescola può essere sbagliato (Q18).
- **In gara** si aggiungono i giri appena fatti. Se per 2 giri le gomme montate sono le più lente, l'app dice di cambiarle alla prossima sosta, oppure di rientrare subito quando il tempo guadagnato supera di 10 s quello di una sosta in più. Conta sempre una sosta intera, anche se quella dopo slitta: è prudente. Finché il cambio gomme non è misurato usa 20 s, una stima.
- **Nel piano** «Pioggia prevista dal giro» rallenta i giri da lì alla fine e segna la prima sosta in cui si possono montare le Wet. Il consumo a giro resta quello dell'asciutto, che è prudente.
- Il muretto non usa la previsione: calcola il carburante sul passo che si sta tenendo, così non si resta corti se la pioggia non arriva.

## Limiti
La benzina a bordo e la pioggia che cade non entrano nel confronto. Nessun consiglio per una pista bagnata a tratti.
