from billing.plans import find_plan


def pricing_page(code, render):
    plan = find_plan(code)
    return render("pricing.html", code=plan.code, price=plan.price_cents / 100)
