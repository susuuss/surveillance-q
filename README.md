# surveillance-q

**Market abuse surveillance rules written in q/kdb+, tested against labelled synthetic order flow and calibrated on real crypto derivatives tick data.**

I spend my days doing trade surveillance at a crypto derivatives exchange — contract mechanics,
mark price, risk limits, liquidation, and market manipulation investigation, including the EU MiCA
rollout. This repository is that work expressed in q.

---

## Why this exists

Surveillance systems in crypto are, for the most part, still primitive. Meanwhile MiCA has extended
market abuse obligations to crypto assets, so the compliance requirement now exists whether or not the
tooling does. That gap is the reason this repository is in q rather than Python: the venues that will
have to close it are going to buy time-series infrastructure, and kdb+ is what the equities world
already runs surveillance on.

---

## The data problem, stated honestly

Public exchange data does **not** contain order events. Binance publishes trades and periodic depth
snapshots; it does not publish order placements, cancellations, order IDs, or participant IDs.

Almost every classic market abuse scenario needs exactly those fields:

| Scenario | Needs |
|---|---|
| Order-to-trade ratio, cancellation rate | order placements + cancellations |
| Spoofing / layering | order-level book with cancels |
| Wash trading | participant identifiers |
| Quote stuffing | message-rate at order level |

So this repository is built in three layers, and is explicit about which layer each number comes from.

### Layer 1 — real data baseline
Binance USDⓈ-M futures `BTCUSDT`, one full day (**5.74 million trades**), loaded into q and aggregated
into per-minute microstructure: OHLCV, trade count, aggressor imbalance, realised move.
Purpose: demonstrate the plumbing on a realistic volume, and calibrate the generator in Layer 2 so the
synthetic flow has the same shape as the real market.

### Layer 2 — labelled synthetic order flow
An order-event generator, calibrated on Layer 1, that emits placements, amendments, cancellations and
executions — and injects **labelled** abuse episodes (spoofing, layering, wash trades, quote stuffing).

This is not a shortcut around missing data. It is what surveillance vendors and consultancies actually
do: you cannot tune alert thresholds without scenarios of known ground truth, because real abuse is
rare, unlabelled, and mostly unproven. Scenario testing is the standard method.

### Layer 3 — detection rules in q
The rules run against Layer 2 and are scored against the injected labels, so every rule reports
precision and recall rather than an unfalsifiable list of alerts.

---

## Rules

| # | Rule | Behaviour it targets | q features used |
|---|---|---|---|
| 1 | Order-to-trade ratio / cancellation rate | Excessive messaging; the KX surveillance whitepaper's baseline metric | `xbar`, `select ... by` |
| 2 | Spoofing / layering | Non-bona-fide orders placed to move price, cancelled before execution | `aj` (as-of join) |
| 3 | Wash trading / self-match | Trades with no change in beneficial ownership | self-join, grouping |
| 4 | Quote stuffing | Message-rate bursts intended to degrade others' latency | `wj` (window join) |

Every rule ships with a short note on **what the threshold is and why** — thresholds are where
surveillance actually lives, and where sitting inside an exchange for three years is worth more than
any amount of tuning in the abstract.

---

## Layout

```
q/       detection rules and the loader
tools/   data preparation and the synthetic order-flow generator
data/    raw/ is gitignored; fetch instructions below
docs/    notes per rule: definition, threshold rationale, evaluation
```

## Reproducing

```bash
# 1. Fetch one day of Binance USDⓈ-M futures trades (public, no auth)
curl -O https://data.binance.vision/data/futures/um/daily/trades/BTCUSDT/BTCUSDT-trades-2026-08-25.zip
unzip BTCUSDT-trades-2026-08-25.zip -d data/raw/

# 2. Convert to a q-friendly CSV
python3 tools/prep_trades.py data/raw/BTCUSDT-trades-2026-08-25.csv data/work/trades.csv

# 3. Load and build the per-minute baseline
rlwrap q q/01_load_and_bars.q
```

kdb+ Personal Edition is free: https://code.kx.com/q/learn/install/

---

## Status

Layer 1 complete. Layers 2 and 3 in progress.
