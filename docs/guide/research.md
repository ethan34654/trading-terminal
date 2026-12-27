# Research

One company or fund up close: its figures, value, earnings and dividends. Back to the [README](../../README.md).

- **Company research:** income statement, balance sheet, cash flow and ratios by year or quarter, what analysts expect, what was said on its earnings calls, who owns the company, and its SEC filings.
- **Industry and competitors:** click any ratio of a stock to see it next to its industry's median and its competitors.
- **Chart company numbers:** any figure of up to 6 companies on one chart, such as revenue, margins, P/E or interest coverage, by year or quarter, often back to about 2009.
- **Debt health:** whether a company can pay its interest, what it owes, and a bankruptcy risk score with what it is made of.
- **Credit risk:** what a company's bonds pay above government bonds, when its debt is due, what new loans would cost, and how likely a default is, also in a recession.
- **Company comparison:** 2 to 5 companies side by side, with the leader in value, growth, profit, debt and past performance highlighted.
- **ETFs and funds:** what a fund holds, what it costs, and how much any two funds have in common, for US and Canadian funds.
- **DCF valuation:** an estimated value per share in bear, base and bull cases, with a sensitivity table.
- **Valuation calculators:** four more ways to value a stock next to the DCF, with numbers you can change.
- **Valuation football field:** the value ranges from several methods, the stock's own past multiples and takeovers you add, on one chart next to today's price.
- **Short interest:** how much of a stock is sold short, days to cover, past reports, the borrow fee when available, and signs of a short squeeze.
- **Earnings analysis:** past results against what analysts expected, and what the stock did after each report.
- **Earnings reactions:** how a stock moved in the days and weeks after past reports, after beats and after misses.
- **Dividend center:** a stock's dividend history and growth, whether the company can afford it, and what reinvesting could do.
- **Strategy backtest:** moving average rules, such as the 50-day crossing the 200-day, tested against buying once and holding.

**On this page:** [Company research](#company-research) · [Chart company numbers](#chart-company-numbers) · [Company comparison](#company-comparison) · [ETFs and funds](#etfs-and-funds) · [DCF valuation](#dcf-valuation) · [Valuation calculators](#valuation-calculators) · [Valuation football field and short interest](#valuation-football-field-and-short-interest) · [Earnings analysis](#earnings-analysis) · [Earnings reactions and dividend center](#earnings-reactions-and-dividend-center) · [Strategy backtest](#strategy-backtest)

## Company research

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

## Chart company numbers

Add up to 6 companies and pick a number: every line of the financial statements, the ratios, P/E and other multiples, or the bankruptcy risk score. Amounts can also show as the change on a year earlier, or all start at 100 to compare growth.

- **Fiscal years** can end in different months. Each dot stands at the end of the company's own year, and the page says when they don't line up. The table puts a year next to the calendar year that most of it was in.
- **How far back:** Yahoo has about 4 years and 5 quarters. Older numbers come from the company's reports to the SEC, only where the two agree on the periods they share. Otherwise the history is shorter.
- **Multiples** cover up to 5 years, by week, and are worked out as in the football field. They need a company that trades and reports in US dollars.
- **Different currencies** are turned into US dollars, at the average rate of each period, or the rate of the day for the balance sheet.

## Company comparison

In the Research tab, add 2 to 5 companies by name or ticker. The best number in each row is highlighted, and the boxes on top show who leads the most measures in each category.

- **The ratios** are the same as in the stock details. For value and debt the lowest number leads, apart from free cash flow yield and the current ratio. For growth, profit and returns the highest leads.
- **A missing number** says why, and that company can't lead the row. A row needs at least two numbers to have a leader.
- **Past performance** counts dividends. The chart starts on the first day that all the companies have prices for, up to five years back.
- **Leading isn't a recommendation.** The cheapest company can be cheap for a reason, and normal debt and margins differ between industries.

## ETFs and funds

In the Research tab, or click **What it holds and overlap** on the page of any fund. Type a fund for its fee, size, holdings and sectors, a chart of its returns, and a ring that shows where $1,000 in it goes. Then type a second one to see how much they overlap, as two circles, with the sectors, shared companies and returns of both next to each other.

- **Overlap** adds up, for each company, the smaller of its two parts. If Apple is 8% of one fund and 5% of the other, that is 5% in common. Share classes and listings of one company count together, and a bond counts only if it is exactly the same bond.
- **Funds of funds**, such as XEQT.TO, are followed into the funds they hold. VFV.TO holds VOO, so the two overlap completely.
- **Full lists** come from the sites of iShares (US and Canada), Vanguard in the US, State Street (SPDR) and Invesco. Most are from the last trading day, and Vanguard's are from the end of a month.
- **Other funds**, such as those of BMO, Global X and most of Vanguard Canada, have only Yahoo's list, usually the ten largest holdings. The overlap then says "at least", with the most it could be.
- **Foreign stocks** often have no common ticker in these lists and are matched by name. Some are missed, so the overlap of two world funds can be a little higher than shown.
- **Not counted:** the contracts of funds that multiply or reverse their market, such as TQQQ.

## DCF valuation

![Bear, base and bull values per share for Microsoft, their assumptions, and a sensitivity table](../screenshots/dcf.png)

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

## Valuation calculators

Compares five methods for one stock: the DCF above and the four below. Open one to change its numbers, and the value updates as you type. A method that doesn't suit the company says why.

- **Dividend discount:** all future dividends in today's money. The first year has the current dividend, and growth from the second year starts from the past 3 years of regular dividends, between -5% and 12%.
- **Residual income:** book value plus the profit above what shareholders ask for. By default that extra return fades away over 10 years. It works for banks and insurers, which the DCF doesn't cover.
- **Comparable companies:** what the stock would cost at the middle P/E, forward P/E, EV/EBITDA, price to sales and price to book of similar companies. It starts with the largest ones in the same industry on Yahoo, and you can type your own.
- **Reverse DCF:** the sales growth that today's price needs, next to the growth of the past 3 years.

The dividend and residual income methods discount at the 10-year US Treasury yield plus beta times 5%, and at least 6%. All of this covers companies that trade and report in USD.

## Valuation football field and short interest

In the Research tab. Type a ticker to see the range of values from the DCF, comparable companies, dividend discount and residual income methods, next to the 52-week trading range and analysts' price targets. The dashed line is today's price.

- **Its own past multiples** are the middle half of the stock's price to earnings, sales and operating cash flow over up to five years, applied to its last four quarters. They need quarterly reports at the SEC, which most foreign companies don't file.
- **Takeovers (precedent transactions)** have no reliable free source. Add the multiples you know, up to 20 per company, and they become a bar on the chart. They are kept in `trades.db`.
- **A method without a value** is named below the chart with the reason. That includes one that comes out at zero or less, because a share can't be worth less than nothing.
- **A bar that says little**, because its ends are far apart or its weakest case is below zero, has a note below the chart.

**Short interest** shows the share of the float sold short, the days to cover and what the shorted shares are worth.

- **Past reports** come from FINRA, twice a month, for up to five years. If FINRA doesn't answer, Yahoo's two latest reports are shown instead. Every part of the float uses today's float.
- **The borrow fee** comes from Interactive Brokers' public list. Other brokers can charge something else. If the list can't be read, or doesn't have the stock, the page says so and doesn't estimate.
- **Signs of a short squeeze** compare six figures with common rules of thumb. Most stocks that reach them never squeeze, so this isn't a prediction.

## Earnings analysis

Up to 5 years of reports for one company, with its next report date on top.

- **Profit per share** is compared with what analysts expected and with a year earlier.
- **Sales surprises** build up over time. Yahoo has no past sales estimates, so the app saves the current one before each report, for the stocks you trade, watch or look up here, and compares it afterwards. This only works if the app runs at some point in the weeks before the report.
- **The price after a report** is measured from the last close before it to the first close after it, and over 5 trading days, next to the S&P 500 on the first day.
- **Sales and profit by year** opens Financial statements, where **Change on a year earlier** shows the growth.

It looks for changes every hour while it is on screen, and company figures are kept for 12 hours.

## Earnings reactions and dividend center

- **Earnings reactions** show the average move after beats and misses, next to the S&P 500, and how much more the stock swings around a report.
- **The dividend center** has a sustainability score out of 100. It is a rule of thumb from payout ratios, past cuts and similar checks, which are all listed with their points. It doesn't promise that a dividend continues.
- **The reinvestment projection** works out the growth you type, and isn't a forecast.

## Strategy backtest

![Backtest of Microsoft over five years, where the 20-day average rule ends behind just holding the stock](../screenshots/backtest.png)

*Over these five years of Microsoft prices, the rule did much worse than just holding.*

Pick a rule: the price and its 20-day average, the 20-day and 50-day averages, the 50-day and 200-day averages, or two lengths of your own up to 250 days. It buys after the shorter one crosses above the longer one, and sells after it falls back below. The result shows the return in total and per year, the biggest drop, and the win rate, next to just holding.

Each signal trades at the next day's opening price, because a day's close isn't known until the day is over. The averages use prices from before the period you pick, so they are ready on its first day. The backtest never touches your paper trades.

The 50-day and 200-day rule often makes only a few trades in 10 years. That is too few to tell skill from luck.
