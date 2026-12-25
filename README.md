# Trading Terminal

Practice trading stocks with $100,000 of virtual money, then check whether your trades beat the S&P 500. It runs on your own computer, needs no account or API key (only earnings call transcripts ask for a free one), and never places a real trade.

Built with Python, FastAPI, SQLite, yfinance and Lightweight Charts.

![One year of Microsoft candles with a 20-day moving average line, above the Buy and Sell buttons](docs/screenshots/price-chart.png)

*One year of Microsoft (MSFT) prices with the 20-day moving average.*

## What it does

A market bar, the portfolio switcher, a search box and your account total are at the top of the page, and everything else is in fifteen tabs. On a phone, the tabs are in a menu behind the button with the open tab's name.

| Tab | What's in it |
| --- | --- |
| **Dashboard** | The first page: widgets from the other tabs, which you can add, move and resize |
| **Trade** | Price chart, technical analysis, Buy and Sell, short selling, stock details and ratios, risk and beta, comparing stocks and indexes, seasonality, orders, smart alerts, watchlist |
| **Portfolio** | Holdings, single bonds and other currencies, short positions and options, cash and dividends, tax estimate, rebalancing, comparison with the S&P 500 and a library of benchmarks, profit by stock, why you beat or trailed an index, portfolio risk, analytics and X-ray, Monte Carlo simulator, corporate actions, trading journal, transaction log, reports and export |
| **Ideas** | Stock ideas to buy, which of your own stocks to consider selling, the test of their rules, and the stock screener |
| **Research** | Financial statements, analyst estimates, earnings call transcripts, owners, SEC filings, industry and competitors, debt health, credit risk, company comparison, a chart of any company number over the years, ETFs and funds, DCF valuation, valuation calculators, valuation football field and short interest, earnings analysis and reactions, dividend center and strategy backtest |
| **Forecast** | Forecasting models tested on past prices, and tools for volatility, market regimes, momentum, pairs, options, risk factors and rare crashes |
| **Options** | Option chain, buying and selling options with paper money, strategy builder, Greeks calculator and volatility surface |
| **Market** | Stock indexes around the world, sectors and which of them gain or lose strength, biggest moves, new highs and lows, volatility, and a network of what moves together |
| **Economy** | Interest rates, inflation, jobs, growth and coming announcements, for the US, Canada and other large economies you add, with a short list of bonds, currencies and commodities |
| **Bonds** | Yield curves, credit spreads, about 15,000 single bonds that you can buy with paper money, a bond calculator, and what rates would do to your own bonds |
| **Currencies** | Currency ranking, your portfolio's currencies, exchanging paper money, exchange rate charts, forward rates, interest rates, volatility and correlations |
| **Commodities** | Prices of energy (with coal), metals, crops and livestock, futures contracts, returns by year, volatility, and which ones move together |
| **Alternatives** | US real estate funds (REITs), house prices and mortgage rates, listed private equity, the private investments you enter yourself, and how much of your money is in real estate |
| **News** | News for your stocks and the market, and a financial calendar |
| **Data & models** | Whether the app's data sources work, what is odd in your stocks' data, how good the forecasting models have been, and backups |

- **Dashboard:** your account, holdings, watchlist, news and more on one page, arranged the way you like.
- **Global search:** companies, sectors, financial metrics, sections of the app and your own notes, from one box. Press `/` to jump to it.
- **Market bar:** the S&P 500, Nasdaq, TSX, VIX, 10-year yield, USD/CAD, oil and gold at the very top, and whether the US market is open. Click one to open its tab. Now and then it shows your own stocks, the biggest moves of large US companies, sectors, or other markets for a moment. The button next to it stops that.
- **Keyboard shortcuts:** press **G** and then a letter to open a tab, such as **G T** for Trade. Press **?** for the whole list.
- **Small conveniences:** click a column's name to sort your holdings or the watchlist. Trade can fill in the most shares you can buy or all you own, and has buttons for the stocks you opened last. Removing a stock from the watchlist can be undone.
- **Price charts:** candles of 1 day, 1 hour or 1 minute, with a moving average of 20 candles.
- **Before and after market hours:** what a US stock costs outside market hours, next to its price, in the watchlist and shaded on the 1-minute chart, so you see its reaction to earnings the same evening.
- **Compare stocks and indexes:** up to six of them as lines that start together at 0%, from 1 month to 40 years.
- **Seasonality:** how a stock usually did in each month of the year, how many years are behind that, and whether it could be luck.
- **Technical analysis:** Bollinger Bands, RSI with divergences, MACD with crossovers, Fibonacci levels, support and resistance, and your own trendlines, on the price chart.
- **Look and layout:** the account value, today's change and the tabs stay in view. Click a section's title to fold it, and the app remembers it. The **i** next to a title explains its numbers. The sun or moon at the top fades between a dark and a light page.
- **Every tab as you left it:** lists, checkboxes and views keep what you picked, and the last company, fund and option chain open again. Amounts, orders and other things you type into forms start empty.
- **Backups:** a copy of your trades and settings every day the app runs, and a button to put one back.
- **Logos and price lines:** holdings and the watchlist show each stock's logo and its past month. Logos come from the free [ticker-logos](https://github.com/davidepalazzo/ticker-logos) collection on GitHub, which is asked for them by ticker. A stock without one shows its first letters.
- **Name search:** type a company name or a ticker in any stock box, so "Apple" finds AAPL. The list under a box only has what that section can open, such as REITs under **One REIT up close**. Boxes start empty, with a dimmed example.
- **Stock details:** each stock's ratios, past year of prices and what the company does, below its chart.
- **Risk and beta:** how much a stock moves with the market, how much of that comes from its debt (equity, asset and debt beta), and how that changed.
- **Cash and dividends:** add or withdraw cash whenever you like. Dividends are paid into it by themselves, and a list shows where every change came from.
- **Dividend reinvestment:** a switch that puts new dividends back into the stock that paid them.
- **Cash flow:** cash added, cash withdrawn and dividends by month or year.
- **Tax estimate:** what your gains, dividends and interest would cost in tax in your country, and what selling a stock now would add.
- **Several portfolios:** up to 10 separate accounts, each with its own cash, trades, orders, alerts and journal.
- **Currencies:** a portfolio can count in US or Canadian dollars, euros, pounds and six other currencies, and hold stocks from other countries, such as RY.TO.
- **Paper trading:** buy and sell whole shares, with holdings, a pie chart of them by value, average cost, profit and loss, what moved your account today, and recent trades.
- **Limit, stop and stop-limit orders:** paper orders that buy or sell by themselves at a price you set, while the app is running, with lists of waiting, filled and cancelled orders.
- **Smart alerts:** a message when a stock or your whole account does what you are waiting for, such as reaching a price, a new 1-year high, a coming earnings report or too much money in one stock.
- **Trading journal:** why you made each trade, how each buy turned out, and which habits and reasons made or cost you money, once there are enough trades to tell.
- **Transaction log:** every trade, order, dividend, split and cash change, with your cash after each one.
- **Reports and export:** an Excel report about your portfolio, the market and the economy, with charts and tables. Lists can be saved as CSV.
- **Excel button on every graph and table:** each graph says what it shows, and each graph and table has a small button that saves its numbers as an Excel file. The file has what is on the page at that moment, such as the 1-hour candles, or a table with the countries you added and in the order you sorted it.
- **Over time:** what your account was worth by minute, hour or day, with the gain over any range.
- **Performance:** your account next to the same money in the S&P 500, with dividends on both sides.
- **Benchmarks:** your return, biggest drop, volatility, Sharpe ratio, Sortino ratio and beta next to SPY, QQQ, XIU or others from a library of indices and funds.
- **Profit by stock:** which stocks added to your return and which cost you, counting sold ones and dividends.
- **Performance attribution:** how much of the difference between you and the S&P 500, S&P/TSX 60 or Nasdaq 100 came from sectors, stock picks, cash and currencies, by month, sector and stock.
- **Portfolio risk:** your biggest drop so far, and how today's holdings would have moved over the past year.
- **Portfolio analytics:** the efficient frontier, value at risk and expected shortfall, which stocks add the most risk, factor exposure, how easily your stocks could be sold, past crashes on today's holdings, drawdowns, rolling returns and tax-loss harvesting.
- **Corporate actions:** splits, special dividends, buybacks, new shares and merger papers of your stocks, and a form that makes your holdings follow a merger or spin-off.
- **Portfolio X-ray:** what you really own by company, sector and country, looking inside every fund: hidden concentration, how much your funds overlap, what they cost and which companies moved them, with warnings when too much is in one place.
- **Monte Carlo simulator:** 10,000 possible futures for your account, with the chance of reaching an amount you choose.
- **Suggested mix:** five methods (lowest risk, risk parity, maximum diversification, mean-variance and Black-Litterman) that split your money between the stocks you own and watch, within limits you set, with a check on prices they haven't seen.
- **Rebalancing:** set a target for each stock and see the trades that get you there.
- **Watchlist:** the latest price and daily change for up to 50 stocks.
- **Company research:** income statement, balance sheet, cash flow and ratios by year or quarter, what analysts expect, what was said on its earnings calls, who owns the company, and its SEC filings.
- **Industry and competitors:** click any ratio of a stock to see it next to its industry's median and its competitors.
- **DCF valuation:** an estimated value per share in bear, base and bull cases, with a sensitivity table.
- **Valuation calculators:** four more ways to value a stock next to the DCF, with numbers you can change.
- **Chart company numbers:** any figure of up to 6 companies on one chart, such as revenue, margins, P/E or interest coverage, by year or quarter, often back to about 2009.
- **Debt health:** whether a company can pay its interest, what it owes, and a bankruptcy risk score with what it is made of.
- **Credit risk:** what a company's bonds pay above government bonds, when its debt is due, what new loans would cost, and how likely a default is, also in a recession.
- **Valuation football field:** the value ranges from several methods, the stock's own past multiples and takeovers you add, on one chart next to today's price.
- **Short interest:** how much of a stock is sold short, days to cover, past reports, the borrow fee when available, and signs of a short squeeze.
- **Earnings analysis:** past results against what analysts expected, and what the stock did after each report.
- **Earnings reactions:** how a stock moved in the days and weeks after past reports, after beats and after misses.
- **Dividend center:** a stock's dividend history and growth, whether the company can afford it, and what reinvesting could do.
- **Stock ideas:** stocks that pass a set of simple rules, with reasons and share amounts that fit your cash.
- **Stocks to consider selling:** which of your own stocks fail those checks or have become too large a part of your account, with reasons and the number of shares.
- **Stock screener:** your own filters over about 3,200 US stocks, with alerts in the app when a new stock passes a saved screen.
- **ETFs and funds:** what a fund holds, what it costs, and how much any two funds have in common, for US and Canadian funds.
- **Company comparison:** 2 to 5 companies side by side, with the leader in value, growth, profit, debt and past performance highlighted.
- **Stock idea test:** the price trend part of those rules on 5 or 10 years of past prices, against the S&P 500 and holding every stock on the list.
- **Strategy backtest:** moving average rules, such as the 50-day crossing the 200-day, tested against buying once and holding.
- **Market Forecasting Lab:** ARIMA, exponential smoothing, linear regression, random forest, XGBoost, an LSTM neural network, GARCH and more, up to five side by side on one chart, with a leaderboard of how right each would have been. For one stock or your whole portfolio.
- **Forecast tools:** the market regime, mean reversion, a momentum ranking, pairs trading, option prices, CAPM, Fama-French factors and the risk of a rare crash.
- **Financial calendar:** earnings, dividends and US and Canadian economic announcements by month.
- **Dividend forecast:** what your holdings could pay in dividends over the next 12 months, and when.
- **Single bonds:** buy and sell government and company bonds with paper money. They pay interest twice a year and the face value back at the end.
- **Money in other currencies:** exchange paper money between 18 currencies, and see what exchange rates do to it.
- **Short selling:** bet on a falling stock with paper money: borrow shares, sell them and buy them back later.
- **Options:** the calls and puts of a stock, what six common strategies can make or lose, and the Greeks of any option. Buy and sell them with paper money, and they settle by themselves on their last day.
- **Volatility surface:** implied volatility across strikes and dates in 3D or as a heat map, with the smile, skew, term structure and the stock's real past moves.
- **Economy:** the US and Canada side by side with interest rates, inflation, jobs, growth, currencies and commodities. Add the European Union, China, Germany, Japan, India, the UK and ten more.
- **Bonds:** government yield curves, what companies pay on top, the price, yield and duration of about 15,000 bonds, and what rate changes would do to yours.
- **Currencies:** which of 18 currencies rise and fall, how much of your account depends on each, 15-year charts of any pair, forward rates, interest rate gaps, volatility and correlations.
- **Commodities:** 23 of them, from oil, gas and coal to gold, nickel, wheat and coffee, with past returns, volatility, what each delivery month costs, and correlations.
- **REITs:** over 100 US real estate funds by kind of property, with price to FFO, property yield, debt and dividends, and any one of them up close.
- **Homes and commercial property:** house prices in the US and Canada, mortgage rates, empty rentals and late loans, over 20 years.
- **Private investments:** private equity firms and funds that trade on an exchange, and your own list of what has no market price, with its return a year and how the same money would have done in the S&P 500.
- **Your real estate:** what you have in REITs, inside your funds and in your own property, by kind.
- **Market dashboard:** how each sector, about 3,000 US stocks and the VIX are doing.
- **World indexes:** 23 stock indexes of the Americas, Europe and Asia Pacific in one view, with which markets are open now.
- **Sector rotation:** a chart of which sectors are gaining or losing strength against the S&P 500, over 3 months or a year.
- **Market correlation network:** an interactive graph of which companies, bonds and commodities move together, and how that changes when the market is under stress.
- **Sources and calculations:** click a number to see where it came from, how old it is, whether it is a market price or an estimate, how it was worked out and every number that went in.
- **Data quality:** a check of every data source and of the prices and figures of your stocks.
- **Model scorecard:** how the forecasting models did over all the stocks you tested, and whether saved forecasts came true.
- **Events by stock:** earnings, dividends, splits, insider trades, analyst rating changes, company reports and news for each stock you hold or watch.
- **Saved articles:** keep an article or event with your own note.
- **News:** up to 9 recent articles about the stocks you hold or watch and the wider market, each with a link to its source.

## Run it

You need [Python](https://www.python.org/downloads/) 3.10 or newer and an internet connection.

1. On this page, click **Code**, then **Download ZIP**, and unzip it. Or clone it with Git.
2. Open a terminal in the folder that contains `app.py` and install the packages:

   ```
   python -m pip install -r requirements.txt
   ```

3. Start the app:

   ```
   python serve.py
   ```

4. Open http://127.0.0.1:8000 in your browser. To stop the app, press **Ctrl+C** in the terminal.

On Windows, after step 1 you can double-click `start.bat` instead. It installs what is missing, starts the app and opens the page for you. The first start takes a few minutes.

On Mac or Linux, type `python3` instead of `python` if `python` isn't found.

Your trades, cash changes and watchlist are saved in `trades.db` in the same folder. To try something new, create another portfolio. To erase everything and start over with $100,000, stop the app and delete that file.

A copy of `trades.db` is saved in the folder `backups` every day the app runs. The section **Backups** at the bottom of the **Data & models** tab lists the copies, saves an extra one when you click, and puts one back. It says how many trades each copy has.

- **In a copy:** the trades, notes, orders, alerts and bookmarks of all portfolios, the watchlist and the dashboard. What your browser remembers is in it too, such as chosen countries, trendlines and dark or light.
- **Putting one back** replaces all of that at once. How everything was just before is saved first, so you can go back.
- **How long:** the copies of the last 14 days the app ran, the first one of each of the last 12 months, and the last 10 made before putting one back. The ones you save yourself always stay.
- **Another place:** copy the folder to a USB stick or a cloud drive now and then, because it is lost too if the computer breaks.

The first start after the update that added portfolios saves a copy of your old file as `trades-backup-DATE.db`, then turns your account into the first portfolio with everything in it. The update that added short selling and options saves a copy in the same way, and then only adds empty lists next to the old ones. The one that added bonds and other currencies does the same. An older version of the app would leave bonds and other currencies out of its numbers.

## A closer look

### Dashboard

Click **Customize** to add, remove, drag and resize widgets. With a keyboard, use the arrow keys on a widget's handle or lower right corner. Changes are saved as you make them, and **Start over** brings back the standard dashboard.

- **Widgets that show one stock**, such as a price chart, can be added more than once.
- **On a phone** the widgets stand below each other. What you change there doesn't change the wide layout.
- **A click on a widget's title** opens the full section.
- **The price chart** follows the Trade tab: it shows the stock, range and candles you last opened there. To keep one on the same stock, click **Customize** and pick **One stock** in the widget.
- **Where your money is** shows your stocks and cash as a pie chart. A stock has the same color there as in Portfolio.

The layout is kept in `trades.db`.

### Portfolios and currencies

**Manage**, next to the switcher at the top, lists your portfolios and creates, renames and removes them. Removing one saves a copy of `trades.db` first. Your first portfolio can't be removed.

- **Its own in each portfolio:** cash, trades, orders, alerts, dividends, reinvestment, targets, recorded mergers and journal. Orders, alerts and reinvestment keep working in the portfolios you aren't looking at.
- **Shared by all:** watchlist, saved screens and articles, and the dashboard's layout.
- **Currency:** you choose it when you create a portfolio, and it can't be changed later. The first one is in US dollars.
- **Stocks in another currency** are converted at the exchange rate of the day, without a fee. If you hold money in the stock's currency, you can pay with that instead, and a sale can bring in that currency: pick it under **Money to use**, next to Buy. Holdings show both amounts, and how much of a gain comes from the exchange rate alone.
- **Tickers** from other markets need Yahoo's ending, such as `RY.TO` for Toronto or `VOD.L` for London.

Rates come from Yahoo and can be delayed.

### Stock details

Open any stock by name or ticker, or click one in your holdings or watchlist. Its details are below the chart, and its address (such as `#trade/AAPL`) can be bookmarked.

- **Ratios** cover value (such as P/E and price to sales), profit, growth, debt and dividends. Each one says which period it covers and uses the latest price where a price is needed.
- **A missing number** says "Not available" with the reason, never zero. For example, a company that made a loss has no P/E.
- **Companies that report in another currency** have no price ratios, because their figures and their US price don't match.
- **ETFs** show their fee, yield and size instead.
- **Two bars** show where the price is between its low and high of the past year, and what is left of $100 of sales as profit.

Name search covers US and Canadian stocks and ETFs that still trade. Each section lists only what it can open: funds for the fund pages, stocks with options for the option chain, companies for their statements. Boxes for several tickers search for the one after the last comma. If you press Enter without picking from the list, the closest match opens. An order that waits for a price asks you to check the ticker first.

Company figures are kept for an hour.

### Risk and beta

Below the details of the stock on the chart. A beta of 1 means a stock moves as much as the S&P 500, and 2 means twice as much.

- **Equity beta** is the beta of the shares: Yahoo's, over 5 years of months, which the DCF uses too. Funds, and stocks that don't trade in US dollars, get one measured here, because Yahoo compares those with their own market.
- **Asset beta** is the beta of the business as if it had no debt: equity beta ÷ (1 + (1 − tax) × debt ÷ market value). Debt and tax are the DCF's. Banks, insurers, brokers and companies with lending arms have none, because their debt is part of the business. Neither do companies that don't trade and report in US dollars.
- **Debt beta** is a rough estimate, because bond prices aren't free. It takes the rating that usually goes with the company's interest coverage, and divides what such companies pay above Treasury bonds by the 5% extra return of stocks that the DCF uses. It is left out for companies worth less than $5 billion, or that can hardly pay their interest.
- **The charts** show how much of the beta comes from debt, how large the debt is next to the market value, each month next to the S&P 500, and the beta over the 2 years before each week.
- **Other ways to measure beta** are in a table, with the likely range. They never agree exactly.

The ratings table in `stock_risk.py` is [Aswath Damodaran's](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ratings.html) from January 2026. He updates it once a year.

### Price chart

Pick how long one candle is, then a range. Both change right away for the stock that is open.

| One candle is | Ranges | How far back Yahoo goes |
| --- | --- | --- |
| **1 day** | 1 month to 5 years | As long as the stock has traded |
| **1 hour** | 5 days to 2 years | 730 trading days, almost 3 years |
| **1 minute** | 1, 5 or 7 trading days | About 8 trading days |

Short candles show the time at the stock's own exchange and leave out dividends. The chart updates every 3 minutes (15 at night and on weekends), or when you click **Refresh chart**.

### Before and after market hours

US stocks also trade from 4:00 to 9:30 AM and from 4:00 to 8:00 PM in New York. Companies often report earnings then, so the first reaction shows up there.

- **Under the stock's price** are the latest two of these sessions. After hours is compared with that day's close, and before the open with the close of the day before.
- **In the watchlist** the newest of these prices is below the stock's own, except during market hours.
- **On 1-minute candles** those minutes are shaded. **Before and after hours** switches them off, also for the averages and other tools on the chart.
- **Few people trade then**, so prices jump more and can be gone by the next morning. Yahoo also lists some trades late, at prices from hours before. The app leaves out jumps that go straight back within 15 candles, and cuts off thin lines far from the candles around them.
- **Buying and selling here** still uses the price of market hours, and so do orders, alerts and your account's value.

Yahoo has these prices for US stocks and funds only.

### Compare stocks and indexes

Below the stock's details in the Trade tab. Add stocks and funds by name or ticker, and indexes from the list. Your browser remembers them. Until you pick something, it shows the stock on the chart next to the S&P 500.

If a stock is newer than the range you picked, every line starts on its first day. Dividends count for stocks and funds. Most indexes leave them out, and the page says which. Each line is in its own currency.

### Seasonality

The bars show the median return of each month, the thin lines the middle half of the years, and the numbers below them how many years ended higher. With fewer than 10 years, the bars are striped, because so few say little. A check called Friedman's test says how often luck alone would make the months differ this much.

### Technical analysis

The buttons above the price chart switch each tool on or off, and the app remembers your choice.

- **SMA 20:** the average of the past 20 closing prices.
- **Bollinger Bands:** two standard deviations above and below the 20-day average.
- **RSI:** 14 days, with lines at 70 (overbought) and 30 (oversold). Dashed lines mark divergences, where the price and the RSI disagree: green when the price made a lower low but the RSI a higher one, red when the price made a higher high but the RSI a lower one.
- **MACD:** 12, 26 and 9 days. Arrows mark the days its line crossed the signal line.
- **Fibonacci:** levels between the highest and lowest price of the range on the chart, or between two points you choose.
- **Support and resistance:** up to three of the nearest prices on each side where the stock turned at least twice. It looks at the past year, or 5 years on the 5-year chart.
- **On 1-hour and 1-minute candles** the same numbers count hours or minutes instead of days. Support and resistance still come from daily prices, and trendlines stay on the candles you drew them on.
- **Trendlines:** click **Draw trendline**, then two points. The line continues to the right. Click a line to select and remove it. Lines are kept per stock in your browser, not in `trades.db`.

A turning point needs five later days to confirm it, so a divergence or a new level always shows up at least five trading days late. It would not have been visible on the day itself. A crossover from today can still disappear before the market closes.

### Your portfolio over time

A graph of what your account was worth, in the Portfolio tab. One point is a minute, an hour or a day, and you pick the range.

- **Gains** count from the dashed line: the close before the range, or your money before your first trade. Cash you add or withdraw moves the line, but isn't a gain or a loss. **Gain or loss** at the top draws only the gain.
- **Up or down compared with before:** the change since the past minute, hour, day, 7 days, month and year, and since your first trade, as far back as the account goes. They stay the same whichever graph is open.
- **On this graph:** the highest and lowest point, the best and worst minute, hour or day, and the biggest drop. Pointing at the graph shows the change since the start and from the point before.
- **Minutes and hours** cover US market hours. Yahoo keeps 1-minute prices for about a week. Each trade counts from the minute you made it.
- **One price a day** is all there is for exchange rates, bonds, options and money in other currencies, so those change at the end of each day.
- **It updates** every 3 minutes while it is on screen, every 15 at night and on weekends, and after a trade.

### Time ranges of the line graphs

Every line graph that shows change over time has its own **Range** list, such as past week, past month, this year or past 5 years. A graph offers only the ranges it has numbers for.

- **What is next to a graph follows it:** its totals, its table and its sentences are about the days on screen. Yearly tables and tables about today don't change.
- **The Excel button** above the graph saves those same days, and so does the Excel report.
- **Several graphs at once:** where a tab has a group of them, such as the four of The economy now, a list at the top sets them all. Each can then still have its own range.
- **Your choice is remembered** for each graph. The account against the S&P 500 and your benchmarks share one range.

### Your account against the indexes

One section with two graphs. **S&P 500** and **All indexes** at the top switch between them.

#### The S&P 500

![Account value and the same money in the S&P 500, as two lines over the first trading day](docs/screenshots/performance.png)

*Taken after one trading day, which is far too short to judge a strategy, and before the app counted dividends.*

Both lines start with the same money, at the last close before your first trade. The chart adds one point per trading day, and the newest one follows the latest prices.

- **Dividends** count on both sides. Yours go to your cash. The S&P 500 side is the index with dividends reinvested (^SP500TR on Yahoo).
- **Cash you add or withdraw** goes in or out of both sides on the same day, so it is never a profit or a loss. Percentages compare the profit with the most money you have put in at one time.

### Cash and dividends

In the Portfolio tab, type an amount under the account's numbers and click **Add cash** or **Withdraw cash**. You can't withdraw more than you have in cash. Under **Cash and dividends**, a short sum and a list explain your balance.

- **Who gets a dividend:** you need to own the shares before the ex-dividend date. If you sell them on that day or later, you still get it.
- **When it is paid:** on the ex-dividend date. Real companies pay days or weeks later, but free data often leaves out that date. The share price usually falls by about the dividend on that day, so paying it then also keeps your account's value fair.
- **Dividends from while the app was off**, or from before it had this feature, are added the next time you open it. Each one is paid once.
- **Stock splits** are already counted, because the app uses the shares you had at the time.

Amounts are before tax and come from Yahoo, so one can show up late or be corrected.

**Reinvest my dividends** saves up each stock's new dividends until they cover a whole share, then buys it at the latest price. It checks every 15 minutes while the app is running, even if the page is closed. Until then the money stays in your cash. If you sell all of a stock, what it had saved up stays in cash.

**Cash flow** adds up the cash you added, the cash you withdrew and your dividends by month or year. **Your cash over time** draws your balance at the end of each day.

### Tax estimate

Choose the country you live in and answer its questions, such as your province or your other income. The estimate is for a regular taxable account, in that country's money. Your answers are kept in your browser, and nothing is taken out of your cash.

| Country | Gains | Dividends |
| --- | --- | --- |
| **Australia** | Half of a gain is taxed after 12 months | Added to your income |
| **Canada** | Half of a gain is taxed, by province | Added to your income |
| **Germany** | Flat 26.375% above the tax-free amount | The same |
| **India** | 12.5% after 24 months, otherwise added to your income | Added to your income |
| **United Kingdom** | 18% or 24% above £3,000 | Dividend rates above £500 |
| **United States** | Lower rates after a year, plus your state's rate if you type it | Long-term rates |
| **Hong Kong, Singapore, United Arab Emirates** | No tax | Only what the US keeps |
| **Another country** | A flat rate you type | A flat rate you type |

- **The cost of a sale** follows each country's rule: average cost in Canada, matching with recent purchases first in the UK, and oldest shares first elsewhere.
- **Losses** lower gains and carry forward. The rules in Canada, the US and the UK for buying a stock back within 30 days are included.
- **Bonds:** interest is taxed like income in most countries, and what you paid the seller for built-up interest comes off it. A gain counts like that of a stock, except in Australia and India, and in Germany in its own way.
- **Other currencies:** a gain counts in Australia, Canada (above C$200 a year), India and the US. Germany's and the UK's are listed but not taxed here. Paying for a stock with such money counts as selling it.
- **Not included:** short positions and options.
- **Dividends** are treated as coming from US companies. The US keeps part of them, and that counts towards the tax at home.
- **Exchange rates** of each day are used, so a gain can come from the rate alone.
- **Tax years** follow the country, for example April 6 to April 5 in the UK.

The rates are for 2026, or the tax year that starts in 2026, and are used for every year until `tax_countries.py` and `tax_rates.py` are updated. Australia's rules change on July 1, 2027, and the new ones aren't included. The section lists what else is left out. This is not tax advice.

### Rebalancing

You pick the percentages here. **Suggested mix** is the other way around: the app picks them, by a method you choose, and can send them here as your targets.

Type a target percentage for each stock and click **Suggest trades**. The table shows what you own now, and each change in shares, in money and as a percentage of the shares you own. Percentages are of the whole account, and what is left over is cash. A stock without a target stays as it is, and you can add stocks you don't own yet. Trades are in whole shares and never cost more than you have. It never trades for you, and it remembers your targets.

### Trading journal

At the bottom of the Portfolio tab. After a trade, a box below Buy and Sell asks why you made it. The trade is already saved by then, so you can ignore the box and add the note later. Orders that filled by themselves and older trades can have notes too.

- **Each buy's result** is its profit so far. A sell uses up your oldest shares of that stock first, so this can differ from the profit based on average cost in Holdings. Dividends aren't included.
- **What your trades show** is below the list. It has how often your sales made money and how often they need to, a chart of their results and one of how long you held them.
- **Habits that can cost money** checks for seven known mistakes: selling winners and keeping losers, selling too early, buying after a jump, buying more of a loser, buying right after a loss, much bigger bets, and buying a lot in one day. **Details** explains each one and lists the trades behind it.
- **Which buys did well** compares your buys by reason, by how long you held them and by weekday.

A few trades can show any pattern by luck. So the journal judges a group only after 10 trades in at least 5 different stocks, with as many to compare them with, and buys count once they are 30 days old. Results are compared with the S&P 500 over the same days. Trades of the same stock count as related, and a pattern has to be stronger the more of them are checked at once (Holm's method). Until then it says **Too early to say** or **Could be luck**. Reinvested dividends and shares from options aren't your choice, so they aren't judged.

The journal shows your last 100 trades. Pick **Last 500** or **All time** above it to see more. For what each trade came to, and how far the price has moved since for stocks you still hold, pick **Buys and sells** in the transaction log.

Notes are saved in `trades.db` on your computer, next to your trades.

### All indexes

The second graph of **Your account against the indexes**. The table shows what the same money would be worth in each benchmark, what it would have earned, and how far you are ahead or behind in money and percent. **Percent** and **Money** switch what the graph shows.

Percentages count from the last close before your first trade, with dividends on every side. Every result is turned into your portfolio's currency. Pick up to 6 benchmarks from the library, or type another ticker. Each one is a line on the chart next to your account. The library also shows each one's past returns. A few indices only come without dividends, and say so. Cash you add or withdraw doesn't count as a return.

Volatility, Sharpe, Sortino and beta of your own results appear after 60 trading days. Until then, Portfolio risk shows them for the stocks you hold today. The safe rate in the Sharpe and Sortino ratios is the average 3-month government rate over the same time, in your portfolio's currency, such as that of US Treasury bills. Free data has none for the Singapore and Hong Kong dollar, so the US one stands in.

**Where your profit came from** adds up each stock's price gains and dividends since your first trade. The stocks add up to your total return.

**Why you beat or trailed an index** splits the difference between your return and that of the S&P 500, S&P/TSX 60 or Nasdaq 100:

- **Sectors:** you had more or less in a sector than the index, and that sector did better or worse than the rest.
- **Stock picks:** your stocks did better or worse than the same sector of the index.
- **Cash:** money that wasn't invested while the index moved.
- **Currencies:** what exchange rates did to your holdings, minus what they did to the index. The other effects leave exchange rates out.
- **Your funds, short positions and options, time of your trades, fees and small differences** only show if they mattered. A fund that is almost all in one sector, such as XLK, counts as part of that sector.

They are worked out for every day (Brinson-Fachler) and linked over time (Cariño), so they add up to the difference exactly, also for each month. The sectors of the index are rebuilt from the companies that iShares Canada lists for the end of each month, back to June 2019, and Yahoo's daily prices. From 2024 to 2026 that stayed within 0.25 percentage points of the S&P 500 fund in every month. The first time each day takes up to half a minute, because it needs the prices of every company in the index.

Other benchmarks have no free lists for past days, so they aren't offered. The same goes for the sectors that your own funds had in the past.

### ETFs and funds

In the Research tab, or click **What it holds and overlap** on the page of any fund. Type a fund for its fee, size, holdings and sectors, a chart of its returns, and a ring that shows where $1,000 in it goes. Then type a second one to see how much they overlap, as two circles, with the sectors, shared companies and returns of both next to each other.

- **Overlap** adds up, for each company, the smaller of its two parts. If Apple is 8% of one fund and 5% of the other, that is 5% in common. Share classes and listings of one company count together, and a bond counts only if it is exactly the same bond.
- **Funds of funds**, such as XEQT.TO, are followed into the funds they hold. VFV.TO holds VOO, so the two overlap completely.
- **Full lists** come from the sites of iShares (US and Canada), Vanguard in the US, State Street (SPDR) and Invesco. Most are from the last trading day, and Vanguard's are from the end of a month.
- **Other funds**, such as those of BMO, Global X and most of Vanguard Canada, have only Yahoo's list, usually the ten largest holdings. The overlap then says "at least", with the most it could be.
- **Foreign stocks** often have no common ticker in these lists and are matched by name. Some are missed, so the overlap of two world funds can be a little higher than shown.
- **Not counted:** the contracts of funds that multiply or reverse their market, such as TQQQ.

### Portfolio X-ray

- **By company:** if you own QQQ, the part of it in Apple counts as Apple, next to what you hold directly. Funds inside funds are opened too, and two share classes or listings of a company count as one. The lists are the same ones that the fund pages use.
- **What free lists leave out** stays visible as its own part and is never spread over the rest. Funds of iShares, Vanguard in the US, State Street and Invesco are known in full. Of others, such as BMO's, Yahoo names about ten holdings.
- **By sector** uses Yahoo's sector weights of each fund. **By country** is where a company has its head office. For companies in funds that comes from the lists of iShares. Many companies also earn money elsewhere.
- **Hidden concentration** names companies that you own in several places at once, and funds that are mostly the same.
- **Spreads your money like 17 equal ones** is 1 divided by the sum of the squared parts of every company, a common measure of concentration.
- **What your funds cost** adds up their yearly fees. **How much your funds overlap** compares your eight largest funds with each other. Click a number for the companies in both.
- **What moved your funds** takes the 50 largest companies in them and works out what today's amount of each gained over the period, as if you and the fund had held the same shares all along. What they don't explain is its own row: smaller holdings, trades inside the fund, fees and hedging.
- **Funds that multiply or reverse a market**, such as TQQQ, aren't opened, because their lists say little about what they depend on.
- **Currencies** are in the Currencies tab, which looks inside funds in the same way.
- **Warnings** start at 20% of your account in one company and 40% in one sector, and you can change both. They also show at the top of the page.
- **How your stocks move together** uses the past year of daily prices. "As well as 2 unrelated stocks" is the diversification ratio squared: with equal amounts of unrelated, equally jumpy stocks, it is the number of stocks.

### Monte Carlo simulator

Pick an amount, a number of years and, if you like, money to add each month. Each simulated month is 21 trading days in a row from up to 10 years of real prices, and all your stocks take the same days. That keeps their real swings and correlations.

Nobody knows the average return to come, and it matters most. So every result is shown twice: with your stocks' past average, and with an ordinary return, which is the 10-year US Treasury yield plus 5% a year times your stocks' beta. The past average usually flatters stocks that were picked after they did well.

Your mix stays as it is today, and cash earns nothing. Taxes, costs and inflation are left out. The history starts when your newest stock did, and a stock with less than a year of prices is left out.

### Portfolio risk

Your largest companies and sectors are in Portfolio X-ray, which also counts what is inside your funds. Every drop is in Portfolio analytics, under Drawdowns.

The biggest drop is the largest fall from a high to a later low since your first trade, using each day's closing value and the latest prices. A fall that recovers within the same day isn't counted. Cash you add or withdraw doesn't count as a rise or a drop.

**Volatility, beta, Sharpe ratio and Sortino ratio** show how the stocks and other positions you hold today would have moved over the past year. They are not your account's results. Volatility and beta count your cash, and the two ratios leave it out. The safe rate is the average 3-month government rate of that year, in your portfolio's currency. A stock needs a year of prices to be included.

### Suggested mix

Click **Suggest a mix** to split the money you have in stocks over the ones you own and watch. Five methods answer at once, and the buttons switch between them. It never trades, but **Use as my rebalancing targets** sends a mix to Rebalance.

- **Lowest risk** is the split that moved up and down the least.
- **Risk parity** lets every stock add the same amount of risk, so calm stocks get more money.
- **Maximum diversification** favors stocks that move differently from each other, compared with how much each swings alone.
- **Mean-variance** finds the highest expected return for the risk you accept, which is that of your mix today unless you type another. The expected return is the one that is fair for each stock's risk (CAPM), or the past average.
- **Black-Litterman** starts from what the market owns and the returns that implies, then leans towards your own expectations, such as "KO returns 12%" or "NVDA beats AAPL by 5%". How sure you are decides how far. Without any, it follows the market.
- **Limits:** the most and least in one stock, the most in a sector, the cash to keep, and a range for any single stock, sector or type of investment. Funds count as what they hold. Without your own limit, one stock gets at most 25%, or 40% with three to five stocks. If the limits can't all be met, it says which one to loosen. It needs at least three stocks. Limits and expectations are kept in your browser for each portfolio.
- **The fair check** picks each mix from the year before and measures it on the past year, next to your mix and an equal split. A mix always looks good on the prices it was chosen from, so trust this check more.
- **How this is worked out, and from what** at the bottom has the formula of the method you picked and every number that went into it.

### Portfolio analytics

One section of the Portfolio tab with nine views. All of them use past prices, and none of them trades.

- **Efficient frontier:** pick up to 15 stocks to see 5,000 random ways to split money over them, and the mixes with the least risk for their return. A slider picks the risk you accept, and the mix can become your rebalancing targets. Past averages say little about future returns, so you can switch to the return that is fair for each stock's risk (CAPM), and a check on the past year shows how such a mix really did.
- **Value at risk:** the loss that only the worst 1 in 10, 20, 40 or 100 days, weeks or months pass (VaR), and the average loss when they do (expected shortfall). It is worked out in three ways, and a check on up to five past years shows whether limits set the same way would have held. Nothing here is the most you can lose.
- **Risk by holding:** each stock's and sector's part of your ups and downs and of your worst days, and what selling a stock would do to the whole.
- **Factor exposure:** how your stocks lean towards the market, size, value, quality, investment and momentum, how much of your risk each one is, and what changes in interest rates, oil, the dollar and credit usually did to them.
- **Liquidity:** how long selling would take and what it could cost, on ordinary days, in a quiet market and in a crisis, also for an account up to 10,000 times larger. The cost is an estimate from volume and volatility. The gap between buying and selling prices isn't in free data, so it is left out.
- **Stress test:** what past crashes would have done to today's holdings, or a fall you make up. A stock that wasn't trading in a crash gets the market's fall times its beta, marked as an estimate. Everything is counted in your portfolio's currency at the exchange rates of those days, because the US dollar often rises in a crash.
- **Drawdowns and rolling returns:** falls from a high, and returns over 30 days, 90 days and a year.
- **Tax-loss harvesting:** your holdings at a loss and what selling them would do to this year's tax. It uses your answers from the tax estimate.

### Corporate actions

Splits and special dividends change your holdings and cash by themselves. Free data doesn't say what holders get in a merger or spin-off, so you record the terms once and the app works out your shares, cost and cash. Removing the record undoes it, and your saved trades never change. The tax estimate treats such a swap as a sale, and the trading journal keeps following the original stock.

### Company research

- **Financial statements:** about 4 years and 5 quarters from Yahoo, as amounts, as part of revenue or assets, or as changes. A few main figures go back much further, from the company's own reports to the SEC.
- **Analyst estimates:** expected profit and sales, how the estimates moved over 90 days, price targets, ratings and past surprises. These are other people's estimates, kept apart from the app's own forecasts.
- **Earnings calls:** what managers said and what analysts asked, back to 2010, from [Alpha Vantage](https://www.alphavantage.co/support/#api-key). You need your own free key, which allows about 25 requests a day.
  - **Paste the key** in the Earnings calls tab. It is kept in `.trading-terminal` in your home folder, outside this folder, and is only sent to Alpha Vantage. **Remove key** deletes it.
  - **A transcript is only fetched when you click for it**, and then kept in `trades.db`, so opening it again uses no request.
  - **Quarters** are the company's own fiscal ones. Companies whose year ends in January don't all number it the same way, so check the date in the call.
- **Owners:** institutions, funds and insiders. Free data has only the latest quarter, so the app saves it for the stocks you trade, watch or look up, and builds the history from then on.
- **SEC filings:** annual, quarterly and other reports, proxy statements and insider trades. Search the list, and save a filing to the News tab. Canadian companies also get a link to SEDAR+, which has no free data feed.
- **Industry and competitors:** every ratio next to its industry and competitors. In the Trade tab, click a ratio, or **Compare with industry and competitors** for all of them.
  - **The industry number** is the median of up to 30 of the largest other companies in the same industry on Yahoo. Each figure says how many of them have it, and fewer than 5 is too few.
  - **An industry with fewer than 5 other companies**, such as Apple's, is replaced by the whole sector, and the page says so.
  - **Competitors** start as the largest companies in the industry, the same ones as in the valuation calculators. Type your own tickers to replace them. Your browser remembers them for each company.

- **Debt health** has two main numbers:
  - **Interest coverage** is how many times a year of operating income pays the interest, the same number as in Risk and beta.
  - **The bankruptcy risk score** is Edward Altman's Z''-score of 1995, from four ratios of the company's books. Above 2.6 is the low-risk zone and below 1.1 the high-risk zone. It is a rough guide with many false alarms. Banks, insurers, real estate and companies that lend to their customers have none, because it wasn't made for them.

- **Credit risk** goes on from there:
  - **Credit spread and rating group** come from the prices of its bonds in US dollars, which iShares publishes for its bond funds. The rating group is A or better, BBB, BB, or B or lower. The exact letters of S&P, Moody's and Fitch aren't free, so the app doesn't have them.
  - **Default chances** come from three methods next to each other: how often companies of its group defaulted since 1981, what its bond prices imply, and Merton's model with the share price. They often disagree, and none of them is a forecast.
  - **When its debt is due** comes from its annual report to the SEC. Some companies don't list it in a form that programs can read, and then the app says so.
  - **What if things go wrong?** shows interest coverage and default chances in four bad cases, or in one you type in yourself. The cases are the app's own assumptions.
  - Banks, insurers and companies that lend to their customers get no model or what-if cases, because it wasn't made for them.

### Your stocks next to the search boxes

On a wide screen, most sections of Research, the option chain, the volatility surface and Suggested mix show a small table of your own stocks until you open one there, such as the highest dividend yields next to the dividend center. Click a ticker to use it in that section. In News, your stocks' latest moves are next to the articles.

They cover up to 12 stocks, your largest holdings first and then your watchlist, and update every 15 minutes while you use those tabs. A dash means Yahoo has no figure.

### Chart company numbers

Add up to 6 companies and pick a number: every line of the financial statements, the ratios, P/E and other multiples, or the bankruptcy risk score. Amounts can also show as the change on a year earlier, or all start at 100 to compare growth.

- **Fiscal years** can end in different months. Each dot stands at the end of the company's own year, and the page says when they don't line up. The table puts a year next to the calendar year that most of it was in.
- **How far back:** Yahoo has about 4 years and 5 quarters. Older numbers come from the company's reports to the SEC, only where the two agree on the periods they share. Otherwise the history is shorter.
- **Multiples** cover up to 5 years, by week, and are worked out as in the football field. They need a company that trades and reports in US dollars.
- **Different currencies** are turned into US dollars, at the average rate of each period, or the rate of the day for the balance sheet.

### DCF valuation

![Bear, base and bull values per share for Microsoft, their assumptions, and a sensitivity table](docs/screenshots/dcf.png)

*Microsoft (MSFT). The outlined cell is the base case.*

The model projects five years of unlevered free cash flow, adds a Gordon growth terminal value, and discounts both at the weighted average cost of capital (WACC).

- **Growth** starts from the company's own recent revenue growth.
- **The discount rate** uses the latest 10-year US Treasury yield, the stock's beta and the company's debt.
- **Terminal growth** starts at 2.5%.

The value is as of today. The forecast starts at the end of the last fiscal year, but only the cash made after the newest balance sheet counts, because the rest is already in it. Cash and debt come from that sheet too. Minority interest and preferred shares are subtracted, because they belong to others.

You can change all three rates. The sensitivity table shows the base value at discount rates and terminal growth rates up to one percentage point higher and lower.

The method is ported from my [equity valuation platform](https://github.com/ethan34654/equity-valuation-platform). Unlike the Excel models there, it counts short-term investments as cash and uses the live Treasury yield.

- **Shares** are counted as today's market value divided by the price when the annual report counts a different kind, such as Berkshire's class A shares or BP's London shares.
- **The automatic discount rate** is never below 6%, because the value grows without limit as the rate nears terminal growth. You can still type a lower one.
- **Some companies have no DCF**, and the page says why: banks, insurers, real estate trusts, companies whose debt pays for loans to their customers (such as Ford, GM, Caterpillar and Deere), and companies without operating income. The rest must trade and report in USD.

### Valuation calculators

Compares five methods for one stock: the DCF above and the four below. Open one to change its numbers, and the value updates as you type. A method that doesn't suit the company says why.

- **Dividend discount:** all future dividends in today's money. The first year has the current dividend, and growth from the second year starts from the past 3 years of regular dividends, between -5% and 12%.
- **Residual income:** book value plus the profit above what shareholders ask for. By default that extra return fades away over 10 years. It works for banks and insurers, which the DCF doesn't cover.
- **Comparable companies:** what the stock would cost at the middle P/E, forward P/E, EV/EBITDA, price to sales and price to book of similar companies. It starts with the largest ones in the same industry on Yahoo, and you can type your own.
- **Reverse DCF:** the sales growth that today's price needs, next to the growth of the past 3 years.

The dividend and residual income methods discount at the 10-year US Treasury yield plus beta times 5%, and at least 6%. All of this covers companies that trade and report in USD.

### Valuation football field and short interest

In the Research tab. Type a ticker to see the range of values from the DCF, comparable companies, dividend discount and residual income methods, next to the 52-week trading range and analysts' price targets. The dashed line is today's price.

- **Its own past multiples** are the middle half of the stock's price to earnings, sales and operating cash flow over up to five years, applied to its last four quarters. They need quarterly reports at the SEC, which most foreign companies don't file.
- **Takeovers (precedent transactions)** have no reliable free source. Add the multiples you know, up to 20 per company, and they become a bar on the chart. They are kept in `trades.db`.
- **A method without a value** is named below the chart with the reason. That includes one that comes out at zero or less, because a share can't be worth less than nothing.
- **A bar that says little**, because its ends are far apart or its weakest case is below zero, has a note below the chart.

**Short interest** shows the share of the float sold short, the days to cover and what the shorted shares are worth.

- **Past reports** come from FINRA, twice a month, for up to five years. If FINRA doesn't answer, Yahoo's two latest reports are shown instead. Every part of the float uses today's float.
- **The borrow fee** comes from Interactive Brokers' public list. Other brokers can charge something else. If the list can't be read, or doesn't have the stock, the page says so and doesn't estimate.
- **Signs of a short squeeze** compare six figures with common rules of thumb. Most stocks that reach them never squeeze, so this isn't a prediction.

### Earnings analysis

Up to 5 years of reports for one company, with its next report date on top.

- **Profit per share** is compared with what analysts expected and with a year earlier.
- **Sales surprises** build up over time. Yahoo has no past sales estimates, so the app saves the current one before each report, for the stocks you trade, watch or look up here, and compares it afterwards. This only works if the app runs at some point in the weeks before the report.
- **The price after a report** is measured from the last close before it to the first close after it, and over 5 trading days, next to the S&P 500 on the first day.
- **Sales and profit by year** opens Financial statements, where **Change on a year earlier** shows the growth.

It looks for changes every hour while it is on screen, and company figures are kept for 12 hours.

### Earnings reactions and dividend center

- **Earnings reactions** show the average move after beats and misses, next to the S&P 500, and how much more the stock swings around a report.
- **The dividend center** has a sustainability score out of 100. It is a rule of thumb from payout ratios, past cuts and similar checks, which are all listed with their points. It doesn't promise that a dividend continues.
- **The reinvestment projection** works out the growth you type, and isn't a forecast.

### Stock ideas

The app checks 32 large US companies plus your watchlist, and suggests up to five.

- **Every idea** must have a yearly profit, positive free cash flow and a price above its 200-day average. Financial companies skip the cash flow rule.
- **The score** out of 100 looks at price compared with profit and cash flow (40), margin, sales growth and debt (30), and price trend (30). An idea needs at least 60.
- **The amount** splits your cash evenly in whole shares, with at most 10% of your account in one stock and two stocks per sector.

If nothing passes, it says so. It never places a trade. The cutoffs are reasonable starting points, and most of the score can't be tested on past prices, so treat the results as ideas to try with paper money.

A small chart in each idea shows its past year, with dividends counted.

To limit requests to Yahoo, company figures are kept for 6 hours. Only the prices of the suggested stocks update every 3 minutes.

### Your stocks to consider selling

The app checks every stock you own, and suggests a sale in two cases:

- **Sell all** of a stock whose price is below its 200-day average and that scores below 40 out of 100. The score uses the same checks as the ideas to buy.
- **Sell part** of a company that is more than 15% of your account, to bring it back to 10%. Funds are left out, because they hold many companies.

Buying takes a score of 60 and selling a score below 40, so a stock in between is simply kept. A figure that Yahoo doesn't have is left out of the score here. With under half of the points known, there is no score and no suggestion to sell all. Real estate and utilities don't get a score either.

Each card shows the reasons on both sides and the profit or loss you would lock in, before tax. **Stocks you can keep** says why each of the others stays. Nothing is sold unless you press Sell. The rules haven't been tested on past prices.

### Stock idea test

Click **Run the test** to see how the rules would have done. It covers only the price trend part, 30 of the score's 100 points. Yahoo doesn't show what a company's profits, cash flow and debt looked like on a past day, and using today's would let the test see the future.

- **Each month** it picks up to five stocks from prices known by the last trading day, and trades at the next day's opening price.
- **It compares** the result with the S&P 500 (the fund SPY) and with holding all 32 stocks. Dividends count on every side.
- **The list flatters the result.** The 32 companies were picked today because they are large and successful, so the comparison with holding all of them is the fairer one.
- **Ties** are common with only two checks, and the app settles them by alphabet. The test tries 500 other orders and shows how much of the result was luck.

Trading costs, taxes and interest on cash are left out. Prices are kept for 12 hours. A result that stays on screen is worked out again after that.

### Stock screener

Set limits on 15 figures, such as P/E, sales growth, return on equity, debt and free cash flow, and pick sectors if you like. **Show matches** lists the stocks that pass. **Save and watch** keeps up to 10 screens and checks them by itself.

- **The stocks** come from Yahoo's lists for the 11 sectors: about 3,200 on the New York Stock Exchange and Nasdaq with a price above $5. The page says how many were checked and when. A watchlist stock outside those lists isn't included.
- **Checks** run every 30 minutes of market hours and once after the close, while the app is running, even if the page is closed. Each one takes about 20 requests to Yahoo. Without a saved screen, nothing is downloaded until you click.
- **New matches** show above the tabs and on the Ideas tab. The stocks that pass when you save or change a screen are its starting point, so they don't cause alerts. If you open the app after a break, stocks that started passing meanwhile are announced then.
- **Missing figures** never count as passing. Those stocks are listed separately with what is missing. If a stock couldn't be checked for a while, it is compared with the last time it could be, so coming back isn't news by itself.
- **A stock that keeps crossing a limit** is announced at most once a day per screen.
- **Sales growth, profit margin, debt to equity and free cash flow** aren't in Yahoo's lists, so the app looks them up per company, and only for stocks that pass your other filters. The first time can take a minute or two. After that they are kept for a day.
- **Free cash flow** is a part of sales, so it works for every currency. Type 0 under "At least" for companies with positive free cash flow. It says little about banks and insurers, and neither does their debt.
- **Debt and free cash flow can differ from the stock details.** The screener works them out from the financial statements, and Yahoo's own ratios there can count them another way, such as with leases.

Just after a stock split, some of Yahoo's figures can be wrong for a while and cause a false match.

### Company comparison

In the Research tab, add 2 to 5 companies by name or ticker. The best number in each row is highlighted, and the boxes on top show who leads the most measures in each category.

- **The ratios** are the same as in the stock details. For value and debt the lowest number leads, apart from free cash flow yield and the current ratio. For growth, profit and returns the highest leads.
- **A missing number** says why, and that company can't lead the row. A row needs at least two numbers to have a leader.
- **Past performance** counts dividends. The chart starts on the first day that all the companies have prices for, up to five years back.
- **Leading isn't a recommendation.** The cheapest company can be cheap for a reason, and normal debt and margins differ between industries.

### Strategy backtest

![Backtest of Microsoft over five years, where the 20-day average rule ends behind just holding the stock](docs/screenshots/backtest.png)

*Over these five years of Microsoft prices, the rule did much worse than just holding.*

Pick a rule: the price and its 20-day average, the 20-day and 50-day averages, the 50-day and 200-day averages, or two lengths of your own up to 250 days. It buys after the shorter one crosses above the longer one, and sells after it falls back below. The result shows the return in total and per year, the biggest drop, and the win rate, next to just holding.

Each signal trades at the next day's opening price, because a day's close isn't known until the day is over. The averages use prices from before the period you pick, so they are ready on its first day. The backtest never touches your paper trades.

The 50-day and 200-day rule often makes only a few trades in 10 years. That is too few to tell skill from luck.

### Market Forecasting Lab

In the Forecast tab. Pick a stock or **My portfolio**, price or volatility, 5, 30 or 90 trading days ahead, and up to five models. They run in the background, which takes from a few seconds to a few minutes.

- **The chart** shows every model's forecast after the past prices. The bars on the right compare the ranges in which the price should land 8 times out of 10.
- **The test is walk-forward.** It goes back 2, 5 or 10 years, gives each model only the prices known on that day, compares its forecast with what happened, and moves on. The tests don't overlap.
- **The leaderboard** shows the average error (MAE), the error with large misses counting more (RMSE), how often the direction was right, how often the price landed in the range, and the Sharpe ratio of owning the stock only while the model expects a rise.
- **Before the first run**, bars show how far each of your stocks could move in that time if it keeps swinging as it did over the past year.
- **Baselines** take no skill, such as "the price stays the same". A model only counts as better if the difference would rarely come from luck, in at least 20 tests. Most price models don't get there, because price moves are very hard to predict. Volatility is easier.

**My portfolio** treats what you own today like one stock: what that mix would have been worth on each past day, with today's percentages throughout. All the models and tests work on it.

- **It flatters the past.** You picked your stocks knowing how they did. Expect less growth than the past shows. Volatility suffers less from this.
- **Cash** isn't in the forecast, because it doesn't move. One column adds it back to show the range of your whole account.
- **A new stock** counts as if its money were spread over your others until it has prices. The same goes for a stock without past prices. If that is more than a quarter of your money, the test starts later, or can't run.

| Model | Forecasts |
| --- | --- |
| **ARIMA, SARIMA** | The price, from its latest changes. SARIMA adds a weekly rhythm |
| **Exponential smoothing (ETS)** | The price, from a level, trend or weekly rhythm in which the newest days count most |
| **Linear regression** | The price, from the latest moves of the stock, the market, its sector, interest rates and the dollar, and trading volume |
| **Random forest, XGBoost** | The price, from many small decision trees that look at past returns, RSI, moving averages, volume and volatility |
| **LSTM neural network** | The price, from the last 20 days read in order |
| **Kalman filter** | The price, from a hidden trend that fades back to the average pace |
| **Bayesian regression** | The price, from ordinary stock growth that signals only change as far as past prices support it |
| **VAR** | The price, from the latest moves of the stock, the S&P 500, Treasury yields, the Canadian dollar and oil together |
| **Mean reversion** | The price, from how fast it used to return to its two-year average (an Ornstein-Uhlenbeck process) |
| **Momentum** | The price, from its trend over 1, 3, 6 and 12 months and how much of such trends carried on |
| **GARCH(1,1), EWMA** | Volatility, from how wild the latest days were |
| **Hidden Markov Model** | The price or volatility, from the chance that the stock is in a calm or a wild regime |

The machine learning models train on up to eight years of prices and again after every 126 trading days of a test. The newest quarter of those prices is held back at first, to see when to stop learning and how wide the range should be. Each one shows its chance of a rise, and all but the LSTM show which signals counted most. The LSTM is written in numpy, because PyTorch would be a download of over 100 MB.

**Forecast tools**, below the lab, answer other questions than where one price goes:

| Tool | Shows |
| --- | --- |
| **Volatility and risk** | A stock's volatility over time, whether wild days come in clusters, and how bad a bad day could be tomorrow |
| **Market regime** | Whether a stock, or the market through SPY, is bullish, bearish or sideways, with low or high volatility, and how likely that is to change within a week or a month |
| **Mean reversion** | How far the price is from its 20, 50 or 200-day average, whether anything pulls it back, and what happened after earlier gaps that large |
| **Momentum ranking** | 3 to 30 stocks ranked by their returns over 1, 3, 6 and 12 months, next to the S&P 500, and whether buying the strongest every month beat holding the whole list |
| **Pairs trading** | Whether two stocks, or any pair from a list of up to 12, keep a steady price relation (cointegration), the gap between them now, and a past test of trading such gaps |
| **What a stock moves with** | How much of its weekly moves the market, a sector, bonds, the dollar or other tickers explain |
| **CAPM** | The fair return for a stock's market risk, and whether it earned more than that |
| **Fama-French** | How much of stocks' returns comes from the market, size, value, profitability and investment. The factor data comes from Kenneth French's website |
| **VAR** | How a stock, the S&P 500, yields, the dollar, oil, gold or the VIX move together, and whether one's past helps predict another |
| **Kalman trend** | The trend below a price's noise, and how the stock's beta changed |
| **Bayesian chances** | The chance of each return, from your own belief updated with every past day |
| **Extreme value theory** | How bad a very rare day could be |

Prices and implied volatility of options are in the Options tab.

- **Market regime** has two methods. The Hidden Markov Model learns three regimes from daily moves and says how sure it is. Clustering groups days with a similar 3-month return and 1-month volatility. The two can disagree, because they look at different things. A regime describes how prices have been moving, and isn't a signal to buy or sell.
- **Pairs trading** needs a short position in one of the two stocks. You can try it with [paper money](#short-selling-and-trading-options).

To add a model, add a file to `forecast_models`. `base.py` there explains how, and `python -m unittest test_forecast` checks it. `python -m unittest` runs every check, and needs `python -m pip install openpyxl httpx` first. Prices are kept until the next trading day has finished.

### Options

- **The chain** has bid, ask, volume, open interest and implied volatility for each strike. Prices come from Yahoo and are delayed.
- **Before you pick a stock**, a picture of each strategy shows where it makes and loses money. Click one to choose it.
- **The strategy builder** covers covered calls, cash-secured puts, protective puts, bull call spreads, bear put spreads and iron condors. It shows the most you can make or lose, where you break even and the payoff at each stock price.
- **The Greeks calculator** shows how an option's price reacts to the stock price, volatility, time and interest rates, and which volatility its real price implies.

Results at expiration follow from the prices alone. Values before that, the chance of a profit and the Greeks are estimates. They come from a binomial tree, because options on US stocks can be used on any day, which makes puts worth more than the Black-Scholes formula says. **Trade this with paper money** places the strategy as a paper trade.

**The volatility surface explorer** uses up to 13 expiration dates between a week and two years. Pick one or two dates to see their smile. Yahoo has no past implied volatility, so "historical" is always how much the stock really moved. While the market is closed there are few bids and asks, so the surface is rougher.

### Short selling and trading options

All of it is paper money, in the portfolio that is open. Before you confirm a trade, the app says what it costs or brings in, how much of your cash it ties up and what happens to your free cash.

**Short selling:** open a stock on the Trade tab and click **Short or buy back**. You borrow shares and sell them, and buy them back later. Any stock with a price can be shorted, unless you own it.

- **Cash behind it:** what the sale brought in stays in your cash, together with half of what the shares are worth. You can't spend that part. It moves with the stock's price.
- **When losses grow:** once your cash no longer covers what buying back costs plus 30%, the app buys the shares back by itself at the latest price, the largest position first. In between, it warns you and takes no new trades that need cash. It checks every 5 minutes while the market is open and the app is running, and at every start. If the price jumped more than 20%, it waits up to an hour in case it is a split.
- **Dividends** on a shorted stock are owed, so they come out of your cash. Splits are followed by themselves.

**Options:** click a price in the option chain, or build a strategy. You buy at the ask and sell at the bid. A last trade is only used if it is from the same day. Only US stocks have options here, with 100 shares a contract.

- **An option you bought** can lose no more than it cost.
- **An option you sold** ties up the most it can still cost on its last day, minus what options you bought for the same day would bring in then. A sold call is backed by shares you own. Without them, it follows the rules of a short position.
- **On its last day** an option ends by itself, 30 minutes after the market closes or at the next start of the app, always at that day's closing price. Its value is paid in cash. A sold call takes the shares you own at the strike, and a sold put without a bought one buys the shares at the strike if you have the cash. Otherwise the difference is settled in cash.

**Short positions and options** in the Portfolio tab lists what is open, with its profit or loss, and closes it.

- **Included everywhere it counts:** your account value, return, the comparison with the S&P 500, profit by stock, cash, transaction log and export.
- **In the risk tools,** a short position counts the other way round from a stock, and an option as the shares it moves like right now (its delta). Value at risk and the stress test price options again for every move, because they don't move in a straight line. This covers portfolio risk, most analytics, Monte Carlo and the risk alerts.
- **Counted as cash,** as if you closed them now: X-ray, the efficient frontier, liquidity, suggested mix and the forecast of your portfolio. These sections say so when you have such positions.
- **Left out:** the tax estimate and the trading journal.
- **Not like real life:** there are no fees for borrowing or trading and no interest, shares can always be borrowed, options are never used early, and there are no limit or stop orders for shorts and options. Prices are delayed. On days without a saved option price, your charts use an estimate from the same kind of model as the options page.

### Economy

- **Sources** are the Federal Reserve, the Bank of Canada, FRED and Statistics Canada, plus Yahoo for currencies, commodities and the calendar. All are free, and every figure shows the date it is for.
- **Other countries:** pick one, or the European Union, under "Add an economy" at the top of the tab. Up to four countries show at a time, the × next to a name removes one, and your browser remembers the choice. The figures come from the Bank for International Settlements (interest rates and inflation) and from the OECD and the World Bank through FRED (bond yields, jobs and growth). The European Central Bank's rate comes through FRED, and the European Union's jobs and bond yields from Eurostat. When the first one doesn't answer, FRED stands in with the overnight rate between banks and with inflation, for some countries only of whole years.
- **What other countries lack:** the page says "No free source" where there is none, such as unemployment in China, India and Brazil. China's growth is only there for whole years. The bond market part and the coming announcements stay with the US and Canada.
- **An overview:** the bond market, currencies and commodities are short lists here. Click a currency or a commodity to see it up close in its own tab. Yield curves, forward rates and futures contracts are only in the Bonds, Currencies and Commodities tabs.
- **Commodities** are futures prices, in a list you can scroll. One that Yahoo has no past prices for at the moment is left out. Coal is the International Monetary Fund's average price of Australian coal for each month, through FRED, because no free source still updates a daily one. It comes out a few weeks after the month ends.
- **Coming announcements** are the next six. The financial calendar in the News tab has all of them, about three weeks ahead. After that only interest rate decisions are listed.

### Bonds

The Bonds tab reads nothing until you open it. The first time takes about 15 seconds. Its free sources publish once a day, and the app looks for new numbers every few hours, or when you click **Refresh**.

- **Yield curves** of the US since 1962, Canada since 2001, the euro area since 2004, and inflation-protected Treasuries since 2003. Compare them with each other or with any earlier day.
- **Credit spreads** by rating are those of ICE BofA's bond indexes. FRED may only show their past three years. Moody's spreads go back to the 1980s, for two ratings.
- **Single bonds:** about 15,000 with their price, coupon, maturity, yield, duration and spread. They come from the lists that iShares publishes daily of what its bond funds hold. The prices are estimates of the last evening and not offers from a broker. Bonds that no such fund holds are missing, most municipal ones for example.
- **Ratings are groups,** such as BBB, because exact grades are sold by the rating agencies. The group comes from funds that hold only one, or from the same issuer's other bonds. Then it says "likely".
- **The calculator** is right for bonds with a fixed coupon until the end. When iShares gives a clearly different yield, because a bond can be repaid early or its coupon changes, the page says so.
- **My bonds** shows the risks of the bonds you [bought with paper money](#buying-bonds-and-other-currencies) and of bonds you have somewhere else and add to the list. Adding one isn't trading and doesn't use your cash. Bond funds that you hold count along if iShares or Vanguard's US site publishes their bonds. Yahoo's durations of other funds turned out to be far off, so those funds are left out.
- **Not there:** past prices of a single bond, because no free source has them.

### Currencies

Nothing is downloaded until you open the tab. "Measured in" at the top starts with your portfolio's currency, and "Average of all" gives every currency a place in the ranking.

- **Your portfolio's currencies:** a company counts in the currency it reports its results in, and a fund by what its holdings are priced in. A fund with "hedged" in its name counts in its own currency. What no free list says is shown as not known.
- **Usual swing in a year** is the volatility of your foreign currencies together over the past year, with today's amounts.
- **Exchange rates** come from Yahoo. A day on which a rate is more than 4% away from the days around it is left out as a mistake.
- **Forward rates** are today's rate moved by the steps between currency futures of the Chicago Mercantile Exchange. That covers the euro, yen, pound, Canadian and Australian dollar and Swiss franc for 12 months, and the New Zealand dollar and Mexican peso for as far as contracts have prices. For the Swedish krona, Norwegian krone and rand it is an estimate from interest rates, for up to 3 months. The other currencies have no reliable free source.
- **Interest rates** are 3-month rates between banks from the OECD (through FRED) and Eurostat, the overnight rate for the pound, and the central bank's rate for the rupee and the real. The Singapore and Hong Kong dollar have no free source.

`python -m unittest test_currency_market` checks the calculations.

### Buying bonds and other currencies

All of it is paper money, in the portfolio that is open. Before you confirm a trade, the app says what it costs, what it pays and what happens to your free cash.

**Bonds:** click **Buy** next to one under Find a bond in the Bonds tab. The search goes by who issued the bond, suggests issuers that have bonds of the kind you picked while you type, and says what to try when it finds nothing. To sell it, use **Bonds and currencies** in the Portfolio tab.

- **Price:** free prices come out once a day. A bond trades at iShares' price of the last evening, carried on to today at the same yield, plus the interest since the last coupon. That way today's price fits the days since.
- **Steps:** $1,000 of face value, and $100 for US Treasuries.
- **Interest and the face value** come into your cash by themselves on their days, also if the app was off. Payments in another currency are converted at that day's rate.
- **Inflation-protected Treasuries** grow with US consumer prices from FRED. You type the face value they came out with.
- **Which bonds:** those with a fixed coupon twice a year, about 98% of the list. The app says so when a bond pays in another way or has stopped paying, and doesn't sell it to you.
- **Off the list:** iShares stops listing most bonds in their last year. Yours then keeps its last yield, so its price moves towards 100 until it is paid back, and you can still sell it. Your charts do the same for days without a saved price.

**Currencies:** use **Exchange money** in the Currencies tab. Any of the 18 currencies can be exchanged for any other, at Yahoo's latest rate. You can only give money that you have, so there is no betting on a fall with borrowed money. Bonds, orders that wait for a price, and dividends use the cash in your portfolio's currency. **Your cash by currency** in the Portfolio tab, under Holdings, lists all your cash once you hold a second currency. Paying for a stock with held money shows in the log as an exchange and a purchase at the same moment.

- **Included everywhere it counts:** your account value, today's change, return, the comparison with the S&P 500, profit by stock, why you beat or trailed an index, cash, currencies, X-ray, My bonds, transaction log, export and report.
- **In the risk tools,** money moves with its exchange rate. Free data has no past prices of single bonds, so a bond's past moves are worked out from past government yields and, for companies, from what Moody's Baa companies paid on top. News about one company isn't in there. This covers portfolio risk, most analytics, Monte Carlo and the risk alerts.
- **In the tax estimate:** interest, gains on bonds, and gains on currencies where your country taxes them.
- **Counted as cash,** as if you sold them now: the efficient frontier, liquidity, suggested mix and the forecast of your portfolio. These sections say so.
- **Left out:** the trading journal.
- **Not like real life:** there are no fees and no gap between buying and selling prices, no issuer pays late, goes bankrupt or pays back early, and money in other currencies earns no interest.

`python -m unittest test_exchange` checks the prices, payments and sums.

### Commodities

Nothing is downloaded until you open the tab. The latest prices update every 10 minutes. Volatility and correlations use finished trading days, so they change once a day.

- **Daily prices** are Yahoo's futures prices of 21 commodities, always of the nearest contract. When one contract takes over from the last, the price makes a step that nobody gained or lost. That step is in the returns and the volatility.
- **Coal and nickel are monthly.** They are the International Monetary Fund's average price of each month, through FRED, and come out a few weeks after the month ends. Yahoo's only coal future ended in December 2025.
- **Futures prices by delivery month** cover about two years ahead, next to a month earlier. The comparison is with the same season a year later, because gas costs more for winter. Of European gas and aluminum Yahoo only has the next few months.
- **Volatility and correlations** use daily changes of the past year. To include coal and nickel, switch to monthly averages of the past five years.
- **Left out,** because no free source is good enough: a daily coal price, coal and nickel futures, warehouse stocks, and the return of actually holding futures.

### Alternatives

Everything here is free data from Yahoo and FRED, or what you type yourself.

- **Funds from operations (FFO)** are to a REIT what profit is to other companies: profit for ordinary shareholders, plus depreciation, minus one-off gains and losses. Companies publish their own, but no free source collects them, so this app works out an estimate from their statements. For most it is within some percent. It is too low for REITs that own much through joint ventures, and those have a **~**.
- **Property yield** compares what all of a REIT's buildings earn with what the whole company costs, debt included. It is close to the industry's cap rate, and a little lower.
- **REITs from other countries**, such as `REI-UN.TO`, can be opened by ticker. They follow other accounting rules, so they have a price to book instead of FFO.
- **Your private investments** aren't trades and don't use your cash. Type what one is worth, what you still owe, and each payment in or out. The app works out the money multiple (TVPI), the yearly return (IRR) and the comparison with the S&P 500 (PME), up to the day of the value you typed.
- **Nobody publishes prices of private funds for free**, so the app doesn't pretend to have them.

### Watchlist

![Watchlist with Apple's price and its change since the previous close](docs/screenshots/watchlist.png)

Click a ticker to open its chart at the top of the Trade tab.

### Market dashboard

Nothing is downloaded until you open the Market tab. Then it takes about 35 requests to Yahoo, and the answer is kept for 10 minutes, or until the next trading day once the market has closed.

- **Sectors** are measured by the 11 SPDR sector funds, such as XLK for technology. Price only, without dividends.
- **World indexes** takes 3 requests of its own and is kept for 5 minutes. Each index is in its own currency and without dividends, except the DAX, which counts them. The 1 day change is that of the market's latest trading day, whose date is below its name while it is closed.
- **Sector rotation** places each sector by how many percentage points it did better than the S&P 500: over 3 months from left to right, and over the past month from bottom to top (or 1 year and 3 months). So a sector is leading, weakening, lagging or improving. Point at a dot to see its past 6 weeks. The numbers are differences between rows of the Sectors table, not the RS-Ratio of commercial rotation graphs.
- **Companies in a sector:** click a sector for a heatmap of its 60 largest companies (30 on a phone). A bigger box is a company worth more. Click a box to open its chart. Each sector takes 3 more requests.
- **Rising and falling stocks, biggest moves, and new highs and lows** count the companies in Yahoo's lists for the 11 sectors with a price above $5. Preferred shares and most funds are left out, and so are the few companies whose market value Yahoo doesn't give. Pick the smallest company size to count at the top of the tab.
- **Volatility** compares the VIX, what traders expect, with how much the S&P 500 really moved.

### Market correlation network

At the bottom of the Market tab: 88 large US companies, eight from each sector, with bonds and commodities measured by funds. Lines join the ones whose daily prices move together. Drag, zoom, click a dot, or add up to 15 stocks of your own.

- **Time:** the past 1, 3 or 10 years, calm days, stress days, or one of the market's big falls.
- **Calm and stress days** are the half of the past 10 years with the lowest VIX the day before, and the fifth with the highest.
- **Leave out moves of the whole market** shows what is left after taking out what every stock shares with the S&P 500.

A correlation describes the past and doesn't say why two things move together.

### Data and models

Opening the tab checks the data, at most every 30 minutes.

- **Data sources** each get a small real request. The table shows whether they answered, how new their figures are, and the checks of the past 90 days.
- **Your stocks' data** looks for missing days, prices that can't be right, jumps like an unlisted split, and sales that differ from the SEC filings. It covers up to 20 stocks you hold or watch.
- **Do two sources agree?** compares Yahoo with official figures.
- **Model scorecard** puts together the past tests of every stock you ran the forecasting lab on. A model is compared with the simplest baseline on the same days.
- **Saved forecasts** keeps each run's forecast of a stock and checks it once its days have passed. That is the fairest test, but it takes months to fill.

### Sources and calculations

Click almost any number, such as the WACC of a DCF, your value at risk or your total return. A small box shows:

- what it is: a market price, published data, a calculation, an estimate, an assumption of the app or your own choice
- its source and the last day of its data
- the formula, and every number that went in, each with its own source and date. A blue one opens how that number was worked out, so WACC leads to the cost of equity and from there to the Treasury yield
- what the app does when data is missing

**Copy** puts all of it on the clipboard, so that you can work the number out again yourself. With the keyboard, Tab goes to a number, the arrow keys move inside a table, Enter opens the box and Escape closes it.

Three small signs show only where they matter: a clock for a price that is late, ≈ for an estimate, and a broken circle for a gap in the data. Numbers without a sign have none of these.

The lines in charts can't be clicked for this. A number that already opens something else keeps doing that, and its name opens the box.

For developers: `trails/` describes the numbers, and `@traced(...)` below a route adds the description to its answer. A figure has the name that the page shows, which is how `sources.js` finds it. `python -m unittest test_sources` works figures out again from their inputs.

### Events by stock and saved articles

In the News tab. Pick the stocks you own or your watchlist, then narrow it to one stock, a length of time or some kinds of events.

- **Analyst ratings** list upgrades, downgrades and first ratings. Repeats of the same rating are left out.
- **Company reports** are the 8-K and 6-K forms that companies file with the US market regulator when something important happens.
- **Splits** show up on the day they happen. Yahoo's free data doesn't list them ahead of time, so an announced one only appears in the news.
- **Up to 30 stocks** are covered at once. Events are kept for 12 hours and news for an hour.

**Save** keeps an article or event at the bottom of the tab, where you can add a note. Saved items stay after the news feed has dropped the article. They are kept in `trades.db`, next to your trades.

### Dividend forecast

It is in the Portfolio tab, and assumes each company keeps paying what it pays now. It is only an estimate. Your cash gets the real dividends, when they happen.

- **Companies that pay at least four times a year** are assumed to repeat their latest amount. Those that pay once or twice a year repeat their last year of payments, and funds repeat their average payment of the past year.
- **Dates** follow last year's, unless Yahoo's calendar already lists the next one. They are ex-dividend dates: you need to own the stock before that day to get the payment.
- **One-time payments** are left out and named. The app treats a dividend as one-time if it is more than 2.5 times the largest regular one of the past year or so and nothing similar has followed.
- **No forecast** is made for a stock that has paid only once or seems to have stopped paying.
- **Stock splits** are already counted, because Yahoo gives past dividends in today's shares.

Dates and past dividends are kept for 12 hours to limit requests to Yahoo. The forecast updates every hour, and when you trade.

### Financial calendar

In the News tab. It shows the coming earnings and dividends of the stocks you hold or watch, and economic announcements for the US and Canada. Earnings dates come from Yahoo, and the app marks each one **Confirmed** or **Estimated** as Yahoo does. If Yahoo gives a range of days or doesn't say, it counts as an estimate. Announcements are listed about three weeks ahead, in your computer's time zone.

### Transaction log, reports and export

Both are at the bottom of the Portfolio tab, and are about the portfolio that is open, in its currency. The log is worked out from your saved trades, orders, dividends and cash changes, and checks that they add up to your cash. It can't be edited.

**The Excel report** asks the same functions as the page, so its numbers match it. About half of it is your portfolio, and the rest is the market and the economy. The tabs have a color for each part.

- **Summary** has the main numbers, what stands out and a link to every sheet. The sentences are worked out from the figures by fixed rules.
- **Portfolio** covers performance next to your benchmarks, the value by day, hour and minute, bonds and money in other currencies, allocation, funds, risk, stress tests, correlation, attribution, other mixes, the outlook, dividends and dates, your journal, sell ideas, the tax estimate and valuations.
- **Market** covers prices, sectors, the biggest moves, world indexes and headlines.
- **Economy** puts the countries that are in "The economy now" next to each other: inflation, interest rates, jobs and growth. It also has commodities, currencies and announcements.
- **It has what you see on the page when you make it.** That goes for the countries you added or removed, your benchmarks, the range of each graph, the limits and views of the suggested mix, and the settings of range of outcomes, value at risk, liquidity, attribution, corporate actions and the market's company size. A setting that can't be used is left as the page starts.
- **The tax estimate** is only in the report when you answered its questions on the page.
- **Behind the numbers** says how each figure is worked out, where it comes from and how old it is, and has the values that the charts use.
- **Your lists** are your holdings, trades, dividends and the rest. Totals and the holdings' values are formulas.
- **Valuations** cover your 12 largest holdings that trade and report in US dollars.
- **What can't be loaded** is left out, and the report says why. The first report of a day can take a minute.

**The Excel button above a graph** saves the points the graph is drawn from, in the view that is open, and works in every tab. The top of the file says what the graph shows, which company or fund it is about, what its sides count and where the numbers are from. Below that is a named Excel table with a heading above each column, and next to it the same graph as one of Excel's own. A correlation grid or another colored table comes as a table only. Files about your account name the portfolio.

Every other table gets the button by itself, also one that is added to the app later (`chart_export.js` looks for tables without it). The numbers are read from the table on the page when you click, so the file has the same rows, columns and order, with what you added, removed, filtered or sorted. Of a long list that shows a part, the file has that part and says how many rows.

A CSV file holds one list. The files include your trade notes, so check a file before you share it. Files are made on your computer and nothing is sent anywhere.

### Orders

The Buy and Sell buttons are market orders, which fill right away. The others wait for a price:

- **Limit:** buys at your price or lower, or sells at your price or higher.
- **Stop:** sells once the price falls to yours, or buys once it rises to yours.
- **Stop-limit:** the same, but never at a worse price than your limit. If the price jumps past both, the order waits for it to come back to your limit, so it may never fill.

**Waiting**, **Filled** and **Cancelled** show your orders in three lists, with market orders and reinvested dividends among the filled ones.

The app checks Yahoo's one-minute prices every minute, even if the page is closed. Orders wait until they fill or you cancel them.

- **They only work while the app is running** and the computer is awake. Prices from while it was off never fill an order.
- **The fill price** comes from a full minute after you placed the order, during regular market hours. If a minute opens past your price, the order fills at that opening price. Real stop orders can fill at a slightly worse price than shown here.
- **Cash and shares** aren't set aside. They are checked again when the price is reached, and the order is cancelled if there isn't enough. A sell order is also cancelled once you hold too few shares for it.
- **Stock splits** change a waiting order's shares and price to match. If a price is more than 20% away from the previous close, the order waits up to an hour in case Yahoo reports a split late, then fills at the price it had reached.

### Smart alerts

In the Trade tab. Pick what to wait for, and a stock if it is about one:

- **Price:** it rises or falls to your target, moves by a percentage in one day or from your average cost, or reaches a new 1-year high or low.
- **RSI (14 days):** it rises above 70 or falls below 30, or levels you choose.
- **Moving averages:** the price crosses its 20-day average, the 20-day crosses the 50-day, or the 50-day crosses the 200-day. This is judged on closing prices, so the alert comes about 30 minutes after the market closes.
- **MACD and Bollinger Bands:** MACD crosses its signal line, judged on closing prices, or the price leaves the bands.
- **Valuation:** P/E, forward P/E, price to sales, price to book or EV/EBITDA falls below or rises above your number. Or the price is far below or above the DCF value or the analysts' average target, or one of those estimates changes.
- **Coming dates:** an earnings report or ex-dividend date is a number of weekdays away.
- **Your whole account:** its total, a fall in one day or from its high, too much in one stock or sector, or low cash.
- **Risk of your account:** Value at Risk, expected shortfall, volatility or beta rises above your limit, or one stock causes too much of the risk. These are the numbers of the Portfolio tab.
- **Economy:** a US or Canadian announcement is near, or its result is out, next to what was expected.

Three buttons at the top turn on a ready-made set each: valuation changes of your 10 largest holdings, risk breaches, and economic events. In the financial calendar, **Set alert** fills in the form for that date.

An alert goes off once, shows above the tabs, and can be turned on again. With **Keep it on after it goes off** it stays on, and tells you at most once a day, or once for each announcement or change of an estimate. If its condition is already true when you set it, it waits for the next time. You can also get desktop notifications while the page is open in your browser.

- **Checks** run about every 2 minutes while the market is open and once after it closes, while the app is running. A price target that was reached while the app was off still goes off the next time you open it. The other kinds only look at the latest figures. Economic announcements are checked at any hour, and results of the past week are still told after a break.
- **Up to 60 alerts** can be on at once, about 20 different stocks at most, to limit requests to Yahoo.
- **Stock splits** change a price target to match.

### Automatic refresh

While the page is open, everything on it updates by itself. Sections only ask while they are on screen, and catch up when you scroll or switch back to them. That keeps requests to Yahoo low.

| What | How often |
|---|---|
| Charts, portfolio, watchlist, price strip, DCF, valuation, risk numbers | 3 minutes |
| Options | 5 minutes |
| Commodities, exchange rates, Market tab | About 10 minutes |
| REITs, volatility surface, company comparison, football field, rebalancing | 15 minutes |
| Screener results, data quality, analytics, housing figures | 30 minutes |
| News, economy, company research, earnings, funds, dividends, backtest, Monte Carlo, optimizer, stock risk, forecast tools | 1 hour |
| Yield curves, credit spreads and interest rates abroad, which come out daily | 3 hours |
| Prices of single bonds, which come out daily | 6 hours |
| Seasonality, correlation network, efficient frontier, comparison with the index, which use finished days | 3 hours |
| Stock idea test, compared forecasts | 12 hours |

- **Slower sources:** the app often looks before there is anything new. Yields come out once a day, housing and most economic figures once a month, and company statements once a quarter.
- **Nights and weekends:** outside 4 AM to 8 PM New York time on weekdays, nothing updates more than every 15 minutes.
- **A background browser tab** updates when you return to it.
- **If a source doesn't answer,** the old numbers stay, and the app tries again after a few minutes.
- **What you typed or picked** stays as it was.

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

## How the code is organized

| File | What it does |
| --- | --- |
| `app.py` | Web server, prices, paper trades and watchlist |
| `shared.py` | What many files need: the ticker check, reading Yahoo's numbers, serving scripts and error messages |
| `yahoo.py` | Checks prices before they are used, remembers daily prices for a while and fetches data that yfinance doesn't cover |
| `dashboard.py`, `dashboard.js`, `dashboard_widgets.js` | The dashboard and its widgets. `dashboard.js` explains how to add a widget |
| `index.html` | The page and its tabs, price chart, portfolio and watchlist, its styles and what all sections share: `money`, `pct`, `change` and `day` to write numbers and dates, `table`, `pie`, `newChart`, and the classes `key` and `read` for a chart's legend and numbers |
| `look.js` | Folding, dark and light, loading, error and success messages, and the bubble next to the mouse over a chart |
| `elements.js` | Small helpers that the dashboard builds its page with |
| `global_search.py`, `global_search.js` | The search box at the top of the page |
| `search.py`, `search.js` | Search by company name, in every box that takes a ticker |
| `stock.py`, `stock.js` | Stock details and ratios, and their section of the page |
| `stock_risk.py`, `stock_risk.js` | Risk and beta of the stock on the chart |
| `candles.py` | Hourly and 1-minute candles of the price chart |
| `compare_chart.py`, `compare_chart.js` | Stocks and indexes as lines from the same start, and their section of the page |
| `seasonality.py`, `seasonality.js` | How a stock did in each month, and its section of the page |
| `technical.py`, `technical.js` | Technical analysis: the indicators, levels and trendlines on the price chart |
| `ranges.py`, `time_ranges.js` | The time ranges of the line graphs, for the report and for the page |
| `performance.py` | Daily account value and the S&P 500 comparison |
| `portfolio_time.py`, `portfolio_time.js` | The account by minute, hour and day, and its section of the page |
| `risk.py`, `risk.js` | The parts of the account by stock and sector, for the reports, and its biggest drop, with the Portfolio risk section of the page |
| `splits.py` | Adjusts holdings for stock splits |
| `short_rate.py` | The safe rate in the Sharpe and Sortino ratios: what 3-month government rates paid while something was measured, by currency |
| `metrics.py`, `metrics.js` | Volatility, beta, Sharpe ratio and Sortino ratio of today's holdings, inside the portfolio risk section |
| `portfolios.py`, `portfolios.js` | Separate portfolios, the change of an older `trades.db`, and the switcher. Read the top of `portfolios.py` before you write to `trades.db` |
| `currencies.py` | Exchange rates, and which currency each stock trades in |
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
| `risk_positions.py` | How short positions, options, bonds and other currencies move, for the risk tools |
| `practice.py`, `positions.js` | Placing those trades, settling options on their last day, buying back when cash runs low, and their sections of the page |
| `reinvest.py`, `reinvest.js` | Dividend reinvestment: the background check, purchases and their part of the cash section |
| `chart_export.py`, `chart_export.js` | The line and the Excel button above each graph and table, and the file it saves |
| `cashflow.js` | Cash flow by month or year, inside the cash section |
| `tax.py`, `tax.js` | Tax estimate: exchange rates, tax years and its section of the page |
| `tax_countries.py` | Each country's tax rules and rates |
| `tax_others.py` | Bonds and money in other currencies for the tax estimate |
| `tax_lots.py` | The cost and gain of each sale, by each country's rule |
| `tax_rates.py` | Canadian federal and provincial tax rates |
| `rebalance.py`, `rebalance.js` | Target percentages, the trades that reach them and their section of the page |
| `orders.py`, `orders.js` | Limit, stop and stop-limit orders: the background check, fills and their section of the page |
| `alerts.py`, `alerts.js` | Smart alerts: the conditions, the background check and their section of the page |
| `more_alerts.py` | Alerts about the whole account, coming dates, and more prices and indicators |
| `watch_alerts.py` | Alerts about estimated value, the risk of the account and economic announcements, and the ready-made sets |
| `transactions.py`, `transactions.js` | Transaction log |
| `export.py`, `export.js` | The lists, and their section of the page |
| `report.py` | What a report says: its numbers, tables and sentences |
| `report_excel.py` | Writes the Excel files |
| `journal.py`, `journal.js` | Trading journal: notes, the result of each buy and their section of the page |
| `analytics.py`, `analytics.js` | Portfolio analytics: the section and what its views share |
| `frontier.py`, `value_at_risk.py`, `portfolio_risk.py`, `liquidity.py`, `stress.py`, `drawdown.py`, `harvest.py` and their `.js` files | Its views: efficient frontier, value at risk, risk by holding and factors, liquidity, stress test, drawdowns and rolling returns, tax-loss harvesting |
| `journal_patterns.py`, `journal_patterns.js` | The journal's patterns: sales figures, habits, and buys by reason |
| `corporate_actions.py`, `corporate_actions.js` | Corporate actions of your stocks, and their section of the page |
| `holding_changes.py` | The mergers and spin-offs you record, and what they do to your holdings |
| `company_numbers.py`, `company_numbers.js` | Chart company numbers, and the line chart that Debt health uses too |
| `company_research/` | Statements, estimates, earnings calls, owners, filings, peers, debt health and credit risk, one `.py` and one `.js` file each. `company_bonds.py` finds a company's bonds and their spreads. `long.py` joins Yahoo's statements with older ones from the SEC. `shell.js` holds their section of the page |
| `your_stocks.py`, `your_stocks.js` | Figures of your own stocks in space that is still empty, and the bars in the forecasting lab |
| `suggest.py`, `suggest.js` | Stock ideas: rules, share amounts and their section of the page |
| `screener.py`, `screener.js` | Stock screener: Yahoo's stock lists, filters, the background check, alerts and their section of the page |
| `figures.py` | Sales growth, margins, debt and cash flow from financial statements, for the screener and the comparison |
| `funds.py`, `funds.js` | Fund pages and overlap: figures and their section of the page |
| `fund_holdings.py` | What a fund holds, funds inside funds, matching companies between lists, and the overlap |
| `fund_companies.py` | Readers of the fund companies' own lists |
| `competitors.py`, `competitors.js` | Company comparison: measures, leaders and their section of the page |
| `sell_ideas.py`, `sell_ideas.js` | Which of your own stocks to consider selling: rules, share amounts and their section of the page |
| `idea_test.py`, `idea_test.js` | Test of the stock ideas' price trend rules on past prices, and its section of the page |
| `market.py`, `market.js` | Market dashboard: Yahoo's stock lists, sector funds, volatility and the Market tab |
| `events.py`, `events.js` | Events and news by stock, and their section of the page |
| `bookmarks.py`, `bookmarks.js` | Saved articles and events with notes, and their section of the page |
| `upcoming.py`, `upcoming.js` | Coming earnings dates for the financial calendar, and the dividend forecast with its section of the page |
| `financial_calendar.py`, `financial_calendar.js` | Financial calendar |
| `dcf.py` | DCF model and sensitivity table |
| `football.js`, `football_field.py`, `takeovers.js` | Valuation football field, with past multiples and the takeovers you add |
| `short_interest.py`, `short_interest.js` | Short interest, borrow fees and signs of a squeeze |
| `valuation.py`, `valuation.js` | Dividend discount, residual income, comparable companies and reverse DCF, and their section of the page |
| `earnings.py`, `earnings.js` | Past earnings against estimates, saved sales estimates, and their section of the page |
| `reactions.py`, `reactions.js` | Earnings reactions, and their section of the page |
| `dividend_center.py`, `dividend_center.js` | Dividend center, and its section of the page |
| `options.py`, `options.js` | Option chain, strategy builder, Greeks calculator and the Options tab |
| `economy.py`, `economy.js` | Economy dashboard: its sources and the Economy tab |
| `setup.js` | Remembers how you left each tab. A section names the ids of its lists and checkboxes in `setup.boxes` |
| `fresh.js` | Keeps sections on screen up to date without losing your place |
| `bonds.py`, `bonds.js`, `my_bonds.js` | The Bonds tab |
| `exchange.py`, `exchange.js` | Buying and selling bonds and other currencies, and their section of the page |
| `bond_positions.py` | What the bonds you bought are worth each day, and what they pay |
| `bond_lists.py`, `bond_rates.py`, `bond_math.py` | Prices of single bonds, yield curves and credit spreads, and the arithmetic of a bond |
| `economy_countries.py` | The countries that can be added to the Economy tab |
| `commodities.py`, `commodities.js` | The Commodities tab. To add a futures price, add a line to `FUTURES` and its code to `ORDER` |
| `volatility_surface.py`, `volatility_surface.js` | Volatility surface explorer in the Options tab |
| `world.py`, `world.js` | World indexes in the Market tab. To add an index, add a line to `REGIONS` |
| `rotation.py`, `rotation.js` | Sector rotation in the Market tab |
| `market_network.py`, `market_network.js` | Market correlation network, and its companies and funds |
| `data_quality.py`, `data_quality.js` | Checks of the data sources and your stocks' data. To add a source, add a line to `SOURCES` |
| `backups.py`, `backups.js` | The daily copies of `trades.db`, and putting one back |
| `model_record.py`, `model_record.js` | Model scorecard and saved forecasts |
| `backtest.py` | Moving average backtest |
| `forecast.py`, `forecast.js` | Forecasting lab: the walk-forward test, scores, background runs and the Forecast tab |
| `forecast_portfolio.py` | Turns today's holdings into one price table for the lab |
| `forecast_models/` | The forecasting models and tools, one file each |
| `test_forecast.py`, `test_learning.py` | Checks of the forecasting lab and its machine learning models, including that no model sees the future |
| `test_forecast_portfolio.py` | Checks of the portfolio forecast |
| `test_regimes.py`, `test_relative.py` | Checks of market regimes, and of mean reversion, momentum and pairs |
| `test_finance_models.py` | Checks of the finance models against known answers |
| `test_financial_math.py` | Checks of risk numbers, performance, optimization, Monte Carlo, indicators, valuation and taxes against hand-worked answers, a published example and other libraries |
| `test_analytics.py`, `test_backups.py`, `test_bonds.py`, `test_calls.py`, `test_chart_export.py`, `test_commodities.py`, `test_company_numbers.py`, `test_company_research.py`, `test_corporate.py`, `test_credit.py`, `test_currency_market.py`, `test_dashboard.py`, `test_economy.py`, `test_exchange.py`, `test_funds.py`, `test_look_through.py`, `test_market_network.py`, `test_mixes.py`, `test_options.py`, `test_outperformance.py`, `test_portfolios.py`, `test_positions.py`, `test_short_and_field.py`, `test_stock_risk.py`, `test_valuation.py`, `test_volatility_surface.py`, `test_world_rotation.py`, `test_your_stocks.py` | Checks of the features they are named after |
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
| `news.py` | Collects news from Yahoo Finance, The Wall Street Journal, MarketWatch and the Federal Reserve |
| `performance.js`, `dcf.js`, `backtest.js`, `news.js` | Their sections of the page |
