/ ============================================================
/ 05 · Rule 3: wash trading / matched orders
/ What it catches: trades with no actual change of beneficial ownership, used to
/         fabricate volume or fabricate a price. The most relevant rule for a
/         crypto venue — volume inflation is this industry's native disease.
/ Two layers: 3a self-match (one account on both sides), 3b matched orders
/         (two accounts acting as each other's counterparty).
/         Evaluating them separately is deliberate: 3a is deterministic and 3b is
/         statistical, and merging them into "one wash rule" hides the false
/         positives of the latter.
/ Threshold rationale: docs/rule3-wash-trading.md
/ ============================================================

/ ---------- 3a self-match ----------
/ No threshold needed. Both sides being the same participant is itself the finding.
selfMatch:select from execs where buyParticipant = sellParticipant
r3a:distinct select participant: buyParticipant, win: W xbar time from selfMatch

/ ---------- 3b matched orders ----------
/ Using a second account is enough to evade 3a. The signature of matched orders
/ is not in any single trade, it is in the flow: A sells to B, B sells back to A,
/ round and round, and the net position stays close to zero.
xt:select from execs where buyParticipant <> sellParticipant
flow:0!select qty: sum qty, n: count i
  by src: sellParticipant, dst: buyParticipant, win: W xbar time
  from xt

/ Pair each flow with its reverse. ij = inner join, so a flow with no reverse is
/ dropped.
rev:`src`dst`win xkey select src:dst, dst:src, win, qtyBack:qty, nBack:n from flow
paired:flow ij rev
paired:update pairVol: qty + qtyBack from paired

/ Counterparty concentration: the volume between this pair of accounts as a
/ share of each one's total volume in that minute.
/ This is what separates out the market makers — a market maker also trades both
/ ways and also ends close to flat, but does it with everyone, so concentration
/ is low; the two accounts in a matched-order scheme trade almost exclusively
/ with each other.
legs:(select participant:buyParticipant,  win: W xbar time, qty from execs) ,
      select participant:sellParticipant, win: W xbar time, qty from execs
vol:0!select vol: sum qty by participant, win from legs
paired:paired lj `src`win xkey select src:participant, win, volSrc:vol from vol
paired:paired lj `dst`win xkey select dst:participant, win, volDst:vol from vol

hit:select from paired where
    n >= 2, nBack >= 2,                            / more than one trade each way, ruling out coincidence
    abs[qty - qtyBack] < 0.05 * qty + qtyBack,     / net is under 5% of gross
    pairVol > 0.3 * volSrc,                        / both sides put over 30% of their volume into the other
    pairVol > 0.3 * volDst

r3b:distinct (select participant:src, win from hit) , select participant:dst, win from hit

/ ---------- 3a + 3b combined ----------
/ Each is incomplete on its own: 3a misses anyone who uses a second account, and
/ 3b misses an account trading with itself (a self-match never enters the flow
/ table at all). Covering wash trading takes a set of rules, not one rule.
r3:distinct r3a , r3b

show "rule 3a self-matches ", (string count selfMatch), " -> ", (string count r3a), " cells | rule 3b matched pairs ", (string count hit), " -> ", (string count r3b), " cells"
