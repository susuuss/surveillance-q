#!/usr/bin/env python3
"""Convert Binance public tick trades into a q-friendly CSV.

Source columns: id,price,qty,quote_qty,time,is_buyer_maker
  time            millisecond timestamp
  is_buyer_maker  true  = the buyer was the maker -> this trade is an aggressive sell
                  false = the seller was the maker -> this trade is an aggressive buy

Output columns: time,price,qty,notional,side
  time  native q timestamp literal 2026.08.25D12:00:00.206, read with "P"
  side  B = aggressor buy, S = aggressor sell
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
    print(f"{convert(src, dst, s, e):,} rows -> {dst}")
