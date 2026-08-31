/ ============================================================
/ 06 · 规则 4：Quote stuffing / 报价轰炸
/ 抓什么：短时间内灌入海量下单+撤单，目的不是成交，是把撮合引擎和
/         别人的行情通道塞住，给自己制造延迟优势。
/ 用到的 q：wj1（window join）——每一行都要往前后各看 5 秒，
/         这正是 window join 存在的理由；用 self-join 写会慢一个数量级。
/ 阈值理由见 docs/rule4-quote-stuffing.md
/ ============================================================

S:0D00:00:01

rate:0!select nMsg: count i, nFill: sum evt=`F
  by participant, time: S xbar time
  from orders

rate:`participant`time xasc rate
rate:update `p#participant from rate         / window join 要求右表按连接列排序

/ 10 秒滚动窗口。用 wj1 不用 wj：
/   wj  会把窗口开始前的最后一条也算进来（报价语义：区间开头得有个现价）
/   wj1 只看落在窗口里的记录（计数语义：我要的就是这 10 秒里发了多少条）
/ 这个区别在报价场景无关紧要，在「数消息」的场景会系统性高估。
w:(rate[`time] - 0D00:00:05; rate[`time] + 0D00:00:05)
roll:wj1[w; `participant`time; rate; (rate; (sum;`nMsg); (sum;`nFill))]

r4:distinct select participant, win: W xbar time from roll where nMsg > 600, nFill = 0

show "规则4 告警 ", (string count r4), " 格"
