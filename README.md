# Project Optima — v4.0

**Adaptive sports market intelligence system.**  
Turns 2 KES into KES 10,000–40,000 via a 30-game tiered accumulator built by a
9-gate AI pipeline.

> This is a decision-support tool. It does not guarantee financial outcomes.

---

## What it does

Optima scrapes Betika, cross-references Pinnacle (the sharpest sportsbook in the
world), runs every match through nine elimination gates, and builds a tiered slip
automatically:

| Tier | Market | Games | Logic |
|---|---|---|---|
| 1 | Draw No Bet | 15 | Removes draw risk on 72–88% confidence picks |
| 2 | Over 1.5 Goals | 10 | Poisson model on high-xG matchups |
| 3 | Corners / Win | 5 | Anti-Bus filter + highest-confidence wins |

---

## Quick start (5 minutes)

### 1. Install `uv` (fast Python package manager)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Clone and install

```bash
git clone https://github.com/yourname/project-optima
cd project-optima
uv sync
uv run playwright install chromium
```

### 3. Configure

```bash
cp .env.example .env
```

Open `.env` and add at minimum:

```
GROQ_API_KEY=your_key_here
```

Get a free Groq key at [console.groq.com](https://console.groq.com).

### 4. Seed the memory layer (run once)

```bash
uv run python scripts/seed_memory.py
```

This populates Qdrant and SQLite with synthetic historical data so the
Historian gate has patterns to work with from day one.

### 5. Run

**Launch the UI:**
```bash
uv run python -m ui.app
```

**Headless CLI (faster for testing):**
```bash
# Live Betika data
uv run python scripts/run_pipeline.py

# Sample fixtures (no scraping, instant)
uv run python scripts/run_pipeline.py --sample

# Save slip to JSON
uv run python scripts/run_pipeline.py --save
```

---

## The 9-gate pipeline

Each match must survive all nine gates to appear in the final slip:

```
Raw Betika matches
       │
Gate 0 — Oracle          Pinnacle edge ≥ 2%
Gate 1 — Sifter          Odds 1.15–1.70 · stable leagues · 48h window
Gate 2 — Cross-Examiner  Consensus probability confirmed across 2+ books
Gate 3 — Data Enricher   xG · ELO · squad · rest · weather · travel
Gate 4 — Syllogizer       Groq LLM 4-premise Aristotelian reasoning
Gate 5 — Historian        Qdrant semantic memory — similar match outcomes
Gate 6 — Calibrator       4-source blended probability + EV check
Gate 7 — Risk Engine      Dead rubber · rotation · GK · weather flags
         Market Intel     Anti-Bus · Keeper-Ref · Volatility Guard → market
Gate 8 — Ranker           Composite score → tiered 30-game slip
       │
Tiered Slip Output
```

---

## Project structure

```
project-optima/
├── config/          Settings, leagues whitelist, SQLite schema
├── core/            Pydantic models, enums, RAM monitor
├── scraper/         Betika, Pinnacle, SofaScore, understat, ClubElo, weather
├── pipeline/        LangGraph state machine + all 9 gate nodes
├── intelligence/    Anti-Bus, Keeper-Ref, Volatility Guard, Market Selector
├── memory/          Qdrant client, embedder, store, retrieve, decay
├── analytics/       Calibration, Brier score, performance P&L
├── ui/              PySide6 dashboard, workers, dark theme
├── tests/           pytest suite
└── scripts/         CLI runners, seed, export
```

---

## Running tests

```bash
uv run pytest tests/ -v
uv run pytest tests/test_scraper.py -v        # fast — no network
uv run pytest tests/test_intelligence.py -v   # fast — no network
uv run pytest tests/test_pipeline.py -v       # fast — mocked
uv run pytest tests/test_memory.py -v         # loads MiniLM (~80MB)
```

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | required | Groq inference API key |
| `PINNACLE_API_KEY` | optional | Pinnacle odds API (free to register) |
| `FOOTBALL_DATA_API_KEY` | optional | api.football-data.org free tier |
| `MIN_ODDS` | 1.15 | Minimum odds for Gate 1 |
| `MAX_ODDS` | 1.70 | Maximum odds for Gate 1 |
| `MIN_PINNACLE_EDGE` | 0.02 | Minimum Pinnacle edge (Gate 0) |
| `MIN_CALIBRATED_PROB` | 0.72 | Minimum calibrated probability (Gate 6) |
| `ROTATION_KILL_THRESHOLD` | 0.55 | Rotation score that kills a selection |
| `GROQ_MODEL` | llama-3.3-70b-versatile | LLM for Gate 4 Syllogizer |
| `LOG_LEVEL` | INFO | Logging verbosity |
| `STAKE_PER_SLIP` | 2.0 | KES stake per slip leg |

---

## RAM management (8GB machines)

Optima is built for 8GB RAM systems:

- **Playwright**: blocks images, CSS, fonts — scraping uses ~60% less memory
- **Adaptive semaphore**: drops from 3 to 1 concurrent browser contexts as RAM fills
- **Kill switch**: pipeline halts at 85% RAM, resumes when freed
- **MiniLM**: 80MB embedding model, CPU-only
- **Qdrant**: local on-disk mode — no Docker, no separate process

Monitor live RAM usage in the bottom-right of the UI dashboard.

---

## Adding real Pinnacle data

Pinnacle offers a free API at [api.pinnacle.com](https://api.pinnacle.com).
Register for a Pinnacle account, generate an API key, and add it to `.env`:

```
PINNACLE_API_KEY=username:password_base64
```

Without a Pinnacle key, Gate 0 is bypassed and all matches pass through
(reduced edge accuracy but still functional).

---

## Weekly workflow

1. **Friday–Saturday**: Run Optima against the weekend fixture list
2. **Review slip**: Check all 30 legs in the UI — confirm kick-offs, no late changes
3. **Place bets**: Copy bet IDs from the export or use the one-click export
4. **Monday**: Mark outcomes in the UI (or let the nightly reconciler handle it)
5. **Review calibration**: Check the Analytics tab — if Brier > 0.15, recalibrate

---

## Roadmap

- [ ] Nightly result reconciler (auto-resolve outcomes from SofaScore)
- [ ] Betika jackpot mode (17-game fixed-pool jackpot optimizer)
- [ ] Accumulator builder (portfolio of smaller accas)
- [ ] Odds boost hunter (detect bookmaker promo boosts)
- [ ] Monte Carlo compounder (bankroll growth simulator)

---

*Project Optima v4.0 — Not financial advice.*
