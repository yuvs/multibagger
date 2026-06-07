# Multibagger Screening System

A multi-agent pipeline that hunts for publicly traded stocks with 10x
potential, implementing a four-stage framework: find growing sectors → filter
to small-enough, high-growth companies → analyze them qualitatively → score,
rank, and report.

It is built around one core idea from the design sessions: **separate
deterministic work from judgment work.** Numeric filtering and scoring are
plain Python (exact, cheap, reproducible). Sector reasoning and company
analysis are LLM agents (judgment, web research). They never touch each
other's jobs.

## Architecture

```
Orchestrator  (schedules, enforces freshness, handles triggers)
   │
   ├─ Stage 1  Sector Scout      LLM    monthly/quarterly   → sectors.json, universe.json
   ├─ Stage 2  Universe Filter   CODE   weekly              → shortlist.json
   ├─ Stage 3  Company Analyst   LLM    weekly / on-trigger → analysis/<TICKER>.json
   └─ Stage 4  Scorer + overlay  CODE   on demand           → scores.json, reports/*.md

State store (state/):  every record timestamped + sourced; downstream agents
refuse to run on stale upstream data.
MCP / data layer:  yfinance adapter for Stage 2 numbers; the LLM agents do
their own web research.
```

## Two refinements baked in (from live pipeline runs)

1. **Forward demand is split** into `contracted_demand` (backlog, signed GW,
   pipeline) and `time_to_revenue` (how soon it converts). This stops a
   pre-revenue name with a huge 2030s pipeline from being scored on the same
   axis as a company already selling product. (The SMR-vs-BESS lesson.)

2. **A quality / risk overlay** runs alongside the score and is *never*
   averaged into it. It flags dilution, balance-sheet stress, going-concern
   language, related-party demand, and insider selling, producing a 0-100 risk
   number. This is why the system can rank a turnaround bet (EOSE) #1 while
   simultaneously showing it carries a risk score of 40 — the ranking never
   hides the danger.

## Setup

```bash
uv sync
```

`pyyaml` is required. `yfinance` is needed for live Stage 2 data. `anthropic`
is only needed if you set `llm_runtime.mode: api`.

## Running it — Max plan (recommended for you)

The LLM stages run on your **Claude Max** plan, not the paid API. In
`config/config.yaml`, `llm_runtime.mode` is set to `max`.

> **Billing footgun:** when running the LLM stages via Claude Code, make sure
> `ANTHROPIC_API_KEY` is **not** set in your shell. If it is, Claude Code
> authenticates with that key and bills the API instead of using your Max
> subscription.

```bash
# Full pipeline for a sector
uv run orchestrator.py sector "energy"
```

In `max` mode the orchestrator prints the Stage 1 prompt. Run it in the Claude
app or via Claude Code, then ingest the JSON reply:

```bash
uv run cli.py ingest stage1          # paste the JSON, Ctrl-D
```

Re-run the orchestrator; Stage 2 filters automatically, then it prints a
Stage 3 prompt per shortlisted ticker. Run and ingest each:

```bash
uv run cli.py ingest stage3 EOSE     # paste the JSON, Ctrl-D
```

Then render the report any time (cheap — no re-analysis):

```bash
uv run orchestrator.py report
uv run orchestrator.py status        # freshness of every stage
```

## Running it — unattended (API mode)

Set `llm_runtime.mode: api` and export `ANTHROPIC_API_KEY`. Now the LLM stages
call the API with web search and parse JSON automatically; the whole pipeline
runs with no manual steps. Bills per token. Same code, same state, same report.

## Tuning

Everything tunable lives in `config/config.yaml`: gate thresholds, scoring
weights, the forward-demand sub-weights, risk-flag thresholds and weights, and
freshness windows. Agents read config; nothing is hardcoded.

## What this is and isn't

It makes you faster and more systematic at *sourcing* candidates. It does not
change the base rate: 10x hunting is a low-hit-rate, portfolio game where most
picks disappoint. The risk overlay exists precisely so the tool never lulls you
into treating a high score as a safe bet. Not investment advice.
