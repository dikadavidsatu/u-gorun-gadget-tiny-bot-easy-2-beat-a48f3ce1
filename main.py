"""Tiny rotation bot for the make.fun "Beat Buy-and-Hold on Solana" bounty.

Harness: agent-fun/bars-replay/v1. The bot is fed hourly bars for seven
Solana symbols (SOL, WETH, JITOSOL, RAY, WIF, POPCAT, FARTCOIN) over one
window, starts with 10,000 USDC of paper cash, and is scored on net PnL
after fees. A placement needs a better score than the best house baseline
(buy-and-hold is the named bar) and the guardrails ask for at least eight
trades with drawdown under 25 percent.

Why dip-buying, and why so much cash:

- The dev window is a falling, choppy market: buy-and-hold loses about
  8.7 percent of the stake there, and trend-following whipsaws (the
  house momentum and EMA-cross baselines lose too; the house's
  mean-reversion baseline loses least). Hourly Solana bars overshoot and
  snap back, so this bot buys weakness instead of strength: a symbol
  becomes a candidate only when its close has fallen at least DIP_BPS
  below its own TREND_BARS mean while still falling over the lookback.
- Every position has a planned exit from the moment it opens. It is sold
  when the close recovers to that same mean (the rebound the entry bet
  on), when it is up TP_BPS from the entry reference close (take the
  profit and leave), or when it is down STOP_BPS (the dip was a falling
  knife after all; cut it before it becomes the drawdown). Exits are
  checked on every bar, entries only on a cadence, so the book reacts
  fast on the way out and patiently on the way in.
- Costs are real: a round trip pays the 10 bps fee and 5 bps slippage
  twice, plus price impact. A 2 percent dip against a 3 percent target
  keeps the reward comfortably larger than the cost of the round trip,
  and the entry cadence of a few bars keeps turnover, and therefore fee
  drag, bounded while still producing comfortably more than the eight
  trades the guardrails require inside a short 72-bar final window.
- The harness caps one position at 25 percent of equity
  (max_weight_bps 2500). Each position is sized to just under that cap,
  so no order is refused for weight, and at most TOP_N positions use at
  most three quarters of equity: a quarter always stays in cash as a
  buffer against fees and adverse fills.

Determinism: every decision is integer arithmetic over the bars seen so
far. No clock, no randomness, no environment, no files: two runs over the
same window emit the same orders byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- Strategy constants (bars are one hour each) ---------------------------

LOOKBACK = 12          # a dip must still be falling over the last 12 bars
TREND_BARS = 24        # dips and rebounds are measured against the 24-bar mean
TOP_N = 3              # hold at most this many symbols at once
ENTRY_EVERY = 6        # look for new entries every 6 bars (6 h)
FIRST_DECISION = 24    # first decision once TREND_BARS of history exist
TARGET_WEIGHT_BPS = 2400   # aim just under the 2500 bps position cap
DIP_BPS = 200          # buy when the close is 2.00% below its mean
TP_BPS = 300           # take profit 3.00% above the entry reference close
STOP_BPS = 500         # cut a position 5.00% below its entry reference close
SLIPPAGE_BPS = 200         # max_slippage_bps named on every order
MIN_NOTIONAL = 1_000_000   # the harness's minimum order size (1 USDC)


class RotationBot:
    """Dip-buying mean reversion with planned exits on every position.

    State kept between batches:

    - ``closes``: per-symbol list of closes, one per batch that carried a
      bar for that symbol, in arrival order. Bars arrive one batch per
      hour with every symbol in it, so the lists stay in lock-step.
    - ``bars_seen``: number of batches processed since the hello.
    - ``entry_ref``: per-symbol decision close of the bar that ordered
      the current position's buy; the take-profit and stop levels are
      measured from it. The fill lands one bar later near that close, so
      the reference tracks the real entry closely without depending on
      the harness's cost-basis units.
    """

    def __init__(self):
        self.symbols = []
        self.closes = {}
        self.bars_seen = 0
        self.entry_ref = {}

    # -- harness callbacks --------------------------------------------------

    def on_hello(self, state):
        # The universe is fixed by the hello: take the symbols from it,
        # sorted, so iteration order never depends on the wire's order.
        self.symbols = sorted(state.symbols)
        self.closes = {symbol: [] for symbol in self.symbols}

    def on_batch(self, state, batch):
        # Record this batch's close for every symbol it carries. A batch
        # with no bar for a symbol leaves that symbol's history alone.
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            if symbol in self.closes:
                self.closes[symbol].append(int(bar["c"]))
        self.bars_seen += 1

        # Warmup bars are for history only: the harness refuses orders
        # while warming up, and the strategy wants its full lookback
        # before the first decision anyway.
        if state.warming_up:
            return None
        if self.bars_seen < FIRST_DECISION:
            return None

        orders = []
        # Exits are checked on every bar: a rebound, a take-profit or a
        # stop should not wait for the next entry cadence to be acted on.
        exiting = self._exits(state, orders)
        # Entries only on the cadence: patience on the way in bounds the
        # turnover, and symbols being exited this bar are not re-bought.
        if (self.bars_seen - FIRST_DECISION) % ENTRY_EVERY == 0:
            self._entries(state, orders, exiting)
        return orders or None

    # -- the decisions ---------------------------------------------------------

    def _exits(self, state, orders):
        """Append a sell for every position whose exit rule has fired.

        A position exits when its close has recovered to its TREND_BARS
        mean (the rebound is complete), when it stands TP_BPS above its
        entry reference close, or when it stands STOP_BPS below it.
        Returns the set of symbols sold this bar.
        """
        exiting = set()
        for symbol in self.symbols:
            holding = state.positions.get(symbol)
            if holding is None or holding.qty <= 0:
                self.entry_ref.pop(symbol, None)
                continue
            history = self.closes[symbol]
            if len(history) < TREND_BARS:
                continue
            close = history[-1]
            if symbol not in self.entry_ref:
                # A fill we did not just decide (e.g. first sight of the
                # account): anchor the levels to the current close
                # rather than guessing an entry we never saw.
                self.entry_ref[symbol] = close
                continue
            change_bps = close * 10000 // self.entry_ref[symbol] - 10000
            trend_mean = sum(history[-TREND_BARS:]) // TREND_BARS
            if close >= trend_mean or change_bps >= TP_BPS or change_bps <= -STOP_BPS:
                orders.append(self._sell(symbol, holding.qty))
                exiting.add(symbol)
                self.entry_ref.pop(symbol, None)
        return exiting

    def _entries(self, state, orders, exiting):
        """Append buys for the deepest qualifying dips, strongest first.

        A symbol qualifies when its close is at least DIP_BPS below its
        TREND_BARS mean and it is still falling over LOOKBACK bars (a
        dip in progress, not a bottom already rebounding). At most TOP_N
        positions are held; each buy spends the target weight of equity,
        bounded by the harness's weight room and the cash on hand, and a
        running cash budget keeps the batch's buys from overspending the
        account before any of them fills.
        """
        held = {symbol for symbol in self.symbols
                if symbol in state.positions and state.positions[symbol].qty > 0}
        slots = TOP_N - len(held - exiting)
        if slots <= 0:
            return
        cash_budget = state.cash
        for symbol, _depth in self._ranked_dips():
            if slots <= 0:
                break
            if symbol in held or symbol in exiting:
                continue
            want = state.equity * TARGET_WEIGHT_BPS // 10000
            spend = min(state.weight_room(symbol), want, cash_budget)
            if spend >= MIN_NOTIONAL:
                orders.append(self._buy(symbol, spend))
                self.entry_ref[symbol] = self.closes[symbol][-1]
                cash_budget -= spend
                slots -= 1

    def _ranked_dips(self):
        """Qualifying dip candidates, deepest discount first.

        Depth and momentum are computed in integer basis points against
        the symbol's own history; ties break by symbol name so the
        ranking is total and deterministic.
        """
        ranked = []
        for symbol in self.symbols:
            history = self.closes[symbol]
            if len(history) <= LOOKBACK or len(history) < TREND_BARS:
                continue
            close = history[-1]
            trend_mean = sum(history[-TREND_BARS:]) // TREND_BARS
            depth_bps = 10000 - close * 10000 // trend_mean
            if depth_bps < DIP_BPS:
                continue
            momentum_bps = close * 10000 // history[-1 - LOOKBACK] - 10000
            if momentum_bps >= 0:
                continue
            ranked.append((symbol, depth_bps))
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked

    # -- order shapes ---------------------------------------------------------

    def _buy(self, symbol, notional):
        return {
            "side": "buy",
            "symbol": symbol,
            "notional_quote_units": int(notional),
            "max_slippage_bps": SLIPPAGE_BPS,
        }

    def _sell(self, symbol, qty):
        return {
            "side": "sell",
            "symbol": symbol,
            "qty": int(qty),
            "max_slippage_bps": SLIPPAGE_BPS,
        }


BOT = RotationBot()

if __name__ == "__main__":
    makefun_bars.run(BOT.on_batch, on_hello=BOT.on_hello)
