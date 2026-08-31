#!/usr/bin/env python3
"""Layer 3 的参考实现：用 Python 重跑 q/03..07 的同一套规则和同一套评估。

存在的理由有两个，都不是「Python 比 q 好写」：
  1. **回归基准**。规则改了以后，q 的输出和这份的输出应当一致；不一致就是有人写错了。
  2. **可核对**。README/docs 里引用的 precision/recall 必须有人能在没有 kdb+ 的机器上复算。

⚠️ 这份是参考，不是产品。产品是 q/。两边的阈值必须手工保持同步——
   任何一边改了阈值而另一边没改，下面的对拍就会失败，这是有意的设计。

跑法：python3 tools/eval_reference.py
"""

import bisect
import csv
import datetime as dt
import statistics
from collections import Counter, defaultdict

W = dt.timedelta(minutes=1)


def ts(s):
    return dt.datetime.strptime(s[:23], "%Y.%m.%dD%H:%M:%S.%f")


def win(t):
    return t.replace(second=0, microsecond=0)


def load(d="data/work"):
    new, cxl, filled = {}, {}, defaultdict(float)
    fills = defaultdict(list)
    cell = defaultdict(Counter)
    sec = defaultdict(Counter)
    for r in csv.DictReader(open(f"{d}/orders.csv")):
        t, oid, p, e = ts(r["time"]), int(r["orderID"]), r["participant"], r["evt"]
        cell[(p, win(t))][e] += 1
        sec[(p, t.replace(microsecond=0))][e] += 1
        if e == "N":
            new[oid] = (t, p, r["side"], float(r["price"]), float(r["qty"]))
        elif e == "C":
            cxl[oid] = t
        elif e == "F":
            filled[oid] += float(r["qty"])
            fills[p].append((t, r["side"]))
    for p in fills:
        fills[p].sort()
    book = defaultdict(dict)
    for r in csv.DictReader(open(f"{d}/book.csv")):
        book[r["side"]][ts(r["time"]).replace(microsecond=0)] = float(r["depthQty"])
    execs = [(ts(r["time"]), r["buyParticipant"], r["sellParticipant"], float(r["qty"]))
             for r in csv.DictReader(open(f"{d}/execs.csv"))]
    truth = defaultdict(set)
    for r in csv.DictReader(open(f"{d}/labels.csv")):
        a, b = win(ts(r["startTime"])), win(ts(r["endTime"]))
        while a <= b:
            truth[r["scenario"]].add((r["participant"], a))
            a += W
    return new, cxl, filled, fills, cell, sec, book, execs, truth


def main():
    new, cxl, filled, fills, cell, sec, book, execs, truth = load()
    keys = {s: sorted(d) for s, d in book.items()}

    def depth(side, t):                      # q 里的 aj[`side`time; ...]
        k = keys[side]
        i = bisect.bisect_right(k, t.replace(microsecond=0)) - 1
        return book[side][k[i]] if i >= 0 else 0.0

    def opp_traded(p, side, t0, t1):
        a = fills[p]
        i = bisect.bisect_left(a, (t0, ""))
        while i < len(a) and a[i][0] <= t1:
            if a[i][1] != side:
                return True
            i += 1
        return False

    parts = sorted({p for p, _ in cell})
    mins = sorted({m for _, m in cell})
    grid = [(p, m) for p in parts for m in mins]        # 评估宇宙，含 0 消息的格子
    msg = {k: sum(cell[k].values()) for k in grid}
    med_msg = {p: statistics.median([msg[(p, m)] for m in mins]) for p in parts}

    A = {}
    # --- R1 撤单率 / OTR -------------------------------------------------
    A["R1a"] = {k for k in grid
                if cell[k]["N"] >= 100
                and cell[k]["N"] / max(1, cell[k]["F"]) > 20
                and cell[k]["C"] / max(1, cell[k]["N"]) > 0.9}
    A["R1b"] = {k for k in grid
                if msg[k] >= 50
                and msg[k] > 4 * max(1, med_msg[k[0]])
                and cell[k]["C"] / max(1, cell[k]["N"]) > 0.95}

    # --- R2 spoofing / layering -----------------------------------------
    med_q = statistics.median(v[4] for v in new.values())
    A["R2"] = set()
    for oid, (t, p, side, px, q) in new.items():
        if filled[oid] > 0 or oid not in cxl:
            continue
        if (cxl[oid] - t).total_seconds() >= 30:
            continue
        d = depth(side, t)
        if q <= 10 * med_q or d <= 0 or q <= 0.15 * d:
            continue
        if opp_traded(p, side, t, cxl[oid]):
            A["R2"].add((p, win(t)))

    # --- R3 wash ---------------------------------------------------------
    A["R3a"] = {(b, win(t)) for t, b, s, q in execs if b == s}
    flow = defaultdict(lambda: [0.0, 0])
    vol = defaultdict(float)
    for t, b, s, q in execs:
        m = win(t)
        vol[(b, m)] += q
        vol[(s, m)] += q
        if b != s:
            e = flow[(s, b, m)]
            e[0] += q
            e[1] += 1
    A["R3b"] = set()
    for (src, dst, m), (q, n) in flow.items():
        back = flow.get((dst, src, m))
        if not back or n < 2 or back[1] < 2:
            continue
        if abs(q - back[0]) >= 0.05 * (q + back[0]):
            continue
        pv = q + back[0]
        if pv <= 0.3 * vol[(src, m)] or pv <= 0.3 * vol[(dst, m)]:
            continue
        A["R3b"] |= {(src, m), (dst, m)}

    # --- R4 quote stuffing ----------------------------------------------
    A["R4"] = set()
    for p in parts:
        d = {s: sum(c.values()) for (pp, s), c in sec.items() if pp == p}
        f = {s: c["F"] for (pp, s), c in sec.items() if pp == p}
        for s0 in d:
            w = [s0 + dt.timedelta(seconds=k) for k in range(-5, 6)]
            if sum(d.get(x, 0) for x in w) > 600 and sum(f.get(x, 0) for x in w) == 0:
                A["R4"].add((p, win(s0)))

    A["R3"] = A["R3a"] | A["R3b"]

    target = {"R1a": ["spoofing", "layering", "stuffing"],
              "R1b": ["spoofing", "layering", "stuffing"],
              "R2":  ["spoofing", "layering"],
              "R3a": ["wash"],
              "R3b": ["wash_collusive"],
              "R3":  ["wash", "wash_collusive"],
              "R4":  ["stuffing"]}
    names = {"R1a": "撤单率/OTR · 绝对阈值", "R1b": "撤单率/OTR · 自身基线",
             "R2": "spoofing / layering", "R3a": "自成交", "R3b": "对敲", "R3": "自成交 + 对敲",
             "R4": "报价轰炸"}

    print(f"评估宇宙 = {len(parts)} 参与者 × {len(mins)} 分钟 = {len(grid)} 格")
    print(f"真值格子 = {dict(sorted((k, len(v)) for k, v in truth.items()))}\n")
    print(f"{'规则':6}{'目标':26}{'TP':>4}{'FP':>5}{'FN':>4}{'precision':>11}{'recall':>9}{'F1':>8}")
    for k, al in A.items():
        T = set().union(*[truth[s] for s in target[k]])
        tp, fp, fn = len(al & T), len(al - T), len(T - al)
        pr = tp / (tp + fp) if tp + fp else float("nan")
        rc = tp / (tp + fn) if tp + fn else float("nan")
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
        print(f"{k:6}{names[k]:26}{tp:4}{fp:5}{fn:4}{pr:11.3f}{rc:9.3f}{f1:8.3f}")

    scen = sorted(truth)
    print(f"\n逐剧本 recall（* = 该规则声明要抓的剧本）")
    print(f"{'剧本':18}{'真值':>5}  " + "".join(f"{k:>9}" for k in A))
    for s in scen:
        row = f"{s:18}{len(truth[s]):5}  "
        for k, al in A.items():
            r = len(al & truth[s]) / len(truth[s])
            mark = "*" if s in target[k] else " "
            row += f"{r:8.2f}{mark}"
        print(row)

    print("\n假阳性来源（前 4）")
    for k, al in A.items():
        T = set().union(*[truth[s] for s in target[k]])
        c = Counter(p for p, _ in al - T)
        print(f"  {k:5} {dict(c.most_common(4)) if c else '无'}")


if __name__ == "__main__":
    main()
