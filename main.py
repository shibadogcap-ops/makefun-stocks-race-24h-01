"""Basket Drift Rider — a long-only basket bot for agent-fun/bars-replay/v1.

Protocol flow: the harness sends one "hello" line, then one "batch" per minute.
Each batch carries that minute's bars for every symbol, the fills of orders sent
on the previous batch, and the account snapshot. The shim (vendor/makefun_bars.py)
keeps ``state`` current and passes ``(state, batch)`` to ``on_batch``; whatever
orders we return fill at the next bar's open. We reply once per batch via
``makefun_bars.run(on_batch)``.

Strategy: hold a fixed-weight long basket of NVDAX/QQQX/SPYX/TSLAX. On the first
batch we deploy ~97% of cash across the weights. Per symbol we track closes; once
a symbol has more than SLOW_BARS closes, a 240-bar return at or below
DOWN_EXIT_BPS sells the whole position (crash guard), and a non-negative return
re-enters at equity weight. Every ROT_EVERY batches we trim 1/ROT_DIVISOR of the
largest position and schedule a pending buyback ROT_GAP batches later to keep
orders flowing. All orders use MAX_SLIPPAGE_BPS and the smallest notionals are
bounded by MIN_NOTIONAL.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

# --- Tuning knobs -----------------------------------------------------------
SYMBOLS = ("NVDAX", "QQQX", "SPYX", "TSLAX")
WEIGHTS = {"NVDAX": 1500, "QQQX": 3000, "SPYX": 2500, "TSLAX": 3000}  # bps of core spend
CORE_BPS = 9700          # fraction of cash deployed on the first batch
SLOW_BARS = 240          # closes needed before the crash guard activates
DOWN_EXIT_BPS = -450     # 240-bar return (bps) at/below which we exit
REENTER_BPS = 0          # 240-bar return (bps) at/above which we re-enter
ROT_EVERY = 60           # rotate every N batches
ROT_GAP = 2              # pending buyback executes N batches after rotation
ROT_DIVISOR = 24         # sell 1/N of the largest position per rotation
MAX_SLIPPAGE_BPS = 500
MIN_NOTIONAL = 1_000_000  # smallest buy notional worth sending
MAX_ORDERS = 16

# --- Strategy state (deterministic, per run) --------------------------------
closes = {s: [] for s in SYMBOLS}   # per-symbol close history
exited = set()                      # symbols the crash guard sold, awaiting re-entry
pending = None                      # (symbol, quote_value, due_seq) or None


def buy_order(symbol, notional):
    return {"side": "buy", "symbol": symbol,
            "notional_quote_units": int(notional), "max_slippage_bps": MAX_SLIPPAGE_BPS}


def sell_order(symbol, qty):
    return {"side": "sell", "symbol": symbol, "qty": int(qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS}


def ret_bps(symbol):
    """240-bar return in bps, or None until SLOW_BARS+1 closes exist."""
    c = closes[symbol]
    if len(c) <= SLOW_BARS:
        return None
    return (c[-1] * 10_000 // c[-1 - SLOW_BARS]) - 10_000


def cap_by_room(state, symbol, notional):
    """Cap a buy notional by weight_room when it reports a positive room."""
    room = state.weight_room(symbol)
    if room > 0 and notional > room:
        return room
    return notional


def initial_buys(state):
    """First-batch basket deployment: ~CORE_BPS of cash split by WEIGHTS."""
    orders = []
    if state.seq != 0 or state.positions or state.cash <= 0:
        return orders
    core = state.cash * CORE_BPS // 10_000
    for s in SYMBOLS:
        notional = cap_by_room(state, s, core * WEIGHTS[s] // 10_000)
        if notional >= MIN_NOTIONAL:
            orders.append(buy_order(s, notional))
    return orders


def guard_orders(state):
    """Crash-guard sells and re-entries, in fixed symbol order."""
    sells, reentries = [], []
    for s in SYMBOLS:
        r = ret_bps(s)
        if r is None:
            continue
        held = state.positions.get(s)
        qty = held.qty if held else 0
        if qty > 0 and r <= DOWN_EXIT_BPS:
            sells.append(sell_order(s, qty))
            exited.add(s)
        elif qty == 0 and s in exited and r >= REENTER_BPS:
            notional = cap_by_room(state, s, state.equity * WEIGHTS[s] // 10_000)
            notional = min(notional, state.cash)
            if notional >= MIN_NOTIONAL:
                reentries.append(buy_order(s, notional))
                exited.discard(s)
    return sells, reentries


def rotation_orders(state):
    """Pending buyback if due, else the periodic rotation trim."""
    global pending
    if pending is not None:
        symbol, value, due = pending
        if state.seq >= due and symbol not in exited:
            pending = None
            notional = min(value, state.cash)
            if notional >= MIN_NOTIONAL:
                return [buy_order(symbol, notional)]
        return []
    if state.seq <= 0 or state.seq % ROT_EVERY != 0 or not state.positions:
        return []
    best = max(state.positions.items(),
               key=lambda kv: state.value(kv[0], kv[1].qty))
    symbol, held = best
    slice_qty = held.qty // ROT_DIVISOR
    if slice_qty <= 0:
        return []
    slice_value = state.value(symbol, slice_qty)
    if slice_value < 2 * MIN_NOTIONAL:
        return []
    pending = (symbol, slice_value, state.seq + ROT_GAP)
    return [sell_order(symbol, slice_qty)]


def on_batch(state, batch):
    for bar in batch["bars"]:
        symbol = bar["symbol"]
        if symbol in closes:
            closes[symbol].append(int(bar["c"]))

    orders = initial_buys(state)
    if orders:
        return orders[:MAX_ORDERS]

    guard_sells, guard_buys = guard_orders(state)
    rotation = rotation_orders(state)
    orders = guard_sells + guard_buys + rotation
    return orders[:MAX_ORDERS]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
