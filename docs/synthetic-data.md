# Layer 2 — the labelled synthetic order flow

## Why synthesise at all

Public exchange data does not contain order events. Binance publishes trades and periodic depth
snapshots; it does not publish placements, cancellations, order IDs, or participant IDs. Every
classic market abuse scenario needs at least one of those fields, so Layer 1 alone cannot support a
single one of the four rules.

The alternative to synthesising is not "use real abuse data" — that does not exist in a usable form.
Real abuse is rare, unlabelled, and mostly unproven; a venue's own case files are a handful of
confirmed episodes per year, under legal privilege. This is why scenario testing is what surveillance
vendors, consultancies and regulators actually do: you cannot calibrate an alert threshold without
episodes of known ground truth.

## What the generator does

`tools/gen_orders.py` builds a one-hour venue on top of Layer 1:

1. **Calibration.** The per-second mid-price path is the last traded price of real BTCUSDT futures on
   2026-08-25, 12:00–13:00 UTC. `sigma` — the mean absolute per-second price change, **3.82** on this
   day — becomes the yardstick for every quote distance in the simulation. Median trade size comes
   from the same tape.
2. **A quasi-matching engine.** Resting limit orders are filled when the price path crosses them,
   subject to a queue-position probability (`QUEUE_FILL_P = 0.10`): price reaching your level is not
   the same as your order trading, because there is size ahead of you. Without that layer, market
   makers fill on ~40% of their quotes and their cancellation rate — the thing rule 1 measures — is
   fiction.
3. **Participants.** 2 market makers quoting narrow clips at 0.15–8σ with a 0.30/s cancel hazard,
   25 ordinary participants quoting wider and slower, and one actor per abuse scenario.
4. **Injected episodes**, each written to `labels.csv` with participant and time bounds.

| Scenario | Episodes | Behaviour |
|---|---|---|
| `spoofing` | 12 | One large non-bona-fide order near the touch; a genuine execution on the other side; cancel |
| `layering` | 8 | 5–8 non-bona-fide orders across successive levels on one side, then the same pattern |
| `wash` | 10 | Self-match: the same participant on both sides of the trade |
| `wash_collusive` | 6 | Two accounts trading back and forth, equal size each way, net position ≈ 0 |
| `stuffing` | 5 | 300–700 place/cancel pairs in 1–2.5s, far from the touch, never executing |

## The benign market maker is the point

`MM01`/`MM02` are not scenery. They run an order-to-trade ratio around 25 and cancel 96% of what they
send — entirely legitimately. Any surveillance dataset without a participant like that will make an
absolute-threshold cancellation rule look excellent, and it is not. Half the results in
[evaluation.md](evaluation.md) exist because these two are in the data.

## What is true by construction, and therefore not evidence

Stated plainly, because it is the first thing a reviewer should ask:

- **Injected non-bona-fide orders never execute.** They are excluded from the matching engine. This is
  the definition of the behaviour being modelled — an order cancelled before the price reaches it —
  not a finding about it. Any rule conditioned on "never filled" inherits that certainty.
- **Benign and abusive quote distances overlap on purpose.** Market makers quote at 0.15–8σ and spoof
  orders sit at 0.2–0.9σ. An earlier version had no overlap, and a distance-to-touch filter separated
  the two classes almost perfectly — a property of the generator, not of markets. The overlap is what
  makes rule 2's precision (0.31) informative rather than decorative.
- **The synthetic venue is thinner than the real tape.** ~391k order events produce ~11k trades in an
  hour, against 292k real trades in the same hour. The object of study is order events, not volume.
- **One actor per scenario.** Participant identity is therefore a perfect predictor of scenario for an
  observer who peeks. Nothing in `q/` reads `participant` against the label set; the evaluation in
  `q/07-evaluate.q` is the only place labels are touched.

## Determinism

`--seed 42` fixes everything. Same seed, same 390,862 events, same 47 episodes, same metrics.
