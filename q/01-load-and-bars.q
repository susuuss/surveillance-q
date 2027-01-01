/ ============================================================
/ 01 · Load real trades + the first surveillance metric
/ Data:  Binance public futures tick trades, BTCUSDT 2026-08-25 (UTC)
/ Run:   rlwrap q q/01-load-and-bars.q
/ ============================================================

/ ---------- Load ----------
/ 0: reads a file into a table. ("PFFFS";enlist",") is column types + delimiter:
/   P=timestamp  F=float  F=float  F=float  S=symbol
/ This single step is kdb's headline claim: 5.74M CSV rows straight into an
/ in-memory column store.
trades:("PFFFS";enlist",") 0: `:data/work/trades_1h.csv

/ Take a look. In q, 5#t takes the first 5 rows (5 take t).
show 5#trades
show count trades

/ ---------- Mental model: a table is a flipped dictionary ----------
/ These two lines prove it. cols gives the column names; flip turns the table
/ into a "column name -> column data" dictionary.
show cols trades
show type trades                       / 98 = table

/ ---------- Per-minute aggregation (xbar) ----------
/ xbar floors a value to the nearest bucket. 0D00:01 is a one-minute timespan.
/   0D00:01 xbar 12:00:37.412  ->  12:00:00.000
/ This is the foundation of every time-series surveillance metric: it cuts
/ continuous time into windows that can be compared with each other.
bars:select
    open:      first price,
    high:      max   price,
    low:       min   price,
    close:     last  price,
    volume:    sum   qty,
    notional:  sum   notional,
    nTrades:   count i,                          / count i = rows in this bucket
    buyVol:    sum qty * side = `B,              / side=`B yields 0b/1b; multiplying gives a conditional sum
    sellVol:   sum qty * side = `S
  by minute: 0D00:01 xbar time
  from trades

/ Key step: in qSQL, any select with a by clause returns a keyed table, and a
/ keyed table in q is really a dictionary (type 99), not an ordinary table
/ (type 98). Indexing a dictionary with ` looks up a key rather than taking a
/ column, so bars`nTrades raises a type error.
/ 0! drops the key back into ordinary columns; everything downstream then
/ treats it as a plain table.
bars:0!bars

show 10#bars

/ ---------- Metric 1: aggressor imbalance ----------
/ (aggressive buy volume - aggressive sell volume) / total volume, in [-1, 1]
/ Surveillance reading: sustained one-sided imbalance with price moving the
/ same way is one of the signatures of momentum ignition.
bars:update imbalance: (buyVol - sellVol) % buyVol + sellVol from bars

/ ---------- Metric 2: abnormal trade count ----------
/ Median rather than mean: in surveillance the outliers are the thing we are
/ looking for, and a mean is dragged upwards by them while a median is not.
/ This is the default choice in practice.
medTrades: med bars`nTrades
bars:update rateFlag: nTrades > 3 * medTrades from bars

/ ---------- Output: suspicious minutes ----------
suspect:select minute, nTrades, volume, imbalance, ret: 10000 * (close - open) % open
  from bars where rateFlag

show "== minutes with trade count > 3x median (ret in basis points) =="
show suspect

/ Persist for the rules that follow
`:data/work/bars.csv 0: csv 0: bars
show "bars written -> data/work/bars.csv"
