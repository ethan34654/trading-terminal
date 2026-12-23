"""Company research: financial statements, analyst estimates, owners and SEC filings of one company, in one section of the Research tab.

Each part has its own .py file for the data and .js file for the page. shell.js holds the ticker box and the tabs they share.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from . import estimates, filings, statements
from .ownership import Ownership

SCRIPTS = ("shell", "statements", "estimates", "ownership", "filings")


def company_research_router(connect):
    """connect: opens trades.db, which keeps past ownership figures."""
    ownership = Ownership(connect)
    router = APIRouter()

    @router.get("/company_research/{name}.js")
    def script(name: str):
        if name not in SCRIPTS:
            raise HTTPException(404, "No such script")
        return FileResponse(Path(__file__).parent / f"{name}.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    router.add_api_route("/api/company/{symbol}/statements", statements.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/estimates", estimates.report, methods=["GET"])
    router.add_api_route("/api/company/{symbol}/filings", filings.report, methods=["GET"])
    router.add_api_route("/api/insider-form/{cik}/{accession}/{document}", filings.insider_form, methods=["GET"])
    router.include_router(ownership.router)
    return router
