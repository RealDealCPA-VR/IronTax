"""IronTax: local-first tax intelligence engine.

Python SDK:

    import irontax
    result = irontax.calculate(2024, {"filing_status": "single", "wages": 50000}, ["total_tax"])
    work = irontax.resolve({"tax_year": 2024, "facts": {...}, "question": "..."})
    print(work.to_markdown())
"""
from __future__ import annotations

__version__ = "0.1.0"

from typing import Any


def load_knowledge(root: str | None = None):
    from .knowledge import load_knowledge as _load
    return _load(root)


def calculate(tax_year: int, facts: dict[str, Any], targets: list[str], kb=None):
    """Deterministic calculation with a full trace. Returns an ``engine.Result``."""
    from .engine import evaluate
    kb = kb or load_knowledge()
    return evaluate(kb.registry, tax_year, facts, targets)


def resolve(case: dict, kb=None, assistant=None):
    """Run the ten-stage pipeline. Returns a ``pipeline.WorkProduct``."""
    from .pipeline import resolve as _resolve
    return _resolve(case, kb or load_knowledge(), assistant)


def plan(case: dict, kb=None, **kwargs):
    """Search permissible planning alternatives for an objective. Returns a ``planner.PlanResult``."""
    from .planner import plan as _plan
    return _plan(case, kb or load_knowledge(), **kwargs)


__all__ = ["__version__", "load_knowledge", "calculate", "resolve", "plan"]
