"""BTC 4-hour race bot: trend riding plus dip scalps, paper money only.

Trades CBBTC/USDC on 1-minute bars, long only, no leverage, one shared
position, starting from 1,000 USDC of paper money. Pure integer math, no
clock, no network, no randomness: the same bars always give the same
replies.

How it trades, in plain terms:

1. Trend legs: three look-back windows (90, 40 and 15 bars). When the
   latest close beats the highest close of the previous N bars, the bot
   buys $100 more (one step per bar, per leg) until the position is worth
   95% of equity. When the close drops below the lowest close of the
   previous 90 bars, it sells the whole trend position. A 300 bps
   take-profit and a 300 bps stop-loss on the trend lots' average entry
   price act as a safety net. Small $100 steps keep each trade's fee and
   pool impact low, and they also make the bot trade often, which the
   race rewards: an entry needs at least 20 trades on the 4-hour race
   window.

2. Dip scalps: when the price has fallen 25 bps or more over the last
   two bars, the bot buys one $100 lot (at most two scalp lots open at
   once). It sells a scalp lot when it is up 20 bps, down 35 bps, or
   older than 40 bars, so scalp money turns over quickly.

Protocol: agent-fun/bars-replay/v1, spoken through the kit's Python shim
(vendor/makefun_bars.py, copied byte for byte from the kit). One reply
per batch, echoing its seq. Orders decided on a bar fill at the next
bar's open, so every decision uses only closes already seen.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- tuning: bps are hundredths of a percent, money in micro-USDC ---
TREND_WINDOWS = (90, 60, 40, 25, 15)  # look-back bars for the trend legs
TREND_STEP = 100_000_000       # $100 bought per leg per bar
TREND_MAX_BPS = 9500           # trend position up to 95% of equity
TREND_TAKE_BPS = 300           # trend take-profit above average entry
TREND_STOP_BPS = 300           # trend stop-loss below average entry
EXIT_WINDOW = 90               # low break over this many bars sells all
DIP_LOOKBACK = 2               # dip measured over this many bars
DIP_BPS = 15                   # dip of 15 bps or more triggers a scalp buy
SCALP_LOT = 100_000_000        # $100 per scalp lot
SCALP_MAX_OPEN = 5             # at most five scalp lots open at once
SCALP_TAKE_BPS = 15            # scalp take-profit
SCALP_STOP_BPS = 30            # scalp stop-loss
SCALP_MAX_AGE = 30             # scalp lots older than this many bars are sold
MIN_BUY = 100_000_000          # never buy less than $100 (the race minimum)
MAX_SLIPPAGE_BPS = 500         # generous: 1-minute moves rarely exceed this


class Position:
    """One filled buy: quantity, fill price, tag and age in bars."""

    __slots__ = ("qty", "price", "tag", "age")

    def __init__(self, qty, price, tag):
        self.qty = qty
        self.price = price
        self.tag = tag
        self.age = 0


class Trader:
    def __init__(self):
        self.closes = []       # close prices (ints) in bar order
        self.open = []         # open Position objects, oldest first
        self.waiting = {}      # client_id -> ("buy", tag, notional) or ("sell", [positions], qty, tag)
        self.selling = set()   # id() of lots with a sell order still unfilled
        self.trend_selling = False  # a whole-trend sell is still unfilled
        self.counter = 0

    # -- fills ---------------------------------------------------------
    def _new_id(self, prefix):
        self.counter += 1
        return "%s%d" % (prefix, self.counter)

    def settle(self, fills):
        """Fold the previous batch's fills into the open positions."""
        for fill in fills:
            note = self.waiting.pop(fill.get("client_id"), None)
            if note and note[0] == "sell":
                for pos in note[1]:
                    self.selling.discard(id(pos))
                if note[3] == "trend":
                    self.trend_selling = False
            if fill.get("symbol") != SYMBOL or fill.get("status") != "filled":
                continue
            qty = int(fill["qty"])
            price = int(fill["price"])
            if fill["side"] == "buy":
                tag = note[1] if note else "trend"
                if qty > 0:
                    self.open.append(Position(qty, price, tag))
            else:
                left = qty
                victims = list(note[1]) if note else []
                victims += [p for p in self.open if p not in victims]
                for pos in victims:
                    if left <= 0:
                        break
                    take = min(left, pos.qty)
                    pos.qty -= take
                    left -= take
                self.open = [p for p in self.open if p.qty > 0]

    # -- helpers -------------------------------------------------------
    def position_value(self, state):
        total = 0
        for pos in self.open:
            total += state.value(SYMBOL, pos.qty)
        return total

    def trend_entry(self):
        """(qty, average entry price) of the trend lots, or (0, 0)."""
        qty = 0
        weighted = 0
        for pos in self.open:
            if pos.tag == "trend":
                qty += pos.qty
                weighted += pos.qty * pos.price
        if qty == 0:
            return 0, 0
        return qty, weighted // qty

    def buy_order(self, tag, notional):
        cid = self._new_id("b")
        self.waiting[cid] = ("buy", tag, int(notional))
        return {
            "side": "buy",
            "client_id": cid,
            "symbol": SYMBOL,
            "notional_quote_units": int(notional),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def sell_order(self, positions, qty, tag):
        if qty <= 0:
            return None
        cid = self._new_id("s")
        self.waiting[cid] = ("sell", list(positions), int(qty), tag)
        for pos in positions:
            self.selling.add(id(pos))
        if tag == "trend":
            self.trend_selling = True
        return {
            "side": "sell",
            "client_id": cid,
            "symbol": SYMBOL,
            "qty": str(int(qty)),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    # -- one bar -------------------------------------------------------
    def on_batch(self, state, batch):
        self.settle(batch.get("fills", []))
        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None or state.warming_up:
            return []
        close = int(bar["c"])
        self.closes.append(close)
        for pos in self.open:
            pos.age += 1

        orders = []
        n = len(self.closes)

        # --- exits: scalp lots first ---------------------------------
        for pos in list(self.open):
            if pos.tag != "scalp" or id(pos) in self.selling:
                continue
            up = close * 10000 >= pos.price * (10000 + SCALP_TAKE_BPS)
            down = close * 10000 <= pos.price * (10000 - SCALP_STOP_BPS)
            old = pos.age >= SCALP_MAX_AGE
            if up or down or old:
                orders.append(self.sell_order([pos], pos.qty, "scalp"))

        # --- exits: whole trend on a 90-bar low break, or TP / SL ----
        trend_qty, avg_entry = self.trend_entry()
        if trend_qty > 0 and avg_entry > 0 and not self.trend_selling:
            low_break = False
            if n > EXIT_WINDOW:
                low_break = close < min(self.closes[-EXIT_WINDOW - 1:-1])
            take = close * 10000 >= avg_entry * (10000 + TREND_TAKE_BPS)
            stop = close * 10000 <= avg_entry * (10000 - TREND_STOP_BPS)
            if low_break or take or stop:
                trend_lots = [p for p in self.open if p.tag == "trend"]
                orders.append(self.sell_order(trend_lots, trend_qty, "trend"))

        # --- entries ---------------------------------------------------
        # A sell in this reply does not fund a buy in the same reply,
        # so size buys against cash alone.
        pos_value = self.position_value(state)
        cash = state.cash
        equity = state.equity

        for window in TREND_WINDOWS:
            if n <= window:
                continue
            high = max(self.closes[-window - 1:-1])
            if close <= high:
                continue
            room = equity * TREND_MAX_BPS // 10000 - pos_value
            spend = min(TREND_STEP, room, cash)
            if spend >= MIN_BUY:
                orders.append(self.buy_order("trend", spend))
                pos_value += spend
                cash -= spend

        if n > DIP_LOOKBACK:
            earlier = self.closes[-DIP_LOOKBACK - 1]
            dipped = (earlier - close) * 10000 >= DIP_BPS * earlier
            open_scalps = sum(1 for p in self.open if p.tag == "scalp")
            if dipped and open_scalps < SCALP_MAX_OPEN and cash >= SCALP_LOT:
                orders.append(self.buy_order("scalp", SCALP_LOT))

        return [o for o in orders if o is not None]


def main():
    trader = Trader()
    makefun_bars.run(trader.on_batch)


if __name__ == "__main__":
    main()
