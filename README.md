# Trading Terminal

Practice trading with $100,000 of virtual money, research companies and markets, and see whether your trades beat the S&P 500. It runs on your own computer, needs no account or API key (only earnings call transcripts ask for a free one), and never places a real trade.

![The Trade tab with a year of Microsoft prices, the buttons to buy and sell, and a watchlist](docs/screenshots/trade-tab.png)

- **Paper trading:** stocks, funds, bonds, options, short selling and 18 currencies, in up to 10 separate portfolios.
- **Your results:** profit by stock, risk, dividends, tax, a trading journal, and why you beat or trailed an index.
- **Research:** financial statements, SEC filings, DCF and other valuations, earnings, stock ideas and a screener.
- **Forecasts:** ARIMA, XGBoost, an LSTM neural network and more, each tested on past prices.
- **Markets:** world indexes, the economy, bonds, currencies, commodities and real estate.

Built with Python, FastAPI, SQLite, yfinance and Lightweight Charts.

## Start the app

You need [Python](https://www.python.org/downloads/) 3.10 or newer and an internet connection. Click **Code** on this page, then **Download ZIP**, and unzip it. Or clone it with Git.

**On Windows,** double-click `start.bat`. It installs what is missing, starts the app and opens the page. The first start takes a few minutes. If the page says it can't connect, wait a moment and refresh it.

**On Mac or Linux,** open a terminal in the folder that contains `serve.py`:

```
python3 -m pip install -r requirements.txt
python3 serve.py
```

Then open http://127.0.0.1:8000 in your browser.

Keep the terminal window open while you use the app. To stop it, press **Ctrl+C** there.

**To update,** stop the app, run `git pull` in its folder and start it again. Your trades stay.

## Your data

Everything you do is saved on your computer, next to `start.bat`:

| | |
| --- | --- |
| `trades.db` | Your trades, cash, orders, alerts, notes and watchlist |
| `backups` | A copy of `trades.db` from every day the app ran |

Git leaves both alone. If you download a new ZIP instead of using Git, copy them into the new folder.

- **Go back to an earlier copy** with **Backups** at the bottom of the **Data & models** tab. [More about backups](docs/guide/news-and-data.md#backups)
- **Try something new** by creating another portfolio with **Manage** at the top of the page.
- **Start over** by stopping the app and deleting `trades.db`. This erases all your portfolios.

## What each tab does

| Tab | What's in it | Guide |
| --- | --- | --- |
| **Dashboard** | Widgets from the other tabs, which you can add, move and resize | [The basics](docs/guide/basics.md) |
| **Trade** | Price charts, technical analysis, buying and selling, orders, alerts and the watchlist | [Trade](docs/guide/trade.md) |
| **Portfolio** | Holdings, cash, performance, risk, tax, rebalancing, journal and reports | [Portfolio](docs/guide/portfolio.md) |
| **Ideas** | Stocks to buy, which of your own to consider selling, and the stock screener | [Ideas](docs/guide/ideas.md) |
| **Research** | Statements, filings, valuation, earnings and dividends of one company, and funds | [Research](docs/guide/research.md) |
| **Forecast** | Forecasting models side by side, market regimes, momentum and pairs | [Forecast](docs/guide/forecast.md) |
| **Options** | Option chain, strategy builder, Greeks and the volatility surface | [Options](docs/guide/options.md) |
| **Market** | World indexes, sectors, biggest moves and what moves together | [Markets](docs/guide/markets.md) |
| **Economy** | Interest rates, inflation, jobs and growth by country | [Markets](docs/guide/markets.md#economy) |
| **Bonds** | Yield curves, credit spreads and about 15,000 single bonds | [Markets](docs/guide/markets.md#bonds) |
| **Currencies** | Exchange rates, forward rates and your own currency risk | [Markets](docs/guide/markets.md#currencies) |
| **Commodities** | Energy, metals, crops and livestock, with futures | [Markets](docs/guide/markets.md#commodities) |
| **Alternatives** | Real estate funds, house prices and private investments | [Markets](docs/guide/markets.md#alternatives) |
| **News** | News and events of your stocks, and a financial calendar | [News](docs/guide/news-and-data.md) |
| **Data & models** | Checks of the data, how good the forecasts were, and backups | [Data & models](docs/guide/news-and-data.md#data-and-models) |

Press **/** to search the app and **?** for the keyboard shortcuts.

## How the files are organized

```
start.bat       starts the app on Windows
serve.py        starts the app on any computer
backend/        the calculations, in Python
frontend/       the page in your browser, in JavaScript
tests/          automatic checks
docs/           the guide and screenshots
```

`backend` and `frontend` have the same folders, one for each tab, plus `common` for what every tab uses. The tax estimate, for example, is in `backend/portfolio/tax` and `frontend/portfolio/tax`.

[How the code is organized](docs/code.md) lists every file, and explains how to change the app and run the checks.

## Limits

- Prices come from Yahoo and can be delayed.
- Prices that can't be right, such as zero, are left out. If the newest price of a stock is more than 7 days old, Holdings says so and you can't buy it, but you can still sell it.
- In waiting orders, a one-minute price that is more than 10% away from the minutes around it is ignored. A real jump counts as soon as the next minute confirms it.
- Orders that wait for a price, and alerts about a stock, only work for US and Canadian markets.
- DCF, valuation calculators, company comparison, stock ideas and the strategy backtest only cover stocks that trade in US dollars.
- The Buy and Sell buttons fill at the latest price Yahoo has, even when the market is closed. The other orders only fill during market hours. Neither has fees.
- Dividends arrive on the ex-dividend date, earlier than in real life, and before tax.
- Mergers and spin-offs only change your holdings after you record them under Corporate actions.
- Holdings adjust for stock splits, using the splits Yahoo reports. If a split leaves part of a share, it is paid out in cash.
- The backtest leaves out trading costs, taxes and interest on cash. Past results don't predict future ones.
- The DCF is an estimate for learning, and small changes to its inputs move the result a lot.

This project is for education only and is not investment advice.
