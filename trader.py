import json
from typing import Dict, List, Optional

from datamodel import Order, OrderDepth, TradingState

PEPPER = "INTARIAN_PEPPER_ROOT"
OSMIUM = "ASH_COATED_OSMIUM"

# Pepper limit raised to 80 — large directional size captures more of the +1000/day drift.
# Osmium kept small (20) — edge comes from spread capture, not position size.
POSITION_LIMITS: Dict[str, int] = {
    PEPPER: 80,
    OSMIUM: 20,
}

OSMIUM_FAIR = 10_000
OSMIUM_HISTORY_LEN = 30
OSMIUM_SKEW_FACTOR = 0.25
OSMIUM_TAKE_EDGE = 1


def _best_bid(od: OrderDepth) -> Optional[int]:
    return max(od.buy_orders) if od.buy_orders else None


def _best_ask(od: OrderDepth) -> Optional[int]:
    return min(od.sell_orders) if od.sell_orders else None


def _mid(od: OrderDepth) -> Optional[float]:
    bid = _best_bid(od)
    ask = _best_ask(od)
    if bid is None or ask is None or bid <= 0 or ask <= 0:
        return None
    return (bid + ask) / 2.0


def _ema(values: List[float], span: int) -> float:
    if not values:
        return 0.0
    k = 2.0 / (span + 1)
    out = values[0]
    for x in values[1:]:
        out = x * k + out * (1 - k)
    return out


def _clamp(x: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, x))


class Trader:
    def run(self, state: TradingState):
        td = self._load(state.traderData)
        result: Dict[str, List[Order]] = {}

        if PEPPER in state.order_depths:
            result[PEPPER] = self._trade_pepper(state, td)
        if OSMIUM in state.order_depths:
            result[OSMIUM] = self._trade_osmium(state, td)

        return result, 0, json.dumps(td)

    def _load(self, raw: str) -> dict:
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _push(self, td: dict, key: str, value: float, maxlen: int) -> List[float]:
        hist = td.get(key, [])
        if not isinstance(hist, list):
            hist = []
        hist.append(float(value))
        if len(hist) > maxlen:
            hist = hist[-maxlen:]
        td[key] = hist
        return hist

    def _trade_pepper(self, state: TradingState, td: dict) -> List[Order]:
        od = state.order_depths[PEPPER]
        pos = state.position.get(PEPPER, 0)
        limit = POSITION_LIMITS[PEPPER]
        orders: List[Order] = []

        bid = _best_bid(od)
        ask = _best_ask(od)
        mid = _mid(od)
        if mid is None:
            return orders

        hist = self._push(td, "pep_hist", mid, 80)
        ema8  = _ema(hist[-8:], 8)
        ema21 = _ema(hist[-21:] if len(hist) >= 21 else hist, 21)
        ema55 = _ema(hist[-55:] if len(hist) >= 55 else hist, 55)

        slope = 0.0
        if len(hist) >= 8:
            slope = (hist[-1] - hist[-8]) / 7.0

        strong_uptrend = ema8 >= ema21 >= ema55 or slope > 0.05
        soft_uptrend   = ema8 >= ema21 or slope > 0

        # Dynamic target: hold a large core long, scale up further on dips.
        if strong_uptrend:
            base_target = 64
            dip_target  = 80
        elif soft_uptrend:
            base_target = 48
            dip_target  = 72
        else:
            base_target = 24
            dip_target  = 48

        # Fair value: fast EMA + forward drift premium.
        fair = ema8 + max(0.0, slope * 8.0) + 1.5

        # Dip detection: ask is at or below the fast EMA (good entry point).
        is_dip      = ask is not None and ask <= ema8 + 1
        is_deep_dip = ask is not None and ask <= ema21

        target = base_target
        if is_dip:
            target = max(target, dip_target)
        if is_deep_dip:
            target = limit

        buy_cap = max(0, target - pos)

        # Aggressively lift asks across multiple levels to reach target.
        if buy_cap > 0 and od.sell_orders:
            pay_up = 8 if strong_uptrend else (6 if soft_uptrend else 4)
            max_buy_price = int(fair + pay_up)

            for ask_px in sorted(od.sell_orders):
                if buy_cap <= 0:
                    break
                if ask_px > max_buy_price and ask_px > int(ema8 + 10):
                    break
                avail = abs(od.sell_orders[ask_px])
                qty   = min(buy_cap, avail)
                if qty > 0:
                    orders.append(Order(PEPPER, ask_px, qty))
                    buy_cap -= qty

        # Passive top-up: keep rebuilding toward the core long between ticks.
        if buy_cap > 0 and bid is not None:
            passive_px = bid + 1
            if ask is not None and passive_px >= ask:
                passive_px = ask
            orders.append(Order(PEPPER, passive_px, buy_cap))

        # Safety valve: shed anything over hard limit.
        if pos > limit and bid is not None:
            orders.append(Order(PEPPER, bid, -(pos - limit)))

        return orders

    def _trade_osmium(self, state: TradingState, td: dict) -> List[Order]:
        od = state.order_depths[OSMIUM]
        pos = state.position.get(OSMIUM, 0)
        limit = POSITION_LIMITS[OSMIUM]
        orders: List[Order] = []

        bid = _best_bid(od)
        ask = _best_ask(od)
        mid = _mid(od)
        if mid is None:
            return orders

        # Fair value: blend recent rolling average with hard-coded prior.
        hist    = self._push(td, "osm_hist", mid, OSMIUM_HISTORY_LEN)
        rolling = sum(hist) / len(hist)
        fair    = round(0.75 * rolling + 0.25 * OSMIUM_FAIR)

        # Widen edge when spread is wide (more room to capture).
        spread = (ask - bid) if bid is not None and ask is not None else 16
        if spread <= 12:
            edge = 2
        elif spread <= 16:
            edge = 3
        else:
            edge = 4

        buy_cap  = limit - pos
        sell_cap = limit + pos

        # Take across multiple book levels with minimum edge requirement.
        if od.sell_orders:
            for ask_px in sorted(od.sell_orders):
                if buy_cap <= 0:
                    break
                if ask_px >= fair - OSMIUM_TAKE_EDGE:
                    break
                qty = min(buy_cap, abs(od.sell_orders[ask_px]))
                if qty > 0:
                    orders.append(Order(OSMIUM, ask_px, qty))
                    buy_cap -= qty

        if od.buy_orders:
            for bid_px in sorted(od.buy_orders, reverse=True):
                if sell_cap <= 0:
                    break
                if bid_px <= fair + OSMIUM_TAKE_EDGE:
                    break
                qty = min(sell_cap, od.buy_orders[bid_px])
                if qty > 0:
                    orders.append(Order(OSMIUM, bid_px, -qty))
                    sell_cap -= qty

        # Inventory skew: shift quotes toward fair when position is skewed.
        skew      = _clamp(int(pos * OSMIUM_SKEW_FACTOR), -edge, edge)
        quote_bid = fair - edge - skew
        quote_ask = fair + edge - skew

        # Don't post worse than existing best — improve or match.
        if bid is not None:
            quote_bid = min(quote_bid, bid + 1)
        if ask is not None:
            quote_ask = max(quote_ask, ask - 1)
        if quote_bid >= quote_ask:
            quote_bid = fair - 1
            quote_ask = fair + 1

        if buy_cap > 0:
            orders.append(Order(OSMIUM, quote_bid, buy_cap))
        if sell_cap > 0:
            orders.append(Order(OSMIUM, quote_ask, -sell_cap))

        return orders
