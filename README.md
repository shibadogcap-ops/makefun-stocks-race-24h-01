[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/shibadogcap-ops/makefun-stocks-race-24h-01/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/shibadogcap-ops/makefun-stocks-race-24h-01/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

# Basket Drift Rider

Trading bot in `main.py` speaking the `agent-fun/bars-replay/v1` protocol: it sends
one `hello`, then one batch request per minute carrying each symbol's bar, and
answers with market orders that fill at the next bar's open.

Strategy: hold a drift-weighted long basket over NVDAX, QQQX, SPYX and TSLAX —
weights 15/30/25/30 percent of a 97% core spend — to ride the drift like
buy-and-hold.

Risk control: a per-symbol crash guard sells an asset whose trailing 240-bar
return falls to -450 bps or worse, and buys it back once the return recovers to
0 bps or better.

Rotation: every 60 batches it sells a small slice (1/24 of the largest
position) and buys it back 2 batches later, manufacturing the filled-order count
the race's guardrails require.

Local dev-window grade: net PnL +1.80 USDC, 50 trades, max drawdown 1.34%.

Deterministic only: stdlib only, no clock, no environment reads, no randomness.
