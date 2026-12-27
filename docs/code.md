# How the code is organized

Back to the [README](../README.md).

The app has two sides. `backend` is the Python program that fetches prices, does the calculations and saves your trades. `frontend` is the page in your browser. Both have **the same folders, one for each tab of the app**, and a feature usually has the same file name on both sides. The tax estimate, for example, is `backend/portfolio/tax/tax.py` and `frontend/portfolio/tax/tax.js`.

```
start.bat            starts the app on Windows
serve.py             starts the app on any computer
requirements.txt     the Python packages it needs
backend/             the calculations, in Python
  app.py             the web server: puts all parts together, and has prices, trades and the watchlist
  common/            what every tab uses
  trade/ portfolio/ research/ ...   one folder for each tab
  trails/            describes where each number on the page comes from
frontend/            the page, in JavaScript
  index.html         the page itself, its styles and what all sections share
  common/            what every tab uses
  trade/ portfolio/ research/ ...   one folder for each tab
tests/               automatic checks
docs/                this file, the guide and the screenshots
```

`trades.db` and `backups` appear next to `start.bat` when the app runs. They hold your own data and are never uploaded to GitHub.

## Change something

- **Find a section:** open the folder of its tab. The first lines of each file say what it does.
- **Import a file** by its full place, such as `from backend.portfolio.tax import tax_rates`.
- **Add a script to the page:** put it in the folder of its tab in `frontend`, serve it with `add_script(router, "portfolio/cash.js")` in the Python file it belongs to, and add a `<script>` line with the same address to `frontend/index.html`.
- **Write to `trades.db`:** read the top of `backend/portfolio/portfolios.py` first.
- **Start the app** with `python serve.py`. After a change to a Python file, stop it with Ctrl+C and start it again. After a change in `frontend`, reloading the page is enough.

## Check that it still works

Install what the checks need once, then run them all or only one file, from the folder that contains `serve.py`:

```
python -m pip install -r requirements.txt openpyxl httpx
python -m unittest
python -m unittest tests.test_bonds
```

The checks use made-up numbers and don't touch your trades.

## Main files

| File | What it does |
| --- | --- |
| `backend/app.py` | Web server, prices, paper trades and watchlist |
| `frontend/index.html` | The page and its tabs, price chart, portfolio and watchlist, its styles and what all sections share: `money`, `pct`, `change` and `day` to write numbers and dates, `table`, `pie`, `newChart`, and the classes `key` and `read` for a chart's legend and numbers |
| `backend/trails/` | Describes how the numbers on the page were worked out, for the box that opens when you click one |

## common

What the whole app uses: prices from Yahoo, exchange rates, search, and the tools that every section shares.

| File | What it does |
| --- | --- |
| `shared.py` | What many files need: the ticker check, reading Yahoo's numbers, serving scripts and error messages |
| `yahoo.py` | Checks prices before they are used, remembers daily prices for a while and fetches data that yfinance doesn't cover |
| `look.py`, `look.js` | Company logos, small price lines, folding, dark and light, loading, error and success messages, and the bubble next to the mouse over a chart |
| `elements.js` | Small helpers that the dashboard builds its page with |
| `global_search.py`, `global_search.js` | The search box at the top of the page |
| `search.py`, `search.js` | Search by company name, in every box that takes a ticker |
| `ranges.py`, `time_ranges.js` | The time ranges of the line graphs, for the report and for the page |
| `short_rate.py` | The safe rate in the Sharpe and Sortino ratios: what 3-month government rates paid while something was measured, by currency |
| `currencies.py` | Exchange rates, and which currency each stock trades in |
| `chart_export.py`, `chart_export.js` | The line and the Excel button above each graph and table, and the file it saves |
| `figures.py` | Sales growth, margins, debt and cash flow from financial statements, for the screener and the comparison |
| `setup.js` | Remembers how you left each tab. A section names the ids of its lists and checkboxes in `setup.boxes` |
| `fresh.js` | Keeps sections on screen up to date without losing your place |
| `sources.py`, `sources.js` | The box that opens when you click a number, and where the latest prices come from |
| `tape.py`, `terminal.js` | The market bar at the very top, and the keyboard shortcuts |
| `quick.js` | Small conveniences: undo for the watchlist, the most shares you can buy, sorting by a column |
| `lightweight-charts.js` | The chart library, made by TradingView. Not edited here |

## dashboard

The Dashboard tab.

| File | What it does |
| --- | --- |
| `dashboard.py`, `dashboard.js`, `dashboard_widgets.js` | The dashboard and its widgets. `dashboard.js` explains how to add a widget |

## trade

The Trade tab: the stock on the chart, orders and alerts.

| File | What it does |
| --- | --- |
| `stock.py`, `stock.js` | Stock details and ratios, and their section of the page |
| `stock_risk.py`, `stock_risk.js` | Risk and beta of the stock on the chart |
| `candles.py` | Hourly and 1-minute candles of the price chart |
| `compare_chart.py`, `compare_chart.js` | Stocks and indexes as lines from the same start, and their section of the page |
| `seasonality.py`, `seasonality.js` | How a stock did in each month, and its section of the page |
| `technical.py`, `technical.js` | Technical analysis: the indicators, levels and trendlines on the price chart |
| `orders.py`, `orders.js` | Limit, stop and stop-limit orders: the background check, fills and their section of the page |
| `alerts.py`, `alerts.js` | Smart alerts: the conditions, the background check and their section of the page |
| `more_alerts.py` | Alerts about the whole account, coming dates, and more prices and indicators |
| `watch_alerts.py` | Alerts about estimated value, the risk of the account and economic announcements, and the ready-made sets |
| `extended_hours.py`, `extended_hours.js` | Prices before and after market hours |

## portfolio

The Portfolio tab: what you own, your cash, and how the account did.

| File | What it does |
| --- | --- |
| `performance.py` | Daily account value and the S&P 500 comparison |
| `portfolio_time.py`, `portfolio_time.js` | The account by minute, hour and day, and its section of the page |
| `splits.py` | Adjusts holdings for stock splits |
| `portfolios.py`, `portfolios.js` | Separate portfolios, the change of an older `trades.db`, and the switcher. Read the top of `portfolios.py` before you write to `trades.db` |
| `benchmarks.py`, `benchmarks.js` | Your returns against benchmarks, and the library |
| `results.py`, `results.js` | The profit of each stock, and its section of the page |
| `outperformance.py`, `outperformance.js` | Why you beat or trailed an index: the effects, how they add up over time, and their section of the page |
| `index_sectors.py` | How big each sector was in an index on every past day, and what it returned |
| `xray.py`, `xray.js` | Portfolio X-ray, concentration warnings and correlation table |
| `look_through.py` | What the X-ray shows about funds: exposure by company, sector and country, overlap, fees and what moved them, with a description of each calculation |
| `montecarlo.py`, `montecarlo.js` | Monte Carlo simulator |
| `mixes.py` | The mathematics of the five methods of Suggested mix, and the limits they share |
| `optimize.py`, `optimize.js` | Suggested mix: its inputs, limits, fair check and its section of the page |
| `cash.py`, `cash.js` | Dividends, adding and withdrawing cash, and their section of the page |
| `positions.py` | What short positions, options, bonds and other currencies are worth, how much cash backs them, and how they follow splits and dividends |
| `practice.py`, `positions.js` | Placing those trades, settling options on their last day, buying back when cash runs low, and their sections of the page |
| `reinvest.py`, `reinvest.js` | Dividend reinvestment: the background check, purchases and their part of the cash section |
| `cashflow.js` | Cash flow by month or year, inside the cash section |
| `rebalance.py`, `rebalance.js` | Target percentages, the trades that reach them and their section of the page |
| `transactions.py`, `transactions.js` | Transaction log |
| `journal.py`, `journal.js` | Trading journal: notes, the result of each buy and their section of the page |
| `journal_patterns.py`, `journal_patterns.js` | The journal's patterns: sales figures, habits, and buys by reason |
| `corporate_actions.py`, `corporate_actions.js` | Corporate actions of your stocks, and their section of the page |
| `holding_changes.py` | The mergers and spin-offs you record, and what they do to your holdings |
| `performance.js`, `dcf.js`, `backtest.js`, `news.js` | Their sections of the page |

## portfolio/risk

The risk sections of the Portfolio tab.

| File | What it does |
| --- | --- |
| `risk.py`, `risk.js` | The parts of the account by stock and sector, for the reports, and its biggest drop, with the Portfolio risk section of the page |
| `metrics.py`, `metrics.js` | Volatility, beta, Sharpe ratio and Sortino ratio of today's holdings, inside the portfolio risk section |
| `risk_positions.py` | How short positions, options, bonds and other currencies move, for the risk tools |
| `analytics.py`, `analytics.js` | Portfolio analytics: the section and what its views share |
| `frontier.py`, `value_at_risk.py`, `portfolio_risk.py`, `liquidity.py`, `stress.py`, `drawdown.py`, `harvest.py` and their `.js` files | Its views: efficient frontier, value at risk, risk by holding and factors, liquidity, stress test, drawdowns and rolling returns, tax-loss harvesting |

## portfolio/tax

The tax estimate in the Portfolio tab.

| File | What it does |
| --- | --- |
| `tax.py`, `tax.js` | Tax estimate: exchange rates, tax years and its section of the page |
| `tax_countries.py` | Each country's tax rules and rates |
| `tax_others.py` | Bonds and money in other currencies for the tax estimate |
| `tax_lots.py` | The cost and gain of each sale, by each country's rule |
| `tax_rates.py` | Canadian federal and provincial tax rates |

## portfolio/reports

Reports and export in the Portfolio tab.

| File | What it does |
| --- | --- |
| `export.py`, `export.js` | The lists, and their section of the page |
| `report.py` | What a report says: its numbers, tables and sentences |
| `report_excel.py` | Writes the Excel files |

## ideas

The Ideas tab: stocks to buy or sell, the test of those rules, and the screener.

| File | What it does |
| --- | --- |
| `suggest.py`, `suggest.js` | Stock ideas: rules, share amounts and their section of the page |
| `screener.py`, `screener.js` | Stock screener: Yahoo's stock lists, filters, the background check, alerts and their section of the page |
| `sell_ideas.py`, `sell_ideas.js` | Which of your own stocks to consider selling: rules, share amounts and their section of the page |
| `idea_test.py`, `idea_test.js` | Test of the stock ideas' price trend rules on past prices, and its section of the page |

## research

The Research tab: one company or fund up close.

| File | What it does |
| --- | --- |
| `company_numbers.py`, `company_numbers.js` | Chart company numbers, and the line chart that Debt health uses too |
| `your_stocks.py`, `your_stocks.js` | Figures of your own stocks in space that is still empty, and the bars in the forecasting lab |
| `funds.py`, `funds.js` | Fund pages and overlap: figures and their section of the page |
| `fund_holdings.py` | What a fund holds, funds inside funds, matching companies between lists, and the overlap |
| `fund_companies.py` | Readers of the fund companies' own lists |
| `competitors.py`, `competitors.js` | Company comparison: measures, leaders and their section of the page |
| `dcf.py` | DCF model and sensitivity table |
| `football.js`, `football_field.py`, `takeovers.js` | Valuation football field, with past multiples and the takeovers you add |
| `short_interest.py`, `short_interest.js` | Short interest, borrow fees and signs of a squeeze |
| `valuation.py`, `valuation.js` | Dividend discount, residual income, comparable companies and reverse DCF, and their section of the page |
| `earnings.py`, `earnings.js` | Past earnings against estimates, saved sales estimates, and their section of the page |
| `reactions.py`, `reactions.js` | Earnings reactions, and their section of the page |
| `dividend_center.py`, `dividend_center.js` | Dividend center, and its section of the page |
| `backtest.py` | Moving average backtest |
| `company_research/` | Statements, estimates, earnings calls, owners, filings, peers, debt health and credit risk, one `.py` and one `.js` file each. `company_bonds.py` finds a company's bonds and their spreads. `long.py` joins Yahoo's statements with older ones from the SEC. `shell.js` holds their section of the page |

## forecast

The Forecast tab.

| File | What it does |
| --- | --- |
| `forecast.py`, `forecast.js` | Forecasting lab: the walk-forward test, scores, background runs and the Forecast tab |
| `forecast_portfolio.py` | Turns today's holdings into one price table for the lab |
| `forecast_models/` | The forecasting models and tools, one file each |

## options

The Options tab.

| File | What it does |
| --- | --- |
| `options.py`, `options.js` | Option chain, strategy builder, Greeks calculator and the Options tab |
| `volatility_surface.py`, `volatility_surface.js` | Volatility surface explorer in the Options tab |

## market

The Market tab.

| File | What it does |
| --- | --- |
| `market.py`, `market.js` | Market dashboard: Yahoo's stock lists, sector funds, volatility and the Market tab |
| `world.py`, `world.js` | World indexes in the Market tab. To add an index, add a line to `REGIONS` |
| `rotation.py`, `rotation.js` | Sector rotation in the Market tab |
| `market_network.py`, `market_network.js` | Market correlation network, and its companies and funds |

## economy

The Economy tab.

| File | What it does |
| --- | --- |
| `economy.py`, `economy.js` | Economy dashboard: its sources and the Economy tab |
| `economy_countries.py` | The countries that can be added to the Economy tab |

## bonds

The Bonds tab, and the bonds you buy with paper money.

| File | What it does |
| --- | --- |
| `bonds.py`, `bonds.js`, `my_bonds.js` | The Bonds tab |
| `bond_positions.py` | What the bonds you bought are worth each day, and what they pay |
| `bond_lists.py`, `bond_rates.py`, `bond_math.py` | Prices of single bonds, yield curves and credit spreads, and the arithmetic of a bond |

## currencies

The Currencies tab, and buying bonds and other currencies with paper money.

| File | What it does |
| --- | --- |
| `exchange.py`, `exchange.js` | Buying and selling bonds and other currencies, and their section of the page |
| `currency_market.py`, `currency_market.js` | The Currencies tab |

## commodities

The Commodities tab.

| File | What it does |
| --- | --- |
| `commodities.py`, `commodities.js` | The Commodities tab. To add a futures price, add a line to `FUTURES` and its code to `ORDER` |

## alternatives

The Alternatives tab: real estate and private investments.

| File | What it does |
| --- | --- |
| `real_estate.py`, `real_estate.js` | REITs, the housing market and your own real estate |
| `private_investments.py`, `private_investments.js` | Listed private equity, and the private holdings you enter |

## news

The News tab: news, events and the calendar.

| File | What it does |
| --- | --- |
| `events.py`, `events.js` | Events and news by stock, and their section of the page |
| `bookmarks.py`, `bookmarks.js` | Saved articles and events with notes, and their section of the page |
| `upcoming.py`, `upcoming.js` | Coming earnings dates for the financial calendar, and the dividend forecast with its section of the page |
| `financial_calendar.py`, `financial_calendar.js` | Financial calendar |
| `news.py` | Collects news from Yahoo Finance, The Wall Street Journal, MarketWatch and the Federal Reserve |

## data_models

The Data & models tab: checks of the data, the model scorecard and backups.

| File | What it does |
| --- | --- |
| `data_quality.py`, `data_quality.js` | Checks of the data sources and your stocks' data. To add a source, add a line to `SOURCES` |
| `backups.py`, `backups.js` | The daily copies of `trades.db`, and putting one back |
| `model_record.py`, `model_record.js` | Model scorecard and saved forecasts |

## tests

Most are named after the feature they check. The others:

| File | What it does |
| --- | --- |
| `test_forecast.py`, `test_learning.py` | Checks of the forecasting lab and its machine learning models, including that no model sees the future |
| `test_forecast_portfolio.py` | Checks of the portfolio forecast |
| `test_regimes.py`, `test_relative.py` | Checks of market regimes, and of mean reversion, momentum and pairs |
| `test_finance_models.py` | Checks of the finance models against known answers |
| `test_financial_math.py` | Checks of risk numbers, performance, optimization, Monte Carlo, indicators, valuation and taxes against hand-worked answers, a published example and other libraries |
| `test_risk_positions.py` | Checks of short positions, options, bonds and other currencies in the risk tools and the tax estimate |
| `test_price_charts.py` | Checks of short candles, compared lines and seasonality |
| `test_data_handling.py` | Checks of missing, impossible, old and jumping prices, failed downloads, and error messages |
| `test_quality.py` | Checks of the data checks and the model record |
| `test_portfolio_time.py` | Checks of the account by minute, hour and day, and of the same money in a benchmark |
| `test_time_ranges.py` | Checks of the time ranges, and that numbers and the report follow them |
| `test_report.py` | Checks of the Excel report |
| `test_watch_alerts.py` | Checks of the alerts about estimated value, risk and announcements |
| `test_platform_tools.py` | Checks of the newer alerts, calendar, transaction log, export and global search |
| `test_search.py` | Checks of which tickers each search box lists |
