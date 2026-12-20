# Coach LMU

Coach di guida per Le Mans Ultimate basato sulla tua telemetria (Windows). Stato: Fasi 3 (analisi e report), 4 (consigli del coach) e 5 (overlay, beep di staccata e voce: `live`) completate sui dati sintetici; Fase 6: app Windows con finestra principale e installer, costruita da GitHub Actions, guida utente in [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md); la prova live in pista (Fase 2) e la validazione sulla registrazione reale sono rimandate a quando potrai guidare. Istruzioni: [`docs/SETUP.md`](docs/SETUP.md).

## Sviluppo
Richiede Python 3.12.

```bash
uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python numpy pytest
```

```bash
.venv/bin/python -m pytest
```

```bash
.venv/bin/python -m coach_lmu record --source synthetic --laps 4 --out demo.clmu
```

```bash
.venv/bin/python -m coach_lmu replay demo.clmu
```

```bash
.venv/bin/python -m coach_lmu analyze demo.clmu
```

```bash
.venv/bin/python -m coach_lmu report demo.clmu
```

Documentazione: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/ANALYSIS.md`](docs/ANALYSIS.md), [`docs/COACHING.md`](docs/COACHING.md), [`docs/TELEMETRY_FIELDS.md`](docs/TELEMETRY_FIELDS.md), [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md), [`docs/adr/`](docs/adr/).
