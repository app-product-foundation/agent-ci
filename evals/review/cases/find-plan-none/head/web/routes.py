from web.pricing import pricing_page


def register(app):
    app.get("/pricing/<code>", lambda request, code: pricing_page(code, app.render, app.redirect))
