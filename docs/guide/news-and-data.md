# News, and Data & models

News, events and the calendar, checks of the data, and backups. Back to the [README](../../README.md).

- **News:** up to 9 recent articles about the stocks you hold or watch and the wider market, each with a link to its source.
- **Events by stock:** earnings, dividends, splits, insider trades, analyst rating changes, company reports and news for each stock you hold or watch.
- **Saved articles:** keep an article or event with your own note.
- **Financial calendar:** earnings, dividends and US and Canadian economic announcements by month.
- **Data quality:** a check of every data source and of the prices and figures of your stocks.
- **Model scorecard:** how the forecasting models did over all the stocks you tested, and whether saved forecasts came true.
- **Backups:** a copy of your trades and settings every day the app runs, and a button to put one back.

**On this page:** [Events by stock and saved articles](#events-by-stock-and-saved-articles) · [Financial calendar](#financial-calendar) · [Data and models](#data-and-models) · [Backups](#backups)

## Events by stock and saved articles

In the News tab. Pick the stocks you own or your watchlist, then narrow it to one stock, a length of time or some kinds of events.

- **Analyst ratings** list upgrades, downgrades and first ratings. Repeats of the same rating are left out.
- **Company reports** are the 8-K and 6-K forms that companies file with the US market regulator when something important happens.
- **Splits** show up on the day they happen. Yahoo's free data doesn't list them ahead of time, so an announced one only appears in the news.
- **Up to 30 stocks** are covered at once. Events are kept for 12 hours and news for an hour.

**Save** keeps an article or event at the bottom of the tab, where you can add a note. Saved items stay after the news feed has dropped the article. They are kept in `trades.db`, next to your trades.

## Financial calendar

In the News tab. It shows the coming earnings and dividends of the stocks you hold or watch, and economic announcements for the US and Canada. Earnings dates come from Yahoo, and the app marks each one **Confirmed** or **Estimated** as Yahoo does. If Yahoo gives a range of days or doesn't say, it counts as an estimate. Announcements are listed about three weeks ahead, in your computer's time zone.

## Data and models

Opening the tab checks the data, at most every 30 minutes.

- **Data sources** each get a small real request. The table shows whether they answered, how new their figures are, and the checks of the past 90 days.
- **Your stocks' data** looks for missing days, prices that can't be right, jumps like an unlisted split, and sales that differ from the SEC filings. It covers up to 20 stocks you hold or watch.
- **Do two sources agree?** compares Yahoo with official figures.
- **Model scorecard** puts together the past tests of every stock you ran the forecasting lab on. A model is compared with the simplest baseline on the same days.
- **Saved forecasts** keeps each run's forecast of a stock and checks it once its days have passed. That is the fairest test, but it takes months to fill.

## Backups

A copy of `trades.db` is saved in the folder `backups` every day the app runs. The section **Backups** at the bottom of the **Data & models** tab lists the copies, saves an extra one when you click, and puts one back. It says how many trades each copy has.

- **In a copy:** the trades, notes, orders, alerts and bookmarks of all portfolios, the watchlist and the dashboard. What your browser remembers is in it too, such as chosen countries, trendlines and dark or light.
- **Putting one back** replaces all of that at once. How everything was just before is saved first, so you can go back.
- **How long:** the copies of the last 14 days the app ran, the first one of each of the last 12 months, and the last 10 made before putting one back. The ones you save yourself always stay.
- **Another place:** copy the folder to a USB stick or a cloud drive now and then, because it is lost too if the computer breaks.

The first start after the update that added portfolios saves a copy of your old file as `trades-backup-DATE.db`, then turns your account into the first portfolio with everything in it. The update that added short selling and options saves a copy in the same way, and then only adds empty lists next to the old ones. The one that added bonds and other currencies does the same. An older version of the app would leave bonds and other currencies out of its numbers.
