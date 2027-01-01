/ ============================================================
/ 02 · Load the synthetic order flow + ground-truth labels, and build the
/      evaluation grid
/ Prereq: python3 tools/gen_orders.py
/ Run:    rlwrap q q/02-load-orders.q
/ ============================================================

/ ---------- Load ----------
/ One letter in the type string per column; enlist"," means the first row is a header.
/ P=timestamp J=long F=float S=symbol *=string
orders:("PJJSSSSFF";enlist",") 0: `:data/work/orders.csv    / time seq orderID participant sym side evt price qty
execs: ("PJJFFJJSSS";enlist",") 0: `:data/work/execs.csv     / time seq matchID price qty buyOrderID sellOrderID buyP sellP aggressor
book:  ("PSFJ";enlist",")       0: `:data/work/book.csv      / time side depthQty depthOrders
labels:("JSSPP*";enlist",")     0: `:data/work/labels.csv    / episodeID scenario participant startTime endTime note

show ([] table:`orders`execs`book`labels; rows:count each (orders;execs;book;labels))

W:0D00:01                                    / evaluation window = 1 minute

/ ---------- Ground truth: spread each episode over (participant; minute) cells ----------
/ Why collapse everything to this one granularity: the four rules have different
/ natural output units (rule 1 is a rate, rule 2 an order, rule 3 a trade,
/ rule 4 a burst of messages). Without folding them onto a common unit there is
/ no way to put their precision/recall in the same table.
spread:{[s;e] (W xbar s) + W * til 1 + `long$ ((W xbar e) - W xbar s) % W}
truth:distinct ungroup select scenario, participant, win:spread'[startTime;endTime] from labels

show "== ground-truth cells per scenario =="
show select nCells:count i by scenario from truth

/ ---------- The evaluation universe ----------
/ Every participant x every minute. The absent cells must exist: scoring only
/ over cells that contain activity treats quiet as non-existent, and rules that
/ compare a participant against their own baseline are then fooled by survivorship
/ bias.
parts:asc distinct orders`participant
wins:asc distinct W xbar orders`time
grid:flip `participant`win!flip parts cross wins
show "evaluation universe = ", (string count parts), " participants x ", (string count wins), " minutes = ", (string count grid), " cells"

/ ---------- Scoring ----------
/ Reduce both the alert table and the truth table to sets of (participant; minute);
/ what remains is just inter / except.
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
