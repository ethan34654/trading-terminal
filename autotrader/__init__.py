"""AutoTrader: strategies that trade by themselves with paper money, in an account of their own.

strategies.py  what each strategy buys and sells
risk.py        the limits and the costs of a trade
engine.py      the background thread that places and fills orders
history.py     the test on past prices
store.py       its tables in trades.db
web.py         its requests, and page.js its tab
"""
from .web import autotrader_router
