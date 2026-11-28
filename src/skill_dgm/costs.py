"""Track newly incurred model costs during an evolution run."""

from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


class BudgetExhausted(Exception):
    pass


@dataclass
class RunBudget:
    limit: float
    ledger: Path
    spent: float = 0.0


active_budget: ContextVar[RunBudget | None] = ContextVar("active_budget", default=None)


def check_budget() -> None:
    budget = active_budget.get()
    if budget is not None and budget.spent >= budget.limit:
        raise BudgetExhausted


def record_cost(source: str, cost: float) -> None:
    budget = active_budget.get()
    if budget is not None and cost > 0:
        budget.spent += cost
        with budget.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"source": source, "cost_usd": cost}) + "\n")
