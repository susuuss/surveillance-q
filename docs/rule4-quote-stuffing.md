# Rule 4 — Quote stuffing

**File:** `q/06-rule4-stuffing.q` · **Targets:** `stuffing` · **q feature:** `wj1`

## The behaviour

Flooding the venue with orders and cancellations that are not intended to trade, in order to load the
matching engine and other participants' market data handlers — manufacturing latency for everyone
else and an advantage for yourself.

## Conditions

Rolling 10-second window per participant:

- more than **600 messages** in the window, and
- **zero fills** in the window.

600 is set from the data: benign market makers peak around 505 messages per 10s, the stuffing bursts
reach 1,358. The zero-fill condition carries most of the weight — a participant genuinely working
orders at that rate is executing something.

## Why `wj1` and not `wj`

Both are window joins. The difference is what happens at the window boundary:

- `wj` includes the last record *before* the window opens. That is quote semantics: at the start of an
  interval you need a prevailing price, so the most recent quote is carried in.
- `wj1` considers only records falling inside the window.

Counting messages is not quote semantics. Using `wj` here would add one stale second's messages to
every window — a systematic overcount that grows with how sparse the participant is. This is the kind
of distinction that does not show up as an error, only as numbers that are quietly wrong.

## Results

**Precision 0.750, recall 1.000** (6 true, 2 false).

Both false positives are market makers, one window each, at their busiest moment with no fill landing
inside the ten seconds. A production version would use a per-participant baseline in the same way as
rule 1 v2, rather than an absolute message count.

## Known limits

- 600 messages/10s is venue-specific and instrument-specific. It is not transferable; it is what this
  hour of this symbol looks like.
- Message rate alone does not establish intent. The regulatory question is whether the traffic was
  designed to degrade others' latency, and rate is only the first screen for that.
- Bursts shorter than the window are diluted. A 200ms burst of 400 messages does not clear a 10-second
  threshold, and a shorter window would take the market makers with it.
