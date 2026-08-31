/ ============================================================
/ 05 · 规则 3：Wash trading / 对敲
/ 抓什么：没有发生实际所有权转移的成交。用来伪造成交量、伪造价格。
/         加密交易所最相关的一条——刷量是这个行业的原生病。
/ 分两层：3a 自成交（同一账户两边），3b 对敲（两个账户互为对手方）。
/         分开评估是有意的：3a 是确定性的，3b 是统计性的，
/         把它们混成「一条 wash 规则」会掩盖后者的假阳性。
/ 阈值理由见 docs/rule3-wash-trading.md
/ ============================================================

/ ---------- 3a 自成交 ----------
/ 不需要阈值。买卖两边是同一个参与者，这本身就是结论。
selfMatch:select from execs where buyParticipant = sellParticipant
r3a:distinct select participant: buyParticipant, win: W xbar time from selfMatch

/ ---------- 3b 对敲 ----------
/ 换个账户就绕过 3a 了。对敲的特征不在单笔成交上，在**流向**上：
/ A 卖给 B，B 又卖回给 A，来回打，净头寸接近零。
xt:select from execs where buyParticipant <> sellParticipant
flow:0!select qty: sum qty, n: count i
  by src: sellParticipant, dst: buyParticipant, win: W xbar time
  from xt

/ 把每条流向和它的反向流向对上。ij = inner join，没有反向的自然被丢掉。
rev:`src`dst`win xkey select src:dst, dst:src, win, qtyBack:qty, nBack:n from flow
paired:flow ij rev
paired:update pairVol: qty + qtyBack from paired

/ 对手方集中度：这对账户之间的成交量，占各自当分钟总成交量的比例。
/ 这一条是把做市商摘出去的关键——做市商也会双向成交、净头寸也接近零，
/ 但他是和**所有人**做，集中度很低；对敲的两个账户几乎只和彼此做。
legs:(select participant:buyParticipant,  win: W xbar time, qty from execs) ,
      select participant:sellParticipant, win: W xbar time, qty from execs
vol:0!select vol: sum qty by participant, win from legs
paired:paired lj `src`win xkey select src:participant, win, volSrc:vol from vol
paired:paired lj `dst`win xkey select dst:participant, win, volDst:vol from vol

hit:select from paired where
    n >= 2, nBack >= 2,                            / 双向都不止一笔，排除偶然对上
    abs[qty - qtyBack] < 0.05 * qty + qtyBack,     / 净额小于毛额的 5%
    pairVol > 0.3 * volSrc,                        / 双方都把三成以上的量做在了对方身上
    pairVol > 0.3 * volDst

r3b:distinct (select participant:src, win from hit) , select participant:dst, win from hit

/ ---------- 3a + 3b 合并 ----------
/ 两条单独看都残缺：3a 抓不到换个账户的，3b 抓不到自己对自己的
/（自成交根本不进 flow 表）。wash 这个行为要靠一套规则覆盖，不是一条。
r3:distinct r3a , r3b

show "规则3a 自成交 ", (string count selfMatch), " 笔 -> ", (string count r3a), " 格 ｜ 规则3b 对敲 ", (string count hit), " 对 -> ", (string count r3b), " 格"
