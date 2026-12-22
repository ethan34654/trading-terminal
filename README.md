# Trading Terminal

A free paper trading app with price charts, a 20-day moving average and portfolio tracking. It starts with $100,000 of virtual cash and supports USD stocks.

Built with Python, FastAPI, SQLite, yfinance and Lightweight Charts.

## Automatic refresh

While the page is open, the charts, portfolio, watchlist and any DCF result on screen update every 3 minutes. If the tab is in the background, they update when you return to it. **Refresh chart** updates the chart right away. Prices come from Yahoo and can be delayed.

## Performance against the S&P 500

A chart of your account's value next to $100,000 in the S&P 500, starting at the last close before your first trade. It adds one point per trading day, and the newest one follows the latest prices. Neither line counts dividends.

## Watchlist

Save tickers to see their latest prices and the change since the previous close in one table. Click a ticker to open its chart. The list is stored in `trades.db` next to your trades.

## DCF valuation

Enter a ticker to see an estimated value per share next to the market price, in bear, base and bull cases. The starting growth, discount rate and terminal growth come from the company's own history, and you can change all three.

A sensitivity table below the cases shows the base value per share at discount rates and terminal growth rates up to one percentage point higher and lower.

The method is ported from my [equity valuation platform](https://github.com/ethan34654/equity-valuation-platform): five years of unlevered free cash flow plus a Gordon growth terminal value, discounted at WACC. Unlike the Excel models there, it counts short-term investments as cash and uses the latest 10-year US Treasury yield as the risk-free rate. It covers non-bank companies that report in USD. For education only, not investment advice.

## Strategy backtest

Tests one rule on a stock's past prices: buy when the price closes above its 20-day average, and sell when it closes back below. The result is shown next to buying once and holding. Each signal trades at the next day's opening price, because a day's close isn't known until the day is over. Trading costs, taxes and interest on cash are left out. It doesn't touch your paper trades.

## Run it

```
pip install -r requirements.txt
python -m uvicorn app:app
```

Then open http://127.0.0.1:8000