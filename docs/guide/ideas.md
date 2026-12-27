# Ideas

Which stocks to buy or sell by fixed rules, and the stock screener. Back to the [README](../../README.md).

- **Stock ideas:** stocks that pass a set of simple rules, with reasons and share amounts that fit your cash.
- **Stocks to consider selling:** which of your own stocks fail those checks or have become too large a part of your account, with reasons and the number of shares.
- **Stock screener:** your own filters over about 3,200 US stocks, with alerts in the app when a new stock passes a saved screen.
- **Stock idea test:** the price trend part of those rules on 5 or 10 years of past prices, against the S&P 500 and holding every stock on the list.

**On this page:** [Stock ideas](#stock-ideas) · [Your stocks to consider selling](#your-stocks-to-consider-selling) · [Stock idea test](#stock-idea-test) · [Stock screener](#stock-screener)

## Stock ideas

The app checks 32 large US companies plus your watchlist, and suggests up to five.

- **Every idea** must have a yearly profit, positive free cash flow and a price above its 200-day average. Financial companies skip the cash flow rule.
- **The score** out of 100 looks at price compared with profit and cash flow (40), margin, sales growth and debt (30), and price trend (30). An idea needs at least 60.
- **The amount** splits your cash evenly in whole shares, with at most 10% of your account in one stock and two stocks per sector.

If nothing passes, it says so. It never places a trade. The cutoffs are reasonable starting points, and most of the score can't be tested on past prices, so treat the results as ideas to try with paper money.

A small chart in each idea shows its past year, with dividends counted.

To limit requests to Yahoo, company figures are kept for 6 hours. Only the prices of the suggested stocks update every 3 minutes.

## Your stocks to consider selling

The app checks every stock you own, and suggests a sale in two cases:

- **Sell all** of a stock whose price is below its 200-day average and that scores below 40 out of 100. The score uses the same checks as the ideas to buy.
- **Sell part** of a company that is more than 15% of your account, to bring it back to 10%. Funds are left out, because they hold many companies.

Buying takes a score of 60 and selling a score below 40, so a stock in between is simply kept. A figure that Yahoo doesn't have is left out of the score here. With under half of the points known, there is no score and no suggestion to sell all. Real estate and utilities don't get a score either.

Each card shows the reasons on both sides and the profit or loss you would lock in, before tax. **Stocks you can keep** says why each of the others stays. Nothing is sold unless you press Sell. The rules haven't been tested on past prices.

## Stock idea test

Click **Run the test** to see how the rules would have done. It covers only the price trend part, 30 of the score's 100 points. Yahoo doesn't show what a company's profits, cash flow and debt looked like on a past day, and using today's would let the test see the future.

- **Each month** it picks up to five stocks from prices known by the last trading day, and trades at the next day's opening price.
- **It compares** the result with the S&P 500 (the fund SPY) and with holding all 32 stocks. Dividends count on every side.
- **The list flatters the result.** The 32 companies were picked today because they are large and successful, so the comparison with holding all of them is the fairer one.
- **Ties** are common with only two checks, and the app settles them by alphabet. The test tries 500 other orders and shows how much of the result was luck.

Trading costs, taxes and interest on cash are left out. Prices are kept for 12 hours. A result that stays on screen is worked out again after that.

## Stock screener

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
