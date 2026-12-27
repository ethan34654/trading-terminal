# Portfolio

What you own, your cash, how the account did, its risk, tax and reports. Back to the [README](../../README.md).

- **Several portfolios:** up to 10 separate accounts, each with its own cash, trades, orders, alerts and journal.
- **Currencies:** a portfolio can count in US or Canadian dollars, euros, pounds and six other currencies, and hold stocks from other countries, such as RY.TO.
- **Cash and dividends:** add or withdraw cash whenever you like. Dividends are paid into it by themselves, and a list shows where every change came from.
- **Dividend reinvestment:** a switch that puts new dividends back into the stock that paid them.
- **Cash flow:** cash added, cash withdrawn and dividends by month or year.
- **Tax estimate:** what your gains, dividends and interest would cost in tax in your country, and what selling a stock now would add.
- **Trading journal:** why you made each trade, how each buy turned out, and which habits and reasons made or cost you money, once there are enough trades to tell.
- **Transaction log:** every trade, order, dividend, split and cash change, with your cash after each one.
- **Reports and export:** an Excel report about your portfolio, the market and the economy, with charts and tables. Lists can be saved as CSV.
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
- **Dividend forecast:** what your holdings could pay in dividends over the next 12 months, and when.

**On this page:** [Portfolios and currencies](#portfolios-and-currencies) · [Your portfolio over time](#your-portfolio-over-time) · [Your account against the indexes](#your-account-against-the-indexes) · [All indexes](#all-indexes) · [Cash and dividends](#cash-and-dividends) · [Dividend forecast](#dividend-forecast) · [Portfolio X-ray](#portfolio-x-ray) · [Portfolio risk](#portfolio-risk) · [Portfolio analytics](#portfolio-analytics) · [Monte Carlo simulator](#monte-carlo-simulator) · [Suggested mix](#suggested-mix) · [Rebalancing](#rebalancing) · [Tax estimate](#tax-estimate) · [Corporate actions](#corporate-actions) · [Trading journal](#trading-journal) · [Transaction log, reports and export](#transaction-log-reports-and-export)

## Portfolios and currencies

**Manage**, next to the switcher at the top, lists your portfolios and creates, renames and removes them. Removing one saves a copy of `trades.db` first. Your first portfolio can't be removed.

- **Its own in each portfolio:** cash, trades, orders, alerts, dividends, reinvestment, targets, recorded mergers and journal. Orders, alerts and reinvestment keep working in the portfolios you aren't looking at.
- **Shared by all:** watchlist, saved screens and articles, and the dashboard's layout.
- **Currency:** you choose it when you create a portfolio, and it can't be changed later. The first one is in US dollars.
- **Stocks in another currency** are converted at the exchange rate of the day, without a fee. If you hold money in the stock's currency, you can pay with that instead, and a sale can bring in that currency: pick it under **Money to use**, next to Buy. Holdings show both amounts, and how much of a gain comes from the exchange rate alone.
- **Tickers** from other markets need Yahoo's ending, such as `RY.TO` for Toronto or `VOD.L` for London.

Rates come from Yahoo and can be delayed.

## Your portfolio over time

A graph of what your account was worth, in the Portfolio tab. One point is a minute, an hour or a day, and you pick the range.

- **Gains** count from the dashed line: the close before the range, or your money before your first trade. Cash you add or withdraw moves the line, but isn't a gain or a loss. **Gain or loss** at the top draws only the gain.
- **Up or down compared with before:** the change since the past minute, hour, day, 7 days, month and year, and since your first trade, as far back as the account goes. They stay the same whichever graph is open.
- **On this graph:** the highest and lowest point, the best and worst minute, hour or day, and the biggest drop. Pointing at the graph shows the change since the start and from the point before.
- **Minutes and hours** cover US market hours. Yahoo keeps 1-minute prices for about a week. Each trade counts from the minute you made it.
- **One price a day** is all there is for exchange rates, bonds, options and money in other currencies, so those change at the end of each day.
- **It updates** every 3 minutes while it is on screen, every 15 at night and on weekends, and after a trade.

## Your account against the indexes

One section with two graphs. **S&P 500** and **All indexes** at the top switch between them.

### The S&P 500

![Account value and the same money in the S&P 500, as two lines over the first trading day](../screenshots/performance.png)

*Taken after one trading day, which is far too short to judge a strategy, and before the app counted dividends.*

Both lines start with the same money, at the last close before your first trade. The chart adds one point per trading day, and the newest one follows the latest prices.

- **Dividends** count on both sides. Yours go to your cash. The S&P 500 side is the index with dividends reinvested (^SP500TR on Yahoo).
- **Cash you add or withdraw** goes in or out of both sides on the same day, so it is never a profit or a loss. Percentages compare the profit with the most money you have put in at one time.

## All indexes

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

## Cash and dividends

In the Portfolio tab, type an amount under the account's numbers and click **Add cash** or **Withdraw cash**. You can't withdraw more than you have in cash. Under **Cash and dividends**, a short sum and a list explain your balance.

- **Who gets a dividend:** you need to own the shares before the ex-dividend date. If you sell them on that day or later, you still get it.
- **When it is paid:** on the ex-dividend date. Real companies pay days or weeks later, but free data often leaves out that date. The share price usually falls by about the dividend on that day, so paying it then also keeps your account's value fair.
- **Dividends from while the app was off**, or from before it had this feature, are added the next time you open it. Each one is paid once.
- **Stock splits** are already counted, because the app uses the shares you had at the time.

Amounts are before tax and come from Yahoo, so one can show up late or be corrected.

**Reinvest my dividends** saves up each stock's new dividends until they cover a whole share, then buys it at the latest price. It checks every 15 minutes while the app is running, even if the page is closed. Until then the money stays in your cash. If you sell all of a stock, what it had saved up stays in cash.

**Cash flow** adds up the cash you added, the cash you withdrew and your dividends by month or year. **Your cash over time** draws your balance at the end of each day.

## Dividend forecast

It is in the Portfolio tab, and assumes each company keeps paying what it pays now. It is only an estimate. Your cash gets the real dividends, when they happen.

- **Companies that pay at least four times a year** are assumed to repeat their latest amount. Those that pay once or twice a year repeat their last year of payments, and funds repeat their average payment of the past year.
- **Dates** follow last year's, unless Yahoo's calendar already lists the next one. They are ex-dividend dates: you need to own the stock before that day to get the payment.
- **One-time payments** are left out and named. The app treats a dividend as one-time if it is more than 2.5 times the largest regular one of the past year or so and nothing similar has followed.
- **No forecast** is made for a stock that has paid only once or seems to have stopped paying.
- **Stock splits** are already counted, because Yahoo gives past dividends in today's shares.

Dates and past dividends are kept for 12 hours to limit requests to Yahoo. The forecast updates every hour, and when you trade.

## Portfolio X-ray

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

## Portfolio risk

Your largest companies and sectors are in Portfolio X-ray, which also counts what is inside your funds. Every drop is in Portfolio analytics, under Drawdowns.

The biggest drop is the largest fall from a high to a later low since your first trade, using each day's closing value and the latest prices. A fall that recovers within the same day isn't counted. Cash you add or withdraw doesn't count as a rise or a drop.

**Volatility, beta, Sharpe ratio and Sortino ratio** show how the stocks and other positions you hold today would have moved over the past year. They are not your account's results. Volatility and beta count your cash, and the two ratios leave it out. The safe rate is the average 3-month government rate of that year, in your portfolio's currency. A stock needs a year of prices to be included.

## Portfolio analytics

One section of the Portfolio tab with nine views. All of them use past prices, and none of them trades.

- **Efficient frontier:** pick up to 15 stocks to see 5,000 random ways to split money over them, and the mixes with the least risk for their return. A slider picks the risk you accept, and the mix can become your rebalancing targets. Past averages say little about future returns, so you can switch to the return that is fair for each stock's risk (CAPM), and a check on the past year shows how such a mix really did.
- **Value at risk:** the loss that only the worst 1 in 10, 20, 40 or 100 days, weeks or months pass (VaR), and the average loss when they do (expected shortfall). It is worked out in three ways, and a check on up to five past years shows whether limits set the same way would have held. Nothing here is the most you can lose.
- **Risk by holding:** each stock's and sector's part of your ups and downs and of your worst days, and what selling a stock would do to the whole.
- **Factor exposure:** how your stocks lean towards the market, size, value, quality, investment and momentum, how much of your risk each one is, and what changes in interest rates, oil, the dollar and credit usually did to them.
- **Liquidity:** how long selling would take and what it could cost, on ordinary days, in a quiet market and in a crisis, also for an account up to 10,000 times larger. The cost is an estimate from volume and volatility. The gap between buying and selling prices isn't in free data, so it is left out.
- **Stress test:** what past crashes would have done to today's holdings, or a fall you make up. A stock that wasn't trading in a crash gets the market's fall times its beta, marked as an estimate. Everything is counted in your portfolio's currency at the exchange rates of those days, because the US dollar often rises in a crash.
- **Drawdowns and rolling returns:** falls from a high, and returns over 30 days, 90 days and a year.
- **Tax-loss harvesting:** your holdings at a loss and what selling them would do to this year's tax. It uses your answers from the tax estimate.

## Monte Carlo simulator

Pick an amount, a number of years and, if you like, money to add each month. Each simulated month is 21 trading days in a row from up to 10 years of real prices, and all your stocks take the same days. That keeps their real swings and correlations.

Nobody knows the average return to come, and it matters most. So every result is shown twice: with your stocks' past average, and with an ordinary return, which is the 10-year US Treasury yield plus 5% a year times your stocks' beta. The past average usually flatters stocks that were picked after they did well.

Your mix stays as it is today, and cash earns nothing. Taxes, costs and inflation are left out. The history starts when your newest stock did, and a stock with less than a year of prices is left out.

## Suggested mix

Click **Suggest a mix** to split the money you have in stocks over the ones you own and watch. Five methods answer at once, and the buttons switch between them. It never trades, but **Use as my rebalancing targets** sends a mix to Rebalance.

- **Lowest risk** is the split that moved up and down the least.
- **Risk parity** lets every stock add the same amount of risk, so calm stocks get more money.
- **Maximum diversification** favors stocks that move differently from each other, compared with how much each swings alone.
- **Mean-variance** finds the highest expected return for the risk you accept, which is that of your mix today unless you type another. The expected return is the one that is fair for each stock's risk (CAPM), or the past average.
- **Black-Litterman** starts from what the market owns and the returns that implies, then leans towards your own expectations, such as "KO returns 12%" or "NVDA beats AAPL by 5%". How sure you are decides how far. Without any, it follows the market.
- **Limits:** the most and least in one stock, the most in a sector, the cash to keep, and a range for any single stock, sector or type of investment. Funds count as what they hold. Without your own limit, one stock gets at most 25%, or 40% with three to five stocks. If the limits can't all be met, it says which one to loosen. It needs at least three stocks. Limits and expectations are kept in your browser for each portfolio.
- **The fair check** picks each mix from the year before and measures it on the past year, next to your mix and an equal split. A mix always looks good on the prices it was chosen from, so trust this check more.
- **How this is worked out, and from what** at the bottom has the formula of the method you picked and every number that went into it.

## Rebalancing

You pick the percentages here. **Suggested mix** is the other way around: the app picks them, by a method you choose, and can send them here as your targets.

Type a target percentage for each stock and click **Suggest trades**. The table shows what you own now, and each change in shares, in money and as a percentage of the shares you own. Percentages are of the whole account, and what is left over is cash. A stock without a target stays as it is, and you can add stocks you don't own yet. Trades are in whole shares and never cost more than you have. It never trades for you, and it remembers your targets.

## Tax estimate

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

## Corporate actions

Splits and special dividends change your holdings and cash by themselves. Free data doesn't say what holders get in a merger or spin-off, so you record the terms once and the app works out your shares, cost and cash. Removing the record undoes it, and your saved trades never change. The tax estimate treats such a swap as a sale, and the trading journal keeps following the original stock.

## Trading journal

At the bottom of the Portfolio tab. After a trade, a box below Buy and Sell asks why you made it. The trade is already saved by then, so you can ignore the box and add the note later. Orders that filled by themselves and older trades can have notes too.

- **Each buy's result** is its profit so far. A sell uses up your oldest shares of that stock first, so this can differ from the profit based on average cost in Holdings. Dividends aren't included.
- **What your trades show** is below the list. It has how often your sales made money and how often they need to, a chart of their results and one of how long you held them.
- **Habits that can cost money** checks for seven known mistakes: selling winners and keeping losers, selling too early, buying after a jump, buying more of a loser, buying right after a loss, much bigger bets, and buying a lot in one day. **Details** explains each one and lists the trades behind it.
- **Which buys did well** compares your buys by reason, by how long you held them and by weekday.

A few trades can show any pattern by luck. So the journal judges a group only after 10 trades in at least 5 different stocks, with as many to compare them with, and buys count once they are 30 days old. Results are compared with the S&P 500 over the same days. Trades of the same stock count as related, and a pattern has to be stronger the more of them are checked at once (Holm's method). Until then it says **Too early to say** or **Could be luck**. Reinvested dividends and shares from options aren't your choice, so they aren't judged.

The journal shows your last 100 trades. Pick **Last 500** or **All time** above it to see more. For what each trade came to, and how far the price has moved since for stocks you still hold, pick **Buys and sells** in the transaction log.

Notes are saved in `trades.db` on your computer, next to your trades.

## Transaction log, reports and export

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
