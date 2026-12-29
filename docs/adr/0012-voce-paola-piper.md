# ADR-0012 — Voce neurale inclusa nell'app (Piper, «Paola»)

Stato: accettata (dipendenza e voce approvate dal pilota dopo aver ascoltato un campione). Sostituisce ADR-0010.

## Contesto
Le voci di Windows in italiano sono solo standard e il pilota le giudica scadenti. Le voci online manderebbero i consigli in rete.

## Decisione
- `piper-tts` 1.9.3 con il modello `it_IT-paola-medium`, dentro l'installer. Funziona senza internet.
- Il modello (63 MB) non sta in git: `packaging/fetch_voice.py` lo scarica per la build, con revisione e SHA-256 fissati. L'app non scarica nulla.
- Sintesi in un solo thread con **un core**, per non togliere risorse al gioco. Le frasi finiscono in una cache (`voice/`, massimo 400 file); i promemoria brevi sono preparati all'avvio.
- Paola è la voce predefinita; una voce scelta a mano resta. Se Paola fallisce, l'app passa da sola a quella di Windows e lo scrive in `crash.log`.
- La telemetria di ONNX Runtime viene disattivata all'avvio.

## Conseguenze
- Installer più grande. Piper è GPL-3.0: vedi `docs/THIRD_PARTY.md` prima di distribuire l'app ad altri.
