from typing import Dict, List, Optional

from datamodel import Order, OrderDepth, TradingState

PEPPER = "INTARIAN_PEPPER_ROOT"
OSMIUM = "ASH_COATED_OSMIUM"

POSITION_LIMITS: Dict[str, int] = {
    PEPPER: 80,
    OSMIUM: 50,
}

OSMIUM_FAIR        = 10_000
OSMIUM_SKEW_FACTOR = 0.25     # capped at ±edge to keep quotes always profitable
OSMIUM_TAKE_EDGE   = 0
OSMIUM_MIN_SPREAD  = 4
OSMIUM_EDGE        = 2        # fixed tight edge — more fills, same mean-reversion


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


class Trader:
    def run(self, state: TradingState):
        result: Dict[str, List[Order]] = {}

        if PEPPER in state.order_depths:
            result[PEPPER] = self._trade_pepper(state)
        if OSMIUM in state.order_depths:
            result[OSMIUM] = self._trade_osmium(state)

        return result, 0, ""

    def _wall_mid(self, od: OrderDepth) -> Optional[float]:
        """Average of deepest bid and deepest ask — robust fair value estimate."""
        if not od.buy_orders or not od.sell_orders:
            return None
        wall_bid = max(od.buy_orders, key=lambda p: od.buy_orders[p])
        wall_ask = min(od.sell_orders, key=lambda p: od.sell_orders[p])
        return (wall_bid + wall_ask) / 2

    def _trade_pepper(self, state: TradingState) -> List[Order]:
        """
        Price trends up ~1,000/day consistently. Strategy: be at max long (80) ASAP
        and hold. Sweep all ask levels up to a price ceiling every tick to fill fast.
        """
        od = state.order_depths[PEPPER]
        pos = state.position.get(PEPPER, 0)
        limit = POSITION_LIMITS[PEPPER]
        orders: List[Order] = []

        bid = _best_bid(od)
        ask = _best_ask(od)
        mid = _mid(od)
        if mid is None:
            return orders

        buy_cap = max(0, limit - pos)

        # Sweep all ask levels up to mid + 10 to fill as fast as possible.
        if buy_cap > 0 and od.sell_orders:
            max_buy_price = int(mid + 10)
            for ask_px in sorted(od.sell_orders):
                if buy_cap <= 0:
                    break
                if ask_px > max_buy_price:
                    break
                qty = min(buy_cap, abs(od.sell_orders[ask_px]))
                if qty > 0:
                    orders.append(Order(PEPPER, ask_px, qty))
                    buy_cap -= qty

        # Passive bid for any remaining capacity (catches ticks where ask > ceiling).
        if buy_cap > 0 and bid is not None:
            passive_px = bid + 1
            if ask is not None and passive_px >= ask:
                passive_px = ask
            orders.append(Order(PEPPER, passive_px, buy_cap))

        # Safety valve: shed anything over hard limit.
        if pos > limit and bid is not None:
            orders.append(Order(PEPPER, bid, -(pos - limit)))

        return orders

    def _trade_osmium(self, state: TradingState) -> List[Order]:
        od = state.order_depths[OSMIUM]
        pos = state.position.get(OSMIUM, 0)
        limit = POSITION_LIMITS[OSMIUM]
        orders: List[Order] = []

        fair = self._wall_mid(od) or OSMIUM_FAIR
        bid  = _best_bid(od)
        ask  = _best_ask(od)

        spread = (ask - bid) if (bid is not None and ask is not None) else 16
        edge   = OSMIUM_EDGE

        buy_cap  = limit - pos
        sell_cap = limit + pos

        # Multi-level taking: cross any ask below fair, any bid above fair
        for ask_px in sorted(od.sell_orders):
            if buy_cap <= 0 or ask_px >= fair - OSMIUM_TAKE_EDGE:
                break
            qty = min(buy_cap, abs(od.sell_orders[ask_px]))
            if qty > 0:
                orders.append(Order(OSMIUM, ask_px, qty))
                buy_cap -= qty

        for bid_px in sorted(od.buy_orders, reverse=True):
            if sell_cap <= 0 or bid_px <= fair + OSMIUM_TAKE_EDGE:
                break
            qty = min(sell_cap, od.buy_orders[bid_px])
            if qty > 0:
                orders.append(Order(OSMIUM, bid_px, -qty))
                sell_cap -= qty

        # Passive quoting with inventory skew (capped at ±edge so quotes stay profitable)
        if spread >= OSMIUM_MIN_SPREAD:
            skew = max(-edge, min(edge, int(pos * OSMIUM_SKEW_FACTOR)))
            quote_bid = (min(fair - edge - skew, bid + 1) if bid is not None
                         else fair - edge - skew)
            quote_ask = (max(fair + edge - skew, ask - 1) if ask is not None
                         else fair + edge - skew)
            if quote_bid >= quote_ask:
                quote_bid, quote_ask = fair - 1, fair + 1
            if buy_cap > 0:
                orders.append(Order(OSMIUM, int(quote_bid), buy_cap))
            if sell_cap > 0:
                orders.append(Order(OSMIUM, int(quote_ask), -sell_cap))

        return orders
