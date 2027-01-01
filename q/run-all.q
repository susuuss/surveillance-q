/ ============================================================
/ Run Layer 2 + Layer 3 end to end
/ Run:     rlwrap q q/run-all.q
/ Prereq:  python3 tools/gen_orders.py
/ (Layer 1's 01-load-and-bars.q is run separately: it reads 5.7M rows of real
/  trades, which is a different dataset from the synthetic order flow used here.
/  Do not mix the two.)
/ ============================================================
\l q/02-load-orders.q
\l q/03-rule1-otr.q
\l q/04-rule2-spoofing.q
\l q/05-rule3-wash.q
\l q/06-rule4-stuffing.q
\l q/07-evaluate.q
