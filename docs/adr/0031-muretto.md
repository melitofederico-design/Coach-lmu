# ADR-0031: il muretto in tempo reale

**Stato:** accettata, 30/12/2026. Provata solo su gare simulate.

## Contesto
Il piano di «Strategia» è fatto prima della gara. In gara consumo, passo, meteo e safety car lo cambiano. Il pilota ha chiesto un modello di IA che agisca sulla strategia.

## Decisione
- **Sono conti, non IA:** quanti giri restano e quando fermarsi si calcola in modo esatto e sempre uguale. Un'IA potrà spiegare questi numeri, non sostituirli.
- **Solo consigli:** l'app legge soltanto. Benzina e gomme le imposta il pilota.
- A ogni passaggio sul traguardo, all'uscita dai box e quando entra o esce la safety car, `core/pitwall.py` cerca il minor numero di soste per arrivare in fondo. Dal piano salvato prende solo tempi di sosta, margine, cambio gomme, piloti e risparmio possibile; consumo, serbatoio e passo sono quelli della gara.
- **Consumo:** media degli ultimi 10 giri puliti (verde, fuori dai box). Quando inizia o finisce il lico la media riparte da zero, così il risparmio non sembra il consumo normale.
- **Lico:** il risparmio minimo che toglie una sosta, solo se fa guadagnare almeno 15 s e non supera quello che il pilota riesce a fare. Il costo è proporzionale a quello misurato o scritto in «Strategia».
- **Poche parole:** un cambio si annuncia solo se resta uguale per 3 giri, e mai per spostare la sosta un giro dopo senza un margine di 0,3 giri. Le frasi valgono per un giro, poi scadono.
- **Safety car** (`mGamePhase` = 6, da un lettore open source): dice se sei nella finestra in cui fermarsi non aggiunge soste. Non sa se la corsia è aperta, quindi lo ricorda.
- **Pioggia:** entra attraverso passo e consumo misurati. Nessun consiglio sulle gomme da montare.
- Soste fatte: `mNumPitstops` all'avvio, poi il carico che risale ai box.
- Ogni calcolo resta in `muretto.log`, sul PC, per poterlo controllare dopo la gara.

## Prova
Gare intere simulate giro per giro (2,2, 4, 6 e 8 ore) con consumi irregolari, più alti del piano, pioggia e un pilota che ignora il lico: si arriva sempre in fondo senza restare a secco. Con 2,44% a giro, seguire il lico fa fare una sosta in meno e almeno gli stessi giri.
