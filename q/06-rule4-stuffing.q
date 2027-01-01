/ ============================================================
/ 06 · Rule 4: quote stuffing
/ What it catches: a flood of orders and cancellations in a short interval, whose
/         purpose is not execution but congesting the matching engine and other
/         participants' market data feeds, manufacturing a latency advantage.
/ q feature used: wj1 (window join) — every row has to look 5 seconds either
/         side, which is exactly why window join exists; written as a self-join
/         it would be an order of magnitude slower.
/ Threshold rationale: docs/rule4-quote-stuffing.md
/ ============================================================

S:0D00:00:01

rate:0!select nMsg: count i, nFill: sum evt=`F
  by participant, time: S xbar time
  from orders

rate:`participant`time xasc rate
rate:update `p#participant from rate         / window join needs the right table sorted on the join columns

/ A 10-second rolling window. wj1 rather than wj:
/   wj  also pulls in the last record before the window opens (quote semantics:
/       the start of an interval needs a prevailing price)
/   wj1 considers only records falling inside the window (count semantics: what
/       is wanted here is how many messages were sent in these 10 seconds)
/ The distinction is immaterial for quotes and systematically inflates counts
/ when the thing being counted is messages.
w:(rate[`time] - 0D00:00:05; rate[`time] + 0D00:00:05)
roll:wj1[w; `participant`time; rate; (rate; (sum;`nMsg); (sum;`nFill))]

r4:distinct select participant, win: W xbar time from roll where nMsg > 600, nFill = 0

show "rule 4 alerts ", (string count r4), " cells"
