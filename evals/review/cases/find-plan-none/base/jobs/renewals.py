import logging

from billing.plans import UnknownPlan, find_plan

log = logging.getLogger(__name__)


def renew_all(accounts, charge):
    """Charge every account that is due. An account on a retired plan is skipped and logged."""
    renewed = 0
    for account in accounts:
        try:
            plan = find_plan(account.plan_code)
        except UnknownPlan:
            log.warning("account %s is on a retired plan", account.id)
            continue
        charge(account.id, plan.price_cents)
        renewed += 1
    return renewed
