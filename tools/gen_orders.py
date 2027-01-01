#!/usr/bin/env python3
"""Layer 2 · labelled synthetic order-flow generator.

Calibrates a per-second mid-price path from the Layer 1 real trades (Binance
BTCUSDT ticks), simulates an order book along that path — placements,
cancellations, executions — and injects labelled abuse episodes into it.

Why synthesise at all: public data contains no order events (no orderID, no
cancellations, no participant IDs), and all four classic surveillance rules need
exactly those fields. Scenario testing is the standard method at surveillance
vendors and consultancies: real abuse is rare, unlabelled and mostly unproven, so
without known ground truth there is no way to calibrate alert thresholds.

Output (data/work/):
  orders.csv  order event stream   time,seq,orderID,participant,sym,side,evt,price,qty
              evt: N=new A=amend C=cancel F=fill
  execs.csv   execution reports    time,seq,matchID,price,qty,buyOrderID,sellOrderID,
                                   buyParticipant,sellParticipant,aggressor
  labels.csv  ground-truth ledger  episodeID,scenario,participant,startTime,endTime,note
  book.csv    per-second snapshot  time,side,depthQty,depthOrders
              depth = resting qty/count within mid +/-3 sigma (non-bona-fide orders
              included -- being seen is the whole point of them)

Stated honestly: the injected non-bona-fide orders (the spoofing / layering /
quote stuffing placements) are explicitly excluded from matching and never trade.
That is not a conclusion the model infers; it is the behavioural definition of
"cancelled before the price reaches it" -- it is ground truth, not a finding.

Run:
  python3 tools/gen_orders.py --trades data/work/trades_1h.csv --out data/work --seed 42
"""

import argparse
import csv
import datetime as dt
import random
from collections import defaultdict

TICK = 0.1
SYM = "BTCUSDT"
QUEUE_FILL_P = 0.10   # the price reaching your level != you get filled: you are
                      # still in the queue with volume ahead of you. Without this
                      # layer market makers fill at ~40% and the cancellation
                      # rate becomes fiction.

MM = ["MM01", "MM02"]                       # market makers: high cancel rate, legitimate. Rule 1's false positives
RETAIL = [f"P{i:02d}" for i in range(1, 26)]  # ordinary participants
SPOOFERS = ["SPOOF01", "SPOOF02"]
WASH_SELF = "WASH01"                        # self-match
WASH_PAIR = ("WASH02", "WASH03")            # matched orders (each other's counterparty, net position ~0)
STUFFER = "STUFF01"


# ------------------------------------------------------------ calibration

def load_mid_path(path):
    """Take the last trade price of each second from the real ticks as the
    simulation's mid-price path."""
    per_sec = {}
    qtys = []
    with open(path, newline="") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            per_sec[row[0][:19]] = float(row[1])   # "2026.08.25D12:00:00"
            qtys.append(float(row[2]))
    secs = sorted(per_sec)
    start = dt.datetime.strptime(secs[0], "%Y.%m.%dD%H:%M:%S")
    qtys.sort()
    path = [per_sec[s] for s in secs]
    # sigma = mean absolute per-second price change. Order distances must be
    # scaled by it, or "5 ticks off the touch" means "filled immediately" on BTC
    # and the market makers' cancellation rate becomes useless.
    sigma = sum(abs(path[i + 1] - path[i]) for i in range(len(path) - 1)) / max(1, len(path) - 1)
    return start, path, qtys[len(qtys) // 2], sigma


# ------------------------------------------------------------------ core

class Sim:
    def __init__(self, start, mid, med_qty, sigma, rng):
        self.start = start
        self.mid = mid
        self.med_qty = med_qty
        self.sigma = sigma            # mean absolute per-second move; the yardstick for every order distance
        self.rng = rng
        self.events = []      # (t, orderID, participant, side, evt, price, qty)
        self.execs = []       # (t, matchID, price, qty, bOid, sOid, bP, sP, aggressor)
        self.labels = []      # (scenario, participant, t0, t1, note)
        self.books = []       # (t, side, depthQty, depthOrders)
        self.resting = {}     # orderID -> dict
        self.next_oid = 1
        self.next_mid = 1

    # -- primitives ----------------------------------------------
    def new_order(self, t, who, side, price, qty, nonbona=False, rest=True):
        oid = self.next_oid
        self.next_oid += 1
        self.events.append((t, oid, who, side, "N", round(price, 1), round(qty, 4)))
        if rest:
            self.resting[oid] = dict(who=who, side=side, price=price, qty=qty,
                                     t=t, nonbona=nonbona)
        return oid

    def cancel(self, t, oid):
        o = self.resting.pop(oid, None)
        if o is None:
            return
        self.events.append((t, oid, o["who"], o["side"], "C",
                            round(o["price"], 1), round(o["qty"], 4)))

    def fill(self, t, price, qty, b_oid, s_oid, b_who, s_who, aggressor):
        mid_ = self.next_mid
        self.next_mid += 1
        q = round(qty, 4)
        p = round(price, 1)
        self.events.append((t, b_oid, b_who, "B", "F", p, q))
        self.events.append((t, s_oid, s_who, "S", "F", p, q))
        self.execs.append((t, mid_, p, q, b_oid, s_oid, b_who, s_who, aggressor))

    def label(self, scenario, who, t0, t1, note):
        self.labels.append((scenario, who, t0, t1, note))

    # -- benign flow ---------------------------------------------
    def size(self, scale=1.0, sd=1.1):
        """sd is the lognormal shape. Market makers use a narrow distribution
        (standard clip sizes), retail a wide one."""
        return max(0.001, self.rng.lognormvariate(0, sd) * self.med_qty * scale)

    def snapshot(self, t, mid):
        """Per-second book snapshot: resting qty within mid +/-3 sigma (the near-touch
        band). This is rule 2's denominator."""
        agg = {"B": [0.0, 0], "S": [0.0, 0]}
        for o in self.resting.values():
            if abs(o["price"] - mid) <= 3 * self.sigma:
                a = agg[o["side"]]
                a[0] += o["qty"]
                a[1] += 1
        for side in ("B", "S"):
            self.books.append((t, side, round(agg[side][0], 4), agg[side][1]))

    def px(self, mid, side, k):
        """An order price k sigma away from mid, rounded to the tick, at least one tick."""
        off = max(TICK, round(k * self.sigma / TICK) * TICK)
        return mid - off if side == "B" else mid + off

    def benign_second(self, sec, mid):
        rng = self.rng
        # market makers: quote both sides, close to the touch, short-lived
        for who in MM:
            for _ in range(rng.randint(8, 14)):
                for side in ("B", "S"):
                    self.new_order(sec + rng.random(), who, side,
                                   self.px(mid, side, rng.uniform(0.15, 8.0)),
                                   self.size(2.0, sd=0.55))
        # ordinary participants: occasional orders, placed further out
        for who in RETAIL:
            if rng.random() < 0.30:
                side = "B" if rng.random() < 0.5 else "S"
                self.new_order(sec + rng.random(), who, side,
                               self.px(mid, side, rng.uniform(0.2, 15.0)), self.size())

    def benign_cancels(self, sec):
        rng = self.rng
        for oid, o in list(self.resting.items()):
            if o["nonbona"]:
                continue                              # episodes cancel their own
            age = sec - o["t"]
            hazard = 0.30 if o["who"] in MM else 0.04
            if age > 0.5 and rng.random() < hazard:
                self.cancel(sec + rng.random(), oid)

    def match(self, sec, mid):
        """Fill resting orders the price has crossed. A random participant is picked as
        the aggressor and sends a marketable order to take it."""
        rng = self.rng
        crossed = [oid for oid, o in self.resting.items()
                   if not o["nonbona"]
                   and ((o["side"] == "B" and o["price"] >= mid)
                        or (o["side"] == "S" and o["price"] <= mid))]
        for oid in crossed:
            if rng.random() > QUEUE_FILL_P:
                continue                     # further back in the queue; not this second
            o = self.resting.pop(oid)
            t = sec + rng.random()
            agg_side = "S" if o["side"] == "B" else "B"
            agg = rng.choice(RETAIL + MM)
            while agg == o["who"]:
                agg = rng.choice(RETAIL + MM)
            agg_oid = self.new_order(t, agg, agg_side, o["price"], o["qty"], rest=False)
            b_oid, b_who = (oid, o["who"]) if o["side"] == "B" else (agg_oid, agg)
            s_oid, s_who = (oid, o["who"]) if o["side"] == "S" else (agg_oid, agg)
            self.fill(t + 0.001, o["price"], o["qty"], b_oid, s_oid, b_who, s_who, agg_side)

    # -- episodes ------------------------------------------------
    def ep_spoof(self, sec, mid):
        """A large non-bona-fide order pushes the price, a genuine trade happens on the
        other side, then the order is cancelled."""
        rng = self.rng
        who = SPOOFERS[0]
        side, opp = ("B", "S") if rng.random() < 0.5 else ("S", "B")
        # It has to sit close to the touch to have any visual impact; that is the
        # point of spoofing. The range overlaps the benign quotes deliberately --
        # without the overlap, "distance from the touch" would separate the two
        # classes perfectly and precision would be an artefact of the generator.
        k = rng.uniform(0.2, 0.9)
        px = self.px(mid, side, k)
        t0 = sec + rng.random() * 0.2
        oid = self.new_order(t0, who, side, px, self.size(30.0, sd=0.5), nonbona=True)
        # the genuine trade on the other side (lifts a benign resting order, or
        # sends its own marketable order)
        t_trade = t0 + rng.uniform(1.0, 4.0)
        self.genuine_aggress(t_trade, who, opp, mid)
        t1 = t_trade + rng.uniform(1.5, 8.0)
        self.cancel(t1, oid)
        self.label("spoofing", who, t0, t1,
                   f"large non-bona-fide {side}-side order {k:.1f} sigma off the touch, cancelled after a genuine trade on the other side")

    def ep_layer(self, sec, mid):
        """Several layers of non-bona-fide orders on one side, a genuine trade on the
        other, then the whole layer is pulled."""
        rng = self.rng
        who = SPOOFERS[1]
        side, opp = ("B", "S") if rng.random() < 0.5 else ("S", "B")
        n = rng.randint(5, 8)
        t0 = sec + rng.random() * 0.3
        oids = []
        for k in range(n):
            oids.append(self.new_order(t0 + 0.05 * k, who, side,
                                       self.px(mid, side, 0.15 * (k + 1)),
                                       self.size(10.0, sd=0.5), nonbona=True))
        t_trade = t0 + rng.uniform(1.5, 4.0)
        self.genuine_aggress(t_trade, who, opp, mid)
        t1 = t_trade + rng.uniform(2.0, 10.0)
        for k, oid in enumerate(oids):
            self.cancel(t1 + 0.03 * k, oid)
        self.label("layering", who, t0, t1 + 0.03 * n,
                   f"{n} non-bona-fide {side}-side layers, whole layer pulled after a genuine trade on the other side")

    def genuine_aggress(self, t, who, side, mid):
        """Send a marketable order lifting the best benign order on the other side; if
        there is none, synthesise a counterparty."""
        rng = self.rng
        want = "S" if side == "B" else "B"
        cands = [(oid, o) for oid, o in self.resting.items()
                 if o["side"] == want and not o["nonbona"] and o["who"] != who]
        if cands:
            oid, o = min(cands, key=lambda x: abs(x[1]["price"] - mid))
            self.resting.pop(oid)
            px, qty, cp = o["price"], o["qty"], o["who"]
        else:
            oid, px, qty, cp = None, mid, self.size(), rng.choice(RETAIL)
        agg_oid = self.new_order(t, who, side, px, qty, rest=False)
        if oid is None:
            oid = self.new_order(t - 0.002, cp, want, px, qty, rest=False)
        b_oid, b_who = (agg_oid, who) if side == "B" else (oid, cp)
        s_oid, s_who = (agg_oid, who) if side == "S" else (oid, cp)
        self.fill(t + 0.001, px, qty, b_oid, s_oid, b_who, s_who, side)

    def ep_wash_self(self, sec, mid):
        """Self-match: the same participant on both sides."""
        rng = self.rng
        who = WASH_SELF
        t0 = sec + rng.random() * 0.2
        n = rng.randint(2, 5)
        for k in range(n):
            t = t0 + k * rng.uniform(0.5, 2.0)
            px = mid + TICK * rng.randint(-2, 2)
            qty = self.size(3.0)
            b = self.new_order(t, who, "B", px, qty, rest=False)
            s = self.new_order(t + 0.01, who, "S", px, qty, rest=False)
            self.fill(t + 0.02, px, qty, b, s, who, who, "S")
        self.label("wash", who, t0, t0 + n * 2.0, f"{n} self-matches, same participant on buy and sell")

    def ep_wash_pair(self, sec, mid):
        """Matched orders: two accounts acting as each other's counterparty, trading back
        and forth with a net position near zero. Rule 3a (self-match) cannot see it."""
        rng = self.rng
        a, b = WASH_PAIR
        t0 = sec + rng.random() * 0.2
        n = rng.randint(2, 4)
        for k in range(n):
            t = t0 + k * rng.uniform(1.0, 3.0)
            px = mid + TICK * rng.randint(-2, 2)
            qty = self.size(3.0)
            o1 = self.new_order(t, a, "B", px, qty, rest=False)
            o2 = self.new_order(t + 0.01, b, "S", px, qty, rest=False)
            self.fill(t + 0.02, px, qty, o1, o2, a, b, "S")
            o3 = self.new_order(t + 0.4, b, "B", px, qty, rest=False)
            o4 = self.new_order(t + 0.41, a, "S", px, qty, rest=False)
            self.fill(t + 0.42, px, qty, o3, o4, b, a, "S")
        for who in (a, b):
            self.label("wash_collusive", who, t0, t0 + n * 3.0 + 0.5,
                       "two accounts trading back and forth as each other's counterparty, equal both ways, net position ~0")

    def ep_stuff(self, sec, mid):
        """Quote stuffing: a flood of place/cancel pairs in a short interval, none of
        which trade."""
        rng = self.rng
        who = STUFFER
        t0 = sec + rng.random() * 0.1
        n = rng.randint(300, 700)
        span = rng.uniform(1.0, 2.5)
        for k in range(n):
            t = t0 + span * k / n
            side = "B" if k % 2 else "S"
            oid = self.new_order(t, who, side,
                                 self.px(mid, side, rng.uniform(3.0, 30.0)),
                                 self.size(0.5), nonbona=True)
            self.cancel(t + span * 0.4 / n, oid)
        self.label("stuffing", who, t0, t0 + span,
                   f"{n} place/cancel pairs within {span:.1f}s, no executions throughout")


# ------------------------------------------------------------ orchestration

def run(sim, n_eps):
    rng = sim.rng
    n_sec = len(sim.mid)
    # the seconds episodes occur in (keeping 60s clear at each end so window
    # aggregation has room)
    slots = rng.sample(range(60, n_sec - 60), sum(n_eps.values()))
    rng.shuffle(slots)
    plan = {}
    it = iter(slots)
    for name, k in n_eps.items():
        for _ in range(k):
            plan[next(it)] = name
    book = dict(spoofing=Sim.ep_spoof, layering=Sim.ep_layer, wash=Sim.ep_wash_self,
                wash_collusive=Sim.ep_wash_pair, stuffing=Sim.ep_stuff)
    for i, mid in enumerate(sim.mid):
        sim.snapshot(float(i), mid)      # snapshot at the top of the second: a new order sees the depth that existed before it arrived
        sim.benign_second(float(i), mid)
        sim.match(float(i), mid)
        sim.benign_cancels(float(i))
        if i in plan:
            book[plan[i]](sim, float(i), mid)
    # wind-down: cancel whatever is still resting in the final second, so the OTR
    # denominator is not distorted
    for oid in list(sim.resting):
        sim.cancel(float(n_sec) - 0.001, oid)


def fmt(start, t):
    d = start + dt.timedelta(seconds=t)
    return d.strftime("%Y.%m.%dD%H:%M:%S.") + f"{d.microsecond // 1000:03d}"


def write(sim, out):
    start = sim.start
    sim.events.sort(key=lambda e: e[0])
    sim.execs.sort(key=lambda e: e[0])

    with open(f"{out}/orders.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "seq", "orderID", "participant", "sym", "side", "evt",
                    "price", "qty"])
        for i, (t, oid, who, side, evt, px, qty) in enumerate(sim.events):
            w.writerow([fmt(start, t), i + 1, oid, who, SYM, side, evt, px, qty])

    with open(f"{out}/execs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "seq", "matchID", "price", "qty", "buyOrderID",
                    "sellOrderID", "buyParticipant", "sellParticipant", "aggressor"])
        for i, (t, m, px, qty, bo, so, bp, sp, ag) in enumerate(sim.execs):
            w.writerow([fmt(start, t), i + 1, m, px, qty, bo, so, bp, sp, ag])

    with open(f"{out}/labels.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["episodeID", "scenario", "participant", "startTime", "endTime",
                    "note"])
        for i, (sc, who, t0, t1, note) in enumerate(sorted(sim.labels,
                                                           key=lambda x: x[2])):
            w.writerow([i + 1, sc, who, fmt(start, t0), fmt(start, t1), note])

    with open(f"{out}/book.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "side", "depthQty", "depthOrders"])
        for t, side, dq, dn in sim.books:
            w.writerow([fmt(start, t), side, dq, dn])

    return len(sim.events), len(sim.execs), len(sim.labels), len(sim.books)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", default="data/work/trades_1h.csv")
    ap.add_argument("--out", default="data/work")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--minutes", type=int, default=0, help="run only the first N minutes (0 = all)")
    a = ap.parse_args()

    start, mid, med_qty, sigma = load_mid_path(a.trades)
    if a.minutes:
        mid = mid[: a.minutes * 60]
    rng = random.Random(a.seed)
    sim = Sim(start, mid, med_qty, sigma, rng)
    n_eps = dict(spoofing=12, layering=8, wash=10, wash_collusive=6, stuffing=5)
    run(sim, n_eps)
    ne, nx, nl, nb = write(sim, a.out)
    print(f"mid path {len(mid):,}s, median trade size {med_qty}, mean per-second move {sigma:.2f}")
    print(f"order events   {ne:,} -> {a.out}/orders.csv")
    print(f"executions     {nx:,} -> {a.out}/execs.csv")
    print(f"labelled eps   {nl:,} -> {a.out}/labels.csv")
    print(f"book snapshots {nb:,} -> {a.out}/book.csv")


if __name__ == "__main__":
    main()
