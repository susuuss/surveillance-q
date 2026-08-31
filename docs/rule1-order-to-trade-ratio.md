# Rule 1 — Order-to-trade ratio and cancellation rate

**File:** `q/03_rule1_otr.q` · **Targets:** `spoofing`, `layering`, `stuffing`

## What it measures

Per participant, per minute: new orders, cancellations, fills, total messages. From those,
`otr = nNew / max(1, nFill)` and `cxlRate = nCxl / max(1, nNew)`.

This is the baseline metric in the KX trading-surveillance whitepaper, and it is the ratio MiFID II
RTS 9 obliges trading venues to monitor. Every surveillance stack has some version of it, usually
first.

## v1 — absolute thresholds

```
nNew >= 100, otr > 20, cxlRate > 0.9
```

Chosen the way these are normally chosen: a round number above what "normal" participants do. On this
dataset ordinary participants sit at OTR ≈ 2.4 and the abusers are far above it, so the threshold
looks defensible in isolation.

**Result: precision 0.074, recall 0.214.** 75 false positives, every one of them `MM01` or `MM02`.

## v2 — the participant's own baseline

```
nMsg >= 50, nMsg > 4 * max(1, median nMsg over all windows), cxlRate > 0.95
```

The median is taken over **all 60 windows including the ones where the participant sent nothing**.
That detail is the rule. An account active in six minutes out of sixty has a baseline near zero, so
any burst clears the bar; a market maker's baseline is high and flat, so nothing ever does.

**Result: precision 1.000, recall 0.214 — the same recall, zero false positives.**

## What this pair is actually for

v1 → v2 is the whole argument of this repository in one rule. The 75 false positives were not a
badly chosen number; they were a badly chosen question. "Is this participant's cancellation rate high"
has no good answer, because for a market maker the honest answer is yes, all day, every day. "Is this
participant's message rate abnormal *for them*" has an answer.

You cannot make that argument at all without labels. With an unlabelled alert list, v1 and v2 are two
plausible queries and there is nothing to choose between them.

## Known limits

- **Recall is 0.214 and cannot be much better.** Rule 1 sees `stuffing` perfectly (recall 1.00) and
  `spoofing`/`layering` not at all (recall 0.00). A spoofer who sends four messages a minute is
  invisible to a message-rate rule, whatever the threshold. That is why rule 2 exists — not as an
  improvement on rule 1, but as a different instrument.
- The 4× multiplier and the 0.95 cancellation floor are tuned on 60 windows of one hour. A production
  version would use a trailing baseline over weeks and a peer group, not the participant's own day.
- A patient abuser who keeps message rates flat defeats v2 by construction.
