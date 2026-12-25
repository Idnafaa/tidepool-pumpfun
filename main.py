"""Tidepool — Clean Pump.fun 6H paper trading entry.

The niche: young coins (at most 20 minutes, 1-8 SOL real reserves)
with broad participation — at least eight distinct non-creator
buyers and ten trades behind 0.2-3 SOL of net buying in the last
two minutes, reserves still growing. Net buying above 3 SOL is
treated as exhaustion and skipped. A stricter-breadth sibling of
the Ember Flow shape; on the dev window it trades less often and
with a flatter drawdown profile.

Everything was tuned on the kit dev window with an own replay
simulator whose fills are delayed 2 seconds: with instant fills,
broad momentum variants showed several SOL of phantom profit that
harness latency erases through adverse selection. Under delayed
fills the surviving shape is tight exits — +60% take profit, -3%
stop, 5% trailing stop in profit, 15-minute max hold, stale exit
after 5 quiet minutes — and a guardrail filler that only wakes
after hour 4 if round trips trail a 21-per-6h pace, still
quality-filtered, at 0.02 SOL.

agent-fun/replay/v2 newline JSON; deterministic, event-time only.
"""

import json
import sys
from collections import deque

LAMPORTS_PER_SOL = 1_000_000_000
CURVE_FEE = 0.0125
FLOW_SECONDS = 120

ENTRY = {           # strict entry rule: breadth over heat
    "max_age": 1200, "real_lo": 1.0, "real_hi": 8.0,
    "net_lo": 0.2, "net_hi": 3.0, "buyers": 8, "trades": 10,
    "growth": 0.15, "sell_ratio": 0.35,
}
FILLER = {          # guardrail filler rule (wider, still filtered)
    "max_age": 1200, "real_lo": 1.0, "real_hi": 8.0,
    "net_lo": 0.2, "net_hi": float("inf"), "buyers": 4, "trades": 3,
    "growth": float("-inf"), "sell_ratio": 0.6,
}
EXITS = {"take_profit": 0.60, "stop_loss": 0.03, "trail": 0.05,
         "max_hold": 900, "stale": 300}
STAKE_CEILING = 0.15
STAKE_FLOOR = 0.02      # above the 0.01 SOL guardrail minimum
FILLER_STAKE = 0.02
FILLER_START = 14400
FILLER_PACE = 21        # round trips per 6 hours
BUY_SLIPPAGE_BPS = 800
SELL_SLIPPAGE_BPS = 2000


class CoinState:
    __slots__ = ("vs", "vt", "real", "born", "creator", "trades",
                 "flow", "buyers", "hist", "last_t", "complete")

    def __init__(self, t):
        self.vs = 30e9
        self.vt = 1073e12
        self.real = 0.0
        self.born = None
        self.creator = None
        self.trades = 0
        self.flow = deque()
        self.buyers = deque()
        self.hist = deque()
        self.last_t = t
        self.complete = False

    @property
    def price(self):
        return self.vs / self.vt if self.vt else 0.0

    def proceeds(self, tokens):
        if tokens <= 0 or self.vt <= 0:
            return 0.0
        gross = self.vs - self.vs * self.vt / (self.vt + tokens)
        return gross / LAMPORTS_PER_SOL * (1 - CURVE_FEE)

    def flow_totals(self):
        net = buy = sell = 0.0
        for _, value in self.flow:
            net += value
            if value > 0:
                buy += value
            else:
                sell -= value
        return net, buy, sell


class TidepoolBot:
    def __init__(self, hello):
        caps = hello.get("caps", {})
        self.max_positions = int(caps.get("max_open_positions", 5))
        self.max_orders = int(caps.get("max_orders_per_batch", 16))
        self.cap_bps = int(caps.get("max_order_bps_of_real_reserve", 100))
        self.cash = int(hello["capital"]["lamports"]) / LAMPORTS_PER_SOL
        self.coins = {}
        self.positions = {}
        self.entry_meta = {}
        self.pending = set()
        self.traded = set()
        self.round_trips = 0
        self.first_t = None
        self.order_seq = 0

    def client_id(self):
        self.order_seq += 1
        return "o%d" % self.order_seq

    def coin(self, mint, t):
        state = self.coins.get(mint)
        if state is None:
            state = self.coins[mint] = CoinState(t)
        return state

    def apply(self, event):
        t = int(event.get("timestamp", 0))
        if self.first_t is None and t:
            self.first_t = t
        coin = self.coin(event["mint"], t)
        kind = event.get("event")
        if kind == "CreateEvent":
            coin.born = t
            coin.creator = event.get("creator")
            coin.vs = float(event["virtual_sol_reserves"])
            coin.vt = float(event["virtual_token_reserves"])
        elif kind == "CompleteEvent":
            coin.complete = True
        elif kind == "TradeEvent":
            coin.vs = float(event["virtual_sol_reserves"])
            coin.vt = float(event["virtual_token_reserves"])
            coin.real = float(event["real_sol_reserves"]) / LAMPORTS_PER_SOL
            coin.trades += 1
            coin.last_t = t
            amount = int(event["sol_amount"]) / LAMPORTS_PER_SOL
            coin.flow.append((t, amount if event.get("is_buy") else -amount))
            if event.get("is_buy") and event.get("user") != coin.creator:
                coin.buyers.append((t, event.get("user")))
            coin.hist.append((t, coin.real))
            cutoff = t - FLOW_SECONDS
            for dq in (coin.flow, coin.buyers, coin.hist):
                while dq and dq[0][0] < cutoff:
                    dq.popleft()
        return t

    def qualifies(self, mint, t, rule):
        coin = self.coins[mint]
        if coin.complete or mint in self.traded or mint in self.pending:
            return None
        age = t - (coin.born if coin.born is not None else t)
        if age > rule["max_age"]:
            return None
        if not (rule["real_lo"] <= coin.real <= rule["real_hi"]):
            return None
        if coin.trades < rule["trades"]:
            return None
        net, buy, sell = coin.flow_totals()
        if not (rule["net_lo"] <= net <= rule["net_hi"]):
            return None
        if len({user for _, user in coin.buyers}) < rule["buyers"]:
            return None
        growth = coin.real - (coin.hist[0][1] if coin.hist else coin.real)
        if growth < rule["growth"]:
            return None
        if sell > rule["sell_ratio"] * max(buy, 1e-9):
            return None
        return net

    def sells(self, now):
        orders = []
        for mint in list(self.positions):
            coin = self.coins.get(mint)
            meta = self.entry_meta.get(mint)
            if coin is None or meta is None:
                continue
            tokens, cost = self.positions[mint]
            meta["peak"] = max(meta["peak"], coin.price)
            ret = coin.proceeds(tokens) / cost - 1 if cost > 0 else 0.0
            held = now - meta["t"]
            reasons = (
                coin.complete,
                ret >= EXITS["take_profit"],
                ret <= -EXITS["stop_loss"],
                held >= EXITS["max_hold"],
                now - coin.last_t > EXITS["stale"] and held > 60,
                ret > 0 and coin.price <= meta["peak"] * (1 - EXITS["trail"]),
            )
            if any(reasons):
                orders.append({"side": "sell",
                               "client_id": self.client_id(),
                               "mint": mint, "token_amount": str(tokens),
                               "max_slippage_bps": SELL_SLIPPAGE_BPS})
                del self.positions[mint]
        return orders

    def buys(self, now, touched):
        elapsed = now - (self.first_t or now)
        filling = (elapsed > FILLER_START
                   and self.round_trips + len(self.positions)
                   + len(self.pending) < FILLER_PACE * elapsed / 21600)
        rule = FILLER if filling else ENTRY
        slots = self.max_positions - len(self.positions) - len(self.pending)
        if slots <= 0:
            return []
        ranked = []
        for mint in dict.fromkeys(touched):
            if mint in self.positions:
                continue
            score = self.qualifies(mint, now, rule)
            if score is not None:
                ranked.append((-score, mint))
        ranked.sort()
        orders = []
        for _, mint in ranked[:slots]:
            coin = self.coins[mint]
            stake = min(coin.real * self.cap_bps / 10000.0,
                        FILLER_STAKE if filling else STAKE_CEILING)
            if stake < STAKE_FLOOR or self.cash <= stake * 1.02:
                continue
            orders.append({"side": "buy", "client_id": self.client_id(),
                           "mint": mint,
                           "quote_lamports": str(int(stake * LAMPORTS_PER_SOL)),
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            self.pending.add(mint)
            self.traded.add(mint)
            self.entry_meta[mint] = {"t": now, "peak": coin.price,
                                     "buy_sol": stake}
            self.cash -= stake * 1.02
        return orders

    def on_batch(self, batch):
        now, touched = 0, []
        for mark in batch.get("marks", []):
            coin = self.coin(mark["mint"], now)
            coin.vs = float(mark["virtual_quote_reserves"])
            coin.vt = float(mark["virtual_token_reserves"])
            coin.real = float(mark["real_quote_reserves"]) / LAMPORTS_PER_SOL
        for fill in batch.get("fills", []):
            self.pending.discard(fill["mint"])
            if fill.get("side") == "sell" and fill.get("status") == "filled":
                meta = self.entry_meta.get(fill["mint"])
                if meta and meta["buy_sol"] >= 0.01:
                    self.round_trips += 1
        account = batch.get("account", {})
        if account:
            self.cash = int(account["cash_lamports"]) / LAMPORTS_PER_SOL
            self.positions = {
                p["mint"]: (int(p["token_amount"]),
                            int(p["cost_lamports"]) / LAMPORTS_PER_SOL)
                for p in account.get("positions", [])
                if int(p["token_amount"]) > 0}
        for event in batch.get("events", []):
            now = max(now, self.apply(event))
            if event.get("event") == "TradeEvent":
                touched.append(event["mint"])
        if not now:
            return []
        return (self.sells(now) + self.buys(now, touched))[:self.max_orders]


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            bot = TidepoolBot(message)
        elif kind == "batch" and bot is not None:
            sys.stdout.write(json.dumps(
                {"type": "reply", "seq": message["seq"],
                 "orders": bot.on_batch(message)}) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
