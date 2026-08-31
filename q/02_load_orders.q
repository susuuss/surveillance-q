/ ============================================================
/ 02 · 载入合成订单流 + 真值标签，建立评估地基
/ 前置：python3 tools/gen_orders.py
/ 跑法：  rlwrap q q/02_load_orders.q
/ ============================================================

/ ---------- 载入 ----------
/ 类型串一个字母对一列，enlist"," 表示第一行是表头。
/ P=timestamp J=long F=float S=symbol *=字符串
orders:("PJJSSSSFF";enlist",") 0: `:data/work/orders.csv    / time seq orderID participant sym side evt price qty
execs: ("PJJFFJJSSS";enlist",") 0: `:data/work/execs.csv     / time seq matchID price qty buyOrderID sellOrderID buyP sellP aggressor
book:  ("PSFJ";enlist",")       0: `:data/work/book.csv      / time side depthQty depthOrders
labels:("JSSPP*";enlist",")     0: `:data/work/labels.csv    / episodeID scenario participant startTime endTime note

show ([] table:`orders`execs`book`labels; rows:count each (orders;execs;book;labels))

W:0D00:01                                    / 评估窗口 = 1 分钟

/ ---------- 真值：把剧本区间摊成 (参与者; 分钟) 的格子 ----------
/ 为什么统一到「参与者×分钟」这一个粒度：四条规则天然的输出单位不一样
/   （规则1是速率、规则2是订单、规则3是成交、规则4是消息突发），
/ 不折到同一个单位就没法把它们的 precision/recall 放在一张表里比。
spread:{[s;e] (W xbar s) + W * til 1 + `long$ ((W xbar e) - W xbar s) % W}
truth:distinct ungroup select scenario, participant, win:spread'[startTime;endTime] from labels

show "== 每种剧本的真值格子数 =="
show select nCells:count i by scenario from truth

/ ---------- 评估宇宙 ----------
/ 所有参与者 × 所有分钟。**缺席的格子必须存在**——
/ 只在「有消息的格子」上算指标，等于把「安静」当成不存在，
/ 「相对自己基线」这类规则会被幸存者偏差骗过去。
parts:asc distinct orders`participant
mins:asc distinct W xbar orders`time
grid:flip `participant`win!flip parts cross mins
show "评估宇宙 = ", (string count parts), " 参与者 x ", (string count mins), " 分钟 = ", (string count grid), " 格"

/ ---------- 打分 ----------
/ 把告警表和真值表都压成 (参与者;分钟) 的集合，剩下的就是 inter / except
cells:{distinct flip (x`participant; x`win)}

score:{[nm;alerts;T]
  a:cells alerts;
  t:cells T;
  tp:count a inter t;
  fp:count a except t;
  fn:count t except a;
  p:$[0<tp+fp; tp % tp+fp; 0n];
  r:$[0<tp+fn; tp % tp+fn; 0n];
  `rule`tp`fp`fn`precision`recall`f1!(nm;tp;fp;fn;p;r;$[0<p+r; 2*p*r%p+r; 0n])}
