/ ============================================================
/ 04 · 规则 2：Spoofing / Layering
/ 抓什么：非善意挂单——挂出来是给别人看的，不是想成交的。
/         典型形态：一侧挂大单把价格推向自己想要的方向，
/         在另一侧真实成交，然后把大单撤掉，全程不让它成交。
/ 用到的 q：aj（asof join）——kdb 的招牌动词，也是这条规则的必需品：
/         「下单那一刻盘口有多深」只能按时间向前找最近一条快照。
/ 阈值理由见 docs/rule2-spoofing-layering.md
/ ============================================================

/ ---------- 订单生命周期 ----------
/ 事件流是一行一条消息；规则要的是一行一张订单。
newO:select orderID, participant, side, price, qty, tPlace:time from orders where evt=`N
cxlO:select tCancel: last time by orderID from orders where evt=`C
filO:select filledQty: sum qty by orderID from orders where evt=`F

life:newO lj cxlO
life:life lj filO
life:update filledQty: 0f^filledQty, ttl: tCancel - tPlace from life

/ ---------- aj：下单那一刻，本侧近盘口有多深 ----------
/ 两列 asof join：先按 side 精确匹配，再按 time 向前找最近的一条快照。
/ 快照打在每一秒的开头，所以订单看到的是**它自己进场之前**的深度——
/ 不这样做，大单会把自己算进分母，占比被稀释。
bk:`side`time xasc book
bk:update `p#side from bk                     / aj 要求右表按连接列排序，首列带 p 属性最快

lifeT:`side`time xasc update time: tPlace from life
lifeD:aj[`side`time; lifeT; bk]

/ ---------- 候选 ----------
/ medQ 用全市场新单量的中位数，不用参与者自己的——
/ 用自己的会被规避：只要平时也挂大单，自己的中位数就抬上去了。
medQ: med exec qty from orders where evt=`N

cand:select from lifeD where
    filledQty = 0,                            / 从头到尾没成交
    not null tCancel,                         / 是被撤掉的，不是留到收盘
    ttl < 0D00:00:30,                         / 命短
    qty > 10 * medQ,                          / 显著大于全场中位数
    depthQty > 0,
    qty > 0.15 * depthQty                     / 一张单就占了本侧近盘深度的 15%

/ ---------- 确认：撤单前，同一参与者在另一侧真的成交了 ----------
/ 这一条是 spoofing 和「只是改主意了」的分界线：
/ 挂单本身不违法，用挂单去骗出对手方的成交才违法。
fillEvt:select time, participant, side from orders where evt=`F
oppTraded:{[p;s;t0;t1] 0 < count select from fillEvt where participant=p, side<>s, time within (t0;t1)}
cand:update opp: oppTraded'[participant; side; tPlace; tCancel] from cand

r2:distinct select participant, win: W xbar tPlace from cand where opp

show "规则2 候选订单 ", (string count cand), " 张，其中反向有成交 ", (string count select from cand where opp), " 张 -> ", (string count r2), " 格告警"
