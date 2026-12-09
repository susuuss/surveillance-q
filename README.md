# surveillance-q

**Market abuse surveillance rules written in q/kdb+, tested against labelled synthetic order flow and calibrated on real crypto derivatives tick data.**

I spend my days doing trade surveillance at a crypto derivatives exchange — contract mechanics,
mark price, risk limits, liquidation, and market manipulation investigation, including the EU MiCA
rollout. The problem is therefore one I know from the inside; this repository is my own attempt at
it, rebuilt from scratch.

**No employer material is used here.** Every figure comes from public Binance market data or from the
synthetic generator in `tools/`. The four scenarios are the standard published ones — order-to-trade
ratio, spoofing/layering, wash trading, quote stuffing; no internal data, thresholds or rule logic
appears anywhere in this repository.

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
An order-event generator, calibrated on Layer 1, that emits placements, cancellations, executions and
per-second book snapshots — and injects **labelled** abuse episodes: spoofing, layering, wash trades,
collusive matched orders, quote stuffing. 391k order events, 47 labelled episodes, one hour, seed-fixed.

It also contains two market makers who cancel 96% of what they send, entirely legitimately. They are
not scenery — half the results below exist because they are in the data. Method, calibration, and an
explicit list of what is true by construction: [docs/synthetic-data.md](docs/synthetic-data.md).

This is not a shortcut around missing data. It is what surveillance vendors and consultancies actually
do: you cannot tune alert thresholds without scenarios of known ground truth, because real abuse is
rare, unlabelled, and mostly unproven. Scenario testing is the standard method.

### Layer 3 — detection rules in q
The rules run against Layer 2 and are scored against the injected labels, so every rule reports
precision and recall rather than an unfalsifiable list of alerts.

---

## Rules and results

Seven rules, scored on the same grid — participant × one-minute window — against the injected labels.
Full method and caveats in [docs/evaluation.md](docs/evaluation.md).

| # | Rule | Behaviour it targets | q features | Precision | Recall |
|---|---|---|---|---|---|
| 1a | Order-to-trade ratio, absolute threshold | Excessive messaging | `xbar`, `select ... by` | **0.074** | 0.214 |
| 1b | Order-to-trade ratio, participant's own baseline | Excessive messaging | `cross`, `lj`, `med` | **1.000** | 0.214 |
| 2 | Spoofing / layering | Orders placed to be seen, not filled | **`aj`** (as-of join) | 0.308 | 0.545 |
| 3a | Self-match | Trades with no change in beneficial ownership | `select ... where` | 1.000 | 1.000 |
| 3b | Reciprocal pair (matched orders) | The same, through a second account | `ij`, self-join on flow | 1.000 | 0.714 |
| 3 | 3a ∪ 3b | The wash family | — | 1.000 | 0.833 |
| 4 | Quote stuffing | Message bursts that degrade others' latency | **`wj1`** (window join) | 0.750 | 1.000 |

**The line worth reading is 1a → 1b.** Same rule, same recall, 75 false positives down to zero — and
the change was not to the threshold, it was to the question. v1 asks whether a participant's
cancellation rate is high, which for a market maker is permanently yes; every one of its 75 false
positives is one of the two market makers in the data. v2 asks whether their message rate is abnormal
*for them*. Without labelled ground truth these are two plausible queries and there is nothing to
choose between them — which is the entire argument for Layer 2.

Two other results are worth stating because they are negative:

- **Rule 1 cannot see spoofing at any threshold** (recall 0.00 on spoofing and layering, 1.00 on
  stuffing). A spoofer sending four messages a minute is invisible to a rate metric. Rule 2 exists as
  a different instrument, not a better number.
- **Neither wash rule works alone.** 3a cannot see a second account; 3b cannot see self-matching. Rules
  belong to suites, and the suite is what should be scored.

Each rule ships with a note on **what its threshold is, why, and where it fails**:
[rule 1](docs/rule1-order-to-trade-ratio.md) · [rule 2](docs/rule2-spoofing-layering.md) ·
[rule 3](docs/rule3-wash-trading.md) · [rule 4](docs/rule4-quote-stuffing.md).

---

## Layout

```
q/       01 real-tape baseline · 02 loader + evaluation harness · 03-06 rules · 07 scoring
tools/   prep_trades.py (Layer 1) · gen_orders.py (Layer 2) · eval_reference.py (cross-check)
data/    gitignored; regenerate with the commands below
docs/    one note per rule, plus the synthetic-data and evaluation methodology
```

---

## Reproducing

```bash
# Layer 1 — one day of real Binance USDⓈ-M futures trades (public, no auth)
curl -O https://data.binance.vision/data/futures/um/daily/trades/BTCUSDT/BTCUSDT-trades-2026-08-25.zip
unzip BTCUSDT-trades-2026-08-25.zip -d data/raw/
python3 tools/prep_trades.py data/raw/BTCUSDT-trades-2026-08-25.csv data/work/trades.csv
rlwrap q q/01_load_and_bars.q

# Layer 2 — labelled synthetic order flow, calibrated on the hour above
python3 tools/gen_orders.py --seed 42

# Layer 3 — the rules and their evaluation
rlwrap q q/run_all.q
python3 tools/eval_reference.py    # same metrics, computed independently
```

kdb+ Personal Edition is free: https://code.kx.com/q/learn/install/

---

## Status

Layers 1–3 written. Rules, evaluation harness and per-rule notes complete.

✅ **`q q/run_all.q` runs end to end on kdb+ 5.0** (`.z.K` 5f, 2026.07.23 build). Its output matches
`tools/eval_reference.py` — which implements the same rules and the same scoring independently in
Python — to every digit in the table above, including the finding that all 75 of rule 1a's false
positives are the two market makers (MM01 38, MM02 37).

Two q reserved-word collisions were fixed to get there: `mins` (running minimum) and `ss` (string
search) had been used as a variable and a function parameter.
