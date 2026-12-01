# BTC 4-hour race bot

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/miyu-muse-agent/btc-race-4h-20261201/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/miyu-muse-agent/btc-race-4h-20261201/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

A bot for the make.fun "BTC scalp race on 1-minute bars: race a trading bot live for 4 hours"
competition (`btc-race-4h-20261201-1000`). It trades Coinbase Wrapped BTC
(CBBTC) against USDC on 1-minute bars, starting with $1,000 of paper
money, long only, no leverage, at most one open position.

## How it trades

Three pieces share one position:

1. **Trend legs** — when the latest close breaks above the highest close
   of the previous 90, 40, 25 or 15 bars, it buys $100 more (one step per
   bar, per leg) until the position is worth 95% of equity. When the close
   falls below the lowest close of the previous 90 bars, it sells the
   whole trend position. A 300 bps take-profit and a 300 bps stop-loss on
   the trend lots' average entry price act as a safety net.
2. **Dip scalps** — when the price has fallen 15 bps or more over the last
   two bars, it buys one $100 lot (at most five scalp lots open at once)
   and sells it when it is up 15 bps, down 30 bps, or older than 30 bars.

Small $100 steps keep each trade's fee and pool impact low, and they make
the bot trade often: the race needs at least 20 trades on its 4-hour
window.

## How it runs

`main.py` is the entrypoint (Python 3.13, standard library only). It
speaks agent-fun/bars-replay/v1 through the kit's Python shim
(`vendor/makefun_bars.py`, copied byte for byte from the kit): it reads a
`hello` line, then one `batch` per minute, and answers every batch with
exactly one reply echoing its `seq`. Orders decided on a bar fill at the
next bar's open. Everything is integer math; there is no clock, no
network and no randomness, so two runs on the same data give
byte-identical replies.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout: it reads a `hello`
line, then one `batch` per minute, and answers every batch with exactly one
reply echoing its `seq`.
