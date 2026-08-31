#!/usr/bin/env python3
"""Layer 2 · 带标签的合成订单流生成器。

用 Layer 1 的真实成交（Binance BTCUSDT 逐笔）校准出一条每秒中间价路径，
在这条路径上模拟一个撮合簿：挂单 / 撤单 / 成交，再往里注入**带标签**的滥用剧本。

为什么要合成：公开数据没有订单事件（没有 orderID、没有撤单、没有参与者 ID），
而四条经典监察规则全都需要这些字段。监察厂商和咨询公司的标准做法就是场景测试——
真实滥用稀少、无标签、大多未被证实，没有已知真值就无法校准告警阈值。

输出（data/work/）：
  orders.csv  订单事件流  time,seq,orderID,participant,sym,side,evt,price,qty
              evt: N=新单 A=改单 C=撤单 F=成交
  execs.csv   成交回报    time,seq,matchID,price,qty,buyOrderID,sellOrderID,
                          buyParticipant,sellParticipant,aggressor
  labels.csv  真值台账    episodeID,scenario,participant,startTime,endTime,note
  book.csv    每秒盘口快照 time,side,depthQty,depthOrders
              depth = 中间价 ±3σ 内的挂单量/挂单数（含非善意单——它们本来就是要被看见的）

⚠️ 诚实声明：被注入的非善意订单（spoofing / layering / quote stuffing 的挂单）
   在撮合环节被显式排除，它们永远不会成交。这不是模型推断出来的结论，
   而是「在价格走到之前就撤掉」这个行为定义本身——它是真值，不是发现。

跑法：
  python3 tools/gen_orders.py --trades data/work/trades_1h.csv --out data/work --seed 42
"""

import argparse
import csv
import datetime as dt
import random
from collections import defaultdict

TICK = 0.1
SYM = "BTCUSDT"
QUEUE_FILL_P = 0.10   # 价格走到你的价位 ≠ 你成交：你还在队列里，前面有量。
                      # 不建这一层，做市商的成交率会高到 40%，撤单率就假了。

MM = ["MM01", "MM02"]                       # 做市商：高撤单率，合规。规则1的假阳性来源
RETAIL = [f"P{i:02d}" for i in range(1, 26)]  # 普通参与者
SPOOFERS = ["SPOOF01", "SPOOF02"]
WASH_SELF = "WASH01"                        # 自成交
WASH_PAIR = ("WASH02", "WASH03")            # 对敲（互为对手方，净头寸≈0）
STUFFER = "STUFF01"


# ---------------------------------------------------------------- 校准

def load_mid_path(path):
    """从真实逐笔成交里抽出每秒最后成交价，作为模拟的中间价路径。"""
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
    # sigma = 每秒价格变动的平均绝对值。挂单距离必须按它缩放，
    # 否则「离盘口 5 跳」在 BTC 上等于「立刻成交」——做市商的撤单率会假到没法用。
    sigma = sum(abs(path[i + 1] - path[i]) for i in range(len(path) - 1)) / max(1, len(path) - 1)
    return start, path, qtys[len(qtys) // 2], sigma


# ---------------------------------------------------------------- 主体

class Sim:
    def __init__(self, start, mid, med_qty, sigma, rng):
        self.start = start
        self.mid = mid
        self.med_qty = med_qty
        self.sigma = sigma            # 每秒平均绝对价格变动，所有挂单距离的标尺
        self.rng = rng
        self.events = []      # (t, orderID, participant, side, evt, price, qty)
        self.execs = []       # (t, matchID, price, qty, bOid, sOid, bP, sP, aggressor)
        self.labels = []      # (scenario, participant, t0, t1, note)
        self.books = []       # (t, side, depthQty, depthOrders)
        self.resting = {}     # orderID -> dict
        self.next_oid = 1
        self.next_mid = 1

    # -- 基础动作 ------------------------------------------------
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

    # -- 良性流 --------------------------------------------------
    def size(self, scale=1.0, sd=1.1):
        """sd 是对数正态的形状。做市商用窄分布（标准手数），零售用宽分布。"""
        return max(0.001, self.rng.lognormvariate(0, sd) * self.med_qty * scale)

    def snapshot(self, t, mid):
        """每秒盘口快照：中间价 ±3σ 内的挂单量（近盘口带）。这是规则 2 的分母。"""
        agg = {"B": [0.0, 0], "S": [0.0, 0]}
        for o in self.resting.values():
            if abs(o["price"] - mid) <= 3 * self.sigma:
                a = agg[o["side"]]
                a[0] += o["qty"]
                a[1] += 1
        for side in ("B", "S"):
            self.books.append((t, side, round(agg[side][0], 4), agg[side][1]))

    def px(self, mid, side, k):
        """离中间价 k 倍 sigma 的挂单价，向 tick 取整，至少一跳。"""
        off = max(TICK, round(k * self.sigma / TICK) * TICK)
        return mid - off if side == "B" else mid + off

    def benign_second(self, sec, mid):
        rng = self.rng
        # 做市商：双边挂满、贴近盘口、寿命短
        for who in MM:
            for _ in range(rng.randint(8, 14)):
                for side in ("B", "S"):
                    self.new_order(sec + rng.random(), who, side,
                                   self.px(mid, side, rng.uniform(0.15, 8.0)),
                                   self.size(2.0, sd=0.55))
        # 普通参与者：偶发挂单，挂得更远
        for who in RETAIL:
            if rng.random() < 0.30:
                side = "B" if rng.random() < 0.5 else "S"
                self.new_order(sec + rng.random(), who, side,
                               self.px(mid, side, rng.uniform(0.2, 15.0)), self.size())

    def benign_cancels(self, sec):
        rng = self.rng
        for oid, o in list(self.resting.items()):
            if o["nonbona"]:
                continue                              # 剧本自己负责撤
            age = sec - o["t"]
            hazard = 0.30 if o["who"] in MM else 0.04
            if age > 0.5 and rng.random() < hazard:
                self.cancel(sec + rng.random(), oid)

    def match(self, sec, mid):
        """价格穿过的挂单成交。主动方随机挑一个参与者，发一张可成交单吃掉它。"""
        rng = self.rng
        crossed = [oid for oid, o in self.resting.items()
                   if not o["nonbona"]
                   and ((o["side"] == "B" and o["price"] >= mid)
                        or (o["side"] == "S" and o["price"] <= mid))]
        for oid in crossed:
            if rng.random() > QUEUE_FILL_P:
                continue                     # 排在队列后面，这一秒没轮到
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

    # -- 剧本 ----------------------------------------------------
    def ep_spoof(self, sec, mid):
        """大额非善意买单推价，另一侧真实卖出，随后撤单。"""
        rng = self.rng
        who = SPOOFERS[0]
        side, opp = ("B", "S") if rng.random() < 0.5 else ("S", "B")
        # 贴近盘口才有视觉冲击，这是 spoofing 的要点。区间与良性报价**故意重叠**——
        # 不重叠的话「离盘口多远」这个特征会把两类完美分开，precision 就成了生成器的产物。
        k = rng.uniform(0.2, 0.9)
        px = self.px(mid, side, k)
        t0 = sec + rng.random() * 0.2
        oid = self.new_order(t0, who, side, px, self.size(30.0, sd=0.5), nonbona=True)
        # 反向的真实成交（吃掉一张良性挂单，或自己走一张可成交单）
        t_trade = t0 + rng.uniform(1.0, 4.0)
        self.genuine_aggress(t_trade, who, opp, mid)
        t1 = t_trade + rng.uniform(1.5, 8.0)
        self.cancel(t1, oid)
        self.label("spoofing", who, t0, t1,
                   f"{side} 侧大额非善意挂单，离盘口 {k:.1f} sigma，反向真实成交后撤单")

    def ep_layer(self, sec, mid):
        """一侧铺多档假单，反向真实成交，然后整层撤掉。"""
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
                   f"{side} 侧 {n} 档假单，反向真实成交后整层撤")

    def genuine_aggress(self, t, who, side, mid):
        """发一张可成交单，吃掉对面最优的良性挂单；没有就凭空对一张。"""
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
        """自成交：同一参与者两边都是自己。"""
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
        self.label("wash", who, t0, t0 + n * 2.0, f"{n} 笔自成交，买卖两侧同一参与者")

    def ep_wash_pair(self, sec, mid):
        """对敲：两个账户互为对手方，来回打，净头寸≈0。规则3a（自成交）抓不到。"""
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
                       "两账户互为对手方来回成交，双向等量、净头寸≈0")

    def ep_stuff(self, sec, mid):
        """报价轰炸：短时间内海量下撤，全部不成交。"""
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
                   f"{n} 组下撤，{span:.1f} 秒内，全程无成交")


# ---------------------------------------------------------------- 编排

def run(sim, n_eps):
    rng = sim.rng
    n_sec = len(sim.mid)
    # 剧本发生的秒（避开头尾各 60 秒，方便窗口聚合）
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
        sim.snapshot(float(i), mid)      # 快照取在本秒开头：新单看到的是它自己进场前的深度
        sim.benign_second(float(i), mid)
        sim.match(float(i), mid)
        sim.benign_cancels(float(i))
        if i in plan:
            book[plan[i]](sim, float(i), mid)
    # 收尾：剩下的挂单在最后一秒撤掉，别让 OTR 分母失真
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
    ap.add_argument("--minutes", type=int, default=0, help="只跑前 N 分钟（0=全量）")
    a = ap.parse_args()

    start, mid, med_qty, sigma = load_mid_path(a.trades)
    if a.minutes:
        mid = mid[: a.minutes * 60]
    rng = random.Random(a.seed)
    sim = Sim(start, mid, med_qty, sigma, rng)
    n_eps = dict(spoofing=12, layering=8, wash=10, wash_collusive=6, stuffing=5)
    run(sim, n_eps)
    ne, nx, nl, nb = write(sim, a.out)
    print(f"中间价路径 {len(mid):,} 秒，成交中位数 {med_qty}，每秒平均波动 {sigma:.2f}")
    print(f"订单事件 {ne:,} -> {a.out}/orders.csv")
    print(f"成交回报 {nx:,} -> {a.out}/execs.csv")
    print(f"标签剧本 {nl:,} -> {a.out}/labels.csv")
    print(f"盘口快照 {nb:,} -> {a.out}/book.csv")


if __name__ == "__main__":
    main()
