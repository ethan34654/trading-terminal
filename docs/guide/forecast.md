# Forecast

Forecasting models tested on past prices, and other tools. Back to the [README](../../README.md).

- **Market Forecasting Lab:** ARIMA, exponential smoothing, linear regression, random forest, XGBoost, an LSTM neural network, GARCH and more, up to five side by side on one chart, with a leaderboard of how right each would have been. For one stock or your whole portfolio.
- **Forecast tools:** the market regime, mean reversion, a momentum ranking, pairs trading, option prices, CAPM, Fama-French factors and the risk of a rare crash.

## Market Forecasting Lab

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
- **Pairs trading** needs a short position in one of the two stocks. You can try it with [paper money](options.md#short-selling-and-trading-options).

To add a model, add a file to `backend/forecast/forecast_models`. `base.py` there explains how, and `python -m unittest tests.test_forecast` checks it. `python -m unittest` runs every check, and needs `python -m pip install openpyxl httpx` first. Prices are kept until the next trading day has finished.
