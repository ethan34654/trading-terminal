# The basics

What works the same everywhere in the app, and the Dashboard tab. Back to the [README](../../README.md).

- **Dashboard:** your account, holdings, watchlist, news and more on one page, arranged the way you like.
- **Global search:** companies, sectors, financial metrics, sections of the app and your own notes, from one box. Press `/` to jump to it.
- **Market bar:** the S&P 500, Nasdaq, TSX, VIX, 10-year yield, USD/CAD, oil and gold at the very top, and whether the US market is open. Click one to open its tab. Now and then it shows your own stocks, the biggest moves of large US companies, sectors, or other markets for a moment. The button next to it stops that.
- **Keyboard shortcuts:** press **G** and then a letter to open a tab, such as **G T** for Trade. Press **?** for the whole list.
- **Small conveniences:** click a column's name to sort your holdings or the watchlist. Trade can fill in the most shares you can buy or all you own, and has buttons for the stocks you opened last. Removing a stock from the watchlist can be undone.
- **Look and layout:** the account value, today's change and the tabs stay in view. Click a section's title to fold it, and the app remembers it. The **i** next to a title explains its numbers. The sun or moon at the top fades between a dark and a light page.
- **Every tab as you left it:** lists, checkboxes and views keep what you picked, and the last company, fund and option chain open again. Amounts, orders and other things you type into forms start empty.
- **Logos and price lines:** holdings and the watchlist show each stock's logo and its past month. Logos come from the free [ticker-logos](https://github.com/davidepalazzo/ticker-logos) collection on GitHub, which is asked for them by ticker. A stock without one shows its first letters.
- **Name search:** type a company name or a ticker in any stock box, so "Apple" finds AAPL. The list under a box only has what that section can open, such as REITs under **One REIT up close**. Boxes start empty, with a dimmed example.
- **Excel button on every graph and table:** each graph says what it shows, and each graph and table has a small button that saves its numbers as an Excel file. The file has what is on the page at that moment, such as the 1-hour candles, or a table with the countries you added and in the order you sorted it.
- **Sources and calculations:** click a number to see where it came from, how old it is, whether it is a market price or an estimate, how it was worked out and every number that went in.

**On this page:** [Dashboard](#dashboard) · [Time ranges of the line graphs](#time-ranges-of-the-line-graphs) · [Sources and calculations](#sources-and-calculations) · [Your stocks next to the search boxes](#your-stocks-next-to-the-search-boxes) · [Automatic refresh](#automatic-refresh)

## Dashboard

Click **Customize** to add, remove, drag and resize widgets. With a keyboard, use the arrow keys on a widget's handle or lower right corner. Changes are saved as you make them, and **Start over** brings back the standard dashboard.

- **Widgets that show one stock**, such as a price chart, can be added more than once.
- **On a phone** the widgets stand below each other. What you change there doesn't change the wide layout.
- **A click on a widget's title** opens the full section.
- **The price chart** follows the Trade tab: it shows the stock, range and candles you last opened there. To keep one on the same stock, click **Customize** and pick **One stock** in the widget.
- **Where your money is** shows your stocks and cash as a pie chart. A stock has the same color there as in Portfolio.

The layout is kept in `trades.db`.

## Time ranges of the line graphs

Every line graph that shows change over time has its own **Range** list, such as past week, past month, this year or past 5 years. A graph offers only the ranges it has numbers for.

- **What is next to a graph follows it:** its totals, its table and its sentences are about the days on screen. Yearly tables and tables about today don't change.
- **The Excel button** above the graph saves those same days, and so does the Excel report.
- **Several graphs at once:** where a tab has a group of them, such as the four of The economy now, a list at the top sets them all. Each can then still have its own range.
- **Your choice is remembered** for each graph. The account against the S&P 500 and your benchmarks share one range.

## Sources and calculations

Click almost any number, such as the WACC of a DCF, your value at risk or your total return. A small box shows:

- what it is: a market price, published data, a calculation, an estimate, an assumption of the app or your own choice
- its source and the last day of its data
- the formula, and every number that went in, each with its own source and date. A blue one opens how that number was worked out, so WACC leads to the cost of equity and from there to the Treasury yield
- what the app does when data is missing

**Copy** puts all of it on the clipboard, so that you can work the number out again yourself. With the keyboard, Tab goes to a number, the arrow keys move inside a table, Enter opens the box and Escape closes it.

Three small signs show only where they matter: a clock for a price that is late, ≈ for an estimate, and a broken circle for a gap in the data. Numbers without a sign have none of these.

The lines in charts can't be clicked for this. A number that already opens something else keeps doing that, and its name opens the box.

For developers: `backend/trails/` describes the numbers, and `@traced(...)` below a route adds the description to its answer. A figure has the name that the page shows, which is how `sources.js` finds it. `python -m unittest tests.test_sources` works figures out again from their inputs.

## Your stocks next to the search boxes

On a wide screen, most sections of Research, the option chain, the volatility surface and Suggested mix show a small table of your own stocks until you open one there, such as the highest dividend yields next to the dividend center. Click a ticker to use it in that section. In News, your stocks' latest moves are next to the articles.

They cover up to 12 stocks, your largest holdings first and then your watchlist, and update every 15 minutes while you use those tabs. A dash means Yahoo has no figure.

## Automatic refresh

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
