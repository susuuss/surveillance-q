# Rule 3 — Wash trading and matched orders

**File:** `q/05_rule3_wash.q` · **Targets:** `wash` (3a), `wash_collusive` (3b)

Trades that transfer no beneficial ownership. Used to manufacture volume, to paint a price, or to
generate the appearance of interest. In crypto this is the resident pathology of the industry rather
than an exotic edge case, which is why it is split into two rules here rather than one.

## 3a — self-match

```q
select from execs where buyParticipant = sellParticipant
```

No threshold, because there is no judgement to make. Both sides of the trade are the same account.

**Precision 1.000, recall 1.000 on `wash`. Recall 0.000 on `wash_collusive`.**

The perfect score is not a result. It is a restatement of the data: the generator labels exactly the
episodes that satisfy this predicate. It is in the repository as a control — a rule whose metrics are
known in advance is how you check that the evaluation harness is wired up correctly.

## 3b — reciprocal flow between accounts

Opening a second account defeats 3a completely. What survives is the shape of the flow: A sells to B,
B sells back to A, the sizes match, and neither ends up with a position.

| Condition | Value |
|---|---|
| Both directions traded | `n >= 2` and `nBack >= 2` in the window |
| Net ≈ 0 | `abs(qty - qtyBack) < 5% of (qty + qtyBack)` |
| Counterparty concentration | pair volume > 30% of **each** side's total volume that minute |

The concentration test is what separates this from market making. A market maker also trades both
directions and also ends the minute close to flat — but against everybody. Two accounts running a wash
scheme trade almost exclusively with each other. Without this condition the rule produces 59 false
positives, all market makers; with it, zero.

**Precision 1.000, recall 0.714 on `wash_collusive`.**

## 3a + 3b together

Neither rule covers the family: 3a cannot see a second account, and 3b cannot see self-matching at all
(self-trades are excluded from the flow table by construction). The union is reported separately:

**Precision 1.000, recall 0.833 across `wash` + `wash_collusive`.**

This is the case for evaluating a *suite* rather than a rule. Reported individually, 3b's 0.714 looks
like a weak rule; what it actually is, is half of a complete one.

## Known limits

- Three or more accounts in a ring defeat 3b — the flow is A→B→C→A and no pair is reciprocal. Detecting
  that is a cycle search on the participant graph, not a pairwise join.
- The 30% concentration floor is calibrated on a venue with 33 participants. On a real venue with
  thousands, legitimate concentration is lower and the threshold has to come down, which will cost
  precision.
- Common beneficial ownership across nominally separate accounts is a KYC join this data does not have.
  In production that link is usually where wash cases are actually made.
