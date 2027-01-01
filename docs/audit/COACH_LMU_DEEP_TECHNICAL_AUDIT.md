# Coach LMU: audit tecnico e priorità di sviluppo

Data: 1 gennaio 2027. Versione esaminata: 0.35.0, commit `2835933`, ramo `claude/amazing-pasteur-cjnx1v`.

**Aggiornamento dello stesso giorno:** B1, B2 e B3 sono stati corretti nella 0.35.1 con test che prima fallivano (ADR-0042). La prova con LMU manca ancora. Il resto del documento descrive la 0.35.0. I numeri della gara sono stati tolti perché il progetto è pubblico.

**Come leggere le prove**

| Parola | Significato |
|---|---|
| Misurato | Ottenuto eseguendo un test o una misura durante questo audit |
| Letto nel codice | Visto nel codice, non provocato dal vivo |
| Riferito | Viene dalla documentazione o dalle prove precedenti, non ripetuto oggi |
| NON VERIFICATO | Non ho potuto controllarlo |

**Limiti di questo audit**
- È stato fatto su Linux, senza LMU e senza le registrazioni vere del pilota: il PC non era collegato.
- Chi lo ha scritto ha anche sviluppato l'app. Non è quindi un giudizio indipendente.
- Il codice non è stato modificato. Gli script di misura stavano fuori dal progetto.

---

## 1. Sintesi esecutiva

Coach LMU è un'app completa e ben provata con dati simulati. La base è sana: legge il gioco senza modificarlo, salva tutto in locale e separa bene i calcoli dall'interfaccia. **Non serve riscriverla.**

Non ho trovato problemi critici (P0). Ho trovato tre difetti importanti (P1) nella parte che lavora mentre guidi:

1. Se la finestra dell'app si blocca, **il beep di frenata suona in ritardo** invece di essere scartato. Con un blocco di mezzo secondo arriva 487 ms dopo, circa 34 m a 250 km/h (misurato).
2. **Un solo errore imprevisto di lettura ferma l'acquisizione** per tutta l'uscita (misurato).
3. **Un errore nel controllo che avvia il coach da solo lo spegne** fino al riavvio dell'app, senza avvisarti (letto nel codice).

Il rischio maggiore per una gara lunga è un altro: **il Muretto non è mai stato usato in una gara vera**. Anche HUD nuovo, beep del gas, safety car, cambio pilota e scelta Medium/Wet sono provati solo in simulazione.

Consiglio: correggere i tre difetti, poi provare in pista, e non aggiungere funzioni fino ad allora.

---

## 2. Stato effettivo del progetto

| Voce | Dichiarato | Verificato oggi |
|---|---|---|
| Ultima versione pubblicata | 0.34.0 | **0.35.0**, pubblicata l'1/1/2027 alle 11:01 UTC |
| Build 0.35.0 | In corso | Riuscita, installer da 128 MB |
| Righe di Python | Circa 20.000 | 20.458 nell'app, 8.346 nei test |
| Test | Circa 520 | **521 eseguiti, 521 superati** |
| ADR | 41 | 41 |
| Versioni pubblicate | Non indicato | 38 |
| Build su GitHub | Non indicato | 63 riuscite, 9 fallite, 8 annullate |

- Delle 9 build fallite, 8 si sono fermate ai test su Windows e 1 alla prova dell'eseguibile. Il controllo ha quindi fatto il suo lavoro.
- **Il ramo principale `main` contiene solo il commit iniziale.** Tutto il lavoro, 102 commit, è nel ramo di sviluppo. Nessuno dei due è protetto.
- `README.md` parla ancora della versione 0.18.0.
- Il progetto è pubblico e **non ha una licenza**.
- Nel repository e nella sua storia non ho trovato registrazioni, file di assetto o l'header di Studio 397.

---

## 3. Architettura e qualità del codice

### Com'è fatta

```
LMU → lettura (100 Hz) ─┬→ coda limitata → calcoli live → finestra, HUD, beep, voce
                        └→ coda completa → registrazione su disco
                                            analisi a ogni giro, in un thread separato
```

| Cartella | Compito | Giudizio |
|---|---|---|
| `sources/` | Lettura del gioco, replay, dati simulati | Buono: un'unica interfaccia `TelemetrySource` |
| `core/` | Calcoli puri | Buono: niente file né interfaccia, facile da provare |
| `coaching/` | Regole e frasi | Buono |
| `storage/` | Registrazioni e archivio | Buono |
| `ui/` | Finestre, HUD, audio | Discreto: cinque file tra 734 e 923 righe |

### Punti solidi
- La lettura non aspetta mai l'interfaccia (`sources/runner.py`, `AcquisitionThread`).
- I calcoli live superano un dato sbagliato e avvisano il pilota (`live_pipeline.py`, `LiveWorker._failed`).
- Le registrazioni hanno un controllo per ogni blocco e si leggono anche se troncate (`storage/recording.py`).
- L'archivio si aggiorna in un solo passaggio: o riesce o torna com'era (`storage/db.py`, `Database.migrate`).
- Prima di un ricalcolo viene fatta una copia dell'archivio (`refresh.py`).

### Carico in sessioni lunghe (misurato con dati simulati)

| Giri già fatti | Durata dell'analisi dopo il giro | Ritardo massimo causato a un altro thread | Memoria del processo di prova |
|---|---|---|---|
| 10 | 0,16 s | 8 ms | 229 MB |
| 20 | 0,19 s | 8 ms | 241 MB |
| 40 | 0,25 s | 8 ms | 264 MB |

La crescita è lenta e regolare. Proiettando la stessa crescita su 330 giri si arriva a circa 1,1 s e 500 MB: è una **stima**, non una misura. Il comportamento dopo ore di guida con LMU aperto è NON VERIFICATO.

Le registrazioni occupano circa **76 MB all'ora**, 0,6 GB per 8 ore, calcolati dalla dimensione dei dati dell'auto del pilota. I giri degli altri piloti si aggiungono. Non c'è una pulizia automatica né un avviso sullo spazio.

### Punti deboli
- **La coda verso la finestra non ha limite** e nessuno controlla l'età dei dati (`ui/live_app.py`, `Bridge` e `LiveController.on_update`). È la causa del beep in ritardo.
- **Lettura e avvio automatico non si riprendono da un errore imprevisto** (`AcquisitionThread.run`, `MainWindow.watch`). Se dopo un errore di lettura l’avvio automatico riaccenda il coach con una nuova registrazione è NON VERIFICATO.
- La finestra usa una funzione interna del programma a riga di comando (`cli._analyze_session`). Funziona, ma lega due parti che dovrebbero essere separate.

Nessuno di questi punti giustifica una riscrittura.

---

## 4. Analisi dettagliata delle funzionalità

### A. Telemetria
- **Sola lettura: confermata nel codice.** `sources/win32_shm.py` apre la memoria condivisa solo in lettura. Non c'è codice che legga il processo del gioco, invii comandi o scriva nei suoi file. Il salvataggio degli assetti rifiuta la cartella del gioco (`MainWindow.download_setup`).
- **Frequenza:** 100,0 Hz e 5,0 Hz, 1501 letture coerenti su 1501 (riferito, diagnosi del 29/12/2026).
- **Dati a metà scrittura:** ogni lettura viene ricontrollata e ripetuta fino a 5 volte (`lmu_reader.py`).
- **Giri non validi:** LMU non usa mai il campo dedicato, quindi l'app ne usa un altro, verificato su 20 registrazioni (ADR-0028).
- **Limite:** l'app riconosce un cambio di formato solo se cambia la dimensione dei dati. Un aggiornamento di LMU che spostasse i campi senza cambiarla darebbe numeri sbagliati, notati solo in parte.

### B. HUD
- Tredici riquadri, due profili, opacità per riquadro, modalità solo audio.
- Il delta sparisce quando la posizione non è sicura, e il beep tace (`core/live.py`, `LiveTracker`). È una scelta giusta.
- Il ritardo resta sotto 50 ms nel test a 100 Hz. Sul PC del pilota con LMU è NON VERIFICATO: si legge in «In pista».
- Con lo schermo intero esclusivo l'HUD non si vede. È documentato.
- Leggibilità e carico mentale durante la guida: NON VERIFICATI per le versioni 0.33-0.35.

### C. Coach vocale
- Le frasi lunghe partono solo se il rettilineo è abbastanza lungo (`coaching/live_rules.py`).
- La durata reale della voce Paola è confrontata con il tempo riservato per frasi campione e per tutte le parole brevi (`test_phrases_fit_the_time_the_coach_reserves`, superato).
- Dopo un errore grosso, un'uscita larga o con le gomme fredde il coach tace.
- **Una frase nuova interrompe quella in corso**: non c'è una coda. Evita voci sovrapposte, ma può tagliare un messaggio utile.
- «A fianco» può essere detto anche in frenata, per scelta: dopo sarebbe inutile.
- Se parla troppo o al momento sbagliato: NON VERIFICATO in pista.

### D. Analisi delle prestazioni
- Curve, staccate e velocità minime vengono ritrovate entro ±5 m e ±2 km/h sui dati simulati (`tests/test_analysis.py`).
- La causa del tempo perso divide la perdita tra curva precedente, ingresso e uscita (`core/causes.py`). Quanto viene dalla curva precedente è una **stima**, limitata alla perdita reale.
- Se nessuna causa è chiara l'app non ne dichiara una.
- Il report protegge i testi inseriti e non dipende da internet.
- Sui giri veri non esiste una «verità» con cui confrontarsi: la precisione reale è NON VERIFICATA oltre al controllo dei tempi ufficiali.

### E. Ingegnere
- Chiede almeno 5 giri validi, propone una prova alla volta e scrive prima la previsione.
- Dopo confronta gli stessi numeri, a parità di pista e benzina (`core/engineer.py`, `judge`).
- Un'idea smentita non viene riproposta. La staccata si sposta al massimo di 5 m.
- La soglia statistica è ragionevole, ma con 5-10 giri può ancora scambiare un caso fortunato per un miglioramento.
- L'efficacia dei consigli nel tempo è NON VERIFICATA: serve un diario con prove vere.

### F. Assetto
- Legge i file `.svm` in sola lettura, riconosce 25 problemi e propone fino a tre modifiche ordinate, con prezzo e fonte.
- **Nessuna fonte ufficiale riguarda le GT3.** La guida di LMU parla di LMP3; le altre vengono da siti e guide, alcuni dei quali vendono assetti (ADR-0036).
- L'app indica la direzione, non valori «giusti», e avvisa se la fonte parla di un'altra categoria.
- I dati su ABS e controllo di trazione dicono quanto intervengono, non se è troppo.
- Le temperature usano l'ottimale pubblicato da LMU. Se valga per la carcassa o la superficie è NON VERIFICATO. Il margine di 10 °C è una scelta nostra.

### G. Strategia endurance

**Formule controllate**
- Quota a giro = il valore più alto tra benzina/serbatoio ed energia/100.
- Giri per stint = parte intera di (1 / quota − riserva). Riserva predefinita: 1 giro.

**Misura:** 300 piani casuali, nessuno con uno stint oltre il pieno o giri che non tornano. Anche il piano reale della squadra torna.

**Assunzioni da conoscere**

| Assunzione | Effetto |
|---|---|
| Cambio gomme a 0 s finché non lo misuri | Piano **ottimista** |
| Tempo in corsia da un solo passaggio, pieno da un solo rifornimento | Numeri fragili |
| Sul bagnato il consumo resta uguale | Prudente |
| Rifornimento proporzionale alla quantità | Da confermare |
| Cambio pilota senza tempo | Indicato dal pilota |

Traffico, danni, penalità e degrado delle gomme non entrano nel piano.

### H. Muretto

| Funzione | Stato reale |
|---|---|
| Ricalcolo a ogni giro | Solo simulato |
| Avvisi vocali | Solo simulati |
| Safety car | Solo simulata; il codice che la segnala è NON VERIFICATO (Q20) |
| Cambio pilota e compagni | Solo simulati; i dati pubblicati sono NON VERIFICATI (Q22) |
| Medium o Wet | Solo simulata: nessun giro valido delle due mescole con la stessa acqua (Q21) |

**Difetto:** durante la guida una sosta viene contata solo se benzina o energia aumentano (`core/pitwall.py`, `fill_seen`). Una sosta per sole gomme o riparazioni non viene contata. Da lì possono slittare l'alternanza delle gomme e il pilota indicato. Letto nel codice, non provocato.

### I. Aggiornamento e distribuzione
- L'aggiornamento controlla origine, dimensione e impronta del file, non torna indietro di versione e non parte mentre guidi (`updater.py`).
- La build prova installazione, aggiornamento e disinstallazione.
- **Ogni numero di versione nuovo diventa subito pubblico per tutti**, senza approvazione manuale né canale di prova.
- Programma e installer non sono firmati: Windows può mostrare un avviso.
- Le librerie non hanno versioni bloccate, tranne la voce. Due build dello stesso codice possono essere diverse.
- Non c'è un ritorno facile alla versione precedente.

---

## 5. Stato dei test automatici

**Risultato:** 521 eseguiti, 521 superati, 0 falliti, 0 saltati, su Linux. La build Windows della 0.35.0 è riuscita, test compresi.

**Righe di codice eseguite dai test:** 95%, misurate con uno script esterno.

| Parte | Righe eseguite |
|---|---|
| `core/` | 97% |
| `coaching/` | 96% |
| `sources/` | 96% |
| `storage/` | 96% |
| `ui/` | 95% |
| File principali | 90% |

File meno coperti: `gui.py` 68%, `sources/lmu_setups.py` 74%, `cli.py` 81%, `storage/paths.py` 83%, `ui/setup_page.py` 85%. Una riga eseguita non è per forza una riga controllata bene.

| Tipo di prova | Presente? |
|---|---|
| Regressione su errori passati | Sì, `test_regressions.py`, `test_real_cases.py` |
| Integrazione dalla lettura all'HUD | Sì, `test_live.py`, con dati simulati |
| Calcoli di strategia | Sì, `test_strategy.py`, `test_pitwall.py`, `test_rain.py` |
| Casi limite | Sì: disco pieno, file troncato, gioco chiuso, dati sbagliati |
| **Registrazioni vere** | **No.** Alcuni test usano numeri o situazioni presi dalla pista, ma ricostruiti |
| **Ore di funzionamento continuo** | **No** |
| **Finestra bloccata e beep in ritardo** | **No** |
| **Ripresa dopo un errore di lettura** | **No.** `test_runner.py` verifica solo che l'errore sia segnalato |

I test proteggono bene i calcoli. Proteggono meno ciò che dipende da LMU, da Windows e dal tempo.

---

## 6. Validazione reale e simulata

| Funzione | Stato dichiarato | Evidenza disponibile nel repository | Evidenza necessaria | Test reale ancora da effettuare |
|---|---|---|---|---|
| Lettura dei dati | Provata | Diagnosi riportata in `OPEN_QUESTIONS.md` (Q2, Q6) | Conferma dopo ogni aggiornamento di LMU | Diagnosi dopo un aggiornamento |
| Delta | Provato | Test simulati; conferma del pilota su una versione precedente | Uso con la 0.35.0 | 5 giri validi |
| Beep di frenata | Provato | Errore entro 5 m nei test; conferma del pilota su una versione precedente | Prova con il PC sotto carico | Stessa uscita |
| Analisi | Provata su registrazioni | Test simulati, ADR-0028 | Confronto con ciò che il pilota ricorda di una curva | Un'uscita commentata |
| Strategia | Provata su registrazioni | Test, ADR-0030 | Soste complete | Una sosta di benzina, una con gomme |
| Assetto | Provato su un file vero | Test, ADR-0036 e 0038 | Prove nel diario | Una modifica, due uscite |
| Coach 0.34.0 | Rivissuto su 23 giri veri | Solo test simulati nel repository | Uso alla guida | 4 giri di riscaldamento e 5 validi |
| HUD 0.33-0.35 | Da provare | Test simulati | Leggibilità e ritardo veri | Stessa uscita |
| Beep del gas | Da provare | `test_hud_beeps.py` | Utilità e confusione con la frenata | Stessa uscita |
| Muretto in gara | Da provare | Gare simulate | `muretto.log` di una gara | Gara breve con una sosta |
| Safety car | Da provare | Simulata | Valore reale pubblicato da LMU | Gara con safety car |
| Cambio pilota | Da provare | Simulato | `muretto.log` di squadra | Sessione di squadra |
| Auto del compagno | Da provare | Simulata | Dati visti da chi è sceso | Stessa sessione |
| Scelta Medium/Wet | Da provare | Simulata | 3 giri validi per mescola, stessa acqua, due livelli | Prova sul bagnato |

Le prove su registrazioni vere sono riferite: il repository, correttamente, non contiene i file del pilota.

---

## 7. Analisi UX/UI

Basata sulle immagini dell'app a 1360×900 e 1280×680 con dati di esempio. Nessun utente osservato.

**Cosa funziona:** tre zone chiare, comandi cambiabili senza fermare il coach, miniatura dello schermo, testi senza tagli nei test.

| Problema specifico | Priorità |
|---|---|
| Molti interruttori insieme, tra comandi e riquadri: difficile trovarne uno al volo | P3 |
| In finestre basse compaiono tre barre di scorrimento | P3 |
| Durante la guida le temperature delle gomme non hanno il nome della ruota | P3 |
| «Avvia» e «Ferma e analizza» hanno lo stesso colore | P3 |
| Per le curve senza consiglio compare una frase generica | P3 |

- **Alla guida** conta l'HUD, non questa schermata, utile su un secondo monitor.
- **In VR** c'è il solo audio. Con beep di frenata, beep del gas, voce e traffico insieme il carico è NON VERIFICATO.
- **Analisi** resta una pagina separata, raggiungibile da «Perché?».

Non serve un nuovo disegno. Queste correzioni vanno decise dopo la prova in pista.

---

## 8. Sicurezza e affidabilità

| Tema | Esito |
|---|---|
| Modifica del gioco o invio di comandi | Assenti |
| Invio di telemetria | Assente. L'unica connessione trovata nel codice è quella verso GitHub per gli aggiornamenti |
| Dati personali nelle diagnosi | Nomi, Steam ID e indirizzi rimossi (`test_sanitized_dump_has_no_personal_data`) |
| `muretto.log` | Può contenere i nomi dei piloti scritti nel piano |
| Aggiornamento | Impronta e file arrivano entrambi da GitHub: se l'account fosse compromesso, il controllo non basterebbe |
| Build | Strumenti esterni indicati per versione generica, non bloccati |
| Archivio più nuovo dell'app | Si apre **senza avviso** (misurato): rischio se torni a una versione vecchia |
| Copia dell'archivio | Solo prima di un ricalcolo, non periodica |

**Licenza:** l'installer contiene Piper, con licenza GPL-3.0. `docs/THIRD_PARTY.md` lo spiega già, ma il progetto non dichiara una licenza propria. Il codice è pubblico, quindi manca soprattutto la dichiarazione. Non è un parere legale.

---

## 9. Debiti tecnici e rischi

### Decisioni (ADR)

| Gruppo | ADR | Stato |
|---|---|---|
| Lettura, archivio, struttura | 0001-0008 | Valide |
| Finestra | 0009, 0011 | Superate in parte da 0011 e 0041 |
| Voci naturali di Windows | 0010 | Abbandonata, sostituita da 0012 |
| Voce, piloti veloci, aggiornamenti, gara | 0012-0016 | Valide |
| Assetto | 0017-0019, 0034, 0035 | Valide in parte: corrette da 0018, 0036 e 0038 |
| Condizioni, cause, ingegnere, radio, riscaldamento, avvio | 0020-0025 | Valide; 0022 corretta da 0036 |
| Strategia, stile, giri, ricalcolo, soste | 0026-0030 | Valide |
| Muretto, pioggia, squadra | 0031-0033 | Valide ma provate solo in simulazione |
| Fonti, temperature, mescola | 0036-0038 | Valide |
| HUD, coach, schermata | 0039-0041 | Valide, da provare in pista |

**Da sistemare nella documentazione**
- Le ADR 0011, 0022, 0034 e 0035 non dicono nello stato di essere state corrette.
- In `OPEN_QUESTIONS.md` ci sono due Q12; Q11 e la Q12 sulle voci sono superate ma risultano aperte.
- `ARCHITECTURE.md` si intitola ancora «Fase 0, proposta» e cita la vecchia voce. `ANALYSIS.md` dice «validato solo su dati sintetici».
- `SETUP.md` usa nomi di pulsanti che valgono solo per la riga di comando.

**Da rivalutare**
- **ADR-0014:** pubblicazione automatica a tutti. Andava bene con un solo utente; con una squadra in gara è rischiosa.
- **ADR-0031:** come contare una sosta senza rifornimento.

**Scelte che condizionano il futuro:** formato del gioco trascritto a mano, GPL della voce, niente server.

### Rischi principali

| Rischio | Probabilità | Danno |
|---|---|---|
| Il Muretto si comporta diversamente in gara | Media | Alto |
| Un aggiornamento di LMU cambia i dati | Media | Alto |
| Una versione difettosa arriva prima della gara | Bassa | Alto |
| Beep in ritardo con il PC sotto carico | NON VERIFICATA | Alto |

---

## 10. Problemi individuati

Lavoro: piccolo = poche righe e test; medio = più file; grande = più giorni o prove esterne.

### 10.1 Bug da correggere

| ID | Problema osservato | Evidenza concreta | Beneficio per il pilota | Lavoro | Rischio | Dipendenze | Verifica | Priorità |
|---|---|---|---|---|---|---|---|---|
| B1 (corretto, 0.35.1) | Beep e voce in ritardo se la finestra si blocca | Misurato: blocchi di 0,1, 0,5 e 2 s danno ritardi di 86, 487 e 1987 ms. `LiveController.on_update` | Mai un beep nel punto sbagliato | Piccolo | Basso | Scegliere l'età massima | Test con finestra bloccata: nessun beep vecchio | **P1** |
| B2 (corretto, 0.35.1) | Un errore imprevisto di lettura chiude l'acquisizione | Misurato: un solo errore, 86 eventi su 7218. `AcquisitionThread.run` | Il coach non si spegne a metà stint | Piccolo | Medio: non riprovare all'infinito | Nessuna | Test con un errore singolo e con errori continui | **P1** |
| B3 (corretto, 0.35.1) | L'avvio automatico si spegne dopo un errore, senza avviso | Letto nel codice: `MainWindow.watch` | Nessuna uscita persa senza saperlo | Piccolo | Basso | Nessuna | Test con un errore singolo | **P1** |
| B4 | Una sosta senza rifornimento non viene contata | Letto nel codice: `PitWall.update`, `fill_seen` | Gomme e pilota giusti dopo un danno | Medio | Medio: non contare passaggi e penalità | Dati di una gara | Gara simulata con sosta di sole gomme, poi `muretto.log` | P2 |
| B5 | Un archivio più nuovo dell'app si apre senza avviso | Misurato: schema 99 accettato, l'app usa 17. `Database.migrate` | Dati protetti se torni indietro | Piccolo | Basso | Nessuna | Test con schema più nuovo | P2 |

### 10.2 Funzionalità da validare in pista

| ID | Problema osservato | Evidenza concreta | Beneficio per il pilota | Lavoro | Rischio | Dipendenze | Verifica | Priorità |
|---|---|---|---|---|---|---|---|---|
| V1 | Muretto mai usato in gara | ADR-0031, Q20 | Fidarsi degli avvisi in gara | Medio, in pista | Alto se si salta | B1-B3 | Gara breve con sosta, `muretto.log` | **P1** |
| V2 | Tempi di sosta da una sola misura, gomme a 0 | Q17, Q19 | Piano realistico | Piccolo, in pista | Basso | Nessuna | Una sosta di benzina, una con gomme | **P1** |
| V3 | HUD, coach e beep del gas mai usati alla guida | ADR-0039-0041 | Sapere se aiutano o distraggono | Piccolo, in pista | Basso | Meglio dopo B1 | 4 giri di riscaldamento e 5 validi | **P1** |
| V4 | Medium o Wet senza dati | ADR-0032, Q21 | Scelta giusta quando piove | Medio, in pista | Medio | Pioggia costante | 3 giri validi per mescola, due livelli d'acqua | **P1** |
| V5 | Auto del compagno e cambio pilota sconosciuti | ADR-0033, Q22 | Seguire la gara quando non guidi | Medio, in pista | Medio | Un compagno | Gara di squadra breve, `muretto.log` | **P1** |
| V6 | Comportamento dopo ore sconosciuto | Misurato solo fino a 40 giri simulati | Nessun calo a fine gara | Medio | Basso | Nessuna | Stint lungo, memoria e latenza annotate | P2 |

### 10.3 Miglioramenti delle funzioni esistenti

| ID | Problema osservato | Evidenza concreta | Beneficio per il pilota | Lavoro | Rischio | Dipendenze | Verifica | Priorità |
|---|---|---|---|---|---|---|---|---|
| M1 | Ogni versione va subito a tutti | `.github/workflows/windows-exe.yml` | Nessuna sorpresa prima della gara | Medio | Basso | Decisione del proprietario | Una versione di prova non viene proposta | P2 |
| M2 | Librerie non bloccate | Stesso file, `numpy>=2.0`, `PySide6>=6.7` | Versioni ripetibili | Piccolo | Basso | Nessuna | Due build con le stesse librerie | P2 |
| M3 | Cambio di formato del gioco riconosciuto solo dalla dimensione | `lmu_reader.py` | Avviso invece di consigli sbagliati | Medio | Medio: falsi allarmi | Sapere come cambia il numero di versione | Test con dati spostati | P2 |
| M4 | Nessuna copia periodica, nessun avviso sullo spazio | `refresh.py`, `storage/paths.py` | Giri al sicuro | Medio | Basso | Decisione su quanto conservare | Ripristino di una copia | P2 |
| M5 | `main` vuoto, README vecchio, licenza assente | Sezione 2 | Progetto chiaro per chi lo apre | Piccolo | Basso | Scelta della licenza | Lettura da GitHub | P2 |
| M6 | Documentazione con voci superate | Sezione 9 | Meno errori nei lavori futuri | Piccolo | Nessuno | Nessuna | Rilettura | P3 |
| M7 | Finestra legata alla riga di comando, file grandi | `cli._analyze_session` | Indiretto | Medio | Medio | Solo se si lavora già lì | Test esistenti | P3 |
| M8 | Programma non firmato | Nessun passaggio di firma nella build | Meno avvisi di Windows | Medio, a pagamento | Basso | Decisione di spesa | Installazione su PC pulito | P3 |

### 10.4 Nuove funzionalità
Nessuna è necessaria. Le idee non approvate sono nella sezione 13.

### 10.5 Miglioramenti estetici

| ID | Problema osservato | Evidenza concreta | Beneficio per il pilota | Lavoro | Rischio | Dipendenze | Verifica | Priorità |
|---|---|---|---|---|---|---|---|---|
| E1 | Gomme senza nome della ruota | Immagini della 0.35.0 | Lettura immediata | Piccolo | Nessuno | V3 | Immagine | P3 |
| E2 | «Avvia» e «Ferma» uguali | Immagini della 0.35.0 | Meno errori di clic | Piccolo | Nessuno | V3 | Immagine | P3 |
| E3 | Tre barre di scorrimento in finestre basse | Immagine a 1280×680 | Meno ricerca | Medio | Basso | V3 | Immagine | P3 |

---

## 11. Classificazione delle priorità

| Priorità | Interventi |
|---|---|
| **P0** | Nessuno trovato |
| **P1** | B1, B2, B3, V1, V2, V3, V4, V5 |
| **P2** | B4, B5, V6, M1, M2, M3, M4, M5 |
| **P3** | M6, M7, M8, E1, E2, E3 |

---

## 12. I 10 interventi più importanti consigliati

1. **B1:** scartare beep e frasi troppo vecchi.
2. **B2:** riprendere la lettura dopo un errore singolo.
3. **B3:** tenere vivo l'avvio automatico e avvisare se si ferma.
4. **V3:** provare HUD, coach e beep del gas in pista.
5. **V2:** misurare due soste complete.
6. **V1:** provare il Muretto in una gara breve.
7. **V4:** confrontare Medium e Wet con la stessa acqua.
8. **V5:** provare una sessione di squadra.
9. **B4:** contare anche le soste senza rifornimento.
10. **M1:** separare le versioni di prova da quelle per tutti.

---

## 13. Funzioni che NON conviene sviluppare adesso

| Idea | Stato | Perché aspettare |
|---|---|---|
| Mappa e grafici sincronizzati in Analisi | Non approvata | Utile, ma non risolve nessun rischio della gara |
| Radio vocale con un tasto del volante | Non approvata | Nuovo componente e nuovo carico mentale, prima di aver provato la voce attuale |
| Chat con IA sopra ai calcoli | Non approvata | Costi, dati fuori dal PC e risposte non sempre esatte |
| Altri riquadri dell'HUD | Non richiesta | Quelli nuovi non sono ancora stati usati alla guida |
| Altri consigli di assetto | Non richiesta | Mancano fonti per le GT3: servono prove nel diario |
| Riscrittura o nuovo disegno | Non necessaria | Nessun problema concreto la giustifica |

---

## 14. Piano operativo suddiviso in fasi

Nessuna percentuale di avanzamento: non c'è un metodo serio per calcolarla.

### Fase A: problemi critici
- **Obiettivo:** il coach non inganna e non si spegne da solo. Non ci sono P0, quindi si parte dai tre difetti P1.
- **Attività:** B1, B2, B3, ognuno con un test che oggi fallirebbe.
- **Dipendenze:** approvazione del proprietario.
- **Rischio:** basso.
- **Completata quando:** i tre test nuovi e tutti gli altri passano e la build Windows è riuscita.

### Fase B: validazione in pista
- **Obiettivo:** sostituire le simulazioni con prove vere prima della gara.
- **Attività, in ordine:** V3, V2, V1, V4, V5.
- **Dipendenze:** tempo del pilota, pioggia impostata, un compagno.
- **Rischio:** medio, possono emergere difetti nuovi.
- **Completata quando:** ogni riga della tabella della sezione 6 ha una prova o un limite scritto.

### Fase C: affidabilità
- **Obiettivo:** nessuna sorpresa da aggiornamenti, disco o versioni.
- **Attività:** B4, B5, M1, M2, M3, M4, V6.
- **Dipendenze:** dati della Fase B e decisioni della sezione 15.
- **Rischio:** medio per B4 e M3.
- **Completata quando:** ogni punto ha un test e una copia dell'archivio è stata ripristinata con successo.

### Fase D: miglioramenti funzionali
- **Obiettivo:** sistemare ciò che la pista ha mostrato scomodo.
- **Attività:** E1, E2, E3, M5, M6; M7 solo se si lavora già su quei file.
- **Dipendenze:** commenti della Fase B.
- **Rischio:** basso.
- **Completata quando:** il pilota conferma le schermate e la documentazione è allineata.

### Fase E: eventuali nuove funzionalità
- **Obiettivo:** decidere se serve altro.
- **Attività:** nessuna approvata. Si rivaluta la sezione 13 con i dati raccolti.
- **Dipendenze:** Fasi A, B e C chiuse e approvazione esplicita.
- **Rischio:** alto se anticipata.
- **Completata quando:** ogni idea è approvata con uno scopo misurabile, oppure scartata.

---

## 15. Domande che richiedono una decisione del proprietario

1. Quando si corre la prossima gara? Decide quali prove fare per prime.
2. ~~Posso correggere B1, B2 e B3?~~ Sì: corretti nella 0.35.1.
3. Vuoi una versione di prova separata, e bloccare gli aggiornamenti nei giorni prima della gara?
4. Quale licenza vuoi per il progetto, tenendo conto della GPL della voce? Deve restare pubblico?
5. Per quanto tempo conservare le registrazioni, circa 76 MB l'ora?
6. Quanti compagni useranno l'app, e con quale versione?
7. Vuoi pagare un certificato per firmare il programma?
8. Il ramo `main` deve diventare quello ufficiale?
