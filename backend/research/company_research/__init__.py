"""Company research: financial statements, analyst estimates, earnings calls, owners, SEC filings, peers, debt health and credit risk of one company, in one section of the Research tab.

Each part has its own .py file for the data here, and a .js file for the page in the folder of the same name in frontend. shell.js holds the ticker box and the tabs they share.
"""
from fastapi import APIRouter

from backend.common.shared import add_script
from backend.trails import company as how, traced

from . import credit, debt, estimates, filings, peers, statements
from .calls import Calls
from .ownership import Ownership

SCRIPTS = ("shell", "statements", "estimates", "calls", "ownership", "filings", "peers", "debt", "credit")


def company_research_router(connect):
    """connect: opens trades.db, which keeps past ownership figures and call transcripts."""
    ownership = Ownership(connect)
    router = APIRouter()

    for name in SCRIPTS:
        add_script(router, f"research/company_research/{name}.js")

    router.add_api_route("/api/company/{symbol}/statements", traced(how.statements)(statements.report), methods=["GET"])
    router.add_api_route("/api/company/{symbol}/estimates", traced(how.estimates)(estimates.report), methods=["GET"])
    router.add_api_route("/api/company/{symbol}/filings", filings.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/peers", traced(how.peers)(peers.report), methods=["GET"])
    router.add_api_route("/api/company/{symbol}/debt", traced(how.debt)(debt.report), methods=["GET"])
    router.add_api_route("/api/company/{symbol}/credit", traced(how.credit)(credit.report), methods=["GET"])
    router.add_api_route("/api/company/{symbol}/credit/scenario", credit.own_scenario, methods=["GET"])
    router.include_router(ownership.router)
    router.include_router(Calls(connect).router)
    return router
