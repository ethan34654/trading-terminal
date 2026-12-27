# Trade

Charts, one stock up close, orders and alerts. Back to the [README](../../README.md).

- **Price charts:** candles of 1 day, 1 hour or 1 minute, with a moving average of 20 candles.
- **Before and after market hours:** what a US stock costs outside market hours, next to its price, in the watchlist and shaded on the 1-minute chart, so you see its reaction to earnings the same evening.
- **Compare stocks and indexes:** up to six of them as lines that start together at 0%, from 1 month to 40 years.
- **Seasonality:** how a stock usually did in each month of the year, how many years are behind that, and whether it could be luck.
- **Technical analysis:** Bollinger Bands, RSI with divergences, MACD with crossovers, Fibonacci levels, support and resistance, and your own trendlines, on the price chart.
- **Stock details:** each stock's ratios, past year of prices and what the company does, below its chart.
- **Risk and beta:** how much a stock moves with the market, how much of that comes from its debt (equity, asset and debt beta), and how that changed.
- **Paper trading:** buy and sell whole shares, with holdings, a pie chart of them by value, average cost, profit and loss, what moved your account today, and recent trades.
- **Limit, stop and stop-limit orders:** paper orders that buy or sell by themselves at a price you set, while the app is running, with lists of waiting, filled and cancelled orders.
- **Smart alerts:** a message when a stock or your whole account does what you are waiting for, such as reaching a price, a new 1-year high, a coming earnings report or too much money in one stock.
- **Watchlist:** the latest price and daily change for up to 50 stocks.

**On this page:** [Price chart](#price-chart) · [Before and after market hours](#before-and-after-market-hours) · [Technical analysis](#technical-analysis) · [Compare stocks and indexes](#compare-stocks-and-indexes) · [Seasonality](#seasonality) · [Stock details](#stock-details) · [Risk and beta](#risk-and-beta) · [Orders](#orders) · [Smart alerts](#smart-alerts) · [Watchlist](#watchlist)

## Price chart

![One year of Microsoft candles with a 20-day moving average line, above the Buy and Sell buttons](../screenshots/price-chart.png)

*One year of Microsoft (MSFT) prices with the 20-day moving average.*

Pick how long one candle is, then a range. Both change right away for the stock that is open.

| One candle is | Ranges | How far back Yahoo goes |
| --- | --- | --- |
| **1 day** | 1 month to 5 years | As long as the stock has traded |
| **1 hour** | 5 days to 2 years | 730 trading days, almost 3 years |
| **1 minute** | 1, 5 or 7 trading days | About 8 trading days |

Short candles show the time at the stock's own exchange and leave out dividends. The chart updates every 3 minutes (15 at night and on weekends), or when you click **Refresh chart**.

## Before and after market hours

US stocks also trade from 4:00 to 9:30 AM and from 4:00 to 8:00 PM in New York. Companies often report earnings then, so the first reaction shows up there.

- **Under the stock's price** are the latest two of these sessions. After hours is compared with that day's close, and before the open with the close of the day before.
- **In the watchlist** the newest of these prices is below the stock's own, except during market hours.
- **On 1-minute candles** those minutes are shaded. **Before and after hours** switches them off, also for the averages and other tools on the chart.
- **Few people trade then**, so prices jump more and can be gone by the next morning. Yahoo also lists some trades late, at prices from hours before. The app leaves out jumps that go straight back within 15 candles, and cuts off thin lines far from the candles around them.
- **Buying and selling here** still uses the price of market hours, and so do orders, alerts and your account's value.

Yahoo has these prices for US stocks and funds only.

## Technical analysis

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

## Compare stocks and indexes

Below the stock's details in the Trade tab. Add stocks and funds by name or ticker, and indexes from the list. Your browser remembers them. Until you pick something, it shows the stock on the chart next to the S&P 500.

If a stock is newer than the range you picked, every line starts on its first day. Dividends count for stocks and funds. Most indexes leave them out, and the page says which. Each line is in its own currency.

## Seasonality

The bars show the median return of each month, the thin lines the middle half of the years, and the numbers below them how many years ended higher. With fewer than 10 years, the bars are striped, because so few say little. A check called Friedman's test says how often luck alone would make the months differ this much.

## Stock details

Open any stock by name or ticker, or click one in your holdings or watchlist. Its details are below the chart, and its address (such as `#trade/AAPL`) can be bookmarked.

- **Ratios** cover value (such as P/E and price to sales), profit, growth, debt and dividends. Each one says which period it covers and uses the latest price where a price is needed.
- **A missing number** says "Not available" with the reason, never zero. For example, a company that made a loss has no P/E.
- **Companies that report in another currency** have no price ratios, because their figures and their US price don't match.
- **ETFs** show their fee, yield and size instead.
- **Two bars** show where the price is between its low and high of the past year, and what is left of $100 of sales as profit.

Name search covers US and Canadian stocks and ETFs that still trade. Each section lists only what it can open: funds for the fund pages, stocks with options for the option chain, companies for their statements. Boxes for several tickers search for the one after the last comma. If you press Enter without picking from the list, the closest match opens. An order that waits for a price asks you to check the ticker first.

Company figures are kept for an hour.

## Risk and beta

Below the details of the stock on the chart. A beta of 1 means a stock moves as much as the S&P 500, and 2 means twice as much.

- **Equity beta** is the beta of the shares: Yahoo's, over 5 years of months, which the DCF uses too. Funds, and stocks that don't trade in US dollars, get one measured here, because Yahoo compares those with their own market.
- **Asset beta** is the beta of the business as if it had no debt: equity beta ÷ (1 + (1 − tax) × debt ÷ market value). Debt and tax are the DCF's. Banks, insurers, brokers and companies with lending arms have none, because their debt is part of the business. Neither do companies that don't trade and report in US dollars.
- **Debt beta** is a rough estimate, because bond prices aren't free. It takes the rating that usually goes with the company's interest coverage, and divides what such companies pay above Treasury bonds by the 5% extra return of stocks that the DCF uses. It is left out for companies worth less than $5 billion, or that can hardly pay their interest.
- **The charts** show how much of the beta comes from debt, how large the debt is next to the market value, each month next to the S&P 500, and the beta over the 2 years before each week.
- **Other ways to measure beta** are in a table, with the likely range. They never agree exactly.

The ratings table in `stock_risk.py` is [Aswath Damodaran's](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ratings.html) from January 2026. He updates it once a year.

## Orders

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

## Smart alerts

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

## Watchlist

![Watchlist with Apple's price and its change since the previous close](../screenshots/watchlist.png)

Click a ticker to open its chart at the top of the Trade tab.
