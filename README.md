# IMC Prosperity Trading Algorithm

A Python trading strategy built for the IMC Prosperity market simulation. The algorithm reads live order books, estimates fair value, manages inventory, and submits orders while respecting strict position limits.

The current strategy combines two approaches:

- Directional accumulation for an asset with a persistent upward trend.
- Inventory-aware market making for a mean-reverting asset.

## Technologies

- Python
- IMC Prosperity trading API
- Order-book analysis
- Market making
- Inventory and risk controls
- Historical backtesting

## Strategy overview

~~~mermaid
flowchart LR
    A["Trading state"] --> B["Order books"]
    B --> C["Fair-value estimation"]
    C --> D["Strategy selection"]
    D --> E["Risk and position limits"]
    E --> F["Orders"]
    F --> G["Backtest results"]
~~~

On every simulation tick, the trader:

1. Reads the best bid, best ask, market depth, and current inventory.
2. Estimates a fair value for each product.
3. Selects aggressive or passive orders based on the product behavior.
4. Caps every action against the allowed position limit.
5. Returns orders to the exchange simulator for execution.

## Implemented strategies

### Intarian Pepper Root

Pepper Root displays a strong directional pattern in the analyzed dataset. The strategy attempts to reach the maximum permitted long position quickly and hold the exposure.

It uses:

- Multi-level ask sweeping below a calculated price ceiling.
- A passive bid for any remaining capacity.
- A safety order if the position ever exceeds the configured limit.

### Ash Coated Osmium

Osmium is treated as a mean-reverting product. The strategy estimates fair value from the deepest bid and ask liquidity, then combines opportunistic order taking with passive market making.

It uses:

- Liquidity-wall fair-value estimation.
- Aggressive buys below fair value.
- Aggressive sells above fair value.
- Two-sided passive quotes when the spread is wide enough.
- Inventory skew that adjusts quotes as exposure grows.
- Hard position limits on both sides of the book.

## Risk management

The algorithm treats position limits as part of the strategy, not an afterthought.

| Product | Position limit | Primary control |
|---|---:|---|
| Intarian Pepper Root | 80 | Remaining buy capacity and excess-position safety valve |
| Ash Coated Osmium | 50 | Separate buy and sell capacity with inventory-skewed quotes |

Additional safeguards include missing-market-data checks, bounded quote skew, and price constraints that prevent passive quotes from crossing unintentionally.

## Engineering process

I developed each product strategy independently so its assumptions, parameters, and risk controls could be evaluated in isolation.

For Pepper Root, I focused on filling the permitted position efficiently without purchasing far above the current market. For Osmium, I separated fair-value estimation, aggressive order taking, passive quoting, and inventory management so each behavior could be tuned through backtesting.

The implementation uses small helper functions for order-book operations and product-specific strategy methods, keeping the exchange entry point concise and making future strategies easier to add.

## Running the backtest

Install the Prosperity backtester:

~~~bash
pip install -U prosperity3bt
~~~

Run the current strategy against round-one data:

~~~bash
prosperity3bt trader.py 1 --data . --merge-pnl
~~~

The backtester produces simulated profit and loss, position history, and trade logs that can be used to compare strategy changes.

## Repository structure

~~~text
.
├── trader.py        # Strategy, pricing, execution, and risk logic
├── datamodel.py     # Competition market and order types
└── README.md        # Project documentation
~~~

## What I learned

This project strengthened my understanding of:

- How an order book represents supply, demand, and available liquidity.
- Why fair value depends on more than the best visible bid and ask.
- How inventory risk changes otherwise profitable market-making quotes.
- The tradeoff between aggressive execution and passive price improvement.
- How to validate a trading hypothesis through repeatable backtesting.
- Why risk constraints must be enforced inside every execution path.

## Next improvements

- Record and publish comparable backtest results for each strategy revision.
- Add parameter sweeps for edge, spread, and inventory-skew values.
- Build charts for profit and loss, inventory, and drawdown.
- Add more products and product-specific signals.
- Introduce structured logging for fills and strategy decisions.
- Add regression tests for position limits and order-generation behavior.

## Disclaimer

This repository is an educational market-simulation project. It is not financial advice and is not designed to place trades in live markets.
