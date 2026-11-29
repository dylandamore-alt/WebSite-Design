"""
Stripe connection for taking client payments.

How it works, in plain words:
  * You paste your Stripe "secret key" into Settings in the dashboard. It is
    saved only in data/agency.db on your Mac (never on GitHub).
  * "Request payment" creates a Stripe payment link: a secure Stripe checkout
    page you can send to a client. It can be a one-time payment (like a
    setup fee) or a monthly plan (a subscription that charges every month).
  * "Sync payments" asks Stripe what has been paid and adds each new payment
    to Finances automatically, linked to the right customer.

Keys that start with sk_test_ use Stripe's test mode: no real money moves,
and you can pay with the test card 4242 4242 4242 4242.

Only Python's built-in libraries are used.
"""

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("STRIPE_API_BASE", "https://api.stripe.com")


class StripeError(Exception):
    pass


def mode_of(key):
    if not key:
        return None
    if key.startswith(("sk_test_", "rk_test_")):
        return "test"
    if key.startswith(("sk_live_", "rk_live_")):
        return "live"
    return None


def _flatten(params, prefix=""):
    """Stripe wants nested data as form fields like line_items[0][price]."""
    out = []
    if isinstance(params, dict):
        for k, v in params.items():
            out += _flatten(v, f"{prefix}[{k}]" if prefix else k)
    elif isinstance(params, (list, tuple)):
        for i, v in enumerate(params):
            out += _flatten(v, f"{prefix}[{i}]")
    elif params is not None:
        out.append((prefix, "true" if params is True else "false" if params is False else str(params)))
    return out


def call(key, method, path, params=None):
    if not mode_of(key):
        raise StripeError("Add your Stripe secret key in Settings first (it starts with sk_test_ or sk_live_).")
    url = API + path
    data = None
    if params and method == "GET":
        url += "?" + urllib.parse.urlencode(_flatten(params))
    elif params:
        data = urllib.parse.urlencode(_flatten(params)).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{key}:".encode()).decode())
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {}).get("message")
        except Exception:
            msg = None
        if e.code == 401:
            msg = "Stripe didn't accept that key. Copy the secret key again from the Stripe dashboard."
        raise StripeError(msg or f"Stripe returned an error ({e.code}).")
    except urllib.error.URLError:
        raise StripeError("Couldn't reach Stripe. Check that your Mac is online.")


def check_key(key):
    """Returns the Stripe account's display name if the key works."""
    acct = call(key, "GET", "/v1/account")
    name = (acct.get("settings", {}).get("dashboard", {}) or {}).get("display_name") or acct.get("email") or acct.get("id")
    return {"account": name, "mode": mode_of(key)}


def create_payment_link(key, *, amount, description, monthly, lead_id, customer_name):
    cents = int(round(float(amount) * 100))
    if cents < 50:
        raise StripeError("The amount must be at least $0.50.")
    product = call(key, "POST", "/v1/products", {
        "name": f"{description} · {customer_name}" if customer_name else description,
        "metadata": {"lead_id": lead_id or ""},
    })
    price_params = {"product": product["id"], "unit_amount": cents, "currency": "usd"}
    if monthly:
        price_params["recurring"] = {"interval": "month"}
    price = call(key, "POST", "/v1/prices", price_params)
    meta = {"lead_id": lead_id or "", "source": "agency-command-center"}
    link_params = {
        "line_items": [{"price": price["id"], "quantity": 1}],
        "metadata": meta,
        "after_completion": {"type": "hosted_confirmation",
                             "hosted_confirmation": {"custom_message": "Thank you! Your payment was received."}},
    }
    if monthly:
        link_params["subscription_data"] = {"metadata": meta}
    else:
        link_params["payment_intent_data"] = {"metadata": meta}
    link = call(key, "POST", "/v1/payment_links", link_params)
    return {"stripe_id": link["id"], "url": link["url"]}


def create_claim_link(key, *, setup, monthly, lead_id, customer_name):
    """One checkout for a customer who wants their website: the setup fee now, then the monthly plan."""
    meta = {"lead_id": lead_id or "", "source": "agency-command-center", "kind": "claim"}
    name = f"Website for {customer_name}" if customer_name else "Website"
    items = []
    if monthly and float(monthly) >= 0.5:
        prod = call(key, "POST", "/v1/products", {"name": f"{name}: monthly plan (hosting, updates, support)", "metadata": meta})
        price = call(key, "POST", "/v1/prices", {"product": prod["id"], "unit_amount": int(round(float(monthly) * 100)),
                                                 "currency": "usd", "recurring": {"interval": "month"}})
        items.append({"price": price["id"], "quantity": 1})
    if setup and float(setup) >= 0.5:
        prod = call(key, "POST", "/v1/products", {"name": f"{name}: one-time setup", "metadata": meta})
        price = call(key, "POST", "/v1/prices", {"product": prod["id"], "unit_amount": int(round(float(setup) * 100)), "currency": "usd"})
        items.append({"price": price["id"], "quantity": 1})
    if not items:
        raise StripeError("Set a setup fee or a monthly price first.")
    params = {"line_items": items, "metadata": meta,
              "after_completion": {"type": "hosted_confirmation",
                                   "hosted_confirmation": {"custom_message": "Thank you! Your new website is on its way. We'll be in touch within one business day."}}}
    if monthly and float(monthly) >= 0.5:
        params["subscription_data"] = {"metadata": meta}
    else:
        params["payment_intent_data"] = {"metadata": meta}
    link = call(key, "POST", "/v1/payment_links", params)
    return {"stripe_id": link["id"], "url": link["url"]}


def _iso(ts):
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone().date().isoformat()


def fetch_paid(key, link_ids):
    """
    Everything paid through our payment links, as a list of
    {object_id, link_id, subscription, amount, date, kind, email}.
    One-time payments come from completed checkout sessions; monthly plans
    come from paid invoices (the first month and every renewal).
    """
    out, sub_to_link = [], {}
    sessions = call(key, "GET", "/v1/checkout/sessions", {"limit": 100, "status": "complete"}).get("data", [])
    for s in sessions:
        link = s.get("payment_link")
        if link not in link_ids:
            continue
        if s.get("mode") == "subscription" and s.get("subscription"):
            sub_to_link[s["subscription"]] = link
            continue
        if s.get("payment_status") == "paid":
            out.append({"object_id": s["id"], "link_id": link, "subscription": None,
                        "amount": (s.get("amount_total") or 0) / 100, "date": _iso(s.get("created", 0)),
                        "kind": "one_time", "email": (s.get("customer_details") or {}).get("email")})
    if sub_to_link:
        invoices = call(key, "GET", "/v1/invoices", {"limit": 100, "status": "paid"}).get("data", [])
        for inv in invoices:
            sub = inv.get("subscription")
            if sub in sub_to_link and (inv.get("amount_paid") or 0) > 0:
                out.append({"object_id": inv["id"], "link_id": sub_to_link[sub], "subscription": sub,
                            "amount": inv["amount_paid"] / 100,
                            "date": _iso((inv.get("status_transitions") or {}).get("paid_at") or inv.get("created", 0)),
                            "kind": "monthly", "email": inv.get("customer_email")})
    return out
