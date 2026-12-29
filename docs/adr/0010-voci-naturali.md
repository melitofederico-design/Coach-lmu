# ADR-0010 — Voci naturali tramite NaturalVoiceSAPIAdapter (facoltativo, fuori dall'app)

Stato: **abbandonata** (2026-12-29), sostituita da ADR-0012. Restano validi l'ordine di scelta delle voci e il divieto di quelle online.

Motivo, verificato sulle fonti:
- la [tabella Microsoft](https://support.microsoft.com/en-us/Accessibility/windows/narrator/appendix-a-supported-languages-and-voices)
  delle voci naturali non contiene l'italiano (solo Elsa e Cosimo, standard);
- la [wiki del componente](https://github.com/gexgd0419/NaturalVoiceSAPIAdapter/wiki/Narrator-natural-voice-download-links)
  dice che le voci attuali dello Store non funzionano più, perché è cambiata la chiave di decifrazione, e non elenca voci italiane.

## Contesto
Prova in pista: la voce di Windows usata dall'app (Microsoft Elsa, motore `winrt`) è giudicata di scarsa qualità.
Sul PC del pilota Qt vede solo `winrt` (Elsa, Cosimo) e `sapi` (Elsa Desktop). Le voci «naturali» di
Windows 11 sono disponibili solo per l'Assistente vocale; le app le raggiungono via SAPI con il componente
open source NaturalVoiceSAPIAdapter (MIT, v0.2.11), che le registra come voci SAPI.

## Decisione
- Coach LMU non include né installa il componente: è un'installazione di sistema facoltativa, descritta in
  `docs/USER_GUIDE.md`, che il pilota fa (o approva) sul suo PC.
- L'app elenca le voci italiane di tutti i motori, sceglie per prima una voce «Natural», poi `winrt`, poi `sapi`,
  e lascia scegliere al pilota con «Prova la voce».
- Le voci con «Online» nel nome non vengono mai usate: manderebbero in rete il testo dei consigli (vincolo:
  nessun dato in rete, nessuna funzione che richieda internet). Nell'installazione si disattivano anche le
  voci online del componente (`NoEdgeVoices`, `NoAzureVoices` in `HKCU\Software\NaturalVoiceSAPIAdapter\Enumerator`).

## Conseguenze
- Nessuna nuova dipendenza Python; senza il componente l'app funziona come prima.
- Il componente usa lo Speech SDK di Microsoft, che include una DLL di telemetria: da verificare che con le
  sole voci locali non faccia traffico di rete (domanda aperta Q12).
