# ADR-0022 — L'ingegnere: una prova alla volta, con una previsione da verificare

Stato: accettata (0.15.0). Contenuti e tono approvati dall'utente su un'anteprima.

## Contesto
L'app misurava già cause, sterzo in più, condizioni e benzina, ma in pagine separate e una curva alla volta. Nessuno controllava se un consiglio aveva funzionato.

## Decisione
- **Ordine del ragionamento:** giri validi e pista simile → dove si perde di più → perché → un solo cambiamento. Sotto i 5 giri validi nessun consiglio.
- **Le curve si collegano:** il tempo perso nella curva dopo per una velocità d'arrivo più bassa si conta in quella che l'ha causato. Se una curva fa guadagnare e quella dopo perdere, si guarda la somma.
- **Numeri tipici:** mediane sui giri senza errori grossi in quelle curve. Una perdita deve valere almeno 0,05 s e ripetersi nel 70% dei giri.
- **Precedenze:** errori ripetuti e staccata incostante vengono prima della velocità. Se i comandi sono come nel riferimento, l'app dice che non sa perché e non propone nulla.
- **Previsione scritta prima:** «Provo questa» salva nel diario (tabella `trials`) motivo, azione e previsione. Alla sessione dopo si misurano gli stessi numeri con le stesse curve su entrambi i gruppi di giri. Se il cambiamento non si vede, la prova resta aperta; se si vede, decide il tempo in quel tratto. Un'idea smentita non viene riproposta.
- **Affidabilità:** alta con almeno 10 giri contati, 90% dei quali nello stesso verso, pochi errori e, per le uscite, benzina nota. Altrimenti media, con il motivo. Se è troppo bassa non c'è consiglio.
- **Assetto per ultimo:** solo quando non resta nulla da correggere nella guida, il comportamento è peggiorato in quasi tutte le curve rispetto al giro migliore e il pilota lo sente.
- **Solo regolazioni con una fonte** (`CONFIRMED` in `setup_advice.py`):

| Regolazione | Fonte |
|---|---|
| Barre antirollio, ripartizione di frenata | [guida Coach Dave per LMU](https://coachdaveacademy.com/tutorials/the-ultimate-le-mans-ultimate-setup-guide/) |
| Controllo di trazione (tre mappe) | [gameplay.tips](https://gameplay.tips/guides/le-mans-ultimate-how-to-configure-traction-control.html), [Hoekstra](https://arnouthoekstra.substack.com/p/confused-by-tc-you-should-be) |
| ABS | più alto = più intervento e meno bloccaggi: guida di GameGeeker, dai risultati di ricerca |
| Altezza posteriore | [Hoekstra](https://arnouthoekstra.substack.com/p/car-setup-solver-3-steps) (non cita LMU) |

Escluse dall'ingegnere: precarico (fonti in contrasto), convergenza posteriore, ammortizzatori, ala (nessuna fonte trovata). Vedi Q16.

## Aggiornamento (0.17.1)
Le registrazioni consecutive (`[engineer] join_hours`, stesso assetto, nessuna prova iniziata in mezzo) sono lette come un'unica uscita: 3 + 5 giri nella stessa mattina restavano altrimenti sotto il minimo.

## Conseguenze
- Le soglie (`[engineer]`) sono convenzioni nostre.
- Quanto della perdita dopo «nasce qui» è una stima (ADR-0021): nella pagina è dichiarato.
- La pagina «Assetto» resta com'è per chi vuole partire da quello che sente: lì le regolazioni senza fonte sono ancora proposte.
