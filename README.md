# Coach LMU

Coach di guida per Le Mans Ultimate basato sulla tua telemetria (Windows). Stato: Fase 2 (acquisizione live) — in attesa della prova sul PC Windows. Istruzioni: [`docs/SETUP.md`](docs/SETUP.md).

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

Documentazione: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/TELEMETRY_FIELDS.md`](docs/TELEMETRY_FIELDS.md), [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md), [`docs/adr/`](docs/adr/).
