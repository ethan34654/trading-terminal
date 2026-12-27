"""Patterns in the trades of the journal: how the sales went, habits that often cost money, and which kinds of buys did well.

A few trades can show any pattern by luck. So nothing is judged before there are enough trades in enough different stocks,
trades of one stock count as related to each other, and a pattern has to be stronger the more of them are checked at once.
Results leave out dividends, for the stocks and for the S&P 500 that they are compared with.
"""
from bisect import bisect_right
from collections import deque
from datetime import date, timedelta
from math import sqrt
from statistics import mean, median

from scipy.stats import t as student

from backend.portfolio.splits import in_todays_shares

INDEX = "^GSPC"            # without dividends, like the results here
ENOUGH, ENOUGH_STOCKS = 10, 5    # a group is judged from this many trades in this many stocks
OLD_DAYS = 30              # a buy counts once it was made this many days ago, and a sale's aftermath is this long
JUMP = 0.10                # a stock that rose this much in the 30 days before you bought it
AFTER_LOSS_DAYS = 3
BIG = 2                    # times your usual buy
BUSY = 3                   # buys on one day
STALE_DAYS = 10            # a price this much older than the day it is for doesn't count
SURE = 0.05
ROWS = 200                 # trades listed with each check
HISTORY_DAYS = 45          # prices needed from before the first trade
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ------------------------------------------------------------------ which shares were sold when
def matched(trades, splits, closes):
    """Every buy with the sales of its shares, and every sale with its cost, where a sale uses up the oldest shares first.

    trades: (date, symbol, side, qty, price, id), oldest first. The rest is as in splits.py. Shares and prices in the answer are
    today's, after splits. A sale's lacking is the shares that no buy explains, such as ones from a merger.
    held in a sale has the average cost of each stock you owned just before it.
    """
    buys, sales, held = [], [], {}    # held: each stock's buys that aren't fully sold, oldest first

    def average(symbol):
        lots = held.get(symbol)
        return sum(b["left"] * b["price"] for b in lots) / sum(b["left"] for b in lots) if lots else None

    for day, symbol, side, qty, price, *trade_id in in_todays_shares(trades, splits, closes)[0]:
        lots, number = held.setdefault(symbol, deque()), trade_id[0] if trade_id else None    # none for a part of a share after a split
        if side == "buy":
            buy = {"id": number, "symbol": symbol, "date": day, "price": price, "left": qty, "cost": qty * price, "back": 0, "sold": [], "average": average(symbol)}
            lots.append(buy)
            buys.append(buy)
            continue
        sale = {"id": number, "symbol": symbol, "date": day, "price": price, "proceeds": 0, "cost": 0, "days": 0,
                "held": {s: average(s) for s in held if held[s]} if number is not None else {}}
        matched_qty = 0
        while qty and lots:
            lot = lots[0]
            part = min(qty, lot["left"])
            lot["left"] -= part
            lot["back"] += part * price
            lot["sold"].append((day, part * lot["price"]))
            sale["proceeds"] += part * price
            sale["cost"] += part * lot["price"]
            sale["days"] += part * days_between(lot["date"], day)
            matched_qty += part
            qty -= part
            if not lot["left"]:
                lots.popleft()
        sale["lacking"] = qty
        sale["days"] = float(sale["days"] / matched_qty) if matched_qty else None
        sales.append(sale)
    return buys, sales


# ------------------------------------------------------------------ prices on a day
def days_between(first, last):
    return (date.fromisoformat(last) - date.fromisoformat(first)).days


def shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


class Prices:
    def __init__(self, closes):
        self.rows = closes
        self.days = {symbol: [d for d, _ in rows] for symbol, rows in closes.items()}

    def on(self, symbol, day):
        """The close on a day, or the last one before it. None if that is too old."""
        at = bisect_right(self.days.get(symbol, []), day) - 1
        if at < 0 or days_between(self.days[symbol][at], day) > STALE_DAYS:
            return None
        return self.rows[symbol][at][1]

    def change(self, symbol, first, last):
        before, after = self.on(symbol, first), self.on(symbol, last)
        return after / before - 1 if before and after else None


# ------------------------------------------------------------------ luck or not
def estimate(group, others=None, parts=False):
    """The average of a group, or how far it is above that of the others, as {"value", "low", "high", "p"}.

    group, others: [(symbol, value), ...]. low to high is a 95% range. Trades of the same stock tend to end alike, so the range is
    worked out from the total of each stock (cluster-robust, with as many degrees of freedom as the group with the fewest stocks has).
    parts: the values are only 0 and 1. Then each group gets one extra of both (Agresti-Caffo), because the range would be too narrow.
    """
    sides = [group] if others is None else [group, others]
    value = mean(v for _, v in group) - (0 if others is None else mean(v for _, v in others))
    freedom = min(len({s for s, _ in side}) for side in sides) - 1
    if freedom < 1:
        return None
    if parts:
        sides = [[*side, ("extra 0", 0), ("extra 1", 1)] for side in sides]
    middle, scores = 0, {}
    for sign, side in zip((1, -1), sides):
        average = mean(v for _, v in side)
        middle += sign * average
        for symbol, v in side:
            key = (sign, symbol) if symbol.startswith("extra") else symbol
            scores[key] = scores.get(key, 0) + sign * (v - average) / len(side)
    error = sqrt(sum(s * s for s in scores.values()) * len(scores) / (len(scores) - 1))
    if error < 1e-12:
        return None    # every trade ended the same, so there is nothing to measure luck with
    reach = float(student.ppf(1 - SURE / 2, freedom)) * error
    return {"value": value, "low": min(value, middle - reach), "high": max(value, middle + reach), "p": float(2 * student.sf(abs(middle) / error, freedom))}


def enough(group):
    return len(group) >= ENOUGH and len({symbol for symbol, _ in group}) >= ENOUGH_STOCKS


def judge(rows):
    """Adds a verdict to rows that have an estimate, or None in its place if there are too few trades.

    early: too few trades. clear: stands out even though all these rows are checked at once (Holm's method). maybe: would stand out only if
    it were the one thing checked. none: no difference that luck can't explain.
    """
    tested = sorted((r for r in rows if r["estimate"]), key=lambda r: r["estimate"]["p"])
    still = True
    for place, row in enumerate(tested):
        still = still and row["estimate"]["p"] * (len(tested) - place) < SURE
        row["verdict"] = "clear" if still else "maybe" if row["estimate"]["p"] < SURE else "none"
    for row in rows:
        row.setdefault("verdict", "none" if row["enough"] else "early")
    return rows


# ------------------------------------------------------------------ the numbers
def percent(x, digits=0):
    return f"{abs(x) * 100:.{digits}f}%"


def against(x):
    return f"{percent(x, 1)} {'ahead of' if x >= 0 else 'behind'} the S&P 500"


def buys_with_results(buys, prices, today, automatic):
    """Your own buys that are old enough, each with its profit and its result minus that of the S&P 500. Also how many had no price."""
    index, found, missing = prices.rows[INDEX], [], 0
    for b in buys:
        if b["id"] is None or b["id"] in automatic or days_between(b["date"], today) < OLD_DAYS:
            continue
        rows, start = prices.rows.get(b["symbol"]), prices.on(INDEX, b["date"])
        ends = list(b["sold"])
        if b["left"]:
            ends.append((rows[-1][0], b["left"] * b["price"]) if rows else None)
        if not start or None in ends:
            missing += 1
            continue
        profit = float(b["back"] + (b["left"] * rows[-1][1] if b["left"] else 0) - b["cost"])
        # What the same money would have made in the S&P 500 over the same days, part by part
        market = sum(float(cost) * ((prices.on(INDEX, max(day, b["date"])) or index[-1][1]) / start - 1) for day, cost in ends)
        cost = float(b["cost"])
        found.append({**b, "cost": cost, "profit": profit, "result": (profit - market) / cost})
    return found, missing


def sales_facts(sales):
    """The usual figures of a trading record, from (profit, part gained or lost, days held) of each sale."""
    if not sales:
        return None
    wins, losses = [s for s in sales if s["profit"] > 0], [s for s in sales if s["profit"] < 0]
    won, lost = sum(s["profit"] for s in wins), -sum(s["profit"] for s in losses)
    n, share, z = len(sales), len(wins) / len(sales), 1.96
    middle, reach = (share + z * z / 2 / n) / (1 + z * z / n), z * sqrt(share * (1 - share) / n + z * z / 4 / n / n) / (1 + z * z / n)    # Wilson's range
    average_win, average_loss = won / len(wins) if wins else None, lost / len(losses) if losses else None
    return {"sales": n, "wins": len(wins), "losses": len(losses), "win_rate": share, "win_low": max(0, middle - reach), "win_high": min(1, middle + reach),
            "average_win": average_win, "average_loss": average_loss, "won": won, "lost": lost,
            "profit_factor": won / lost if lost else None, "average": (won - lost) / n,
            "needed": average_loss / (average_win + average_loss) if wins and losses else None,    # the win rate at which it comes to nothing
            "days_won": median(s["days"] for s in wins) if wins else None, "days_lost": median(s["days"] for s in losses) if losses else None}


def choices(sales, prices):
    """What you did with each stock you owned on the days you sold something: [{symbol, date, up, sold}, ...].

    As in Odean's study of 1998. Days on which you owned only one stock are left out, because there was nothing to choose.
    """
    days = {}
    for s in sales:
        day = days.setdefault(s["date"], {"held": dict(s["held"]), "sold": {}})
        day["held"].setdefault(s["symbol"], s["held"].get(s["symbol"]))
        day["sold"].setdefault(s["symbol"], s["price"])
    found = []
    for when, day in days.items():
        if len(day["held"]) < 2:
            continue
        for symbol, average in day["held"].items():
            price = day["sold"].get(symbol) or prices.on(symbol, when)
            if average and price and abs(price / average - 1) > 1e-9:
                found.append({"symbol": symbol, "date": when, "up": price > average, "value": int(symbol in day["sold"])})
    return found


def check(key, title, names, group, others, how, text, bad, unit="result", missing=0):
    """One habit. group: the trades that have it. others: the rest, or None if the group is compared with zero. bad: the sign of a costly difference."""
    pairs = [[(o["symbol"], o["value"]) for o in side] for side in (group, others or [])]
    ready = enough(pairs[0]) and (others is None or enough(pairs[1]))
    found = estimate(pairs[0], None if others is None else pairs[1], unit == "share") if ready else None
    sides = [{"name": name, "count": len(side), "stocks": len({s for s, _ in side}), "average": mean(v for _, v in side) if side else None}
             for name, side in zip(names, pairs)]
    recent = sorted(group, key=lambda o: o["date"], reverse=True)[:ROWS]
    return {"key": key, "title": title, "sides": sides, "enough": ready, "estimate": found, "unit": unit, "how": how, "missing": missing,
            "text": text(*(s["average"] for s in sides)) if ready else "", "costly": bool(found and found["value"] * bad > 0),
            "trades": [{k: o.get(k) for k in ("id", "symbol", "date", "value")} for o in recent]}


def habits(buys, own, results, sales, prices, today, missing):
    """own: your own sales. results: from buys_with_results. sales: every sale, also the automatic ones."""
    choice = choices(own, prices)
    later, no_later = [], 0
    for s in own:
        end = shift(s["date"], OLD_DAYS)
        if end > today:
            continue
        after, market = prices.on(s["symbol"], end), prices.change(INDEX, s["date"], end)
        if after is None or market is None:
            no_later += 1
            continue
        later.append({**s, "value": float(after / s["price"]) - 1 - market})

    usual = median([float(b["cost"]) for b in buys]) if buys else 0
    per_day = {}
    for b in buys:
        per_day[b["date"]] = per_day.get(b["date"], 0) + 1
    # Trade numbers go up, so a sale with a lower one came first, also on the same day
    losses = [(s["date"], s["id"]) for s in own if s["profit"] < 0]
    rows = [{**r, "value": r["result"]} for r in results]

    def split(test):
        """The buys with a habit, the others, and how many can't be told."""
        said = [(r, test(r)) for r in rows]
        return [r for r, yes in said if yes], [r for r, yes in said if yes is False], sum(yes is None for _, yes in said)

    def jumped(b):
        moved = prices.change(b["symbol"], shift(b["date"], -1 - OLD_DAYS), shift(b["date"], -1))
        return None if moved is None else moved >= JUMP

    def after_loss(b):
        return any(day <= b["date"] <= shift(day, AFTER_LOSS_DAYS) and number < b["id"] for day, number in losses)

    def about_buys(key, title, name, test, how):
        yes, no, unknown = split(test)
        measured = (f" Each buy's result is its profit so far minus what the same money would have made in the S&P 500 over the same days, without dividends. "
                    f"Buys count once they are {OLD_DAYS} days old.")
        return check(key, title, (name, "Your other buys"), yes, no, how + measured,
                     lambda a, b: f"These buys ended {against(a)} on average, and your other ones {percent(b, 1)} {'ahead' if b >= 0 else 'behind'}.", -1, missing=missing + unknown)

    ups, downs = [c for c in choice if c["up"]], [c for c in choice if not c["up"]]
    return [
        check("winners", "Selling winners and keeping losers", ("Stocks that were up", "Stocks that were down"), ups, downs,
              "For every day on which you sold something and owned at least two stocks, this looks at each stock you owned: was it above or below your average cost, and did you sell it? "
              "Selling winners more often than losers is one of the best known mistakes of investors.",
              lambda a, b: f"On days you sold something, you sold {percent(a)} of your stocks that were up and {percent(b)} of those that were down.", 1, unit="share"),
        check("early", "Selling too early", ("Your sales", ""), later, None,
              f"How the stock did in the {OLD_DAYS} days after each sale, minus the S&P 500 over the same days. Above zero, the stocks you sold went on to beat the market without you.",
              lambda a, _: f"In the {OLD_DAYS} days after you sold, the stocks ended {against(a)} on average.", 1, missing=no_later),
        about_buys("jump", "Buying after a jump", f"Up {percent(JUMP)} or more", jumped,
                   f"Buys of stocks that had risen {percent(JUMP)} or more in the {OLD_DAYS} days before the day you bought them, compared with your other buys."),
        about_buys("loser", "Buying more of a loser", "Below your average cost", lambda b: b["average"] is not None and b["price"] < b["average"],
                   "Buys of a stock you already owned, at a price below your average cost, compared with your other buys."),
        about_buys("revenge", "Buying right after a loss", f"Within {AFTER_LOSS_DAYS} days of a loss", after_loss,
                   f"Buys on the same day as a sale at a loss, or up to {AFTER_LOSS_DAYS} days after it, compared with your other buys."),
        about_buys("big", "Making a much bigger bet", "At least twice your usual buy", lambda b: float(b["cost"]) >= BIG * usual,
                   f"Buys that cost at least {BIG} times as much as your median buy, compared with your other buys."),
        about_buys("busy", "Buying a lot in one day", f"On days with {BUSY} or more buys", lambda b: per_day[b["date"]] >= BUSY,
                   f"Buys on days with {BUSY} or more of them, compared with your other buys."),
    ]


def groups(buys, results, reasons, order):
    """Your buys by reason, by how long you kept them and by weekday, each group compared with all your other buys."""
    def kept(b):
        if b["left"]:
            return "Not fully sold yet"
        days = days_between(b["date"], b["sold"][-1][0])
        return "Sold within 30 days" if days <= 30 else "Sold after 1 to 6 months" if days <= 182 else "Sold after more than 6 months"

    kinds = [("reason", "Reason", [*order, "No reason yet"], lambda b: reasons.get(b["id"]) or "No reason yet"),
             ("kept", "Time held", ["Sold within 30 days", "Sold after 1 to 6 months", "Sold after more than 6 months", "Not fully sold yet"], kept),
             ("weekday", "Weekday", WEEKDAYS, lambda b: WEEKDAYS[date.fromisoformat(b["date"]).weekday()])]
    found = []
    for key, title, names, name_of in kinds:
        rows = []
        for name in names:
            total = sum(name_of(b) == name for b in buys)
            if not total:
                continue
            mine = [r for r in results if name_of(r) == name]
            pairs, rest = [(r["symbol"], r["result"]) for r in mine], [(r["symbol"], r["result"]) for r in results if name_of(r) != name]
            ready = enough(pairs) and enough(rest)
            rows.append({"name": name, "buys": total, "old": len(mine), "stocks": len({s for s, _ in pairs}), "enough": ready, "shown": enough(pairs),
                         "made_money": sum(r["profit"] > 0 for r in mine), "profit": sum(r["profit"] for r in mine), "cost": sum(r["cost"] for r in mine),
                         "average": mean(v for _, v in pairs) if pairs else None, "estimate": estimate(pairs, rest) if ready else None})
        found.append({"key": key, "title": title, "rows": judge(rows)})
    return found


def patterns(trades, splits, closes, today, automatic=(), reasons=None, order=()):
    """Everything the page shows. trades: as in matched, with ids. closes has INDEX too.

    automatic: ids of trades you didn't choose, such as reinvested dividends. Their shares count, but they aren't judged.
    reasons: {id: why you made the trade}. order: the reasons for a buy, as the page lists them.
    """
    buys, sales = matched(trades, splits, closes)
    prices = Prices(closes)
    own_buys = [b for b in buys if b["id"] is not None and b["id"] not in automatic]
    whole = [s for s in sales if s["id"] is not None and s["id"] not in automatic]
    own = [s for s in whole if not s["lacking"]]
    for s in own:
        s["profit"] = float(s["proceeds"] - s["cost"])
    results, missing = buys_with_results(buys, prices, today, automatic)
    return {
        "facts": sales_facts(own),
        "sales": [{"id": s["id"], "symbol": s["symbol"], "date": s["date"], "days": s["days"], "profit": s["profit"], "part": s["profit"] / float(s["cost"])} for s in own],
        "habits": judge(habits(own_buys, own, results, sales, prices, today, missing)),
        "groups": groups(own_buys, results, reasons or {}, order),
        "buys": len(own_buys), "old_buys": len(results), "automatic": sum(t[5] in automatic for t in trades), "unmatched": len(whole) - len(own), "missing": missing,
        "rules": {"trades": ENOUGH, "stocks": ENOUGH_STOCKS, "days": OLD_DAYS}, "price_date": closes[INDEX][-1][0],
    }
