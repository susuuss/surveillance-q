# Rule 2 — Spoofing and layering

**File:** `q/04-rule2-spoofing.q` · **Targets:** `spoofing`, `layering` · **q feature:** `aj`

## The behaviour

An order placed to be seen, not to be filled. The operator posts size on one side to move the price
toward where they want it, executes genuinely on the other side, and cancels the display before it can
trade. Layering is the same intent spread across several price levels.

Posting a large order is not abuse. Posting it to induce someone else's execution is. The rule has to
carry that distinction, and a size threshold alone cannot.

## Conditions

An order is a candidate when **all** of these hold:

| Condition | Value | Why |
|---|---|---|
| Never executed | `filledQty = 0` | Non-bona-fide by definition |
| Cancelled, not expired | `not null tCancel` | The operator withdrew it |
| Short-lived | `ttl < 30s` | Display, not a resting interest |
| Large in absolute terms | `qty > 10 × market median new-order size` | Market-wide median, not the participant's own — a participant who always posts large would otherwise raise their own denominator and disappear |
| Large relative to what is visible | `qty > 15% of near-touch depth on its side` | The measure of whether it could actually move anyone |

and then one confirmation:

- **The same participant executed on the opposite side while the order was live.** This is the line
  between spoofing and changing your mind.

## Why `aj` is required, not decorative

The depth condition needs the state of the book *at the instant the order was placed*, per side. That
is an as-of join and nothing else: exact match on `side`, then backwards in time to the most recent
snapshot.

```q
bk:update `p#side from `side`time xasc book
lifeD:aj[`side`time; `side`time xasc update time:tPlace from life; bk]
```

Snapshots are stamped at the top of each second, so an order placed at 12:04:07.318 joins to the
12:04:07.000 snapshot — the depth **before it arrived**. Otherwise a large order inflates the
denominator it is being measured against.

## Results

**Precision 0.308, recall 0.545** (12 true / 27 false / 10 missed, participant-minutes).

Recall splits: `spoofing` 0.67, `layering` 0.40.

Layering is worse because the size test is applied per order. A layering episode is 5–8 medium orders
whose *aggregate* is large; several fall below 10× median individually. A production rule would
aggregate by participant-side-window before testing size — the honest reading is that this rule is a
spoofing rule that partially generalises, not a layering rule.

False positives are ordinary participants (`P24`, `P10`, `P16`, …) whose order sizes are drawn from a
wide distribution, occasionally posting something large near the touch, cancelling it, and happening
to trade the other way in the same few seconds. No market makers appear: their clip sizes are narrow,
so they never clear the 10× test. That is the intended behaviour of the size condition and the reason
it is expressed against a market-wide median.

## Known limits

- Precision 0.31 means two out of three alerts are wrong. That is roughly the right order of magnitude
  for a real spoofing rule pre-triage, and it is why surveillance teams are large.
- No price-impact condition. A real rule would also require the mid to have moved toward the operator
  during the order's life; that turns the pattern into evidence of intent and would cut the false
  positives materially.
- The 30-second life cap is arbitrary and untested against a sweep. It should be a parameter with a
  sensitivity curve.
