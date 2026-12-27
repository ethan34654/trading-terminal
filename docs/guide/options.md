# Options and short selling

Option prices and strategies, and trading them with paper money. Back to the [README](../../README.md).

- **Options:** the calls and puts of a stock, what six common strategies can make or lose, and the Greeks of any option. Buy and sell them with paper money, and they settle by themselves on their last day.
- **Volatility surface:** implied volatility across strikes and dates in 3D or as a heat map, with the smile, skew, term structure and the stock's real past moves.
- **Short selling:** bet on a falling stock with paper money: borrow shares, sell them and buy them back later.

**On this page:** [Options](#options) · [Short selling and trading options](#short-selling-and-trading-options)

## Options

- **The chain** has bid, ask, volume, open interest and implied volatility for each strike. Prices come from Yahoo and are delayed.
- **Before you pick a stock**, a picture of each strategy shows where it makes and loses money. Click one to choose it.
- **The strategy builder** covers covered calls, cash-secured puts, protective puts, bull call spreads, bear put spreads and iron condors. It shows the most you can make or lose, where you break even and the payoff at each stock price.
- **The Greeks calculator** shows how an option's price reacts to the stock price, volatility, time and interest rates, and which volatility its real price implies.

Results at expiration follow from the prices alone. Values before that, the chance of a profit and the Greeks are estimates. They come from a binomial tree, because options on US stocks can be used on any day, which makes puts worth more than the Black-Scholes formula says. **Trade this with paper money** places the strategy as a paper trade.

**The volatility surface explorer** uses up to 13 expiration dates between a week and two years. Pick one or two dates to see their smile. Yahoo has no past implied volatility, so "historical" is always how much the stock really moved. While the market is closed there are few bids and asks, so the surface is rougher.

## Short selling and trading options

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
