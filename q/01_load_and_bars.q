/ ============================================================
/ 01 · 载入真实成交 + 第一条监察指标
/ 数据：Binance 公开期货逐笔成交 BTCUSDT 2026-08-25（UTC）
/ 跑法：  rlwrap q q/01_load_and_bars.q
/ ============================================================

/ ---------- 载入 ----------
/ 0: 是「文件读成表」。("PFFFS";enlist",") 是列类型 + 分隔符：
/   P=timestamp  F=float  F=float  F=float  S=symbol
/ 这一步就是 kdb 的核心卖点：574 万行 CSV 直接进内存列存表。
trades:("PFFFS";enlist",") 0: `:data/work/trades_1h.csv

/ 看一眼。q 里 5#t 取前 5 行（5 take t）
show 5#trades
show count trades

/ ---------- 心智模型：表就是字典的 flip ----------
/ 下面两句证明它。cols 给列名，flip 把表变成「列名 -> 列数据」的字典。
show cols trades
show type trades                       / 98 = 表

/ ---------- 分钟聚合（xbar）----------
/ xbar 是「向下取整到最近的桶」。0D00:01 是一分钟的 timespan。
/   0D00:01 xbar 12:00:37.412  ->  12:00:00.000
/ 这是所有时序监察指标的地基：把连续时间切成可比较的窗口。
bars:select
    open:      first price,
    high:      max   price,
    low:       min   price,
    close:     last  price,
    volume:    sum   qty,
    notional:  sum   notional,
    nTrades:   count i,                          / count i = 这个桶里的行数
    buyVol:    sum qty * side = `B,              / side=`B 得到 0b/1b，乘上去就是条件求和
    sellVol:   sum qty * side = `S
  by minute: 0D00:01 xbar time
  from trades

/ ⚠️ 关键一步：qSQL 里只要写了 by，出来的就是 keyed table（主键表），
/   而 keyed table 在 q 里本质是「字典」（type 99），不是普通表（type 98）。
/   字典用 ` 索引是「查键」，不是「取列」，所以 bars`nTrades 会报 type error。
/   0! 把主键降回普通列，之后一切按普通表处理。
bars:0!bars

show 10#bars

/ ---------- 指标 1：主动买卖失衡 ----------
/ (主动买量 - 主动卖量) / 总量，落在 [-1, 1]
/ 监察含义：持续单边失衡 + 价格同向走 = momentum ignition 的特征之一
bars:update imbalance: (buyVol - sellVol) % buyVol + sellVol from bars

/ ---------- 指标 2：成交笔数异常 ----------
/ 用中位数而不是均值：监察场景里异常值本身就是我们要找的东西，
/ 均值会被它自己拉高，中位数不会。这是实务里的默认选择。
medTrades: med bars`nTrades
bars:update rateFlag: nTrades > 3 * medTrades from bars

/ ---------- 输出：可疑分钟 ----------
suspect:select minute, nTrades, volume, imbalance, ret: 10000 * (close - open) % open
  from bars where rateFlag

show "== 成交笔数 > 3x 中位数的分钟（ret 单位=基点）=="
show suspect

/ 存下来给后面的规则用
`:data/work/bars.csv 0: csv 0: bars
show "bars 已存 -> data/work/bars.csv"
