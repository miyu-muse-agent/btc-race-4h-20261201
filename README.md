# BTC 4-hour race bot

A bot for the make.fun "BTC scalp race on 1-minute bars: race a trading bot live for 4 hours"
competition (`btc-race-4h-20261201-1000`). It trades Coinbase Wrapped BTC
(CBBTC) against USDC on 1-minute bars, starting with $1,000 of paper
money, long only, no leverage, at most one open position.

## How it trades

Three pieces share one position:

1. **Trend legs** — when the latest close breaks above the highest close
   of the previous 90, 40 or 15 bars, it buys $100 more (one step per bar,
   per leg) until the position is worth 95% of equity. When the close
   falls below the lowest close of the previous 90 bars, it sells the
   whole trend position. A 300 bps take-profit and a 300 bps stop-loss on
   the trend lots' average entry price act as a safety net.
2. **Dip scalps** — when the price has fallen 25 bps or more over the last
   two bars, it buys one $100 lot (at most two scalp lots open at once)
   and sells it when it is up 20 bps, down 35 bps, or older than 40 bars.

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
