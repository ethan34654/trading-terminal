"""The web addresses of the Portfolio analytics section. The calculations are in the files it imports."""
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from backend.common.shared import add_script
from backend.portfolio.performance import fetch_from, trading_date
from backend.portfolio.portfolios import current
from backend.portfolio.risk import drawdown
from backend.portfolio.risk import frontier
from backend.portfolio.risk import harvest
from backend.portfolio.risk import liquidity
from backend.portfolio.risk import portfolio_risk
from backend.portfolio.risk import risk_positions
from backend.portfolio.risk import stress
from backend.portfolio.risk import value_at_risk
from backend.portfolio.tax.tax import exchange_rates, who
from backend.trails import risk as how, traced

SCRIPTS = ("analytics", "frontier", "value_at_risk", "portfolio_risk", "liquidity", "stress", "drawdown", "harvest")


def analytics_router(portfolio, whole, performance, connect, clean, load_traded, account, history):
    """All from app.py, passed in because app.py imports this file. portfolio counts everything but shares as cash, and whole doesn't."""
    router = APIRouter()

    for name in SCRIPTS:
        add_script(router, f"portfolio/risk/{name}.js")

    def owned():
        now = portfolio()
        if not now["holdings"]:
            raise HTTPException(400, "You don't own any stocks yet, so there is nothing to analyze. Buy one first.")
        return now

    def held():
        """All positions, for the tools that know more than shares."""
        now = risk_positions.everything(whole())
        if not now["holdings"]:
            raise HTTPException(400, "You don't own anything but cash yet, so there is nothing to analyze. Buy a stock first.")
        return now

    @router.post("/api/frontier")
    @traced(how.frontier)
    def explore(ask: frontier.Ask):
        now = portfolio()
        return frontier.explore(ask, now["holdings"], now["total"], clean)

    @router.get("/api/value-at-risk")
    @traced(how.value_at_risk)
    def loss_limits(confidence: float = 0.95, days: int = 1, years: int = 5, tested: str = "all"):
        """tested: the range of days on which the limits are checked."""
        now = held()
        return value_at_risk.measure(now["holdings"], now["total"], confidence, days, years, tested)

    @router.get("/api/risk-by-holding")
    @traced(how.by_holding)
    def risk_by_holding():
        now = held()
        return portfolio_risk.by_holding(now["holdings"], now["total"])

    @router.get("/api/factor-exposure")
    @traced(how.factors)
    def factor_exposure():
        now = held()
        return portfolio_risk.by_factor(now["holdings"], now["total"])

    @router.get("/api/liquidity")
    @traced(how.liquidity)
    def ease_of_selling(share: float = 0.10):
        now = owned()
        return liquidity.measure(now["holdings"], now["total"], history, now["currency"], share)

    @router.get("/api/stress")
    @traced(how.stress)
    def stress_test():
        now = held()
        return stress.stress(now["holdings"], now["total"])

    @router.get("/api/drawdown")
    @traced(how.drawdown)
    def drawdowns(of: str = "mix", years: int = 5, period: str = "all"):
        if of == "account":
            return drawdown.of_account(performance()["points"], period)
        if of != "mix" or years not in (1, 3, 5, 10):
            raise HTTPException(400, "Invalid choice")
        now = held()
        return drawdown.of_mix(now["holdings"], years, now["total"])

    @router.get("/api/harvest")
    @traced(how.harvest)
    def tax_losses(country: str, income: float = 0, choice: str = "", state: float = 0, gains_rate: float = 0, dividends_rate: float = 0,
                   us_rate: float = 30, picked: str | None = None):
        """picked: the stocks to sell, separated by commas. Without it, every stock at a loss."""
        c, person = who(country, income, choice, {"state": state, "gains_rate": gains_rate, "dividends_rate": dividends_rate, "us_rate": us_rate})
        today = trading_date(datetime.now(timezone.utc).replace(tzinfo=None).isoformat())
        trades, data = load_traded()
        with closing(connect()) as con:
            now = account(con, *data, trades=trades)
        prices = {}
        for symbol in now["positions"]:
            if not data[0][symbol]:
                raise HTTPException(404, f"No data for {symbol}")
            prices[symbol] = data[0][symbol][-1][1]
        rates = exchange_rates(c.currency, fetch_from(min([today, *(t[0] for t in trades[:1]), *([] if now["book"].empty else [now["book"].first])])), current().currency)
        return {**harvest.losers(c, person, now, prices, now["dividends"], rates, today, None if picked is None else picked.split(",")),
                "own": current().currency, "watch": c.watch, "country": c.name}

    return router
