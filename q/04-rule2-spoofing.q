/ ============================================================
/ 04 · Rule 2: spoofing / layering
/ What it catches: non-bona-fide orders — placed to be seen, not to be filled.
/         The typical shape: a large order on one side pushes the price the way
/         the operator wants, a genuine execution happens on the other side, then
/         the large order is cancelled, never having traded.
/ q feature used: aj (asof join) — kdb's signature verb, and a requirement here:
/         "how deep was the book at the instant this order was placed" can only
/         be answered by looking backwards in time to the nearest snapshot.
/ Threshold rationale: docs/rule2-spoofing-layering.md
/ ============================================================

/ ---------- Order lifecycle ----------
/ The event stream is one row per message; the rule needs one row per order.
newO:select orderID, participant, side, price, qty, tPlace:time from orders where evt=`N
cxlO:select tCancel: last time by orderID from orders where evt=`C
filO:select filledQty: sum qty by orderID from orders where evt=`F

life:newO lj cxlO
life:life lj filO
life:update filledQty: 0f^filledQty, ttl: tCancel - tPlace from life

/ ---------- aj: how deep was the near book on this side at placement time ----------
/ A two-column asof join: match exactly on side, then look backwards on time to
/ the nearest snapshot. Snapshots are stamped at the top of each second, so the
/ order sees the depth that existed before it arrived — without that, a large
/ order counts itself in the denominator and dilutes its own share.
bk:`side`time xasc book
bk:update `p#side from bk                     / aj needs the right table sorted on the join columns; `p# on the first is fastest

lifeT:`side`time xasc update time: tPlace from life
lifeD:aj[`side`time; lifeT; bk]

/ ---------- Candidates ----------
/ medQ uses the median new-order size across the whole market, not the
/ participant's own: using their own is easy to evade, since habitually placing
/ large orders raises their own median.
medQ: med exec qty from orders where evt=`N

cand:select from lifeD where
    filledQty = 0,                            / never traded at all
    not null tCancel,                         / withdrawn, not left to expire
    ttl < 0D00:00:30,                         / short-lived
    qty > 10 * medQ,                          / materially larger than the market median
    depthQty > 0,
    qty > 0.15 * depthQty                     / one order is 15% of near-book depth on its side

/ ---------- Confirmation: the same participant really did trade the other side before cancelling ----------
/ This is the line between spoofing and simply changing your mind: placing an
/ order is not an offence, using one to draw out a counterparty's execution is.
fillEvt:select time, participant, side from orders where evt=`F
oppTraded:{[p;s;t0;t1] 0 < count select from fillEvt where participant=p, side<>s, time within (t0;t1)}
cand:update opp: oppTraded'[participant; side; tPlace; tCancel] from cand

r2:distinct select participant, win: W xbar tPlace from cand where opp

show "rule 2 candidate orders ", (string count cand), ", of which traded the opposite side ", (string count select from cand where opp), " -> ", (string count r2), " alert cells"
