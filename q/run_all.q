/ ============================================================
/ 一键跑完 Layer 2 + Layer 3
/ 跑法：  rlwrap q q/run_all.q
/ 前置：  python3 tools/gen_orders.py
/ （Layer 1 的 01_load_and_bars.q 单独跑，它读的是 5.7M 行真实成交，
/   与这里的合成订单流是两套数据，不要混。）
/ ============================================================
\l q/02_load_orders.q
\l q/03_rule1_otr.q
\l q/04_rule2_spoofing.q
\l q/05_rule3_wash.q
\l q/06_rule4_stuffing.q
\l q/07_evaluate.q
