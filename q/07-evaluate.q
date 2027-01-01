/ ============================================================
/ 07 · Evaluation: match each rule's alerts against ground truth and produce
/      precision / recall
/ This step is the point of the whole repository. A list of suspicious activity
/ is unfalsifiable; a list carrying precision and recall is something you can
/ tune thresholds against, and something you can take to compliance and to a
/ regulator.
/ ============================================================

alerts:`R1a`R1b`R2`R3a`R3b`R3`R4 ! (r1a; r1b; r2; r3a; r3b; r3; r4)

/ Every rule declares what it is trying to catch. Without that declaration there
/ is no way to compute recall: scoring rule 4 against the wash-trading ground
/ truth gives recall=0, which demonstrates nothing.
target:`R1a`R1b`R2`R3a`R3b`R3`R4 ! (
    `spoofing`layering`stuffing;
    `spoofing`layering`stuffing;
    `spoofing`layering;
    enlist `wash;                              / 3a declares self-match only
    enlist `wash_collusive;                    / 3b declares matched orders only
    `wash`wash_collusive;                      / only 3a+3b together declare the whole wash family
    enlist `stuffing)

truthFor:{[scs] distinct select participant, win from truth where scenario in scs}

report:raze {[nm] enlist score[nm; alerts nm; truthFor target nm]} each key alerts

show "== each rule against what it declares it targets (unit: participant x minute cells) =="
show report

/ ---------- Per-scenario recall matrix ----------
/ The summary table hides one thing: a rule can score full marks on one scenario
/ and be completely blind on another. This matrix opens that up.
recallOf:{[nm;s]
  a:cells alerts nm;
  t:cells select participant, win from truth where scenario=s;
  $[0=count t; 0n; (count a inter t) % count t]}

scen:asc exec distinct scenario from truth
mx:flip ((enlist `scenario)!enlist scen)
      , ((enlist `nTruth)!enlist {count distinct select participant, win from truth where scenario=x} each scen)
      , (key alerts)!{[nm;scs] recallOf[nm;] each scs}[;scen] each key alerts

/ Note: the matrix is computed for every rule x every scenario, including the
/ ones a rule never declared. Those cells are incidental hits and do not count
/ towards the summary table above, but they are worth a look — a rule performing
/ well on a scenario it never declared usually means the declaration was written
/ too narrowly.
show "== per-scenario recall (columns = rules, rows = scenarios) =="
show mx

/ ---------- Where the false positives come from ----------
/ "Where do the false positives come from" is more useful than "how many are
/ there": if they all come from market makers, what needs to change is the
/ question the rule asks, not the value of the threshold — which is exactly how
/ R1a became R1b.
fpSource:{[nm]
  fps: (cells alerts nm) except cells truthFor target nm;
  `nFP xdesc select nFP: count i by participant from ([] participant: first each fps)}

show "== R1a (absolute thresholds) false-positive sources =="
show fpSource`R1a
show "== R1b (own baseline) false-positive sources =="
show fpSource`R1b
show "== R2 false-positive sources =="
show fpSource`R2
show "== R3b false-positive sources =="
show fpSource`R3b
