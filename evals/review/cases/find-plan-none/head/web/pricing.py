from billing.plans import find_plan


def pricing_page(code, render, redirect):
    plan = find_plan(code)
    if plan is None:
        return redirect("/pricing")
    return render("pricing.html", code=plan.code, price=plan.price_cents / 100)
