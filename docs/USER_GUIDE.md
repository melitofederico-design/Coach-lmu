# Coach LMU — guida per il pilota

Coach LMU ti allena usando **la tua** guida in Le Mans Ultimate. Impara dai tuoi giri migliori e ti dice, curva per curva, dove staccare, che velocità tenere a centro curva, quando tornare sul gas e dove perdi tempo. Lo fa in due modi:
- **mentre guidi**, con un piccolo HUD sopra il gioco, un segnale acustico al punto di staccata e, se vuoi, consigli a voce;
- **a fine sessione**, con l'analisi curva per curva dentro l'app e un piano di esercizi per la sessione successiva.

Il riferimento è un giro **vero**, fatto con la tua auto, su quella pista e in quelle condizioni: quello del pilota più veloce che hai incontrato in pista oppure il tuo migliore. Scegli tu (vedi «Chi vuoi seguire»). Il «giro ideale» è ricomposto dai tuoi tratti migliori. Coach LMU non calcola una traiettoria perfetta teorica. Quando propone qualcosa che non hai ancora fatto (per esempio staccare un po' più tardi), lo scrive sempre come **stima** e non chiede mai più di 5 m per volta.

## Cosa fa e cosa non fa
- Legge **soltanto** la memoria condivisa che LMU pubblica da sé (`LMU_Data`). Non installa DLL, non legge la memoria del gioco, non invia comandi al gioco e non modifica i suoi file.
- Tutti i dati restano sul tuo PC, in `%APPDATA%\CoachLMU`. I tuoi dati non vengono mai inviati in rete. Internet serve solo per gli aggiornamenti.
- Non dà consigli di setup.

## Prima di iniziare
1. In LMU tieni attiva l'opzione **Enable Plugins** (Impostazioni → Gameplay).
2. Imposta la modalità video **finestra senza bordi**: in schermo intero esclusivo l'HUD non si vede (il segnale acustico invece funziona sempre).
3. Installa Coach LMU (vedi sotto).

## Installazione
1. Apri le [versioni pubblicate](https://github.com/melitofederico-design/Coach-lmu/releases/latest) e scarica `CoachLMU-Setup-<versione>.exe`.
2. Fai doppio clic sul file. Non servono i permessi di amministratore: Coach LMU si installa solo per il tuo utente.
3. Windows può mostrare «PC protetto da Windows», perché l'installer non è firmato: *Ulteriori informazioni → Esegui comunque*.
4. Alla fine trovi **Coach LMU** nel menu Start (e sul desktop, se l'hai scelto).

Per disinstallare: Impostazioni di Windows → App → Coach LMU → Disinstalla. Le tue sessioni in `%APPDATA%\CoachLMU` restano: se vuoi cancellarle, elimina quella cartella.

Senza installare: su GitHub, nella scheda *Actions*, l'artifact **CoachLMU-portable** contiene la stessa app in una cartella da estrarre dove vuoi. Chi sviluppa può usare la versione Python ([`SETUP.md`](SETUP.md)).

### Aggiornare
Quando esce una nuova versione, in basso a sinistra compare **«Aggiorna alla …»**. Un clic la scarica e la installa; l'app si chiude e si riapre da sola. Sessioni e impostazioni restano. Il pulsante è spento mentre il coach è acceso. In **Impostazioni → Aggiornamenti** puoi cercarla a mano, leggere le novità e spegnere il controllo all'avvio.

## L'app
Apri **Coach LMU** dal menu Start. A sinistra ci sono quattro pagine; in basso vedi se il coach è acceso.
- **In pista**: da qui fai quasi tutto. A sinistra avvii il coach e scegli chi seguire, su cosa lavorare e cosa sentire. Al centro vedi la pista, le 3 curve dove perdi di più e i giri dell'ultima uscita; **«Perché?»** apre la curva in «Analisi». A destra scegli i riquadri dell'HUD. Mentre guidi, al centro trovi delta, posizione in pista, la curva su cui lavori, gomme, autonomia e ultimi giri: comodo su un secondo monitor.
- **Analisi**: dove guadagni e dove perdi, curva per curva (vedi sotto).
- **Progressi**: come cambiano i tuoi tempi da una sessione all'altra, con la stessa auto, pista, gomme e condizioni.
- **Sessioni**: tutte le sessioni salvate con i loro giri e settori. Doppio clic per aprire l'analisi.
- **Impostazioni**: le regolazioni che tocchi di rado: scelta della voce, traffico, anticipo del beep e curve in cui suona, opacità e dimensione dell'HUD, aggiornamenti.

**Verifica il collegamento** (in «In pista», in basso a sinistra): con il gioco in pista controlla per 15 secondi che i dati arrivino e salva un report da mandare se qualcosa non va.

## Una sessione tipica
1. Avvia LMU ed entra in pista (prova libera va benissimo).
2. In «In pista» scegli **su cosa lavori**: Automatico, Frenata, Velocità in curva, Uscita e gas, Costanza. Puoi sceglierne più di uno. La voce darà solo consigli su quei temi; se non ce ne sono, usa quelli automatici e te lo dice. Vale anche con il coach acceso, dal giro dopo.
3. Lascia aperto Coach LMU, anche ridotto a icona, e guida: **il coach parte da solo quando esci dai box**. Se preferisci, premi tu **«Avvia il coach»**.
4. Guida. L'uscita dai box e i 4 giri dopo sono riscaldamento e non contano: il primo giro valido dopo diventa il riferimento. Se hai già guidato con quella auto su quella pista, delta e beep ci sono da subito.
5. Torna ai box: dopo circa 20 secondi da fermo il coach salva la sessione da solo e apre la pagina **Ingegnere** con il consiglio. Alla prossima uscita riparte. In gara una sosta non lo ferma: si ferma quando lasci la macchina. Puoi sempre chiudere prima con **«Termina sessione e analizza»**, che apre l'analisi. Se chiudi la finestra mentre il coach è acceso, la sessione viene salvata lo stesso.

**A che punto sei.** Nel riquadro del delta e nell'app leggi una riga come «Riscaldamento: giro 2 di 4» o «Giri validi: 3 di 5»: a 5 l'ingegnere ha abbastanza giri. Se l'ultimo giro non conta, la riga dice perché.

**Avvio automatico.** Si spegne in «In pista» con **«Parte da solo in pista»**. Se termini tu la sessione mentre sei in pista, il coach non riparte finché non torni ai box.

**Registrazioni non salvate.** Se all'avvio l'app trova una registrazione con giri che non è tra le tue sessioni, ti chiede se aggiungerla. I file non vengono mai cancellati.

## Se in «Progressi» manca un'uscita
- **La sessione che stai guidando** entra quando la termini, da solo ai box o con il pulsante.
- **Un'uscita vecchia:** all'avvio, in «In pista», l'app elenca quelle che mancano. Premi **Aggiungi**.
- **Solo i giri validi contano**, e ogni combinazione di auto, pista, condizioni e gomme ha il suo elenco.

## Strategia per le endurance
La pagina **Strategia** prepara la gara: giri, soste, turni dei piloti e se conviene il **lico** (lift and coast: alzare il gas prima della staccata per consumare meno).
1. Scegli auto e pista. Tempo sul giro, benzina ed energia virtuale vengono dai tuoi giri validi; se non ce ne sono, vedi valori d'esempio da correggere.
2. Scrivi durata, piloti e, se serve, le ore in cui sono liberi: «Anna 0-3, 5-6».
3. **Fai una sosta completa** in prova libera con il coach acceso: entra ai box dalla pista, rifornisci e riparti, senza tornare in garage. L'app misura i due tempi di sosta e li mette nel piano. Prima sono solo esempi. Se li scrivi a mano, restano i tuoi.
   - «Tempo perso per passare dai box»: rallentare, corsia e ripartenza, senza il rifornimento.
   - «Rifornimento da vuoto a pieno»: il piano ne conta solo la parte che serve a ogni sosta.
   - «Secondi in più se cambi le gomme» e «Gomme nuove ogni quante soste»: con 2 fai una sosta di sola benzina e una con benzina e gomme. Per misurarli fai una sosta di ognuno dei due tipi.
4. Con **«Salva immagine o PDF»** o **«Copia come immagine»** mandi alla squadra il piano con turni, soste e dati di ogni pilota. «Copia come testo» serve se la chat non accetta immagini.

**Quando conviene il lico.** Quando ti toglie una sosta e il tempo perso è meno di quello risparmiato ai box. Se il numero di soste resta uguale, no: spingi. La pagina ti dice quanto devi consumare a giro, in quanti giri farlo e sotto quale costo conviene.

**Misura il tuo lico.** Nella stessa uscita, dopo il riscaldamento, fai 4 giri normali e poi 4 giri alzando il gas circa 50 m prima delle staccate più lunghe. L'app li riconosce, misura risparmio e tempo perso e ti dice in quali curve costa meno. L'ingegnere non li considera errori.

**Finestra della sosta.** Sono i giri in cui puoi fermarti senza aggiungere una sosta: con la safety car, fermati se ci sei dentro.

**Cosa non calcola:** degrado delle gomme, peso della benzina, traffico e distacco dal leader. In gara il piano non si aggiorna ancora da solo.

## Chi vuoi seguire
Nella pagina «In pista»:
- **Il più veloce con la tua auto:** mentre il coach è acceso, l'app impara anche dai giri delle altre auto **del tuo stesso modello**, online comprese. Il più veloce, a parità di pista, condizioni e mescola, diventa il riferimento per delta, mappa, grafici e consigli. Viene ricordato per le sessioni successive. Se nessuno è più veloce di te, il riferimento sei tu.
- **Me stesso:** conta solo il tuo giro migliore.

Serve prima un tuo giro valido. Il **beep non salta alla staccata dell'altro**: parte da dove freni tu e si sposta di 5 m al massimo verso la sua. Il passo dopo arriva quando quello precedente ti riesce, cioè quando la curva non diventa più lenta. Anche la velocità obiettivo sale a piccoli passi. Assetto e carburante dell'altro possono essere diversi: se la macchina non ci sta, fermati prima.

**Carburante.** Chi gira da scarico, per esempio in qualifica, è più veloce anche solo per il peso. L'app non segue un giro fatto con oltre il 10% di serbatoio in meno di te, e te lo dice. LMU pubblica il carburante degli altri in qualifica e in gara, ma **non in prova libera**: lì vedi «carburante non noto» e il confronto va preso con prudenza.

L'app non legge né salva i nomi dei piloti. I giri con dati imprecisi vengono scartati.

## L'HUD durante la guida
Ogni elemento è una piccola finestra a sé, che accendi, spegni e sposti dove vuoi. All'inizio sono accesi i primi tre.

| Elemento | Cosa ti dice |
|---|---|
| **Delta** | Quanto sei avanti (verde, −) o indietro (rosso, +) rispetto al riferimento, in questo punto del giro. |
| **Prossima curva** | Nome, metri che mancano alla staccata del riferimento, velocità minima obiettivo e marcia. |
| **Conto alla rovescia ed esito** | «3 · 2 · 1 · FRENA» prima di ogni staccata: FRENA si accende insieme al beep. Dopo la curva, per 1,5 s, l'esito: «Staccata 7 m prima · Vmin −4 km/h» in verde, giallo o rosso. Staccare più tardi o portare più velocità non conta come errore. |
| **Minimappa** | Dove sei e i tratti in cui stai guadagnando (verde) o perdendo (rosso). |
| **Pedali** | Il tuo gas e il tuo freno; la tacca azzurra è il riferimento nello stesso punto. |
| **Tracce gas e freno** | Gli ultimi secondi dei tuoi pedali sopra quelli del riferimento. |
| **Gomme** | Temperatura della carcassa e battistrada rimasto. Verde: entro 10 °C dall'ottimale pubblicato da LMU per quella mescola; azzurro: più fredda; rosso: più calda. Senza colore: LMU non pubblica un ottimale credibile. |
| **Benzina ed energia** | Quanti giri ti restano, contando quella che finisce prima, e il consumo medio a giro. |
| **Storico giri** | Gli ultimi 5 giri, con il distacco dal migliore di questa uscita. |
| **Delta per settore** | Quanto guadagni o perdi in ogni settore rispetto al riferimento. I settori sbiaditi sono quelli del giro prima. |
| **Marcia e velocità** | Marcia inserita e velocità. |

**Profili.** «Allenamento» e «Gara» ricordano ognuno i propri riquadri, le posizioni e l'opacità. Li cambi in **«In pista»**, a destra, anche con il coach acceso. Lo schermo in miniatura mostra dove sono i riquadri. Ogni riquadro acceso ha la sua opacità; «Opacità di tutti» le rimette uguali.

L'HUD ignora i clic, così non disturba il gioco. Per spostare i riquadri: **In pista → «Sposta i riquadri»** (anche senza il gioco), trascinali e premi «Fatto». «Rimetti al loro posto» torna alla disposizione iniziale.

## I segnali acustici
Un beep suona **prima** del tuo punto di staccata di riferimento, in anticipo del tuo tempo di reazione (0,2 s di default, convertiti in metri alla velocità del momento). Così, se freni quando lo senti, inizi a frenare proprio nel punto di riferimento.

In **«In pista»** puoi accendere anche il **beep del gas**: è più acuto e breve, e tace se stai già accelerando. Se il riferimento è un altro pilota, suona al massimo 5 m prima di dove riprendi il gas tu di solito.

Scegli anche **in quali curve** suonano: tutte, le 5 dove perdi di più, o quelle che indichi tu. Dove il beep è spento, «3 · 2 · 1 · FRENA» sull'HUD resta.

## I volumi
In **«In pista»** regoli separatamente il **volume del beep** e il **volume della voce**, da 0 (muto) a 100%: quando lasci il cursore senti come suona. I cursori funzionano anche mentre il coach è acceso e non toccano il volume del gioco. Se al 100% sono ancora coperti dal gioco, abbassa il volume di LMU.

## I consigli a voce
- Arrivano **solo sui rettilinei**, mai in frenata o in curva, e solo se la frase finisce prima della frenata successiva.
- Riguardano le curve dove perdi più tempo, una cosa alla volta e sempre con un numero, per esempio «Curva 4: più 3 all'apice» o «Curva 2: stacca 5 metri dopo».
- La stessa curva viene ripetuta al massimo ogni 3 giri.
- Dopo che hai sentito il consiglio completo di una curva, nei giri seguenti può arrivare un **promemoria di poche parole** poco prima della staccata, per esempio «più tardi». Finisce sempre prima del beep.
- Dopo la curva, se l'obiettivo non è raggiunto, senti **quanto manca**, solo sulla cosa su cui stai lavorando: «Curva 11: gas ancora 5 metri tardi». Al massimo ogni 2 giri per la stessa curva. Dopo un errore grosso, fuori pista o nei primi 4 giri dopo i box il coach tace: lì l'errore non è un'abitudine da correggere.
- Quando una cosa che ti ha chiesto comincia a riuscirti, senti «Curva 4: bravo, così». Non lo ripete a ogni giro.
- Partono quando ci sono almeno 3 giri validi per quella auto e pista (anche di sessioni precedenti).

In **«In pista»**, sotto «Cosa vuoi sentire», accendi o spegni:
- **Voce del coach:** tutto quello che dice, compresi traffico e muretto.
- **Consigli in rettilineo:** le frasi intere.
- **Parole prima della curva:** «più tardi», «gas prima».
- **Esito dopo la curva:** quanto manca all'obiettivo. Spento, senti solo «bravo».

Con **Curve insieme** scegli su quante curve lavorare: 1, 3 o 5. Con 1 impari una cosa per volta.

Se l'app dice «voce non disponibile», aggiungi la voce italiana in Windows (Impostazioni → Ora e lingua → Voce).

### Scegliere la voce
La voce di serie è **Paola**, una voce naturale inclusa in Coach LMU: funziona senza internet e senza installare altro. In **Impostazioni → Voce** puoi scegliere anche le voci di Windows (Elsa, Cosimo), più sintetiche, e premere **«Prova la voce»** per sentirle. Se Paola non dovesse partire, Coach LMU passa da solo alla voce di Windows.

## In gara
Accendi il riquadro **«Gara: carburante e distacchi»** in *In pista*, a destra.
- **Carburante ed energia:** per quanti giri bastano e quanto avanza (verde), basta appena (giallo) o manca (rosso) all'arrivo. La stima parte dopo 2 giri completi senza box e usa la media degli ultimi 5.
- **Giri rimasti:** nelle gare a tempo sono una stima, perché dipendono dal passo del primo assoluto. Bandiere gialle e soste la cambiano.
- **Davanti e dietro:** distacco da chi è vicino in classifica nella tua classe e quanto è più veloce o lento al giro, sugli ultimi 3 giri.
- **Voce:** ti avvisa a 3 giri e a 1 giro di autonomia, solo se non arrivi alla fine e solo in rettilineo.

### Muretto
In gara l'app rifà il piano a ogni giro, con il consumo e il passo che stai tenendo davvero. Funziona da solo: prima della gara controlla in **Strategia** i tempi di sosta, il cambio gomme e i piloti, perché quelli li prende da lì.

- **Quando fermarti:** «Box tra 2 giri. Benzina e gomme.» e di nuovo nel giro della sosta.
- **Se il piano cambia:** «Consumi più del previsto. Sosta al giro 40, non 41.» Lo dice solo se resta vero per 3 giri.
- **Lico:** «Fai lico. Obiettivo 2,36 per cento a giro. Togli una sosta.» e poi «Basta lico. Puoi spingere.»
- **Safety car:** ti dice se sei nella finestra in cui fermarti non aggiunge soste. Se la corsia box è aperta devi controllarlo tu.

Il riquadro **Muretto** nell'HUD mostra il giro della sosta, cosa fare e il consumo da tenere. Nei primi giri usa i consumi del piano. I dettagli sono nella finestra dell'app. Accendilo e spostalo in *In pista*, come gli altri riquadri; l'opacità è in *Impostazioni*. Gli avvisi a voce si spengono in *Impostazioni → Voce → Muretto in gara*.

Benzina e gomme le imposti sempre tu nel gioco.

### Quando guida un compagno
Il muretto continua sul **tuo** PC, e ai compagni non serve l'app. Tu ascolti e riferisci in chat vocale.

1. **Prima della gara**, in *Strategia → Modifica i dati della gara*, scrivi per ogni pilota benzina, energia e tempo sul giro medi, come li leggi in LMU. Mettili nell'ordine in cui guideranno.
2. **In gara**, quando scendi, resta nella sessione e lascia aperto Coach LMU. In cima a *Strategia* compare **«Muretto squadra»** con il giro della sosta, cosa caricare e il carico a bordo.
3. **Controlla il carico:** se c'è scritto «stima», ogni tanto confrontalo con LMU. Se è diverso scrivi il valore giusto e premi «Correggi».
4. Se guida qualcuno che non è quello del piano, sceglilo in «Al volante».

### Pioggia: gomme da asciutto o Wet
1. **Prima della gara, in prova libera:** con benzina simile e pioggia costante fai 4 giri di riscaldamento e almeno 3 validi con le Medium, poi lo stesso con le Wet. Ripeti con più pioggia. In **Strategia**, sotto «Gomme da asciutto o Wet», leggi quali sono più veloci e con quanta acqua.
2. **Nel piano:** in «Modifica i dati della gara» scrivi da quale giro prevedi la pioggia. L'app ti dice a quale sosta montare le Wet, o quanto devono farti guadagnare perché convenga fermarsi apposta.
3. **In gara:** «Alla prossima sosta monta le Wet» oppure «Rientra adesso e monta le Wet». Lo stesso, al contrario, quando la pista si asciuga.

Senza giri per confrontarle il muretto non dice niente sulle gomme. Se non riesci a tenere l'auto in pista, monta le Wet senza aspettarlo.

### Traffico
In *Impostazioni → Traffico*:
- **Classi più veloci in arrivo:** per esempio «Hypercar dietro, 3 secondi». Mai mentre freni.
- **Anche auto affiancate (sperimentale):** «auto a destra», «auto a sinistra», «libero». La precisione delle posizioni online non è ancora misurata: **non usarla al posto degli specchietti.**

## L'ingegnere
Dopo ogni sessione apri **Ingegnere**: in cima trovi il giudizio in due frasi, sotto al massimo 3 cose su cui lavorare, da quella che costa di più. Ognuna ha cinque righe: cosa succede, quanto conta, cosa fare, cosa sentirai e come lo verifichiamo. «Mostra i dati» apre il tempo perso giro per giro.

**Una prova alla volta**
1. Premi **«Provo questa»** su quella attiva, prima di guidare.
2. In **«Prossima uscita»** trovi quanti giri fare, con quanta benzina e cosa non toccare.
3. Guida almeno 5 giri validi con il coach acceso, poi riapri **Ingegnere**.
4. Ti dice se la previsione era giusta. Se il cambiamento non si vede ancora nei giri, la prova resta aperta.

Nel **«Diario»** resta ogni prova con previsione, risultato e decisione. «Interrompi la prova» la chiude senza giudizio.

**La radio in pista**
Mentre c'è una prova aperta, l'ingegnere ti parla in cuffia: «Curva 11, gas un po' prima», «Bene Curva 11. Ancora così», «Tre giri buoni. Ne servono altri due». Parla solo in rettilineo e solo se serve: se tace, va bene così. Il promemoria può arrivare qualche curva prima, se subito prima non c'è un rettilineo abbastanza lungo. Durante la prova gli altri consigli di guida a voce tacciono. Se in Impostazioni la voce è spenta, è spenta anche la radio.

**Quando non ti fa cambiare niente:** meno di 5 giri validi con pista simile, comandi uguali al tuo giro migliore, tempo perso a gas pieno. In questi casi ti dice il motivo.

**Assetto:** l'ingegnere lo tocca solo quando non c'è più nulla da correggere nella guida e l'auto è peggiorata in quasi tutte le curve. Propone solo regolazioni con una fonte che ne conferma l'effetto.

## Assetto
L'app legge gli assetti che hai salvato in LMU. **Non li modifica mai**: le modifiche le fai tu nel gioco.

1. In **Assetto** controlla il file indicato come usato nell'ultima sessione. LMU non dice quale è caricato: se non è quello, scegli quello giusto.
2. **Cosa vedo nei tuoi giri** elenca i problemi misurati, con le curve. Se un problema è peggiorato premi «Lavora su questo»; se è uguale a prima, premi «Lo sento anch'io» solo se lo senti davvero. Oppure scegli in **Cosa senti tu?** prima il tema (come curva, frenata, trazione, cordoli e fondo, gomme e gara), poi il problema.
3. L'app confronta quello che senti con i tuoi giri:
   - lo vede **in quasi tutte le curve**: propone una modifica;
   - **solo in una o due curve**, o non lo vede: ti consiglia di non toccare l'assetto;
   - **non misurabile** (pochi giri, cordoli, cambi di direzione): si fida di te e te lo dice.
   - Per frenata, trazione e gomme ti mostra cosa hanno registrato i sensori: interventi di ABS e controllo di trazione, usura, temperature, altezza minima. LMU non dice quali valori sono giusti: servono a confrontare prima e dopo.

   Per ogni modifica leggi perché aiuta, **cosa può peggiorare** e da dove viene il consiglio. Sotto trovi le alternative, nell'ordine in cui provarle: una alla volta, altrimenti non sai quale ha funzionato.
4. Fai la modifica nel gioco e **salva l'assetto**: se non lo salvi, l'app non la vede.
5. Ferma e riavvia il coach, poi guida almeno 3 giri validi con benzina simile a prima. In **Ha funzionato?** trovi il tempo e se il problema è diminuito.

**Assetto del tuo giro migliore.** A fine sessione l'app copia i valori del tuo assetto e li tiene anche se poi modifichi o cancelli il file. Per ogni auto, pista, condizioni e gomme mostra quelli del giro migliore e cosa è cambiato da allora. Il confronto usa il giro tipico delle due sessioni, non solo il record: un giro isolato può venire da scia o poca benzina.
- Una sessione vale per un solo assetto, quello salvato alla fine: se lo cambi, ferma e riavvia il coach.
- Se quella sessione è stata registrata senza assetto, scegli tu il file. «Salvato dopo quel giro» avvisa che i valori possono essere diversi da quelli di allora.
- **Scarica questo assetto (.svm)** salva una copia identica del file, dove vuoi tu. L'app non scrive nella cartella del gioco: premi «Apri la cartella degli assetti di LMU», copia lì il file e caricalo dal garage.
- Se il pulsante è spento, l'app ha i valori ma non il file, perché l'hai modificato prima che ne conservasse una copia: riporta i valori a mano.

**Temperatura delle gomme.** La tabella mostra la carcassa, cioè l'interno della gomma, a ogni giro dello stint più lungo dell'ultima sessione. Il colore la confronta con la temperatura ottimale che LMU pubblica per quelle gomme, per esempio 92 °C per le Medium e 50 °C per le Wet sulla Mustang GT3: verde entro 10 °C, blu più fredda, rossa più calda. I 10 °C sono un margine scelto dall'app, e LMU non dice se il valore vale per la carcassa o per la superficie. Con almeno 3 giri entro lo 0,5% dal tuo migliore trovi anche le temperature che avevi quando andavi più forte, gomma per gomma: valgono per la tua auto. Vale anche sul bagnato.

**Equilibrio delle temperature.** L'app confronta davanti e dietro, e se la differenza supera gli 8 °C ti propone cosa cambiare con «Lavora su questo». Tra sinistra e destra una differenza è normale: dipende dalle curve della pista. Da 9 giri di stint in su stima dove si fermerà la gomma più calda. Dopo ogni modifica, in «Ha funzionato?» leggi di quanti gradi sono cambiate le gomme: guida due stint simili, di almeno 5 giri, partendo dal garage.

**Condizioni della pista.** L'app legge da LMU grip, temperatura dell'asfalto, pioggia e acqua in pista, e confronta solo giri con condizioni simili: stesso livello di grip, asfalto entro 5 °C, acqua e pioggia entro 5 punti. Se la pista è cambiata troppo non dà un giudizio: riprova la modifica con condizioni simili. Le sessioni registrate prima della 0.12.0 non hanno il grip: il confronto c'è lo stesso, ma con un avviso.

Come misura: impara quanto sterzo serve alla tua auto quando curvi piano, poi guarda quanto ne usi in più al limite. Un po' di sterzo in più è normale per ogni auto, e può dipendere anche da come guidi: da solo non dice che l'assetto è sbagliato. Per questo lo confronta con la sessione del tuo giro migliore, sulle stesse curve. Sotto i 15 punti di differenza è rumore.

La direzione dei consigli viene da guide o da regole generali, non da un calcolo sulla tua auto. Anche pista gommata, gomme usate e confidenza con la pista incidono sui tempi: più giri fai, più il confronto è affidabile.

## Guida in VR: modalità solo audio
In VR l'HUD non si vede: nella pagina «In pista» accendi **«Solo audio, per la VR»**. Senti il beep di staccata, i consigli e, sul rettilineo dopo ogni curva, l'esito a voce («Curva 3, staccata 7 metri prima, velocità meno 4»).

## L'analisi
- A sinistra le **curve in ordine di tempo perso** (la media dei tuoi giri validi rispetto al riferimento). Clicca una curva, nell'elenco o sulla mappa.
- La **mappa** è verde dove il giro confrontato guadagna, rossa dove perde.
- A destra i **numeri della curva**, il consiglio e l'esercizio. «Rinomina» le dà un nome che vale per tutte le sessioni su quella pista.
- Sotto, **velocità, gas e freno, sterzo e delta** sovrapposti al riferimento (azzurro). Passa il mouse: il punto si sposta anche sulla mappa. «Tutto il giro» mostra il giro intero.
- **Confronta con**: un altro tuo giro, la media dei giri validi o il giro ideale (che ha solo velocità e tempo).

### Perché perdi tempo
Sotto i valori della curva trovi dove nasce la perdita, per esempio «Perdi 0,16 s in ingresso: freni 5 m prima del riferimento». Il consiglio riguarda quella fase.

- **«Nasce in ingresso»:** perdi in uscita, ma perché sei arrivato troppo forte e hai riaperto il gas tardi.
- **«Arrivi già più piano»:** la perdita nasce all'uscita della curva precedente. Lavora su quella.
- **«Già a gas pieno»:** può essere scia, benzina o assetto, non la guida.
- **«Un giro con un errore non è contato»:** la media accanto al nome della curva comprende tutti i giri validi, la spiegazione no. Per questo i due numeri possono essere diversi.

Se non c'è una causa netta, l'app non ne inventa una. Servono almeno 3 giri validi oltre al riferimento.

### Traiettoria
Con **«Traiettoria»** vedi la curva dall'alto: la tua linea in arancione, il riferimento in blu. **F** è dove si frena, **A** l'apice (il punto più lento), **G** dove si riapre il gas. Sotto trovi le differenze in metri.
- Lo scostamento tra le due linee è ingrandito 3 volte, altrimenti non si vedrebbe.
- La fascia grigia è la pista usata nei tuoi giri, non i bordi veri.
- Il giro ideale non ha una traiettoria, perché unisce pezzi di giri diversi.

### Il peso della benzina
Se hai un giro più veloce fatto con oltre il 10% di serbatoio in meno di adesso, l'app non lo usa come riferimento e te lo scrive. I giri registrati prima della 0.6.0 non hanno questo dato e restano validi.

## Il report HTML
**«Esporta report»** nella pagina Analisi crea un file unico, apribile anche senza l'app:
- **Mappa della pista** colorata dove guadagni o perdi tempo rispetto al riferimento.
- **Grafici** di velocità, delta, freno, gas e sterzo sovrapposti al riferimento.
- **Tabella per curva**: punto di staccata, pressione di picco, distanza e durata della frenata, trail braking, inserimento, velocità minima e apice, marcia, ritorno sul gas e gas pieno, velocità d'uscita, tempo del tratto, delta, costanza.
- **I consigli prioritari** e **le 3 curve dove perdi più tempo**, ognuna con un esercizio per la sessione successiva.
- **Cosa è migliorato** rispetto alla sessione precedente.

Ogni dato ha un indice di **confidenza**: con pochi giri, o se sei incostante, è basso. Con meno di 3 giri validi il report mostra le metriche ma niente stime né priorità.

## Come leggere i consigli
- Prima si sistema la frenata (punto e pressione), poi la velocità minima, poi l'uscita e il gas.
- Se il tuo punto di staccata varia più di 8 m da un giro all'altro, il consiglio riguarda la **costanza**, non lo staccare più tardi: prima serve un riferimento fisso.
- Le stime («stima») si basano sulla decelerazione più forte che hai già raggiunto in quella curva con quell'auto.

## Quali giri contano
Per il riferimento e i punti di frenata valgono solo i giri validi e completi. Sono esclusi: il giro di uscita dai box e i **4 giri di riscaldamento** dopo ogni uscita, il giro di rientro, i giri tagliati (track limits), giri con passaggio ai box, testacoda o incidenti, giri con dati mancanti. Asciutto e bagnato, auto, pista e mescola hanno riferimenti separati.

Un record fatto nel riscaldamento, per esempio in qualifica, resta visibile in **Progressi** e in **Assetto del tuo giro migliore**, ma non sposta il beep né i consigli. Per cambiare il numero di giri: `warmup_laps` nella sezione `[lap_filter]` (vedi «Personalizzare»).

## Riga di comando (facoltativa)
Tutto quello che fa la finestra principale si può fare anche da PowerShell con `CoachLMU-cli.exe`, nella cartella di installazione (di solito `%LOCALAPPDATA%\Programs\Coach LMU`). Nei comandi qui sotto `coach-lmu` sta per `CoachLMU-cli.exe` (oppure, nella versione Python, `.venv\Scripts\python.exe -m coach_lmu`).

### Comandi
| Comando | A cosa serve |
|---|---|
| `coach-lmu live` | Coach live senza passare dalla finestra principale (`--audio-only`, `--no-voice`). |
| `coach-lmu record` | Registra una sessione senza HUD (Ctrl+C per finire). |
| `coach-lmu sessions` | Elenca le sessioni salvate con il giro migliore. |
| `coach-lmu analyze <sessione>` | Consigli e piano nel terminale. |
| `coach-lmu report <sessione>` | Report HTML. |
| `coach-lmu corners list` | Curve riconosciute per ogni pista. |
| `coach-lmu corners rename <sessione> <numero> "<nome>"` | Dai un nome a una curva (es. «Tertre Rouge»); vale per tutte le sessioni su quella pista. |
| `coach-lmu diagnose` | Controlla la connessione a LMU (gioco in pista). |
| `coach-lmu replay <file>` | Rilegge una registrazione `.clmu`. |
| `coach-lmu live --replay <file>` | Rivede una registrazione con HUD e audio, utile per provare l'HUD senza guidare. |

`<sessione>` è il numero mostrato da `sessions` oppure il percorso di un file `.clmu`.

## Personalizzare
Le impostazioni più comuni sono nella pagina Impostazioni. Tutte le altre soglie (durata del flash, distanza del conto alla rovescia, volumi, frequenza dei consigli…) sono descritte nel file `default_config.toml` del progetto. Per cambiarle crea `%APPDATA%\CoachLMU\config.toml` con solo le voci che vuoi modificare, per esempio:

```toml
[hud]
flash_duration_s = 2.0
voice_repeat_laps = 2
```

Una voce scritta male viene segnalata all'avvio.

## Dove sono i miei dati
In `%APPDATA%\CoachLMU`: `recordings\` (le registrazioni `.clmu`), `reports\` (i report HTML), `coach.db` (sessioni, giri e consigli), `overlay.json` (impostazioni dell'app e dell'HUD), `crash.log` (solo se qualcosa è andato storto). Per ricominciare da zero basta chiudere Coach LMU e spostare altrove questa cartella.

## Problemi comuni
| Cosa succede | Cosa fare |
|---|---|
| «In attesa di LMU» | Il gioco non è in pista o *Enable Plugins* è spento. |
| «LMU in pausa o nei menu» | Normale: riprende da solo quando torni in pista. |
| L'HUD non si vede in gioco | LMU è in schermo intero esclusivo: passa a «finestra senza bordi». |
| Niente delta né beep | Manca ancora un riferimento: completa un giro valido. |
| Nessun consiglio a voce | Servono 3 giri validi; controlla anche «Cosa vuoi sentire» in «In pista». |
| «voce non disponibile» | Reinstalla Coach LMU, oppure aggiungi la voce italiana in Windows; il beep funziona comunque. |
| La voce suona robotica | In Impostazioni → Voce scegli «Automatica» o «Paola». |
