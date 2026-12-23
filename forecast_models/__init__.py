"""The forecasting lab's models. Every file in this folder is picked up by itself, so adding a model means adding a file.

A file lists what it offers: MODELS for forecasts that the lab compares and tests, REPORTS for everything else, such as
market regimes, pairs or rankings. base.py explains both. A file that can't be loaded is left out, and the rest still work.
"""
import logging
from importlib import import_module
from pkgutil import iter_modules


def discover():
    """All models and reports by their key, in the order of the file names."""
    models, reports = {}, {}
    for file in sorted(iter_modules(__path__), key=lambda f: f.name):
        if file.name == "base":
            continue
        try:
            module = import_module(f"{__name__}.{file.name}")
        except Exception:
            logging.getLogger("uvicorn.error").exception("forecast_models/%s.py was left out", file.name)
            continue
        for found, offered in ((models, getattr(module, "MODELS", [])), (reports, getattr(module, "REPORTS", []))):
            for item in offered:
                if item.key in found:
                    raise ValueError(f"Two forecast models are called {item.key}")
                found[item.key] = item
    return models, reports
