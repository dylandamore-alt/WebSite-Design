"""
Builds the customer website that the dashboard previews at /preview/<id>.

Each site is a complete, interactive one-page website filled with the
business's own details from the database: name, tagline, about text,
services, opening hours (with a live "Open now" badge), star rating and
reviews, photo-style gallery, a map of the address, click-to-call and
email buttons, and a contact form whose messages land in the dashboard.

Anything the business hasn't filled in yet gets a sensible default based
on its type of business, so every demo looks finished.
"""

import json
import re
from datetime import date
from html import escape
from urllib.parse import quote

# ---------------------------------------------------------------------------
# Defaults per type of business
# ---------------------------------------------------------------------------

DEFAULTS = {
    "Bakery": {
        "icon": "🥐", "tagline": "Fresh bread and pastries, baked every morning.",
        "about": "We're a neighborhood bakery that starts baking before sunrise so you can have something warm with your coffee. Everything is made from scratch, in small batches, with simple ingredients.",
        "services": [("Custom cakes", "Birthdays, weddings and every celebration in between."),
                     ("Fresh bread daily", "Sourdough, baguettes and sandwich loaves out of the oven each morning."),
                     ("Catering trays", "Pastry and cookie platters for offices and parties.")],
        "hours": "Mon: 7:00-15:00\nTue: 7:00-15:00\nWed: 7:00-15:00\nThu: 7:00-15:00\nFri: 7:00-16:00\nSat: 8:00-14:00\nSun: Closed",
        "gallery": ["🥖", "🎂", "🥐", "🍪", "☕", "🧁"],
        "faq": [("Do you take custom orders?", "Yes. Call or send us a message at least 3 days ahead."),
                ("Do you have gluten-free options?", "We bake a few gluten-free treats every day. Ask what's fresh.")],
    },
    "Plumbing": {
        "icon": "🔧", "tagline": "Fast, honest plumbing for your home.",
        "about": "Local, licensed plumbers who show up on time, explain the problem in plain words and give you a fair price before any work starts.",
        "services": [("Leak repair", "Dripping taps, burst pipes and hidden leaks found and fixed."),
                     ("Water heaters", "Repairs and new installs, tank or tankless."),
                     ("Emergency call-outs", "Help when you need it most, day or night.")],
        "hours": "Mon: 7:00-18:00\nTue: 7:00-18:00\nWed: 7:00-18:00\nThu: 7:00-18:00\nFri: 7:00-18:00\nSat: 8:00-14:00\nSun: Closed",
        "gallery": ["🔧", "🚿", "🛁", "🚰", "🧰", "🏠"],
        "faq": [("Do you charge for estimates?", "No. We give free estimates before any work begins."),
                ("Are you licensed and insured?", "Yes, fully licensed and insured.")],
    },
    "Landscaping": {
        "icon": "🌿", "tagline": "Beautiful yards without the hassle.",
        "about": "From weekly mowing to complete garden makeovers, we keep your yard looking its best so you can enjoy it.",
        "services": [("Lawn care", "Mowing, edging and fertilizing on a schedule that suits you."),
                     ("Garden design", "Plants, paths and beds designed for your space."),
                     ("Seasonal cleanup", "Leaves, branches and debris cleared in spring and fall.")],
        "hours": "Mon: 7:00-17:00\nTue: 7:00-17:00\nWed: 7:00-17:00\nThu: 7:00-17:00\nFri: 7:00-17:00\nSat: 8:00-12:00\nSun: Closed",
        "gallery": ["🌳", "🌷", "🌿", "🪴", "🍂", "🏡"],
        "faq": [("Do you offer weekly service?", "Yes, weekly or every two weeks."),
                ("Do I need to be home?", "No, as long as we can reach the yard.")],
    },
    "Hair Salon": {
        "icon": "💇", "tagline": "Look good, feel great.",
        "about": "A relaxed, friendly salon where experienced stylists take the time to listen and give you a look you'll love.",
        "services": [("Cuts & styling", "For every hair type and length."),
                     ("Color", "Highlights, balayage and full color."),
                     ("Treatments", "Deep conditioning and keratin treatments.")],
        "hours": "Mon: Closed\nTue: 9:00-19:00\nWed: 9:00-19:00\nThu: 9:00-20:00\nFri: 9:00-19:00\nSat: 9:00-17:00\nSun: Closed",
        "gallery": ["💇", "💅", "✂️", "🪞", "💄", "🌸"],
        "faq": [("Do you take walk-ins?", "Yes, when a chair is free. Booking ahead is best."),
                ("How long does color take?", "Usually 1.5 to 3 hours depending on the service.")],
    },
    "Auto Repair": {
        "icon": "🚗", "tagline": "Reliable repairs at fair prices.",
        "about": "Honest mechanics who fix what's needed, show you the old parts and never surprise you with the bill.",
        "services": [("Oil changes", "Quick service, usually while you wait."),
                     ("Brakes", "Pads, rotors and full brake inspections."),
                     ("Diagnostics", "Check-engine lights and strange noises tracked down.")],
        "hours": "Mon: 8:00-18:00\nTue: 8:00-18:00\nWed: 8:00-18:00\nThu: 8:00-18:00\nFri: 8:00-18:00\nSat: 9:00-13:00\nSun: Closed",
        "gallery": ["🚗", "🔩", "🛞", "🧰", "🚙", "⚙️"],
        "faq": [("Do I need an appointment?", "Appointments are best, but we'll fit you in when we can."),
                ("Do you offer a warranty?", "Yes, 12 months on parts and labor.")],
    },
    "Cleaning": {
        "icon": "🧽", "tagline": "A spotless home, every time.",
        "about": "Trusted, careful cleaners who treat your home like their own. We bring our own supplies and leave everything sparkling.",
        "services": [("Home cleaning", "Weekly, every two weeks or one-time."),
                     ("Move-out cleaning", "Get your deposit back with a deep clean."),
                     ("Office cleaning", "After-hours cleaning for small businesses.")],
        "hours": "Mon: 8:00-18:00\nTue: 8:00-18:00\nWed: 8:00-18:00\nThu: 8:00-18:00\nFri: 8:00-18:00\nSat: 9:00-15:00\nSun: Closed",
        "gallery": ["🧽", "🧹", "🪣", "✨", "🛋️", "🏠"],
        "faq": [("Do you bring supplies?", "Yes, everything we need, including eco-friendly options."),
                ("Are your cleaners insured?", "Yes, every cleaner is insured and background-checked.")],
    },
    "Restaurant": {
        "icon": "🍽️", "tagline": "Home-style cooking, made with love.",
        "about": "A friendly local spot serving hearty breakfasts, fresh lunches and comfort food made from family recipes.",
        "services": [("Breakfast", "Pancakes, omelets and fresh coffee all morning."),
                     ("Lunch specials", "A new special every weekday."),
                     ("Takeout", "Call ahead and we'll have it ready.")],
        "hours": "Mon: 7:00-15:00\nTue: 7:00-15:00\nWed: 7:00-15:00\nThu: 7:00-15:00\nFri: 7:00-20:00\nSat: 7:00-20:00\nSun: 8:00-14:00",
        "gallery": ["🍳", "🥞", "🍔", "🥗", "☕", "🍰"],
        "faq": [("Do you take reservations?", "For groups of 6 or more. Just give us a call."),
                ("Do you have vegetarian options?", "Yes, there are several on the menu.")],
    },
    "Dog Grooming": {
        "icon": "🐶", "tagline": "Happy, clean pups.",
        "about": "Gentle, patient grooming for dogs of every size. We go at your dog's pace so every visit is a good one.",
        "services": [("Bath & brush", "Shampoo, blow-dry and a good brush-out."),
                     ("Full groom", "Bath, haircut, nails and ears."),
                     ("Nail trims", "Quick walk-in nail trims.")],
        "hours": "Mon: 8:00-17:00\nTue: 8:00-17:00\nWed: 8:00-17:00\nThu: 8:00-17:00\nFri: 8:00-17:00\nSat: 9:00-15:00\nSun: Closed",
        "gallery": ["🐶", "🛁", "🐩", "🦴", "🐕", "🎀"],
        "faq": [("How long does a groom take?", "Usually 2 to 3 hours. We'll call when your pup is ready."),
                ("Do you groom cats?", "Ask us. We groom calm cats by appointment.")],
    },
    "Electrician": {
        "icon": "⚡", "tagline": "Safe, licensed electrical work.",
        "about": "Licensed electricians for homes and small businesses. We do the job safely, to code and clean up after ourselves.",
        "services": [("Repairs", "Outlets, switches and breakers that stopped working."),
                     ("Panel upgrades", "More power for modern homes."),
                     ("Lighting installs", "Indoor, outdoor and recessed lighting.")],
        "hours": "Mon: 7:00-17:00\nTue: 7:00-17:00\nWed: 7:00-17:00\nThu: 7:00-17:00\nFri: 7:00-17:00\nSat: Closed\nSun: Closed",
        "gallery": ["⚡", "💡", "🔌", "🏠", "🧰", "🔦"],
        "faq": [("Are you licensed?", "Yes, licensed, bonded and insured."),
                ("Do you do emergency work?", "Yes. Call us any time for urgent electrical problems.")],
    },
    "Florist": {
        "icon": "💐", "tagline": "Flowers for every moment.",
        "about": "Fresh, seasonal flowers arranged by hand for birthdays, weddings, sympathy and just because.",
        "services": [("Weddings", "Bouquets, centerpieces and arches."),
                     ("Same-day delivery", "Order by noon for delivery today."),
                     ("Sympathy flowers", "Thoughtful arrangements delivered with care.")],
        "hours": "Mon: 9:00-18:00\nTue: 9:00-18:00\nWed: 9:00-18:00\nThu: 9:00-18:00\nFri: 9:00-18:00\nSat: 9:00-16:00\nSun: Closed",
        "gallery": ["💐", "🌹", "🌻", "🌷", "🌸", "🌼"],
        "faq": [("Do you deliver?", "Yes, same-day delivery for orders placed by noon."),
                ("Can I choose the flowers?", "Absolutely. Tell us your favorites and we'll build around them.")],
    },
    "Fitness": {
        "icon": "💪", "tagline": "Stronger together.",
        "about": "A welcoming gym for every fitness level, with friendly coaches and classes that keep you coming back.",
        "services": [("Group classes", "HIIT, yoga and strength classes all week."),
                     ("Personal training", "One-on-one coaching built around your goals."),
                     ("Open gym", "Weights and cardio whenever we're open.")],
        "hours": "Mon: 5:00-21:00\nTue: 5:00-21:00\nWed: 5:00-21:00\nThu: 5:00-21:00\nFri: 5:00-20:00\nSat: 7:00-16:00\nSun: 8:00-14:00",
        "gallery": ["💪", "🏋️", "🧘", "🚴", "🥇", "🏃"],
        "faq": [("Is there a free trial?", "Yes, your first class is free."),
                ("Do I need experience?", "Not at all. Every class can be adjusted to your level.")],
    },
    "Barber": {
        "icon": "💈", "tagline": "Classic cuts, modern style.",
        "about": "A proper barbershop: sharp cuts, hot towel shaves and good conversation.",
        "services": [("Haircuts", "Fades, tapers and classic cuts."),
                     ("Beard trims", "Shape-ups and beard care."),
                     ("Hot towel shaves", "The full traditional experience.")],
        "hours": "Mon: Closed\nTue: 9:00-19:00\nWed: 9:00-19:00\nThu: 9:00-19:00\nFri: 9:00-19:00\nSat: 8:00-16:00\nSun: Closed",
        "gallery": ["💈", "✂️", "🪒", "🧔", "🪞", "🎩"],
        "faq": [("Do you take walk-ins?", "Yes, every day we're open."),
                ("How long is a haircut?", "About 30 minutes.")],
    },
}
GENERIC = {
    "icon": "⭐", "tagline": "Proudly serving our neighbors.",
    "about": "A local, family-run business that cares about doing great work and treating every customer like a neighbor.",
    "services": [("Friendly service", "We take the time to get it right."), ("Fair prices", "Clear quotes with no surprises."),
                 ("Local experts", "We know this town and the people in it.")],
    "hours": "Mon: 9:00-17:00\nTue: 9:00-17:00\nWed: 9:00-17:00\nThu: 9:00-17:00\nFri: 9:00-17:00\nSat: Closed\nSun: Closed",
    "gallery": ["⭐", "🏠", "🤝", "👍", "📍", "💬"],
    "faq": [("How do I get in touch?", "Call us or use the form below and we'll get back to you the same day.")],
}
REVIEWERS = ["Jessica M.", "Robert T.", "Alicia P.", "Marcus L.", "Emily R.", "David K."]
REVIEW_LINES = ["Friendly, fast and fairly priced. Highly recommend!",
                "Best in town. I won't go anywhere else now.",
                "They went above and beyond. Thank you!"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def defaults_for(category):
    return DEFAULTS.get(category or "", GENERIC)


def parse_services(text, fallback):
    """Services are written one per line, optionally 'Name - description'."""
    if not (text or "").strip():
        return fallback
    out = []
    for line in text.splitlines():
        line = line.strip(" -•\t")
        if not line:
            continue
        name, _, desc = re.split(r"\s[-–:]\s", line, maxsplit=1) + ["", ""] if re.search(r"\s[-–:]\s", line) else [line, "", ""]
        out.append((name.strip(), desc.strip()))
    return out or fallback


def parse_hours(text, fallback):
    """Hours are one line per day, like 'Mon: 8:00-17:00' or 'Sun: Closed'."""
    rows = {}
    for line in (text or fallback).splitlines():
        m = re.match(r"\s*([A-Za-z]{3})[a-z]*\s*:?\s*(.*)$", line)
        if m and m.group(1).title() in DAYS:
            rows[m.group(1).title()] = m.group(2).strip() or "Closed"
    return [(d, rows.get(d, "Closed")) for d in DAYS]


def pretty_time(t):
    try:
        h, m = [int(x) for x in t.split(":")]
    except ValueError:
        return t
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}" if m else f"{h12} {suffix}"


def pretty_hours(value):
    m = re.fullmatch(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", value)
    return f"{pretty_time(m.group(1))} – {pretty_time(m.group(2))}" if m else value


def _content(site):
    try:
        c = json.loads(site.get("content") or "{}")
        return c if isinstance(c, dict) else {}
    except (TypeError, ValueError):
        return {}


def render_site(site, lead, site_id, offer=None):
    """offer = {"setup": 499, "monthly": 49, "url": <Stripe claim link or None>, "agency": "WebTheory"}
    adds the "Claim this website" bar to the demo."""
    lead = lead or {}
    c = _content(site)  # tailored content written by the Design Agent (if it has run)
    d = dict(defaults_for(lead.get("category")))
    if isinstance(c.get("faq"), list) and c["faq"]:
        d["faq"] = [(str(x.get("q", "")), str(x.get("a", ""))) for x in c["faq"] if isinstance(x, dict) and x.get("q")] or d["faq"]
    if c.get("icon"):
        d["icon"] = str(c["icon"])[:4]
    if isinstance(c.get("gallery"), list) and len(c["gallery"]) >= 3:
        d["gallery"] = [str(g)[:4] for g in c["gallery"][:6]]
    e = lambda v: escape(str(v or ""))
    name = e(site["name"])
    color = site["color"] if re.fullmatch(r"#[0-9a-fA-F]{6}", site.get("color") or "") else "#6366f1"
    tpl = site.get("template") or "classic"
    tagline = e(site.get("tagline") or c.get("tagline") or d["tagline"])
    headline = e(c.get("headline") or site["name"])
    about = e(c.get("about") or lead.get("description") or d["about"]).replace("\n", "<br>")
    if isinstance(c.get("services"), list) and c["services"]:
        services = [(str(x.get("name", "")), str(x.get("description") or "") + (f" · {x['price']}" if x.get("price") else ""))
                    for x in c["services"] if isinstance(x, dict) and x.get("name")][:8]
    else:
        services = parse_services(lead.get("services"), d["services"])
    offer_title = e(c.get("offer_title") or "What we do")
    cta = e(c.get("cta") or "Send a message")
    highlights = [x for x in (c.get("highlights") or []) if isinstance(x, dict) and x.get("title")][:3]
    reviews = [x for x in (c.get("reviews") or []) if isinstance(x, dict) and x.get("text")][:3]
    hours = parse_hours(lead.get("hours"), d["hours"])
    city = e(lead.get("city") or "your town")
    phone = lead.get("phone") or ""
    email = lead.get("email") or ""
    address = lead.get("address") or ""
    owner = e(lead.get("contact_name") or "")
    rating = lead.get("rating")
    cat = e(lead.get("category") or "")
    tel = re.sub(r"[^\d+]", "", phone)
    year = date.today().year
    initials = "".join(w[0] for w in re.findall(r"[A-Za-z]+", site["name"])[:2]).upper() or "★"

    hero_bg = {
        "classic": f"linear-gradient(135deg, {color} 0%, {color}d9 55%, {color}99 100%)",
        "bold": f"radial-gradient(circle at 15% 20%, {color} 0%, #111827 70%)",
        "minimal": "#ffffff",
    }.get(tpl, color)
    hero_ink = "#111827" if tpl == "minimal" else "#ffffff"

    svc_html = "".join(
        f"""<div class="card reveal"><div class="ico">{d['icon']}</div><h3>{e(n)}</h3><p>{e(t) or 'Quality work from a team that knows ' + city + '.'}</p>
        <a href="#contact" class="more" data-service="{e(n)}">Ask about this →</a></div>""" for n, t in services)
    hours_html = "".join(f"<tr data-day='{i}'><td>{dname}</td><td>{e(pretty_hours(v))}</td></tr>" for i, (dname, v) in enumerate(hours))
    gallery_html = "".join(
        f"<button class='tile reveal' style='--h:{(i * 47) % 360}deg' data-emoji='{g}' aria-label='Open photo {i + 1}'><span>{g}</span></button>"
        for i, g in enumerate(d["gallery"]))
    # Only real reviews (found by the Design Agent) are shown, never made-up ones.
    reviews_html = "".join(
        f"<div class='card review reveal'><div class='stars'>★★★★★</div><p>“{e(r['text'][:240])}”</p><b>{e(r.get('author') or 'A customer')}</b></div>"
        for r in reviews)
    if highlights:
        stats_html = "".join(f"<div class='stat'><b>{e(h.get('icon') or '✓')}</b><span><b style='display:inline;font-size:14px;color:var(--ink)'>{e(h['title'])}</b><br>{e(h.get('text'))}</span></div>" for h in highlights)
    else:
        stats_html = ((f"<div class='stat'><b>{e(rating)}★</b><span>Customer rating</span></div>" if rating else "")
                      + f"<div class='stat'><b>{len(services)}+</b><span>{offer_title}</span></div>"
                      + f"<div class='stat'><b>100%</b><span>Local to {city}</span></div>")
    rated = ("Rated " + e(rating) + " out of 5 by our neighbors.") if rating else "Kind words from our customers."
    reviews_section = ('<section id="reviews" class="alt"><div class="wrap">\n'
                       '  <h2 class="reveal">What customers say</h2><p class="lead reveal">' + rated + '</p>\n'
                       '  <div class="grid">' + reviews_html + '</div>\n</div></section>') if reviews_html else ""
    if offer:
        price = f"${offer['setup']:,.0f} setup + ${offer['monthly']:,.0f}/month"
        claim_btn = (f'<a class="claim-btn" href="{e(offer["url"])}" target="_blank" rel="noopener">Claim this website</a>' if offer.get("url")
                     else '<span class="claim-btn" style="cursor:default">Reply to our email to claim it</span>')
        demo_bar = (f'<div class="claim"><span>✨ A free demo made for <b>{name}</b> by {e(offer.get("agency") or "WebTheory")}. '
                    f'Make it yours: <b>{price}</b> (hosting, updates and support included).</span>{claim_btn}</div>')
    else:
        demo_bar = '<div class="demo-badge">Preview · not published yet</div>' 
    faq_html = "".join(f"<details class='reveal'><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in d["faq"])
    svc_options = "".join(f"<option>{e(n)}</option>" for n, _ in services)
    map_q = quote(f"{address}" if address else f"{lead.get('city', '')}")
    hours_json = json.dumps([v for _, v in hours])

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}{' · ' + cat + ' in ' + city if cat else ''}</title>
<meta name="description" content="{tagline}">
<style>
:root{{--c:{color};--ink:#111827;--muted:#4b5563;--bg:#fafafa}}
*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif;color:var(--ink);background:var(--bg);line-height:1.55}}
a{{color:inherit}}img{{max-width:100%}}
header{{position:fixed;top:0;left:0;right:0;z-index:20;display:flex;align-items:center;justify-content:space-between;padding:14px 6vw;color:{hero_ink};transition:background .3s,box-shadow .3s,color .3s}}
header.solid{{background:#fff;color:var(--ink);box-shadow:0 2px 20px #0000000f}}
.logo{{display:flex;align-items:center;gap:10px;font-weight:700;font-size:18px;text-decoration:none}}
.logo i{{width:36px;height:36px;border-radius:10px;background:var(--c);color:#fff;display:grid;place-items:center;font-style:normal;font-size:14px;box-shadow:0 4px 14px {color}55}}
nav.links{{display:flex;gap:24px;align-items:center}} nav.links a{{text-decoration:none;font-size:15px;opacity:.9}} nav.links a:hover{{opacity:1;text-decoration:underline}}
.call{{background:var(--c);color:#fff!important;padding:9px 16px;border-radius:999px;font-weight:600;opacity:1!important;text-decoration:none!important}}
.burger{{display:none;background:none;border:0;font-size:26px;color:inherit;cursor:pointer}}
.hero{{min-height:92vh;display:flex;flex-direction:column;justify-content:center;padding:130px 6vw 80px;background:{hero_bg};color:{hero_ink};position:relative;overflow:hidden}}
.hero::after{{content:"{d['icon']}";position:absolute;right:6vw;bottom:8vh;font-size:min(30vw,260px);opacity:.12;transform:rotate(-8deg)}}
.hero .kicker{{display:inline-flex;gap:8px;align-items:center;background:#ffffff26;border:1px solid #ffffff40;padding:6px 12px;border-radius:999px;font-size:14px;width:max-content;margin-bottom:18px}}
{'.hero .kicker{background:'+color+'14;border-color:'+color+'40}' if tpl=='minimal' else ''}
.hero h1{{font-size:clamp(38px,7vw,72px);line-height:1.05;margin:0 0 16px;letter-spacing:-.025em;max-width:900px}}
.hero p{{font-size:clamp(18px,2.2vw,22px);opacity:.92;margin:0 0 30px;max-width:600px}}
.btns{{display:flex;gap:12px;flex-wrap:wrap}}
.btn{{display:inline-flex;align-items:center;gap:8px;padding:14px 24px;border-radius:999px;text-decoration:none;font-weight:600;border:0;cursor:pointer;font-size:16px;transition:transform .15s,box-shadow .2s}}
.btn:hover{{transform:translateY(-2px);box-shadow:0 10px 24px #0000002a}}
.btn.main{{background:{'#111827' if tpl!='minimal' else color};color:#fff}} .btn.ghost{{background:#ffffff26;color:inherit;border:1px solid currentColor}}
.open{{display:inline-flex;align-items:center;gap:6px;font-weight:600}} .open i{{width:9px;height:9px;border-radius:50%;background:#22c55e;box-shadow:0 0 0 4px #22c55e33}} .open.closed i{{background:#ef4444;box-shadow:0 0 0 4px #ef444433}}
section{{padding:84px 6vw}} .wrap{{max-width:1120px;margin:0 auto}}
h2{{font-size:clamp(28px,4vw,40px);margin:0 0 10px;letter-spacing:-.02em}} .lead{{color:var(--muted);font-size:18px;margin:0 0 36px;max-width:640px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:20px}}
.card{{background:#fff;border-radius:18px;padding:26px;box-shadow:0 1px 3px #0000000d,0 10px 30px #00000008;transition:transform .2s,box-shadow .2s}}
.card:hover{{transform:translateY(-4px);box-shadow:0 1px 3px #0000000d,0 18px 40px #00000012}}
.card h3{{margin:14px 0 6px;font-size:20px}} .card p{{margin:0 0 12px;color:var(--muted)}}
.ico{{width:52px;height:52px;border-radius:14px;background:{color}1a;display:grid;place-items:center;font-size:26px}}
.more{{color:var(--c);font-weight:600;text-decoration:none}}
.about{{display:grid;grid-template-columns:1.2fr 1fr;gap:48px;align-items:center}}
.stats{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:26px}} .stat{{background:#fff;border-radius:14px;padding:16px;text-align:center;box-shadow:0 1px 3px #0000000d}} .stat b{{display:block;font-size:28px;color:var(--c)}} .stat span{{font-size:13px;color:var(--muted)}}
.badge-art{{aspect-ratio:1;border-radius:28px;background:linear-gradient(135deg,{color},{color}88);display:grid;place-items:center;font-size:120px;box-shadow:0 30px 60px {color}40;position:relative}}
.badge-art small{{position:absolute;bottom:18px;left:18px;right:18px;background:#fff;border-radius:14px;padding:12px 14px;font-size:14px;color:var(--ink);box-shadow:0 8px 20px #0000001a}}
.alt{{background:#fff}}
.gallery{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}
.tile{{aspect-ratio:4/3;border:0;border-radius:16px;cursor:zoom-in;background:linear-gradient(135deg,hsl(var(--h) 70% 92%),{color}55);display:grid;place-items:center;font-size:56px;transition:transform .25s}}
.tile:hover{{transform:scale(1.03)}}
.lightbox{{position:fixed;inset:0;background:#000000cc;display:none;place-items:center;z-index:50;font-size:min(40vw,280px);cursor:zoom-out}} .lightbox.on{{display:grid}}
.stars{{color:#f59e0b;font-size:20px;letter-spacing:2px}} .review p{{font-size:17px;color:var(--ink)}}
.hours{{width:100%;border-collapse:collapse;background:#fff;border-radius:16px;overflow:hidden;box-shadow:0 1px 3px #0000000d}}
.hours td{{padding:12px 18px;border-bottom:1px solid #f1f1f1}} .hours tr.today td{{background:{color}14;font-weight:700}}
.visit{{display:grid;grid-template-columns:1fr 1.3fr;gap:28px}}
.map{{border:0;width:100%;height:100%;min-height:320px;border-radius:16px;background:#e5e7eb}}
details{{background:#fff;border-radius:14px;padding:16px 20px;margin-bottom:10px;box-shadow:0 1px 3px #0000000d}} summary{{cursor:pointer;font-weight:600;font-size:17px}} details p{{color:var(--muted);margin:10px 0 0}}
.contact{{display:grid;grid-template-columns:1fr 1.2fr;gap:36px}}
.contact-list a{{display:flex;gap:12px;align-items:center;padding:16px;background:#fff;border-radius:14px;margin-bottom:10px;text-decoration:none;box-shadow:0 1px 3px #0000000d;font-weight:600}}
.contact-list a span{{width:40px;height:40px;border-radius:12px;background:{color}1a;display:grid;place-items:center}}
form{{background:#fff;border-radius:18px;padding:26px;box-shadow:0 1px 3px #0000000d,0 10px 30px #00000008;display:grid;gap:12px}}
form .two{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
input,select,textarea{{width:100%;font:inherit;padding:12px 14px;border:1px solid #e5e7eb;border-radius:12px;outline:none;background:#fff}}
input:focus,select:focus,textarea:focus{{border-color:var(--c);box-shadow:0 0 0 3px {color}26}}
.sent{{display:none;background:#dcfce7;color:#166534;padding:14px;border-radius:12px;font-weight:600}}
footer{{padding:36px 6vw;background:#111827;color:#d1d5db;font-size:14px}} footer .wrap{{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}}
.fab{{position:fixed;right:18px;bottom:18px;z-index:30;display:none;background:var(--c);color:#fff;width:58px;height:58px;border-radius:50%;place-items:center;font-size:24px;text-decoration:none;box-shadow:0 10px 24px {color}66}}
.demo-badge{{position:fixed;left:14px;bottom:14px;z-index:30;background:#111827;color:#fff;font-size:12px;padding:7px 12px;border-radius:999px;opacity:.85}}
.claim{{position:fixed;left:12px;right:12px;bottom:12px;z-index:40;display:flex;gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap;background:#111827f2;color:#fff;padding:12px 16px;border-radius:16px;box-shadow:0 12px 30px #0000004d;font-size:14px}}
.claim-btn{{background:var(--c);color:#fff;text-decoration:none;font-weight:700;padding:10px 18px;border-radius:999px;white-space:nowrap}}
body:has(.claim) footer{{padding-bottom:110px}} body:has(.claim) .fab{{bottom:96px}}
.js .reveal{{opacity:0;transform:translateY(18px);transition:opacity .5s ease,transform .5s ease}} .reveal.in{{opacity:1;transform:none}}
@media (max-width:820px){{
  nav.links{{position:fixed;top:64px;left:12px;right:12px;flex-direction:column;align-items:stretch;gap:0;background:#fff;color:var(--ink);border-radius:16px;box-shadow:0 20px 40px #0000002a;padding:8px;display:none}}
  nav.links.open{{display:flex}} nav.links a{{padding:12px 14px}} .burger{{display:block}}
  .about,.visit,.contact,form .two{{grid-template-columns:1fr}} .gallery{{grid-template-columns:repeat(2,1fr)}} .fab{{display:grid}}
}}
@media (prefers-reduced-motion:reduce){{*{{transition:none!important;scroll-behavior:auto!important}} .reveal{{opacity:1;transform:none}}}}
</style></head><body>

<header id="top">
  <a class="logo" href="#home"><i>{initials}</i>{name}</a>
  <nav class="links" id="links">
    <a href="#about">About</a><a href="#services">Services</a><a href="#gallery">Gallery</a>
    {'<a href="#reviews">Reviews</a>' if reviews_html else ''}<a href="#visit">Hours &amp; location</a><a href="#contact">Contact</a>
    {f'<a class="call" href="tel:{e(tel)}">📞 {e(phone)}</a>' if phone else ''}
  </nav>
  <button class="burger" id="burger" aria-label="Menu">☰</button>
</header>

<section class="hero" id="home">
  <div class="wrap" style="margin:0">
    <div class="kicker">{d['icon']} {cat or 'Local business'} in {city} · <span class="open" id="openNow"><i></i><span>Open now</span></span></div>
    <h1>{headline}</h1>
    <p>{tagline}</p>
    <div class="btns">
      {f'<a class="btn main" href="tel:{e(tel)}">📞 Call {e(phone)}</a>' if phone else ''}
      <a class="btn ghost" href="#contact">{cta}</a>
    </div>
  </div>
</section>

<section id="about"><div class="wrap about">
  <div class="reveal">
    <h2>About us</h2>
    <p class="lead" style="margin-bottom:0">{about}</p>
    {f'<p style="color:var(--muted)">Run by <b style="color:var(--ink)">{owner}</b> and a team who love what they do.</p>' if owner else ''}
    <div class="stats">{stats_html}</div>
  </div>
  <div class="badge-art reveal">{d['icon']}<small>{'⭐ Rated ' + e(rating) + ' by customers in ' + city if rating else '📍 Proudly serving ' + city}</small></div>
</div></section>

<section id="services" class="alt"><div class="wrap">
  <h2 class="reveal">{offer_title}</h2><p class="lead reveal">{'Everything you need, done right the first time.' if offer_title == 'What we do' else 'A look at what we offer.'}</p>
  <div class="grid">{svc_html}</div>
</div></section>

<section id="gallery"><div class="wrap">
  <h2 class="reveal">Gallery</h2><p class="lead reveal">A look at our work. Tap a photo to see it bigger.</p>
  <div class="gallery">{gallery_html}</div>
</div></section>

{reviews_section}

<section id="visit"><div class="wrap">
  <h2 class="reveal">Hours &amp; location</h2><p class="lead reveal">{e(address) or 'Serving ' + city + ' and nearby'}</p>
  <div class="visit">
    <div class="reveal"><table class="hours">{hours_html}</table>
      {f'<p style="margin-top:16px"><a class="btn main" target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query={map_q}">🗺️ Get directions</a></p>' if map_q else ''}
    </div>
    <iframe class="map reveal" loading="lazy" title="Map" src="https://maps.google.com/maps?q={map_q}&z=14&output=embed"></iframe>
  </div>
</div></section>

<section class="alt"><div class="wrap">
  <h2 class="reveal">Questions</h2><p class="lead reveal">Quick answers to what people ask us most.</p>
  {faq_html}
</div></section>

<section id="contact"><div class="wrap contact">
  <div class="reveal">
    <h2>Get in touch</h2><p class="lead">Call, email or send a message. We usually reply the same day.</p>
    <div class="contact-list">
      {f'<a href="tel:{e(tel)}"><span>📞</span>{e(phone)}</a>' if phone else ''}
      {f'<a href="mailto:{e(email)}"><span>✉️</span>{e(email)}</a>' if email else ''}
      {f'<a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query={map_q}"><span>📍</span>{e(address)}</a>' if address else ''}
    </div>
  </div>
  <form id="form" class="reveal">
    <div class="two"><input name="name" placeholder="Your name" required><input name="phone" placeholder="Phone"></div>
    <input name="email" type="email" placeholder="Email">
    <select name="service"><option value="">What can we help with?</option>{svc_options}<option>Something else</option></select>
    <textarea name="message" rows="4" placeholder="Your message" required></textarea>
    <button class="btn main" type="submit" style="justify-content:center">Send message</button>
    <div class="sent" id="sent">Thanks! Your message was sent. We'll be in touch soon.</div>
  </form>
</div></section>

<footer><div class="wrap"><span>&copy; {year} {name} · {city}</span><span><a href="#home">Back to top ↑</a></span></div></footer>
{f'<a class="fab" href="tel:{e(tel)}" aria-label="Call">📞</a>' if phone else ''}
{demo_bar}
<div class="lightbox" id="lightbox"></div>

<script>
(function(){{
  document.documentElement.classList.add('js');
  // header turns solid when you scroll
  var h=document.getElementById('top');
  function onScroll(){{h.classList.toggle('solid',window.scrollY>40)}} onScroll(); window.addEventListener('scroll',onScroll);
  // mobile menu
  var links=document.getElementById('links');
  document.getElementById('burger').onclick=function(){{links.classList.toggle('open')}};
  links.querySelectorAll('a').forEach(function(a){{a.addEventListener('click',function(){{links.classList.remove('open')}})}});
  // open now + highlight today
  var hours={hours_json}; var now=new Date(); var idx=(now.getDay()+6)%7;
  var row=document.querySelector('tr[data-day="'+idx+'"]'); if(row) row.classList.add('today');
  var m=/(\\d{{1,2}}):(\\d{{2}})\\s*-\\s*(\\d{{1,2}}):(\\d{{2}})/.exec(hours[idx]||''); var open=false;
  if(m){{var mins=now.getHours()*60+now.getMinutes(); open=mins>=(+m[1]*60+ +m[2]) && mins<(+m[3]*60+ +m[4]);}}
  var o=document.getElementById('openNow'); o.classList.toggle('closed',!open); o.lastElementChild.textContent=open?'Open now':'Closed now';
  // reveal on scroll
  var io=new IntersectionObserver(function(es){{es.forEach(function(e){{if(e.isIntersecting){{e.target.classList.add('in');io.unobserve(e.target)}}}})}},{{threshold:.12}});
  document.querySelectorAll('.reveal').forEach(function(el){{io.observe(el)}});
  // gallery lightbox
  var lb=document.getElementById('lightbox');
  document.querySelectorAll('.tile').forEach(function(t){{t.onclick=function(){{lb.textContent=t.dataset.emoji;lb.classList.add('on')}}}});
  lb.onclick=function(){{lb.classList.remove('on')}};
  // "Ask about this" fills in the form
  document.querySelectorAll('[data-service]').forEach(function(a){{a.addEventListener('click',function(){{document.querySelector('select[name=service]').value=a.dataset.service}})}});
  // contact form: the message goes to your dashboard
  var f=document.getElementById('form');
  f.addEventListener('submit',function(ev){{
    ev.preventDefault(); var data=Object.fromEntries(new FormData(f)); data.website_id={site_id};
    fetch('/api/inquiries',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}})
      .then(function(r){{if(!r.ok) throw 0; f.reset(); document.getElementById('sent').style.display='block';}})
      .catch(function(){{alert('Sorry, the message could not be sent. Please call us instead.')}});
  }});
}})();
</script>
</body></html>"""


def demo_extras(name, site_id, offer=None):
    """Added to a website the Design Agent built: the "Claim this website" bar and a working contact form."""
    e = lambda v: escape(str(v or ""))
    bar = ""
    if offer:
        price = f"${offer['setup']:,.0f} setup + ${offer['monthly']:,.0f}/month"
        btn = (f'<a class="wt-btn" href="{e(offer["url"])}" target="_blank" rel="noopener">Claim this website</a>' if offer.get("url")
               else '<span class="wt-btn">Reply to our email to claim it</span>')
        bar = (f'<div class="wt-claim" role="region" aria-label="About this demo"><span>A free demo made for <b>{e(name)}</b> by '
               f'{e(offer.get("agency") or "WebTheory")}. Make it yours: <b>{price}</b>, hosting, updates and support included.</span>{btn}</div>')
    return f"""
<style>
.wt-claim{{position:fixed;left:12px;right:12px;bottom:12px;z-index:2147483000;display:flex;gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap;
  background:#111418;color:#f4f4f2;padding:12px 16px;border-radius:14px;box-shadow:0 10px 28px rgba(0,0,0,.28);font:14px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif}}
.wt-claim b{{color:#fff}}
.wt-btn{{background:#f4f4f2;color:#111418;text-decoration:none;font-weight:700;padding:10px 18px;border-radius:999px;white-space:nowrap}}
.wt-sent{{margin-top:10px;font-weight:600}}
body{{padding-bottom:96px}}
</style>
{bar}
<script>
(function(){{
  document.querySelectorAll('form[data-contact]').forEach(function(f){{
    f.addEventListener('submit', function(ev){{
      ev.preventDefault();
      var data = Object.fromEntries(new FormData(f)); data.website_id = {int(site_id)};
      fetch('/api/inquiries', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body: JSON.stringify(data)}})
        .then(function(r){{ if(!r.ok) throw 0; f.reset(); var n=document.createElement('p'); n.className='wt-sent'; n.setAttribute('role','status');
          n.textContent='Thanks! Your message was sent. We will be in touch soon.'; f.appendChild(n); }})
        .catch(function(){{ alert('Sorry, the message could not be sent. Please call instead.'); }});
    }});
  }});
}})();
</script>
"""
