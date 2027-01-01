from dataclasses import dataclass


class UnknownPlan(Exception):
    pass


@dataclass(frozen=True)
class Plan:
    code: str
    price_cents: int


PLANS = {plan.code: plan for plan in (Plan("starter", 900), Plan("team", 4900))}


def find_plan(code):
    """The plan with this code, or None."""
    return PLANS.get(code)
