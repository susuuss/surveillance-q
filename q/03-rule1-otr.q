/ ============================================================
/ 03 · Rule 1: cancellation rate / order-to-trade ratio
/ What it catches: excessive messaging. It is the entry-level metric in KX's own
/         surveillance white paper, and it is the ratio MiFID II RTS 9 requires
/         trading venues to monitor.
/ Threshold rationale: docs/rule1-order-to-trade-ratio.md
/ ============================================================

msgs:0!select nNew:sum evt=`N, nCxl:sum evt=`C, nFill:sum evt=`F, nMsg:count i
  by participant, win: W xbar time
  from orders

/ Fill in the cells with no messages (see the note on survivorship bias in 02)
msgs:update nNew:0^nNew, nCxl:0^nCxl, nFill:0^nFill, nMsg:0^nMsg
  from grid lj `participant`win xkey msgs

/ 1 | nFill is "max with 1", guarding against division by zero. In q, | is max,
/ not logical or.
msgs:update otr: nNew % 1 | nFill, cxlRate: nCxl % 1 | nNew from msgs

/ ---------- v1: absolute thresholds ----------
/ The textbook form, and the first version in most venue systems: one number for
/ the whole market.
r1a:select participant, win from msgs where nNew >= 100, otr > 20, cxlRate > 0.9

/ ---------- v2: the participant's own baseline ----------
/ The problem with v1 is not that the thresholds are badly tuned, it is that it
/ asks the wrong question. Market makers have a naturally high OTR and a
/ naturally high cancellation rate, and they have it every single day. The
/ question worth asking is whether this participant is abnormal against itself.
/ The median is taken over all 60 cells (including the zero-message ones), so an
/ account that is active in only a handful of minutes has a baseline near zero
/ and any burst is caught, while a market maker's baseline is high and steady.
base:select medMsg: med nMsg by participant from msgs
r1b:select participant, win from msgs lj base
  where nMsg >= 50, nMsg > 4 * 1 | medMsg, cxlRate > 0.95

show "rule 1a alerts ", (string count r1a), " cells | rule 1b alerts ", (string count r1b), " cells"
