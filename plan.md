# IMC Round 1 — Trading Algorithm Plan

## Overview

Building a market-making algorithm for two products in IMC Prosperity Round 1.
Reference: [Frankfurt Hedgehogs writeup](https://github.com/TimoDiehm/imc-prosperity-3/tree/main) — 2nd place globally, 1,433,876 SeaShells.

---

## Data Analysis

**Source:** `/ROUND1/prices_round_1_day_{-2,-1,0}.csv` and `trades_round_1_day_{-2,-1,0}.csv`

### ASH_COATED_OSMIUM
| Day | Mid Price Range | Bid Wall | Ask Wall |
|-----|----------------|----------|----------|
| -2  | ~9,999–10,005  | ~9,992   | ~10,008  |
| -1  | ~9,992–9,994   | ~9,992   | ~10,008  |
|  0  | ~10,000–10,003 | ~9,992   | ~10,008  |

- True fair value fixed at **10,000** — analogous to "Rainforest Resin" in reference
- Spread ~16 wide; walls deep and stable at 9992/10008
- No trend — pure spread capture

### INTARIAN_PEPPER_ROOT
| Day | Mid Price Range |
|-----|----------------|
| -2  | ~9,998–10,003  |
| -1  | ~10,998–11,003 |
|  0  | ~11,998–12,004 |

- Clear **upward drift of +1,000/day** (~0.1/tick)
- Requires directional, long-biased strategy — symmetric market making loses money

---

## Key Insights

**Wall Mid vs Raw Mid** (from Frankfurt Hedgehogs writeup):
> *"The most reliable way to estimate the true price was identifying the bid/ask walls — deep liquidity levels — and averaging them. Much more stable than raw mid."*

**Simulation order** (from writeup):
> *"Deep-liquidity makers first, then takers, then our bot. We see the full book before acting. No racing needed."*

---

## Backtest Results

| Version | Score | Key change |
|---------|-------|-----------|
| v1 — basic market making | ~4,000 | symmetric, fixed fair value |
| v2 — momentum bias + dynamic asks | ~4,000 | biased fair, dynamic ask offsets |
| v3 — current | **9,500** | large PEPPER limit (80), EMA trend, dip detection, OSMIUM inventory skew |

---

## Current Strategy (v3)

### INTARIAN_PEPPER_ROOT — EMA Trend + Dip Detection
*Position limit: **80**. Large directional size is the primary P&L driver.*

**Trend detection (EMA stack on rolling mid history, up to 80 ticks):**
- `ema8`, `ema21`, `ema55`
- `slope = (mid_now - mid_8_ago) / 7`
- `strong_uptrend` = ema8 ≥ ema21 ≥ ema55 OR slope > 0.05
- `soft_uptrend` = ema8 ≥ ema21 OR slope > 0

**Dynamic target position:**
| Trend | Base target | Dip target |
|-------|------------|-----------|
| Strong | 64 | 80 |
| Soft | 48 | 72 |
| None | 24 | 48 |

**Fair value:** `ema8 + max(0, slope × 8) + 1.5` (fast EMA + forward drift premium)

**Dip detection:**
- `is_dip` = ask ≤ ema8 + 1 → use dip_target
- `is_deep_dip` = ask ≤ ema21 → use full limit (80)

**Execution:**
- Aggressively lift asks across multiple levels up to `fair + pay_up` (8/6/4 by trend)
- Passive bid at `best_bid + 1` for remaining capacity
- Safety valve: shed above hard limit at best bid

---

### ASH_COATED_OSMIUM — Adaptive Spread Capture with Inventory Skew
*Position limit: **20**. Edge is spread capture, not size.*

**Fair value:** `0.75 × rolling_avg(30 ticks) + 0.25 × 10,000`

**Spread-adaptive edge:**
| Spread | Edge |
|--------|------|
| ≤ 12 | 2 |
| ≤ 16 | 3 |
| > 16 | 4 |

**Taking:** iterate multiple book levels; take if `ask < fair - 1` or `bid > fair + 1`

**Passive quoting with inventory skew:**
- `skew = clamp(pos × 0.25, -edge, +edge)` — shifts quotes away from current position direction
- `quote_bid = fair - edge - skew`
- `quote_ask = fair + edge - skew`
- Capped at `best_bid + 1` / `best_ask - 1`

---

## Implementation

**File:** `trader.py`

```
Trader.run(state)
├── _load(traderData) → td dict
├── _trade_pepper(state, td) → List[Order]
│   ├── _push mid to "pep_hist" (max 80 ticks)
│   ├── compute ema8/21/55, slope, trend regime
│   ├── set target from trend + dip detection
│   ├── lift asks aggressively to reach target
│   └── passive bid for remaining capacity
├── _trade_osmium(state, td) → List[Order]
│   ├── _push mid to "osm_hist" (max 30 ticks)
│   ├── fair = 0.75*rolling + 0.25*10000
│   ├── take across levels with edge filter
│   └── post skewed passive quotes
└── return result, 0, json.dumps(td)
```

**traderData schema:**
```json
{ "pep_hist": [10000.0, ...], "osm_hist": [10000.0, ...] }
```

---

## Verification Checklist

- [ ] PEPPER_ROOT position trends toward 64–80 and holds during uptrend
- [ ] OSMIUM position stays within ±20, oscillates near 0
- [ ] No orders cross the spread (simultaneous buy > sell)
- [ ] Backtest with [Jmerle's backtester](https://github.com/jmerle/imc-prosperity-3-backtester)
- [ ] Upload to network and verify PnL

---

## Potential Next Improvements

1. **Sell-side for PEPPER:** currently no active selling — add a shed mechanism when trend weakens (ema8 crosses below ema21)
2. **Multi-day drift calibration:** verify +1000/day trend holds in live round, adjust EMA spans accordingly
3. **Informed trader detection:** watch for predictable bot trades at daily extremes (Squid Ink pattern from reference)
