"""Company research: financial statements, analyst estimates, earnings calls, owners, SEC filings, peers, debt health and credit risk of one company, in one section of the Research tab.

Each part has its own .py file for the data and .js file for the page. shell.js holds the ticker box and the tabs they share.
"""
from pathlib import Path

from fastapi import APIRouter

from shared import add_script

from . import credit, debt, estimates, filings, peers, statements
from .calls import Calls
from .ownership import Ownership

SCRIPTS = ("shell", "statements", "estimates", "calls", "ownership", "filings", "peers", "debt", "credit")


def company_research_router(connect):
    """connect: opens trades.db, which keeps past ownership figures and call transcripts."""
    ownership = Ownership(connect)
    router = APIRouter()

    for name in SCRIPTS:
        add_script(router, f"{name}.js", Path(__file__).parent, f"/company_research/{name}.js")

    router.add_api_route("/api/company/{symbol}/statements", statements.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/estimates", estimates.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/filings", filings.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/peers", peers.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/debt", debt.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/credit", credit.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/credit/scenario", credit.own_scenario, methods=["GET"])
    router.include_router(ownership.router)
    router.include_router(Calls(connect).router)
    return router
