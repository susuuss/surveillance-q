/ ============================================================
/ 03 · 规则 1：撤单率 / order-to-trade ratio
/ 抓什么：过量报文。KX 监察白皮书自己的入门指标，也是 MiFID II RTS 9
/         对交易场所强制要求的那条比率。
/ 阈值理由见 docs/rule1-order-to-trade-ratio.md
/ ============================================================

msgs:0!select nNew:sum evt=`N, nCxl:sum evt=`C, nFill:sum evt=`F, nMsg:count i
  by participant, win: W xbar time
  from orders

/ 补齐没有消息的格子（见 02 里关于幸存者偏差的说明）
msgs:update nNew:0^nNew, nCxl:0^nCxl, nFill:0^nFill, nMsg:0^nMsg
  from grid lj `participant`win xkey msgs

/ 1 | nFill 是「和 1 取大」，用来挡零除。q 里 | 是 max，不是逻辑或。
msgs:update otr: nNew % 1 | nFill, cxlRate: nCxl % 1 | nNew from msgs

/ ---------- v1：绝对阈值 ----------
/ 教科书写法，也是绝大多数场内系统的第一版：一个全场统一的数。
r1a:select participant, win from msgs where nNew >= 100, otr > 20, cxlRate > 0.9

/ ---------- v2：以参与者自己为基线 ----------
/ v1 的问题不是阈值调得不好，是**问错了问题**：做市商天生高 OTR、高撤单率，
/ 而且他天天如此。真正该问的是「他今天和他自己比反常吗」。
/ 中位数取在全部 60 个格子上（含 0 消息的格子），所以只在少数分钟里活动的
/ 账户，基线接近 0，任何一次爆发都会被抓住；而做市商的基线本来就高且稳。
base:select medMsg: med nMsg by participant from msgs
r1b:select participant, win from msgs lj base
  where nMsg >= 50, nMsg > 4 * 1 | medMsg, cxlRate > 0.95

show "规则1a 告警 ", (string count r1a), " 格 ｜ 规则1b 告警 ", (string count r1b), " 格"
