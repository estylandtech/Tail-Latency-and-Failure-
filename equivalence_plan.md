# Equivalence campaign: analysis fixed before measurement

Question: does a time-clocked burst of mean duration D* (paper, equation for D*) act on a resent packet as NetEm-style packet-clocked bursts do?

Design: poor and severe profiles; uniform loss; packet-clocked bursts with r = 0.2 and r = 0.5; for each r, two time-clocked models with
D = D* for the data-stage wait W = RTT + max(2 RTT, 200 ms) and D = D* for the connection-stage wait of 1 s. X25519 and X25519MLKEM768.
50 links per profile, 2 rounds, 200 measured handshakes per link and cell (10,000 per cell). Predictions: equivalence_predictions.csv.

Outcome: repeat rate. Connection stage: share of handshakes with TCP time > RTT + 1500 ms among those with TCP time > RTT + 500 ms.
Data stage: share with TLS time > RTT + 1.5 W among those with TLS time > RTT + 0.5 W. Failures count at the time reached.

Primary (8 comparisons: 2 profiles x 2 r x 2 stages): repeat rate with time-clocked bursts at the D* of that stage minus the rate with packet-clocked bursts,
both key exchanges pooled, 95% interval from 10,000 bootstrap replicates over links. Called equivalent if the interval lies within +-5 points
(connection stage) or +-10 points (data stage, where events are fewer). Otherwise: different (interval excludes 0) or inconclusive.
Secondary: the same difference at the D* of the other stage, where the model predicts a mismatch for r = 0.5 on the poor profile; observed against
predicted repeat rate, delayed share and p99 in all cells; achieved loss.
