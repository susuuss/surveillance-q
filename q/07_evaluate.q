/ ============================================================
/ 07 · 评估：把每条规则的告警对到真值上，出 precision / recall
/ 这一步是整个仓库的重点。一份「可疑清单」是不可证伪的；
/ 一份带 precision/recall 的清单才是可以拿去调阈值、可以拿去
/ 跟合规和监管谈的东西。
/ ============================================================

alerts:`R1a`R1b`R2`R3a`R3b`R3`R4 ! (r1a; r1b; r2; r3a; r3b; r3; r4)

/ 每条规则**声明自己要抓什么**。不声明就没法算 recall：
/ 拿规则4 去对 wash 的真值，recall=0 说明不了任何事。
target:`R1a`R1b`R2`R3a`R3b`R3`R4 ! (
    `spoofing`layering`stuffing;
    `spoofing`layering`stuffing;
    `spoofing`layering;
    enlist `wash;                              / 3a 只声明自成交
    enlist `wash_collusive;                    / 3b 只声明对敲
    `wash`wash_collusive;                      / 3a+3b 合起来才声明整个 wash 家族
    enlist `stuffing)

truthFor:{[scs] distinct select participant, win from truth where scenario in scs}

report:raze {[nm] enlist score[nm; alerts nm; truthFor target nm]} each key alerts

show "== 各规则在其声明目标上的表现（单位：参与者×分钟 格）=="
show report

/ ---------- 逐剧本 recall 矩阵 ----------
/ 汇总表会掩盖一件事：一条规则可能在某个剧本上满分、在另一个上完全瞎。
/ 这张矩阵把它摊开。
recallOf:{[nm;s]
  a:cells alerts nm;
  t:cells select participant, win from truth where scenario=s;
  $[0=count t; 0n; (count a inter t) % count t]}

scen:asc exec distinct scenario from truth
mx:flip ((enlist `scenario)!enlist scen)
      , ((enlist `nTruth)!enlist {count distinct select participant, win from truth where scenario=x} each scen)
      , (key alerts)!{[nm;scs] recallOf[nm;] each scs}[;scen] each key alerts

/ 注意：矩阵对每条规则×每个剧本都算，包括它没声明要抓的那些。
/ 那些格子是「顺带命中」，不计入上面的汇总表，但值得看一眼——
/ 一条规则在自己没声明的剧本上表现很好，往往说明目标声明写窄了。
show "== 逐剧本 recall（列=规则，行=剧本）=="
show mx

/ ---------- 假阳性来自谁 ----------
/ 「假阳性从哪来」比「假阳性有多少」更有用：如果全来自做市商，
/ 那要改的是规则的问法，不是阈值的数值——这正是 R1a -> R1b 的由来。
fpSource:{[nm]
  fps: (cells alerts nm) except cells truthFor target nm;
  `nFP xdesc select nFP: count i by participant from ([] participant: first each fps)}

show "== R1a（绝对阈值）假阳性来源 =="
show fpSource`R1a
show "== R1b（自身基线）假阳性来源 =="
show fpSource`R1b
show "== R2 假阳性来源 =="
show fpSource`R2
show "== R3b 假阳性来源 =="
show fpSource`R3b
