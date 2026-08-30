#!/usr/bin/env python3
"""把 Binance 公开逐笔成交转成 q 友好的 CSV。

原始列: id,price,qty,quote_qty,time,is_buyer_maker
  time            毫秒时间戳
  is_buyer_maker  true = 买方是挂单方 → 这笔是"主动卖"
                  false = 卖方是挂单方 → 这笔是"主动买"

输出列: time,price,qty,notional,side
  time  q 原生 timestamp 字面量 2026.08.25D12:00:00.206，用 "P" 读
  side  B = 主动买 (aggressor buy), S = 主动卖
"""
import csv, sys, datetime as dt

def convert(src, dst, start_ms=None, end_ms=None):
    n = 0
    with open(src, newline="") as fi, open(dst, "w", newline="") as fo:
        r = csv.reader(fi); next(r)
        w = csv.writer(fo)
        w.writerow(["time", "price", "qty", "notional", "side"])
        for row in r:
            t = int(row[4])
            if start_ms is not None and t < start_ms: continue
            if end_ms is not None and t >= end_ms: break
            ts = dt.datetime.utcfromtimestamp(t / 1000.0)
            w.writerow([
                ts.strftime("%Y.%m.%dD%H:%M:%S.") + f"{ts.microsecond // 1000:03d}",
                row[1], row[2], row[3],
                "S" if row[5] == "true" else "B",
            ])
            n += 1
    return n

if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    s = int(sys.argv[3]) if len(sys.argv) > 3 else None
    e = int(sys.argv[4]) if len(sys.argv) > 4 else None
    print(f"{convert(src, dst, s, e):,} 行 -> {dst}")
