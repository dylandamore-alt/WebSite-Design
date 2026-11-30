#!/usr/bin/env python3
"""
WebTheory Command Center
=====================

A small local web app for running an AI web-design agency.

How to start it (on a Mac, in Terminal, inside this folder):

    python3 app.py

Then open http://localhost:8420 in your browser (it opens automatically).

Everything runs on your own computer:
  * The database is a single file: data/agency.db (SQLite).
  * Nothing is sent to any paid service.
  * Delete data/agency.db (or run `python3 app.py --reset`) to start over
    with fresh demo data.

This file uses only Python's built-in libraries, so there is nothing to install.
"""

import json
import queue
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import webbrowser
from datetime import date, datetime, timedelta
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import agent_ai
import geo
import lead_finder
import site_check
import site_builder
import stripe_client

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "agency.db"
HOST = "127.0.0.1"   # only reachable from this computer
PORT = 8420

STAGES = ["discovered", "qualified", "demo", "contacted", "converted"]
STAGE_LABELS = {
    "discovered": "Discovered",
    "qualified": "Qualified",
    "demo": "Demo created",
    "contacted": "Contacted",
    "converted": "Converted",
}

AGENTS = [
    # key, name, role, color
    ("master", "Master Agent", "Delegates tasks and coordinates all agents", "#6366f1"),
    ("lead_finder", "Lead Finder", "Finds businesses without websites", "#0ea5e9"),
    ("research", "Research Agent", "Verifies businesses and contact details", "#14b8a6"),
    ("design", "Design Agent", "Creates branding and website layouts", "#ec4899"),
    ("development", "Development Agent", "Builds functional websites", "#8b5cf6"),
    ("qa", "Quality Control", "Tests websites and fixes issues", "#f59e0b"),
    ("sales", "Sales Agent", "Prepares pitches and outreach", "#f97316"),
    ("account", "Account Manager", "Manages customers and follow-ups", "#22c55e"),
    ("finance", "Finance Agent", "Tracks revenue, expenses and profitability", "#3b82f6"),
]

# Which agent usually hands work to which (used by the live simulation).
HANDOFFS = [
    ("master", "lead_finder", "Start a search for local businesses without websites"),
    ("lead_finder", "research", "Sent {n} new leads to verify"),
    ("research", "master", "Verified {n} leads, {m} qualified"),
    ("master", "design", "Create a brand and layout for {biz}"),
    ("design", "development", "Layout and colors ready for {biz}"),
    ("development", "qa", "Demo site for {biz} ready to test"),
    ("qa", "development", "Found {m} small issues on {biz}, sent back"),
    ("qa", "master", "{biz} demo passed all checks"),
    ("master", "sales", "Prepare a pitch for {biz}"),
    ("sales", "master", "Outreach draft for {biz} waiting for your approval"),
    ("master", "account", "Schedule a follow-up with {biz}"),
    ("account", "finance", "{biz} paid their monthly plan"),
    ("finance", "master", "Monthly profit report updated"),
    ("master", "research", "Double-check phone numbers for new leads"),
]


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business TEXT NOT NULL,
    category TEXT,
    city TEXT,
    contact_name TEXT,
    phone TEXT,
    email TEXT,
    address TEXT,
    stage TEXT NOT NULL DEFAULT 'discovered',
    has_website INTEGER NOT NULL DEFAULT 0,
    rating REAL,
    source TEXT,
    notes TEXT,
    monthly_fee REAL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS websites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    template TEXT NOT NULL DEFAULT 'classic',
    color TEXT NOT NULL DEFAULT '#6366f1',
    tagline TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    qa_score INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER REFERENCES leads(id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('income','expense')),
    category TEXT NOT NULL,
    description TEXT,
    amount REAL NOT NULL,
    date TEXT NOT NULL,
    lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS agents (
    key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    color TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'standby',
    task TEXT,
    progress INTEGER DEFAULT 0,
    tasks_done INTEGER DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_agent TEXT NOT NULL,
    to_agent TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_key TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'todo',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_key TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    radius REAL NOT NULL DEFAULT 25,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS payment_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    stripe_id TEXT NOT NULL,
    url TEXT NOT NULL,
    amount REAL NOT NULL,
    monthly INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    mode TEXT,
    status TEXT NOT NULL DEFAULT 'waiting',
    paid_total REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stripe_payments (
    object_id TEXT PRIMARY KEY,
    link_id TEXT,
    transaction_id INTEGER,
    created_at TEXT NOT NULL
);
"""

# Columns added after the first version. Older databases get them automatically.
NEW_COLUMNS = {
    "agents": [("instructions", "TEXT")],
    "websites": [("content", "TEXT"), ("design_status", "TEXT"), ("built_dir", "TEXT"), ("design_check", "TEXT")],
    "drafts": [("kind", "TEXT"), ("approved_at", "TEXT")],
    "leads": [("description", "TEXT"), ("services", "TEXT"), ("hours", "TEXT"), ("lat", "REAL"), ("lng", "REAL"), ("osm_id", "TEXT"), ("details", "TEXT"), ("research_status", "TEXT")],
}


def migrate(conn):
    for table, cols in NEW_COLUMNS.items():
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, kind in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    place_demo_leads(conn)
    for key, text in agent_ai.DEFAULT_INSTRUCTIONS.items():
        conn.execute("UPDATE agents SET instructions=? WHERE key=? AND (instructions IS NULL OR instructions='')", (text, key))
    conn.commit()

db_lock = threading.Lock()


def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("dist_mi", 4, geo.miles_between, deterministic=True)
    return conn


def now():
    return datetime.now().isoformat(timespec="seconds")


def rows(cur):
    return [dict(r) for r in cur.fetchall()]


# --------------------------------------------------------------------------
# Demo data
# --------------------------------------------------------------------------

NAME_A = ["Sunny", "Oak", "Maple", "Blue Door", "Golden", "Harbor", "Riverside", "Main Street",
          "Copper", "Bright", "Evergreen", "Lucky", "Summit", "Willow", "Red Barn", "Cedar",
          "Hometown", "Northside", "Silver", "Corner", "Prairie", "Lakeside", "Old Mill", "Pine"]
CATEGORIES = {
    "Bakery": ["Bakery", "Bake Shop", "Breads"],
    "Plumbing": ["Plumbing", "Pipe & Drain", "Plumbing Co."],
    "Landscaping": ["Landscaping", "Lawn Care", "Gardens"],
    "Hair Salon": ["Salon", "Hair Studio", "Cuts"],
    "Auto Repair": ["Auto Repair", "Garage", "Auto Care"],
    "Cleaning": ["Cleaning", "Maids", "Clean Co."],
    "Restaurant": ["Diner", "Kitchen", "Grill"],
    "Dog Grooming": ["Pet Spa", "Grooming", "Paws"],
    "Electrician": ["Electric", "Electrical", "Wiring"],
    "Florist": ["Flowers", "Florist", "Blooms"],
    "Fitness": ["Fitness", "Gym", "Yoga"],
    "Barber": ["Barbers", "Barber Shop", "Fades"],
}
CITIES = ["Maple Grove", "Riverside", "Cedar Falls", "Springfield", "Lakewood", "Fairview",
          "Georgetown", "Franklin", "Clinton", "Greenville"]
FIRST = ["Maria", "James", "Linda", "Carlos", "Aisha", "Tom", "Grace", "Omar", "Nina", "Peter",
         "Rosa", "Ken", "Diane", "Luis", "Hannah", "Sam", "Priya", "Victor", "Jenny", "Andre"]
LAST = ["Lopez", "Smith", "Nguyen", "Patel", "Brown", "Garcia", "Kim", "Miller", "Jones",
        "Davis", "Wilson", "Moore", "Clark", "Lewis", "Hall", "Young"]
STREETS = ["Main St", "Oak Ave", "Elm St", "2nd St", "Park Rd", "Mill Rd", "Lake Dr", "Church St"]
SOURCES = ["Public map listing", "Local directory", "Chamber of commerce list",
           "Community board", "Yelp-style review site"]

TAGLINES = {
    "Bakery": "Fresh bread and pastries, baked every morning.",
    "Plumbing": "Fast, honest plumbing for your home.",
    "Landscaping": "Beautiful yards without the hassle.",
    "Hair Salon": "Look good, feel great.",
    "Auto Repair": "Reliable repairs at fair prices.",
    "Cleaning": "A spotless home, every time.",
    "Restaurant": "Home-style cooking, made with love.",
    "Dog Grooming": "Happy, clean pups.",
    "Electrician": "Safe, licensed electrical work.",
    "Florist": "Flowers for every moment.",
    "Fitness": "Stronger together.",
    "Barber": "Classic cuts, modern style.",
}
SERVICES = {
    "Bakery": ["Custom cakes", "Daily fresh bread", "Catering trays"],
    "Plumbing": ["Leak repair", "Water heaters", "24/7 emergencies"],
    "Landscaping": ["Lawn mowing", "Garden design", "Seasonal cleanup"],
    "Hair Salon": ["Cuts & styling", "Color", "Treatments"],
    "Auto Repair": ["Oil changes", "Brakes", "Diagnostics"],
    "Cleaning": ["Home cleaning", "Move-out cleaning", "Office cleaning"],
    "Restaurant": ["Breakfast", "Lunch specials", "Takeout"],
    "Dog Grooming": ["Bath & brush", "Full groom", "Nail trims"],
    "Electrician": ["Repairs", "Panel upgrades", "Lighting installs"],
    "Florist": ["Weddings", "Same-day delivery", "Sympathy flowers"],
    "Fitness": ["Group classes", "Personal training", "Open gym"],
    "Barber": ["Haircuts", "Beard trims", "Hot towel shaves"],
}
SITE_COLORS = ["#6366f1", "#0ea5e9", "#14b8a6", "#ec4899", "#f97316", "#22c55e", "#8b5cf6", "#ef4444"]
TEMPLATES = ["classic", "bold", "minimal"]


def seed(conn, rnd=None):
    rnd = rnd or random.Random(42)
    today = date.today()
    ts = now()

    # Agents
    statuses = {
        "master": ("working", "Coordinating today's work", 60),
        "lead_finder": ("working", "Researching local businesses", 45),
        "research": ("working", "Verifying 12 leads", 70),
        "design": ("standby", None, 0),
        "development": ("working", "Building website demo", 35),
        "qa": ("standby", None, 0),
        "sales": ("awaiting_approval", "Outreach drafts need your OK", 100),
        "account": ("standby", None, 0),
        "finance": ("standby", None, 0),
    }
    for key, name, role, color in AGENTS:
        st, task, prog = statuses[key]
        conn.execute(
            "INSERT INTO agents (key,name,role,color,status,task,progress,tasks_done,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (key, name, role, color, st, task, prog, rnd.randint(4, 40), ts))
        conn.execute("UPDATE agents SET instructions=? WHERE key=?", (agent_ai.DEFAULT_INSTRUCTIONS.get(key, ""), key))
    starter_tasks = {
        "master": [("Review this week's pipeline", "doing"), ("Plan next week's lead search", "todo")],
        "lead_finder": [("Find bakeries without websites in Springfield", "doing"), ("Check community boards in Riverside", "todo")],
        "research": [("Verify phone numbers for 12 new leads", "doing")],
        "design": [("Create a color palette for a dog groomer", "todo")],
        "development": [("Build demo site for a plumbing company", "doing")],
        "qa": [("Test all demo sites on a phone", "todo")],
        "sales": [("Write outreach for 3 demo-ready leads", "done")],
        "account": [("Monthly check-in call with customers", "todo")],
        "finance": [("Prepare the monthly profit report", "todo")],
    }
    for key, items in starter_tasks.items():
        for title, status in items:
            conn.execute("INSERT INTO agent_tasks (agent_key,title,status,created_at,updated_at) VALUES (?,?,?,?,?)",
                         (key, title, status, ts, ts))

    # 128 leads. Stage mix gives the pipeline 128 / 46 / 12 / 8 / 3.
    stage_plan = (["converted"] * 3 + ["contacted"] * 5 + ["demo"] * 4 +
                  ["qualified"] * 34 + ["discovered"] * 82)
    used = set()
    leads = []
    for i, stage in enumerate(stage_plan):
        cat = rnd.choice(list(CATEGORIES))
        while True:
            biz = f"{rnd.choice(NAME_A)} {rnd.choice(CATEGORIES[cat])}"
            if biz not in used:
                used.add(biz)
                break
        first, last = rnd.choice(FIRST), rnd.choice(LAST)
        city = rnd.choice(CITIES)
        slug = re.sub(r"[^a-z]", "", biz.lower())[:14]
        created = today - timedelta(days=rnd.randint(1, 120) if stage != "discovered" else rnd.randint(0, 40))
        verified = stage != "discovered"
        lead = {
            "business": biz, "category": cat, "city": city,
            "contact_name": f"{first} {last}",
            "phone": f"(555) {rnd.randint(200, 989)}-{rnd.randint(1000, 9999)}",
            "email": f"{first.lower()}@{slug}.example" if verified or rnd.random() < 0.3 else "",
            "address": f"{rnd.randint(10, 9900)} {rnd.choice(STREETS)}, {city}",
            "stage": stage, "has_website": 0,
            "rating": round(rnd.uniform(3.6, 5.0), 1),
            "source": rnd.choice(SOURCES),
            "notes": "",
            "monthly_fee": 0,
            "created_at": created.isoformat() + "T09:00:00",
        }
        cur = conn.execute(
            "INSERT INTO leads (business,category,city,contact_name,phone,email,address,stage,has_website,"
            "rating,source,notes,monthly_fee,created_at,updated_at) VALUES "
            "(:business,:category,:city,:contact_name,:phone,:email,:address,:stage,:has_website,"
            ":rating,:source,:notes,:monthly_fee,:created_at,:created_at)", lead)
        lead["id"] = cur.lastrowid
        lead["created"] = created
        leads.append(lead)

        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                     (lead["id"], "agent", f"Lead Finder found this business on a {lead['source'].lower()}.",
                      lead["created_at"]))
        if verified:
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (lead["id"], "agent", "Research Agent verified phone, address and that there is no website.",
                          (created + timedelta(days=1)).isoformat() + "T10:30:00"))

    # Websites for every lead at "demo" or later (12)
    for lead in leads:
        if lead["stage"] in ("demo", "contacted", "converted"):
            status = {"demo": "ready", "contacted": "ready", "converted": "live"}[lead["stage"]]
            if lead["stage"] == "demo" and rnd.random() < 0.5:
                status = "in_review"
            made = lead["created"] + timedelta(days=3)
            conn.execute(
                "INSERT INTO websites (lead_id,name,template,color,tagline,status,qa_score,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (lead["id"], lead["business"], rnd.choice(TEMPLATES), rnd.choice(SITE_COLORS),
                 TAGLINES[lead["category"]], status, rnd.randint(86, 100) if status != "in_review" else None,
                 made.isoformat() + "T14:00:00", made.isoformat() + "T14:00:00"))
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (lead["id"], "agent", "Design and Development Agents built a demo website.",
                          made.isoformat() + "T14:00:00"))
        if lead["stage"] in ("contacted", "converted"):
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (lead["id"], "email", "Outreach email approved by you and saved to your email drafts.",
                          (lead["created"] + timedelta(days=5)).isoformat() + "T11:00:00"))

    # Customers: the 3 converted leads pay a setup fee and a monthly plan
    converted = [l for l in leads if l["stage"] == "converted"]
    plans = [(950, 150), (750, 100), (1200, 150)]
    for lead, (setup, monthly) in zip(converted, plans):
        conn.execute("UPDATE leads SET monthly_fee=?, has_website=1 WHERE id=?", (monthly, lead["id"]))
        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                     (lead["id"], "note", f"Signed! ${setup} setup plus ${monthly}/month care plan.",
                      (lead["created"] + timedelta(days=9)).isoformat() + "T16:00:00"))

    # Outreach drafts waiting for approval (for the "demo" leads)
    for lead in [l for l in leads if l["stage"] == "demo"][:3]:
        first = lead["contact_name"].split()[0]
        body = (f"Hi {first},\n\nI noticed {lead['business']} doesn't have a website yet, so I made a free "
                f"demo to show what yours could look like. It has your services, hours and a simple way for "
                f"customers in {lead['city']} to call you.\n\nWould you like to take a look? If you like it, "
                f"I can have it live within a week.\n\nBest,\nDylan")
        conn.execute("INSERT INTO drafts (lead_id,subject,body,status,created_at) VALUES (?,?,?,?,?)",
                     (lead["id"], f"A free website demo for {lead['business']}", body, "pending", ts))

    # Finances: last 6 months. This month adds up to $2,450 of revenue.
    def month_start(offset):
        y, m = today.year, today.month - offset
        while m <= 0:
            m += 12
            y -= 1
        return date(y, m, 1)

    income_by_month = {5: [("Setup fee", 600)], 4: [("Setup fee", 750), ("Monthly plan", 100)],
                       3: [("Setup fee", 950), ("Monthly plan", 250)],
                       2: [("Setup fee", 800), ("Monthly plan", 250), ("Add-on", 120)],
                       1: [("Setup fee", 1200), ("Monthly plan", 400)],
                       0: [("Setup fee", 1200), ("Setup fee", 750), ("Monthly plan", 400), ("Add-on", 100)]}
    for off, items in income_by_month.items():
        start = month_start(off)
        for j, (cat, amt) in enumerate(items):
            d = start + timedelta(days=min(3 + j * 6, 26))
            if d > today:
                d = today
            desc = {"Setup fee": "New website setup fee", "Monthly plan": "Customer care plans",
                    "Add-on": "Extra page for a customer"}[cat]
            lead_id = converted[j % len(converted)]["id"] if off == 0 and cat == "Setup fee" else None
            if lead_id:
                desc = "Setup fee from " + next(l["business"] for l in converted if l["id"] == lead_id)
            conn.execute("INSERT INTO transactions (kind,category,description,amount,date,lead_id) VALUES (?,?,?,?,?,?)",
                         ("income", cat, desc, amt, d.isoformat(), lead_id))
        expenses = [("Software", "Claude subscription", 100), ("Software", "Domain names", 24 + off * 3),
                    ("Marketing", "Printed flyers", 35 if off % 2 == 0 else 0), ("Hosting", "Website hosting", 30)]
        for cat, desc, amt in expenses:
            if amt:
                d = start + timedelta(days=2)
                conn.execute("INSERT INTO transactions (kind,category,description,amount,date) VALUES (?,?,?,?,?)",
                             ("expense", cat, desc, amt, min(d, today).isoformat()))

    # A few recent agent events so the feed is not empty
    for k in range(8):
        frm, to, msg = HANDOFFS[k]
        conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                     (frm, to, fill_message(msg, rnd, leads), (datetime.now() - timedelta(minutes=40 - k * 5)).isoformat(timespec="seconds")))
    conn.commit()


def fill_message(msg, rnd, leads=None):
    biz = rnd.choice(leads)["business"] if leads else "a local bakery"
    return msg.format(n=rnd.randint(3, 15), m=rnd.randint(1, 4), biz=biz)


def init_db(reset=False):
    DATA_DIR.mkdir(exist_ok=True)
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
    fresh = not DB_PATH.exists()
    conn = connect()
    conn.executescript(SCHEMA)
    migrate(conn)
    if fresh:
        seed(conn)
    place_demo_leads(conn)
    conn.execute("UPDATE leads SET research_status='queued' WHERE research_status='running'")
    conn.commit()
    if fresh:
        print("Created a new database with demo data:", DB_PATH)
    return conn


def place_demo_leads(conn):
    """Give demo leads map coordinates, and make sure there's a demo area to look at."""
    rnd = random.Random(7)
    missing = conn.execute("SELECT id, city FROM leads WHERE lat IS NULL AND city IN (%s)" %
                           ",".join("?" * len(geo.DEMO_TOWNS)), list(geo.DEMO_TOWNS)).fetchall()
    for r in missing:
        lat, lng = geo.demo_coords(r["city"], (rnd.uniform(-2.5, 2.5), rnd.uniform(-2.5, 2.5)))
        conn.execute("UPDATE leads SET lat=?, lng=? WHERE id=?", (lat, lng, r["id"]))
    if missing and not conn.execute("SELECT 1 FROM locations").fetchone():
        cur = conn.execute("INSERT INTO locations (name,lat,lng,radius,created_at) VALUES (?,?,?,?,?)",
                           ("Demo area", geo.DEMO_CENTER[0], geo.DEMO_CENTER[1], 30, now()))
        conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('active_location',?)", (str(cur.lastrowid),))


def active_location(conn):
    r = conn.execute("SELECT value FROM settings WHERE key='active_location'").fetchone()
    if not r or not r["value"]:
        return None
    loc = conn.execute("SELECT * FROM locations WHERE id=?", (int(r["value"]),)).fetchone()
    return dict(loc) if loc else None


def area_filter(conn, alias="leads"):
    """SQL to keep only leads inside the chosen area (or everything when 'All areas' is picked)."""
    loc = active_location(conn)
    if not loc:
        return "", []
    return (f" AND {alias}.lat IS NOT NULL AND dist_mi({alias}.lat,{alias}.lng,?,?) <= ?", [loc["lat"], loc["lng"], loc["radius"]])


def geocode_lead_later(lead_id):
    """Find a new lead on the map in the background (OpenStreetMap allows one lookup a second)."""
    def work():
        with db_lock:
            r = conn.execute("SELECT address, city FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not r:
            return
        for q in [", ".join(x for x in [r["address"], r["city"]] if x), r["city"]]:
            if not q:
                continue
            try:
                lat, lng, _ = geo.geocode(q)
            except geo.GeoError:
                continue
            with db_lock:
                conn.execute("UPDATE leads SET lat=?, lng=? WHERE id=?", (lat, lng, lead_id))
                conn.commit()
            return
    threading.Thread(target=work, daemon=True).start()



# ---------------------------------------------------------------------------
# Real lead finding (OpenStreetMap). Used by the chat and the "Find leads" buttons.
# ---------------------------------------------------------------------------
LEAD_WORDS = re.compile(r"\b(find|get|search|look(?:ing)?\s+for|hunt|pull|grab|bring|scout|locate|discover|need|want|more)\b", re.I)
LEAD_NOUNS = re.compile(r"\b(leads?|business(?:es)?|clients?|customers?|compan(?:y|ies)|prospects?|shops?|stores?|places)\b", re.I)


MORE_WORDS = re.compile(r"^\W*(?:ok(?:ay)?|yes|yeah|sure|please|go|great|cool|nice)?[\s,!.]*(?:find|get|show|give me|search|look for)?\s*(?:me\s+)?(?:some\s+)?(?:more|again|another batch|next batch|keep going|next \d+)\b", re.I)


def last_goal():
    with db_lock:
        r = conn.execute("SELECT value FROM settings WHERE key='email_goal'").fetchone()
    return r["value"] if r and r["value"] else None


def last_hunt():
    with db_lock:
        r = conn.execute("SELECT value FROM settings WHERE key='last_hunt'").fetchone()
    return r["value"] if r else None


def wants_more(text):
    return bool(MORE_WORDS.search(text or "")) and last_hunt() is not None


# Demo leads are made up, so the Research Agent skips them (no point spending Pro usage on them).
NOT_DEMO = " AND NOT (l.osm_id IS NULL AND l.source IN (%s))" % ",".join("'%s'" % x for x in SOURCES)
EMAIL_GOAL_WORDS = re.compile(r"\b(?:that\s+have|having|with)\s+(?:an?\s+|their\s+)?e-?mails?(?:\s+address(?:es)?)?\b", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RESEARCH_WORDS = re.compile(r"\b(research|(?:find|get|look\s+for|search\s+for)\s+(?:their\s+|the\s+|more\s+|missing\s+)?e-?mails?|look\s+(?:them|it|this|these|those)\s+up|(?:more\s+)?(?:info|information|details)\s+(?:on|about|for)\s+(?:the|my|these|those|them|all|each))\b", re.I)


def wants_leads(text):
    t = text or ""
    if wants_more(t):
        return True
    if re.search(r"\b(how|why|what is|explain)\b", t, re.I) and "?" in t and not re.search(r"\b(find|get)\s+(me\s+)?(some|more|new)?\s*leads\b", t, re.I):
        return False
    return bool(LEAD_WORDS.search(t) and (LEAD_NOUNS.search(t) or lead_finder.tags_for(t)))


def place_in(text):
    m = re.search(r"\b(?:in|near|around|by)\s+([A-Za-z0-9][A-Za-z0-9 ,.'-]{1,60}?)\s*(?:within\b|$|[.?!;]|\bthat\b|\bwith\b|\bwho\b)", text or "", re.I)
    if not m:
        return None
    place = m.group(1).strip(" ,.")
    if place.lower() in ("my area", "the area", "this area", "town", "here", "range", "my range", "the map", "my city"):
        return None
    return place


def set_active_location(name, lat, lng, radius):
    with db_lock:
        same = conn.execute("SELECT id FROM locations WHERE name=? AND abs(lat-?)<0.01 AND abs(lng-?)<0.01", (name[:80], lat, lng)).fetchone()
        if same:
            lid = same["id"]
            conn.execute("UPDATE locations SET radius=? WHERE id=?", (radius, lid))
        else:
            lid = conn.execute("INSERT INTO locations (name,lat,lng,radius,created_at) VALUES (?,?,?,?,?)",
                               (name[:80], lat, lng, radius, now())).lastrowid
        conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('active_location',?)", (str(lid),))
        conn.commit()
        return dict(conn.execute("SELECT * FROM locations WHERE id=?", (lid,)).fetchone())


def agent_note(frm, to, message):
    conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)", (frm, to, message, now()))


# ---------------------------------------------------------------------------
# Design + Sales agents: a demo website and an outreach email draft for every lead with an email.
# Free (templates, no Claude usage). Drafts wait for Dylan's approval; nothing is ever sent.
# ---------------------------------------------------------------------------
PITCH_WORDS = re.compile(r"\b(build|make|create)\b.*\b(sites?|websites?|demos?)\b|\bdraft\b.*\bemails?\b|\b(emails?|outreach)\b.*\bdraft", re.I)


DEFAULT_PRICES = {"setup": 499.0, "monthly": 49.0}
FOLLOWUP_DAYS = 4


def get_prices():
    """Dylan's prices (Settings). Call WITHOUT holding db_lock."""
    with db_lock:
        r = conn.execute("SELECT value FROM settings WHERE key='prices'").fetchone()
    try:
        p = {**DEFAULT_PRICES, **json.loads(r["value"])} if r else dict(DEFAULT_PRICES)
        return {"setup": float(p["setup"]), "monthly": float(p["monthly"])}
    except (TypeError, ValueError, KeyError):
        return dict(DEFAULT_PRICES)


def price_text(p):
    return f"${p['setup']:,.0f} to set up, then ${p['monthly']:,.0f} a month for hosting, updates and support"


def claim_link(lead_id, make=True):
    """The Stripe checkout where this business can buy its website. Made once, only when Stripe is connected."""
    with db_lock:
        r = conn.execute("SELECT url FROM payment_links WHERE lead_id=? AND description='Website claim' ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()
        if r or not make:
            return r["url"] if r else None
        key = conn.execute("SELECT value FROM settings WHERE key='stripe_secret_key'").fetchone()
        lead = conn.execute("SELECT business FROM leads WHERE id=?", (lead_id,)).fetchone()
    if not key or not lead:
        return None
    p = get_prices()
    try:
        link = stripe_client.create_claim_link(key["value"], setup=p["setup"], monthly=p["monthly"], lead_id=lead_id, customer_name=lead["business"])
    except stripe_client.StripeError:
        return None
    with db_lock:
        conn.execute("INSERT INTO payment_links (lead_id,stripe_id,url,amount,monthly,description,mode,status,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (lead_id, link["stripe_id"], link["url"], p["setup"] + p["monthly"], 1 if p["monthly"] else 0, "Website claim",
                      stripe_client.mode_of(key["value"]), "waiting", now()))
        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                     (lead_id, "payment", f"Claim link ready: {price_text(p)}. It's the button on their demo website.", now()))
        conn.commit()
    return link["url"]


# Design Agent queue: writes each demo website's content from the business's own details (Claude Code, Pro sign-in).
design_q = queue.Queue()
design_state = {"thread": None, "current": None, "last_error": None}


def queue_design(site_ids):
    ids = [int(i) for i in site_ids]
    with db_lock:
        for i in ids:
            conn.execute("UPDATE websites SET design_status='queued' WHERE id=?", (i,))
        conn.commit()
    for i in ids:
        design_q.put(i)
    t = design_state["thread"]
    if not t or not t.is_alive():
        design_state["thread"] = threading.Thread(target=design_worker, daemon=True)
        design_state["thread"].start()


def design_worker():
    while True:
        try:
            site_id = design_q.get(timeout=5)
        except queue.Empty:
            design_state["current"] = None
            return
        with db_lock:
            site = conn.execute("SELECT * FROM websites WHERE id=?", (site_id,)).fetchone()
            lead = conn.execute("SELECT * FROM leads WHERE id=?", (site["lead_id"],)).fetchone() if site and site["lead_id"] else None
            if not site or not lead or site["design_status"] not in ("queued", None, ""):
                continue
            conn.execute("UPDATE websites SET design_status='running' WHERE id=?", (site_id,))
            conn.execute("UPDATE agents SET status='working', task=?, updated_at=? WHERE key='design'", (f"Designing a website for {lead['business']}", now()))
            conn.commit()
            manual_until["design"] = datetime.now().timestamp() + MANUAL_HOLD_SECONDS
        design_state["current"] = site_id
        try:
            design_one(dict(site), dict(lead))
        except agent_ai.AIError as e:
            with db_lock:
                if str(e) == "USAGE_LIMIT":
                    conn.execute("UPDATE websites SET design_status='paused' WHERE design_status IN ('queued','running')")
                    agent_note("design", "master", "Paused: Claude Pro usage limit reached. Websites will be tailored after it resets.")
                    design_state["last_error"] = "Your Claude Pro usage limit was reached. Tailoring websites is paused until it resets."
                    while not design_q.empty():
                        design_q.get_nowait()
                else:
                    conn.execute("UPDATE websites SET design_status='failed' WHERE id=?", (site_id,))
                    design_state["last_error"] = str(e)
                conn.commit()
        except Exception as e:  # never let one site stop the queue
            with db_lock:
                conn.execute("UPDATE websites SET design_status='failed' WHERE id=?", (site_id,))
                conn.commit()
            design_state["last_error"] = str(e)[:200]
        finally:
            design_state["current"] = None
            with db_lock:
                left = conn.execute("SELECT COUNT(*) FROM websites WHERE design_status IN ('queued','running')").fetchone()[0]
                if not left:
                    conn.execute("UPDATE agents SET status='standby', task=?, updated_at=? WHERE key='design'", ("Websites tailored", now()))
                conn.commit()


IMPECCABLE_DIR = ROOT / ".claude" / "skills" / "impeccable"


def impeccable_check(html_file):
    """Run Impeccable's design checker on a built page. Returns the list of findings (empty = clean)."""
    launcher = IMPECCABLE_DIR / "scripts" / "impeccable"
    if not launcher.exists():
        return None
    try:
        r = subprocess.run(["sh", str(launcher), "detect", "--json", "--no-advisory", str(html_file)],
                           capture_output=True, text=True, timeout=180)
        found = json.loads(r.stdout or "[]")
        return found if isinstance(found, list) else None
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def design_one(site, lead):
    """The Design Agent designs and codes this business's website with the Impeccable skill,
    then Impeccable's checker reviews it."""
    details = json.loads(lead.get("details") or "{}")
    claude = find_claude_path()
    wd = DATA_DIR / "agent-design" / f"site-{site['id']}"
    summary = agent_ai.build_site(claude, lead, details, str(wd), str(IMPECCABLE_DIR))
    page = wd / "site" / "index.html"
    found = impeccable_check(page)
    left = len(found) if found is not None else None
    check = {"findings": [{"rule": f.get("antipattern"), "name": f.get("name"), "line": f.get("line"), "snippet": f.get("snippet")}
                          for f in (found or [])][:30], "checked_at": now(), "summary": summary}
    ts = now()
    with db_lock:
        conn.execute("UPDATE websites SET built_dir=?, design_check=?, design_status='done', qa_score=?, updated_at=? WHERE id=?",
                     (str(wd / "site"), json.dumps(check), max(0, 100 - 8 * left) if left is not None else None, ts, site["id"]))
        look = summary.get("look") or "a look made for this business"
        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                     (lead["id"], "agent", f"Design Agent designed and built this business's website with Impeccable: {look} "
                      + ("Impeccable's design check found nothing to fix." if left == 0 else
                         f"Impeccable's design check flagged {left} thing{'s' if left != 1 else ''} to look at." if left else ""), ts))
        agent_note("design", "qa", f"New website for {lead['business']} built with Impeccable" + (f", {left} design flags" if left else ""))
        conn.commit()


def design_one_json(site, lead):
    """Older, lighter design step (content only, drawn with the built-in template)."""
    details = json.loads(lead.get("details") or "{}")
    claude = find_claude_path()
    c = agent_ai.design_site(claude, lead, details, str(DATA_DIR / "agent-design"))
    style = c.get("style") if c.get("style") in TEMPLATES else site["template"]
    color = c.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(c.get("color") or "")) else site["color"]
    ts = now()
    with db_lock:
        conn.execute("UPDATE websites SET content=?, template=?, color=?, tagline=?, design_status='done', updated_at=? WHERE id=?",
                     (json.dumps(c), style, color, (c.get("tagline") or site["tagline"] or "")[:200], ts, site["id"]))
        n = len(c.get("services") or [])
        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                     (lead["id"], "agent", f"Design Agent tailored the demo website to this business: {c.get('offer_title') or 'services'} ({n} items), "
                      f"their own wording{', real reviews' if c.get('reviews') else ''}, and a {style} look.", ts))
        agent_note("design", "qa", f"Tailored website for {lead['business']} is ready to check")
        conn.commit()


def make_followups():
    """A friendly follow-up draft for anyone who hasn't answered a few days after you sent the first email."""
    cutoff = (datetime.now() - timedelta(days=FOLLOWUP_DAYS)).isoformat(timespec="seconds")
    with db_lock:
        due = [dict(r) for r in conn.execute(
            "SELECT d.lead_id, l.business, l.contact_name, l.email FROM drafts d JOIN leads l ON l.id=d.lead_id"
            " WHERE d.status='approved' AND coalesce(d.kind,'first')='first' AND d.approved_at IS NOT NULL AND d.approved_at <= ?"
            " AND l.stage='contacted' AND NOT EXISTS (SELECT 1 FROM drafts f WHERE f.lead_id=d.lead_id AND f.kind='followup')", (cutoff,))]
    for r in due:
        url = claim_link(r["lead_id"])
        p = get_prices()
        first = (r["contact_name"] or "").split()[0] if (r["contact_name"] or "").strip() else ""
        body = (f"{'Hi ' + first if first else 'Hi ' + r['business'] + ' team'},\n\n"
                f"Just following up on the website demo I made for {r['business']}. I'd love to show it to you, and it only takes a minute to look at.\n\n"
                f"If you like it, it's {price_text(p)}, and I can have it live within a week."
                + (f" You can claim it here whenever you're ready: {url}" if url else "")
                + "\n\nWould you like me to send you the link?\n\nBest,\nDylan\nWebTheory")
        with db_lock:
            conn.execute("INSERT INTO drafts (lead_id,subject,body,status,kind,created_at) VALUES (?,?,?,?,?,?)",
                         (r["lead_id"], f"Following up: your new website, {r['business']}", body, "pending", "followup", now()))
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (r["lead_id"], "agent", f"No reply after {FOLLOWUP_DAYS} days, so the Sales Agent wrote a follow-up email. It's waiting for your OK in Sales.", now()))
            agent_note("sales", "master", f"Follow-up for {r['business']} waiting for your approval")
            conn.execute("UPDATE agents SET status='awaiting_approval', task='Outreach drafts need your OK', progress=100, updated_at=? WHERE key='sales'", (now(),))
            conn.commit()
    return len(due)


def followup_loop():
    while True:
        try:
            make_followups()
        except Exception as e:  # keep the app running no matter what
            print("  (follow-up check skipped:", str(e)[:120] + ")")
        threading.Event().wait(3600)


def pitch_email(lead, details, prices=None):
    """A short, friendly outreach email that fits why this business needs a website."""
    first = (lead.get("contact_name") or "").split()[0] if (lead.get("contact_name") or "").strip() else ""
    hi = f"Hi {first}," if first and first[0].isalpha() else f"Hi {lead['business']} team,"
    kind = details.get("kind") or "no_website"
    probs = [p for p in details.get("site_problems") or [] if not p.startswith("couldn't check")]
    city = lead.get("city") or "the area"
    biz = lead["business"]
    if kind == "social_only":
        hook = (f"I came across {biz} and noticed the only place to find you online is your social media page. "
                f"A lot of people in {city} search Google for businesses like yours and pick from the websites that come up, so they may be missing you.")
    elif kind == "outdated_site":
        nice = {"not mobile-friendly": "it's hard to use on a phone", "not secure (no https)": "browsers mark it \"Not secure\"",
                "website doesn't load": "it isn't loading right now",
                "security certificate is broken (browsers show a warning)": "browsers show a security warning before it opens"}
        bits = [nice.get(p, p) for p in probs[:2]]
        if any(p.startswith("last updated around") for p in probs):
            bits = [b for b in bits if not b.startswith("last updated")] + ["it looks like it hasn't been updated in a few years"]
        detail = " and ".join(bits[:2]) or "it's looking a bit dated"
        hook = (f"I was looking at the {biz} website and noticed {detail}. "
                f"Most people look a business up on their phone first, so that can cost you customers.")
    else:
        hook = (f"I came across {biz} and couldn't find a website for you. "
                f"A lot of people in {city} look businesses up online before they call, so a simple site can bring in new customers.")
    body = (f"{hi}\n\n{hook}\n\n"
            f"I build websites for local businesses, so I went ahead and made a free demo of what a new site for {biz} could look like. "
            f"It has your services, hours, a map, and a button customers can tap to call you.\n\n"
            f"Want me to send you the link? There's no cost to look. If you like it, it's {price_text(prices or DEFAULT_PRICES)}, "
            f"and I can have it live within a week.\n\n"
            f"Best,\nDylan\nWebTheory")
    subject = {"outdated_site": f"A fresh website for {biz}", "social_only": f"A website for {biz}"}.get(kind, f"A free website demo for {biz}")
    return subject, body


def pitch_lead(lead_id):
    """Make the demo website and the email draft for one lead, if it has an email and needs them.
    Call WITHOUT holding db_lock. Returns (made_site, made_draft)."""
    prices = get_prices()  # read before taking the lock
    with db_lock:
        r = conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not r or not r["email"]:
            return False, False
        if r["stage"] in ("contacted", "converted"):  # already emailed: just make sure their demo is tailored
            redo = [x["id"] for x in conn.execute("SELECT id FROM websites WHERE lead_id=? AND built_dir IS NULL AND coalesce(design_status,'') IN ('','failed')", (lead_id,))]
        else:
            redo = None
    if r and r["email"] and r["stage"] in ("contacted", "converted"):
        if redo:
            queue_design(redo)
        return False, False
    with db_lock:
        lead = dict(r)
        details = json.loads(lead.get("details") or "{}")
        if details.get("kind") == "has_good_site":
            return False, False
        ts = now()
        made_site = made_draft = False
        if not conn.execute("SELECT 1 FROM websites WHERE lead_id=?", (lead_id,)).fetchone():
            rnd = random.Random(lead_id)
            conn.execute("INSERT INTO websites (lead_id,name,template,color,tagline,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                         (lead_id, lead["business"], rnd.choice(TEMPLATES), rnd.choice(SITE_COLORS),
                          TAGLINES.get(lead["category"]) or "", "draft", ts, ts))
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (lead_id, "agent", "Design Agent built a demo website for this business.", ts))
            agent_note("design", "development", f"Demo website built for {lead['business']}")
            made_site = True
        old = conn.execute("SELECT id FROM drafts WHERE lead_id=? AND status='pending' AND kind IS NULL AND body LIKE '%made a free demo%'"
                           " AND body NOT LIKE '%a month for hosting%'", (lead_id,)).fetchone()
        if old:  # drafts written before prices were added: rewrite them with your prices
            subject, body = pitch_email(lead, details, prices)
            conn.execute("UPDATE drafts SET subject=?, body=?, kind='first' WHERE id=?", (subject, body, old["id"]))
        if not conn.execute("SELECT 1 FROM drafts WHERE lead_id=? AND status IN ('pending','approved')", (lead_id,)).fetchone():
            subject, body = pitch_email(lead, details, prices)
            conn.execute("INSERT INTO drafts (lead_id,subject,body,status,kind,created_at) VALUES (?,?,?,?,?,?)",
                         (lead_id, subject, body, "pending", "first", ts))
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (lead_id, "agent", "Sales Agent wrote an outreach email. It's waiting for your OK in Sales.", ts))
            agent_note("sales", "master", f"Outreach draft for {lead['business']} waiting for your approval")
            made_draft = True
        if made_site or made_draft:
            if STAGES.index(lead["stage"]) < STAGES.index("demo"):
                conn.execute("UPDATE leads SET stage='demo', updated_at=? WHERE id=?", (ts, lead_id))
            if made_draft:
                conn.execute("UPDATE agents SET status='awaiting_approval', task='Outreach drafts need your OK', progress=100, updated_at=? WHERE key='sales'", (ts,))
        conn.commit()
        untailored = [r["id"] for r in conn.execute(
            "SELECT id FROM websites WHERE lead_id=? AND built_dir IS NULL AND coalesce(design_status,'') IN ('','failed')", (lead_id,))]
    if untailored:
        queue_design(untailored)  # built with the Impeccable design skill  # the Design Agent tailors it to this business (Claude Code)
    claim_link(lead_id)  # Stripe checkout for the "Claim this website" button (only if Stripe is connected)
    return made_site, made_draft


def pitch_all():
    """Every lead that has an email gets its demo website and email draft (skips ones already done)."""
    with db_lock:
        ids = [r["id"] for r in conn.execute("SELECT l.id FROM leads l WHERE l.email IS NOT NULL AND l.email != '' AND l.email NOT LIKE '%.example'"
                                             " AND l.stage != 'converted'" + NOT_DEMO + " ORDER BY l.id")]
    sites = drafts = 0
    for i in ids:
        a, b = pitch_lead(i)
        sites += a
        drafts += b
    return {"sites": sites, "drafts": drafts, "leads": len(ids)}


def pitch_summary(res):
    if not res["sites"] and not res["drafts"]:
        return ("Every lead with an email already has its demo website and email draft. "
                "Find more leads, or check [Sales](#sales) for drafts waiting for your OK.")
    return (f"Done. The **Design Agent** built **{res['sites']} demo website{'s' if res['sites'] != 1 else ''}** "
            f"and the **Sales Agent** wrote **{res['drafts']} email draft{'s' if res['drafts'] != 1 else ''}**. "
            "Read them in [Sales](#sales): click **Open in Gmail** to put one in your Gmail drafts, then send it yourself when you're happy. "
            "Nothing is sent for you. The demos are in [Websites](#websites).")


def hunt_leads(text="", lat=None, lng=None, radius=None, want=20):
    """The Master Agent sends the Lead Finder out: search the area, save new businesses, report back."""
    text = text or ""
    spot = lat is not None  # searching around a clicked map spot instead of the whole area
    if lat is None and wants_more(text) and not LEAD_NOUNS.search(text) and not lead_finder.tags_for(text):
        text = last_hunt()  # "find more" repeats the last search; already-saved businesses are skipped
        text = re.sub(r"\b(?:in|near|around|by)\s+[^.?!;]*?(?=\s*(?:within\b|$|[.?!;]))", "", text)  # stay in the current area
    elif lat is None:
        with db_lock:
            conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('last_hunt',?)", (text or "find leads",))
            conn.commit()
    m = re.search(r"\bwithin\s+(\d{1,3})\s*(?:mi|miles?)\b|\b(\d{1,3})\s*(?:mi|miles?)\b", text, re.I)
    asked_radius = float(m.group(1) or m.group(2)) if m else None
    nm = re.search(r"\b(\d{1,2})\s+(?:new\s+)?(?:leads|businesses)\b", text, re.I)
    if nm:
        want = max(1, min(50, int(nm.group(1))))
    area_name = None
    if lat is not None and lng is not None:
        lat, lng = float(lat), float(lng)
        with db_lock:
            loc = active_location(conn)
        area_name = "the spot you picked"
        radius = float(radius or 3)
    else:
        place = place_in(text)
        if place:
            try:
                plat, plng, pname = geo.geocode(place)
            except geo.GeoError as e:
                raise ApiError(400, str(e))
            loc = set_active_location(pname, plat, plng, asked_radius or 10)
        else:
            with db_lock:
                loc = active_location(conn)
            if not loc:
                raise ApiError(400, "Pick an area first with the 📍 button at the top (or say a place, like \"find leads in Boulder, CO\").")
            if asked_radius:
                with db_lock:
                    conn.execute("UPDATE locations SET radius=? WHERE id=?", (asked_radius, loc["id"]))
                    conn.commit()
                loc["radius"] = asked_radius
        lat, lng, radius, area_name = loc["lat"], loc["lng"], float(radius or loc["radius"]), loc["name"]

    tags = lead_finder.tags_for(text)
    what = (lead_finder.describe(tags) + " businesses") if tags else "local businesses"
    if not spot and EMAIL_GOAL_WORDS.search(text):  # "find 10 leads with emails": keep going until we have them
        with db_lock:
            have = emails_in_area()
            goal = json.loads((conn.execute("SELECT value FROM settings WHERE key='email_goal'").fetchone() or {"value": "null"})["value"] or "null")
            if not goal or not MORE_WORDS.search(text):
                goal = {"target": want if nm else 10, "start": have, "rounds": 0, "text": re.sub(EMAIL_GOAL_WORDS, "", text)}
                conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('email_goal',?)", (json.dumps(goal),))
                conn.commit()
    with db_lock:
        agent_note("master", "lead_finder", f"Find {what} near {area_name} with no website, only a Facebook page, or an outdated site")
        conn.execute("UPDATE agents SET status='working', task=?, updated_at=? WHERE key='lead_finder'",
                     (f"Searching {area_name} for {what}", now()))
        conn.commit()
        manual_until["lead_finder"] = datetime.now().timestamp() + MANUAL_HOLD_SECONDS
        known = {r["osm_id"] for r in conn.execute("SELECT osm_id FROM leads WHERE osm_id IS NOT NULL")}
    try:
        found, searched = lead_finder.search(lat, lng, radius, tags, want, skip=known)
    except lead_finder.FinderError as e:
        with db_lock:
            conn.execute("UPDATE agents SET status='standby', task=? WHERE key='lead_finder'", ("Search failed, waiting to retry", ))
            agent_note("lead_finder", "master", "Map search failed: " + str(e))
            conn.commit()
        raise ApiError(503, str(e))

    added = []
    with db_lock:
        for f in found:
            dup = conn.execute("SELECT 1 FROM leads WHERE lower(business)=lower(?) AND lat IS NOT NULL AND dist_mi(lat,lng,?,?) < 0.3",
                               (f["business"], f["lat"], f["lng"])).fetchone()
            if dup:
                continue
            ts = now()
            notes = "Why it's a good lead: " + "; ".join(f["why"]) + "."
            if f["website"]:
                notes += f"\nTheir current page: {f['website']}"
            if f["hours_raw"]:
                notes += f"\nOpening hours (from the map): {f['hours_raw']}"
            det = {"map_listing": f["map_info"], "why": f["why"], "kind": f["kind"]}
            if f["website"]:
                det["website"] = f["website"]
            if f["site_problems"]:
                det["site_problems"] = f["site_problems"]
            if f["email"]:
                det["email_source"] = f["email_source"]
                det["email_status"] = "found"
            cur = conn.execute(
                "INSERT INTO leads (business,category,city,phone,email,address,stage,has_website,source,notes,hours,lat,lng,osm_id,details,research_status,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,'discovered',?,'OpenStreetMap (Lead Finder)',?,?,?,?,?,?,'queued',?,?)",
                (f["business"], f["category"], f["city"] or area_name.split(",")[0], f["phone"], f["email"] or None, f["address"],
                 1 if f["kind"] == "outdated_site" else 0,
                 notes, lead_finder.hours_lines(f["hours_raw"]) or None, f["lat"], f["lng"], f["osm_id"],
                 json.dumps(det), ts, ts))
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (cur.lastrowid, "note", f"Lead Finder found this business near {area_name}. "
                          + {"no_website": "No website listed.", "social_only": "Only has a social media page.",
                             "outdated_site": "Its website is out of date: " + ", ".join(f["site_problems"][:3]) + "."}[f["kind"]]
                          + (f" Email: {f['email']} (from {f['email_source']})." if f["email"] else ""), ts))
            f["id"] = cur.lastrowid
            added.append(f)
        n = len(added)
        agent_note("lead_finder", "master", f"Found {n} {what} that need a website near {area_name}" if n else f"No new {what} that need a website near {area_name}")
        if n:
            agent_note("lead_finder", "research", f"Please check details for {n} new leads near {area_name}")
            agent_note("master", "design", f"{n} new businesses could use a website")
        conn.execute("UPDATE agents SET status='standby', task=?, updated_at=? WHERE key='lead_finder'",
                     (f"Found {n} new leads near {area_name}", now()))
        conn.commit()

    where_txt = f"within {searched:.0f} miles of **{area_name}**" if area_name != "the spot you picked" else "around **the spot you picked**"
    capped = f" (I searched up to {lead_finder.MAX_SEARCH_MILES} miles, the most the free map search handles well.)" if radius > lead_finder.MAX_SEARCH_MILES else ""
    if not added:
        summary = (f"I sent the **Lead Finder** to look for {what} {where_txt}. It didn't find any new ones that need a website.{capped}\n\n"
                   "Try a bigger range, another place, or a type of business, like \"find plumbers in Boulder, CO within 15 miles\".")
    else:
        lines = []
        for i, f in enumerate(added[:10], 1):
            spot = ", ".join(x for x in [f["address"], f["city"]] if x) or "address not listed (see the pin)"
            bits = [f"📍 {spot}", f"{f['distance']:.1f} mi away"]
            if f["phone"]:
                bits.append(f"📞 {f['phone']}")
            if f["hours_raw"]:
                bits.append(f"🕒 {f['hours_raw'][:60]}")
            if f["email"]:
                bits.insert(0, f"✉️ {f['email']}")
            lines.append(f"{i}. **{f['business']}**, {f['category']} · _{lead_finder.KIND_LABEL[f['kind']]}_\n   " + " · ".join(bits) + "\n   Why: " + "; ".join(f["why"][:3]))
        with_phone = sum(1 for f in added if f["phone"])
        with_email = sum(1 for f in added if f["email"])
        kinds = [f"{c} {lead_finder.KIND_LABEL[k].lower()}" for k in ("no_website", "social_only", "outdated_site")
                 if (c := sum(1 for f in added if f["kind"] == k))]
        summary = (f"I sent the **Lead Finder** to look for {what} {where_txt}. It found **{len(added)} new {'business' if len(added) == 1 else 'businesses'} that need a website** "
                   f"({', '.join(kinds)}). **{with_email} already {'has' if with_email == 1 else 'have'} an email**, and {with_phone} {'has' if with_phone == 1 else 'have'} a phone number. "
                   f"They're pinned on the [Map](#map) now and saved in [Leads](#leads).{capped}\n\n"
                   + "\n".join(lines)
                   + (f"\n…and {len(added) - 10} more on the map." if len(added) > 10 else "")
                   + "\n\nThe **Research Agent** is now hunting for each one's **email** first (Facebook, Instagram, Yelp, BBB, directories), plus owner, phone, hours and reviews. "
                   + (f"I'll keep finding more businesses until {json.loads(goal_row)['target']} of them have an email. " if (goal_row := last_goal()) else "")
                   + "Only emails it actually sees online are saved, never guesses. "
                   "Click a pin on the [Map](#map) to see the details. Or say \"find more\" for the next batch.")
    if added:
        made = [pitch_lead(f["id"]) for f in added if f["email"]]
        if made:
            summary += (f"\n\nFor the {len(made)} with an email, the **Design Agent** built a demo website and the **Sales Agent** "
                        "wrote an email draft. They're waiting for your OK in [Sales](#sales).")
        queue_research([f["id"] for f in added if not f["email"]] + [f["id"] for f in added if f["email"]])
    return {"found": len(added), "lead_ids": [f["id"] for f in added], "area": area_name, "summary": summary,
            "center": [lat, lng], "radius": searched}



# ---------------------------------------------------------------------------
# Research Agent: looks each business up on the web (through Claude Code on this Mac)
# and fills in the lead. One business at a time, in the background.
# ---------------------------------------------------------------------------
research_q = queue.Queue()
research_state = {"current": None, "thread": None, "last_error": None}
RESEARCH_DIR = DATA_DIR / "agent-research"


def find_claude_path():
    with db_lock:
        r = conn.execute("SELECT value FROM settings WHERE key='claude_path'").fetchone()
    return agent_ai.find_claude(r["value"] if r else None)


def queue_research(ids):
    ids = [int(i) for i in ids]
    with db_lock:
        for i in ids:
            conn.execute("UPDATE leads SET research_status='queued' WHERE id=? AND coalesce(research_status,'')!='running'", (i,))
        conn.commit()
    for i in ids:
        research_q.put(i)
    t = research_state["thread"]
    if not t or not t.is_alive():
        research_state["thread"] = threading.Thread(target=research_worker, daemon=True)
        research_state["thread"].start()


def research_worker():
    while True:
        try:
            lead_id = research_q.get(timeout=5)
        except queue.Empty:
            research_state["current"] = None
            return
        with db_lock:
            row = conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
            if not row or row["research_status"] not in ("queued", None, ""):
                continue
            conn.execute("UPDATE leads SET research_status='running' WHERE id=?", (lead_id,))
            conn.execute("UPDATE agents SET status='working', task=?, updated_at=? WHERE key='research'",
                         (f"Researching {row['business']}", now()))
            conn.commit()
            manual_until["research"] = datetime.now().timestamp() + MANUAL_HOLD_SECONDS
        research_state["current"] = lead_id
        try:
            research_one(dict(row))
        except agent_ai.AIError as e:
            msg = str(e)
            with db_lock:
                if msg == "USAGE_LIMIT":  # stop for now; everything waiting stays "paused" until you ask again
                    conn.execute("UPDATE leads SET research_status='paused' WHERE research_status IN ('queued','running')")
                    agent_note("research", "master", "Paused research: Claude Pro usage limit reached. It resets in a few hours.")
                    research_state["last_error"] = "Your Claude Pro usage limit was reached. Research is paused until it resets."
                    while not research_q.empty():
                        research_q.get_nowait()
                else:
                    conn.execute("UPDATE leads SET research_status='failed' WHERE id=?", (lead_id,))
                    research_state["last_error"] = msg
                conn.commit()
        except Exception as e:  # never let one bad lead stop the queue
            with db_lock:
                conn.execute("UPDATE leads SET research_status='failed' WHERE id=?", (lead_id,))
                conn.commit()
            research_state["last_error"] = str(e)[:200]
        finally:
            research_state["current"] = None
            with db_lock:
                left = conn.execute("SELECT COUNT(*) FROM leads WHERE research_status IN ('queued','running')").fetchone()[0]
                if not left:
                    conn.execute("UPDATE agents SET status='standby', task=?, updated_at=? WHERE key='research'",
                                 ("All new leads researched", now()))
                conn.commit()
            if not left and research_q.empty():
                threading.Thread(target=check_email_goal, daemon=True).start()


def research_one(lead):
    details = json.loads(lead.get("details") or "{}")
    updates = {}
    # 1) Free: a street address from the map pin when the listing has none.
    if not lead.get("address") and lead.get("lat") is not None:
        hit = geo.reverse(lead["lat"], lead["lng"])
        if hit:
            street, city, postcode = hit
            if street:
                updates["address"] = street
            if city and not lead.get("city"):
                updates["city"] = city
            details["postcode"] = postcode or details.get("postcode")
    # 2) Free: open their own website (if they have one) and read any email written on it.
    free_note = ""
    own = details.get("website")
    if own and not lead.get("email") and not site_check.is_social(own):
        chk = site_check.check(own)
        if chk.get("emails"):
            updates["email"] = chk["emails"][0]
            details["email_source"] = chk.get("email_page") or own
            free_note = "Email read straight off their website (free). "
    # 3) Web research through Claude Code (counts toward your Pro limits). Skipped when we already have an email.
    claude = find_claude_path()
    found = {}
    if updates.get("email") or lead.get("email"):
        pass
    elif claude:
        found = agent_ai.research(claude, {**lead, **updates}, str(RESEARCH_DIR))
    else:
        research_state["last_error"] = "Claude Code isn't installed, so only the map address could be filled in."
    clean = lambda v: v.strip() if isinstance(v, str) and v.strip() and v.strip().lower() not in ("null", "none", "unknown", "n/a") else None
    fill = {"phone": "phone", "email": "email", "address": "address", "city": "city", "contact_name": "contact_name",
            "description": "description", "hours": "hours"}
    em = clean(found.get("email"))
    if em and not EMAIL_RE.fullmatch(em):
        found["email"] = None  # not a real email address
    elif em:
        found["email"] = em.lower()
    for src, col in fill.items():
        v = clean(found.get(src))
        if v and not (updates.get(col) or lead.get(col)):
            updates[col] = v
    if not lead.get("contact_name") and not updates.get("contact_name") and clean(found.get("owner")):
        updates["contact_name"] = clean(found["owner"])
    if isinstance(found.get("services"), list) and not lead.get("services"):
        svc = [s.strip() for s in found["services"] if isinstance(s, str) and s.strip()]
        if svc:
            updates["services"] = "\n".join(svc[:8])
    try:
        if found.get("rating") is not None and not lead.get("rating"):
            updates["rating"] = round(float(found["rating"]), 1)
    except (TypeError, ValueError):
        pass
    site = clean(found.get("website"))
    site_ok = False
    if site:
        updates["has_website"] = 1
        if not site_check.is_social(site):  # free: is the website they already have any good?
            chk = site_check.check(site)
            if chk.get("emails") and not (updates.get("email") or lead.get("email") or clean(found.get("email"))):
                found["email"] = chk["emails"][0]
                found["email_source"] = chk.get("email_page") or site
                updates["email"] = found["email"]
            if chk.get("outdated"):
                details.update(kind="outdated_site", website=site, site_problems=chk.get("problems", []))
            else:
                site_ok = True
                details["kind"] = "has_good_site"
                details["website"] = site
        elif details.get("kind") in (None, "no_website"):
            details.update(kind="social_only", website=site)
    web = {k: found.get(k) for k in ("website", "email_source", "owner", "postcode", "review_count", "review_summary", "facebook",
                                     "instagram", "yelp", "google_maps", "year_founded", "employees", "sales_notes",
                                     "sources", "confidence") if found.get(k) not in (None, "", [])}
    details["web_research"] = web
    details["researched_at"] = now()
    ts = now()
    with db_lock:
        cols = list(updates)
        conn.execute(f"UPDATE leads SET {''.join(c + '=?, ' for c in cols)}details=?, research_status='done', updated_at=? WHERE id=?",
                     [updates[c] for c in cols] + [json.dumps(details), ts, lead["id"]])
        got = [n for n, k in (("phone", "phone"), ("email", "email"), ("address", "address"), ("owner/contact", "contact_name"),
                              ("hours", "hours"), ("description", "description"), ("services", "services"), ("rating", "rating")) if k in updates]
        extra = [n for n in ("facebook", "instagram", "yelp", "review_summary") if web.get(n)]
        email_now = updates.get("email") or lead.get("email")
        details["email_status"] = "found" if email_now else "not_found"
        conn.execute("UPDATE leads SET details=? WHERE id=?", (json.dumps(details), lead["id"]))
        text = ("✉️ Email found: " + email_now + ". " if updates.get("email") else
                "" if email_now else "No public email found yet. ") + "Research Agent looked this business up. " + (
            f"Added: {', '.join(got + [x.replace('_', ' ') for x in extra])}." if got or extra else "Nothing new found online.")
        if not found and email_now:
            text = "Already had an email, so the Research Agent skipped the web search (saves your Claude Pro usage). " + (
                f"Added: {', '.join(got)}." if got else "")
        text = free_note + text
        if site_ok:
            text += f" ⚠️ It already has a working, modern website ({site}), so it's probably not a prospect."
        elif site and details.get("kind") == "outdated_site":
            text += f" Its website ({site}) is out of date: " + ", ".join(details.get("site_problems", [])[:3]) + "."
        elif site:
            text += f" Only has a social page: {site}"
        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)", (lead["id"], "note", text, ts))
        agent_note("research", "master", f"Researched {lead['business']}" + (" (already has a good website)" if site_ok else ""))
        conn.commit()
    if email_now and not site_ok:
        pitch_lead(lead["id"])


def check_known_websites():
    """Free, in the background: for leads the Research Agent found a website for, open that site and
    see whether it's out of date (still a prospect) or fine (probably not), and pick up any email on it."""
    with db_lock:
        todo = [dict(r) for r in conn.execute("SELECT id, email, details FROM leads WHERE details LIKE '%\"website\"%'")]
    for r in todo:
        d = json.loads(r["details"] or "{}")
        site = (d.get("web_research") or {}).get("website")
        if d.get("kind") or not site:
            continue
        if site_check.is_social(site):
            d.update(kind="social_only", website=site)
            chk = {}
        else:
            chk = site_check.check(site)
            d["website"] = site
            if chk.get("outdated"):
                d.update(kind="outdated_site", site_problems=chk.get("problems", []))
            else:
                d["kind"] = "has_good_site"
        ts = now()
        with db_lock:
            email = None
            if chk.get("emails") and not r["email"]:
                email = chk["emails"][0]
                d["email_source"] = chk.get("email_page") or site
                d["email_status"] = "found"
            conn.execute("UPDATE leads SET details=?, email=coalesce(email, ?), updated_at=? WHERE id=?", (json.dumps(d), email, ts, r["id"]))
            msg = {"social_only": "Only has a social media page", "outdated_site": "Its website is out of date: " + ", ".join(d.get("site_problems", [])[:3]),
                   "has_good_site": "It already has a working, modern website, so it's probably not a prospect"}[d["kind"]]
            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                         (r["id"], "note", f"Website check ({site}): {msg}." + (f" ✉️ Email found on it: {email}." if email else ""), ts))
            conn.commit()
        if email:
            pitch_lead(r["id"])


def safe_check_known_websites():
    try:
        check_known_websites()
        pitch_all()  # every lead with an email gets its demo website and email draft
    except Exception as e:  # a background extra; never stop the app over it
        print("  (website check skipped:", str(e)[:120] + ")")


def research_status():
    with db_lock:
        counts = {r["s"]: r["n"] for r in conn.execute(
            "SELECT coalesce(research_status,'') s, COUNT(*) n FROM leads GROUP BY 1")}
        cur = research_state["current"]
        name = conn.execute("SELECT business FROM leads WHERE id=?", (cur,)).fetchone() if cur else None
    return {"queued": counts.get("queued", 0), "running": counts.get("running", 0), "done": counts.get("done", 0),
            "failed": counts.get("failed", 0), "paused": counts.get("paused", 0),
            "current": name["business"] if name else None, "last_error": research_state["last_error"]}



def lead_brief(r):
    d = json.loads(r["details"] or "{}")
    w = d.get("web_research") or {}
    out = {"business": r["business"], "type": r["category"], "address": ", ".join(x for x in [r["address"], r["city"]] if x),
           "phone": r["phone"], "email": r["email"], "contact": r["contact_name"], "stage": r["stage"],
           "has_website": bool(r["has_website"]), "website": d.get("website") or w.get("website"), "rating": r["rating"],
           "lead_type": {"no_website": "No website", "social_only": "Facebook only", "outdated_site": "Outdated website",
                         "has_good_site": "Already has a good website"}.get(d.get("kind") or "no_website"),
           "website_problems": d.get("site_problems"), "researched": r["research_status"] == "done"}
    return {k: v for k, v in out.items() if v not in (None, "", False) or k == "has_website"}


def lead_full(r):
    r = dict(r)
    d = json.loads(r.pop("details", None) or "{}")
    keep = {k: v for k, v in r.items() if v not in (None, "") and k not in ("osm_id", "lat", "lng")}
    keep["map_listing"] = d.get("map_listing")
    keep["web_research"] = d.get("web_research")
    keep["why_good_lead"] = d.get("why")
    return keep


def research_status_unlocked():
    counts = {r["s"]: r["n"] for r in conn.execute("SELECT coalesce(research_status,'') s, COUNT(*) n FROM leads GROUP BY 1")}
    return {"researched": counts.get("done", 0), "waiting": counts.get("queued", 0) + counts.get("running", 0)}



def emails_in_area():
    """How many real (non-demo) leads in the current area have an email. Call with db_lock held."""
    where, args = area_filter(conn, "l")
    return conn.execute("SELECT COUNT(*) FROM leads l WHERE coalesce(l.email,'')!=''" + NOT_DEMO + where, args).fetchone()[0]


def check_email_goal():
    """When research runs dry, keep finding businesses until the email goal is met (up to 4 extra rounds)."""
    with db_lock:
        r = conn.execute("SELECT value FROM settings WHERE key='email_goal'").fetchone()
        goal = json.loads(r["value"]) if r and r["value"] else None
        if not goal:
            return
        got = emails_in_area() - goal["start"]
        if got >= goal["target"] or goal["rounds"] >= 4:
            agent_note("research", "master", f"Email goal: found {got} new leads with an email" +
                       ("" if got >= goal["target"] else f" (wanted {goal['target']}; try another area or business type)"))
            conn.execute("DELETE FROM settings WHERE key='email_goal'")
            conn.commit()
            return
        goal["rounds"] += 1
        conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('email_goal',?)", (json.dumps(goal),))
        agent_note("master", "lead_finder", f"Only {got} of {goal['target']} leads have an email so far. Finding more businesses.")
        conn.commit()
    try:
        out = hunt_leads("find more " + goal.get("text", ""), want=20)
    except Exception as e:
        out = {"found": 0}
        research_state["last_error"] = "Couldn't find more businesses: " + str(getattr(e, "message", e))[:150]
    if not out.get("found"):  # nothing new nearby: stop instead of waiting forever
        with db_lock:
            agent_note("research", "master", f"Email goal: no more new businesses nearby. Try a bigger range or another area.")
            conn.execute("DELETE FROM settings WHERE key='email_goal'")
            conn.commit()


def reset_data(conn, mode):
    """mode 'empty' wipes everything to zero; 'demo' brings back the demo data.
    A backup copy of the database is saved first, just in case."""
    conn.commit()
    backup = DATA_DIR / f"backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    shutil.copyfile(DB_PATH, backup)
    for table in ["stripe_payments", "payment_links", "activities", "drafts", "transactions",
                  "websites", "leads", "agent_events", "agent_tasks", "chat_messages"]:
        conn.execute(f"DELETE FROM {table}")
    conn.execute("DELETE FROM sqlite_sequence WHERE name NOT IN ('settings')")
    manual_until.clear()
    if mode == "demo":
        conn.execute("DELETE FROM agents")
        seed(conn)
        place_demo_leads(conn)
        conn.commit()
    else:
        ts = now()
        conn.execute("UPDATE agents SET status='standby', task=NULL, progress=0, tasks_done=0, updated_at=?", (ts,))
        conn.commit()
    return backup.name


# --------------------------------------------------------------------------
# Business logic used by the API
# --------------------------------------------------------------------------

def pipeline(conn):
    counts = {s: 0 for s in STAGES}
    where, args = area_filter(conn)
    for r in conn.execute("SELECT stage, COUNT(*) c FROM leads WHERE 1=1" + where + " GROUP BY stage", args):
        if r["stage"] in counts:
            counts[r["stage"]] = r["c"]
    # Each stage counts every lead that reached it or went further.
    out, running = [], 0
    for s in reversed(STAGES):
        running += counts[s]
        out.append({"stage": s, "label": STAGE_LABELS[s], "count": running, "current": counts[s]})
    return list(reversed(out))


def month_key(d):
    return d[:7]


def finance_summary(conn):
    today = date.today()
    months = []
    y, m = today.year, today.month
    for _ in range(6):
        months.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    months.reverse()
    data = {k: {"month": k, "income": 0.0, "expense": 0.0} for k in months}
    for r in conn.execute("SELECT kind, amount, date FROM transactions"):
        k = month_key(r["date"])
        if k in data:
            data[k][r["kind"]] += r["amount"]
    series = list(data.values())
    cur = series[-1]
    prev = series[-2]
    mrr = conn.execute("SELECT COALESCE(SUM(monthly_fee),0) FROM leads WHERE stage='converted'").fetchone()[0]
    by_cat = rows(conn.execute(
        "SELECT kind, category, SUM(amount) total FROM transactions WHERE substr(date,1,7)=? "
        "GROUP BY kind, category ORDER BY total DESC", (months[-1],)))
    return {"months": series, "this_month": cur, "last_month": prev, "recurring": mrr, "by_category": by_cat}


def summary(conn):
    p = pipeline(conn)
    fin = finance_summary(conn)
    where, args = area_filter(conn)
    websites = conn.execute("SELECT COUNT(*) FROM websites w JOIN leads ON leads.id=w.lead_id WHERE 1=1" + where, args).fetchone()[0] \
        if where else conn.execute("SELECT COUNT(*) FROM websites").fetchone()[0]
    week_ago = (date.today() - timedelta(days=7)).isoformat()
    new_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE created_at >= ?" + where, [week_ago] + args).fetchone()[0]
    pending = conn.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]
    return {
        "kpis": {
            "leads": p[0]["count"],
            "new_leads_week": new_leads,
            "qualified": p[1]["count"],
            "websites": websites,
            "revenue": fin["this_month"]["income"],
            "revenue_last": fin["last_month"]["income"],
            "pending_approvals": pending,
        },
        "pipeline": p,
        "location": active_location(conn),
        "agents": rows(conn.execute("SELECT * FROM agents")),
        "events": rows(conn.execute("SELECT * FROM agent_events ORDER BY id DESC LIMIT 8")),
    }


# Agents you edited by hand keep your changes: the simulation leaves them alone for a while.
MANUAL_HOLD_SECONDS = 15 * 60
manual_until = {}


def simulate_step(conn, rnd=random):
    """Pretend one piece of work moves between two agents (demo animation)."""
    t = datetime.now().timestamp()
    held = lambda key: manual_until.get(key, 0) > t
    if not conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]:
        return {"idle": True}
    frm, to, msg = rnd.choice(HANDOFFS)
    leads = rows(conn.execute("SELECT business FROM leads ORDER BY RANDOM() LIMIT 1"))
    text = fill_message(msg, rnd, leads)
    ts = now()
    cur = conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                       (frm, to, text, ts))
    tasks = {
        "lead_finder": "Researching local businesses", "research": "Verifying new leads",
        "design": "Designing a brand and layout", "development": "Building website demo",
        "qa": "Testing a demo website", "sales": "Writing an outreach draft",
        "account": "Following up with customers", "finance": "Updating the books",
        "master": "Coordinating today's work",
    }
    if not held(to):
        conn.execute("UPDATE agents SET status='working', task=?, progress=?, updated_at=? WHERE key=?",
                     (tasks[to], rnd.randint(5, 40), ts, to))
    conn.execute("UPDATE agents SET tasks_done=tasks_done+1, updated_at=? WHERE key=? AND key!='master'", (ts, frm))
    if not held(frm):
        conn.execute("UPDATE agents SET progress=100 WHERE key=? AND key!='master'", (frm,))
    # Occasionally put an idle agent back on standby so it doesn't all look busy.
    if rnd.random() < 0.35 and not held(frm):
        conn.execute("UPDATE agents SET status='standby', task=NULL, progress=0 WHERE key=? AND status='working' AND key NOT IN ('master', ?)",
                     (frm, to))
    conn.execute("DELETE FROM agent_events WHERE id < ?", (cur.lastrowid - 300,))
    conn.commit()
    return dict(conn.execute("SELECT * FROM agent_events WHERE id=?", (cur.lastrowid,)).fetchone())


# --------------------------------------------------------------------------
# Customer website preview: see site_builder.py
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------

LEAD_FIELDS = ["business", "category", "city", "contact_name", "phone", "email", "address",
               "stage", "has_website", "rating", "source", "notes", "monthly_fee",
               "description", "services", "hours", "lat", "lng"]
SITE_FIELDS = ["lead_id", "name", "template", "color", "tagline", "status", "qa_score"]
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
        ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2"}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class Handler(BaseHTTPRequestHandler):
    server_version = "AgencyCommandCenter/1.0"

    def log_message(self, fmt, *args):  # keep the Terminal quiet
        pass

    # --- helpers ---
    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, html, status=200):
        body = html.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n))
        except json.JSONDecodeError:
            raise ApiError(400, "Invalid JSON")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        url = urlparse(self.path)
        path = url.path.rstrip("/") or "/"
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if path.startswith(("/api/payments", "/api/settings", "/api/chat", "/api/ai-status", "/api/locations", "/api/find-leads", "/api/research", "/api/pitch", "/api/design")):
                result = self.payments_api(method, path[5:])
                if isinstance(result, tuple):
                    self.send_json(*result)
                else:
                    self.send_json(result)
            elif path.startswith("/api/"):
                with db_lock:
                    result = self.api(method, path[5:], query)
                if isinstance(result, tuple):
                    self.send_json(*result)
                else:
                    self.send_json(result)
            elif method == "GET" and path.startswith("/preview/"):
                self.preview(path)
            elif method == "GET":
                self.static(path)
            else:
                raise ApiError(404, "Not found")
        except ApiError as e:
            self.send_json({"error": e.message}, e.status)
        except Exception as e:  # show the problem instead of crashing
            print("Error:", repr(e))
            self.send_json({"error": str(e)}, 500)

    def static(self, path):
        if path == "/":
            path = "/index.html"
        target = (STATIC / path.lstrip("/")).resolve()
        if STATIC not in target.parents or not target.is_file():
            target = STATIC / "index.html"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(target.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def preview(self, path):
        if re.fullmatch(r"/preview/\d+/.+", path):
            return self.preview_file(path)
        m = re.fullmatch(r"/preview/(\d+)/?", path)
        if not m:
            raise ApiError(404, "Not found")
        with db_lock:
            site = conn.execute("SELECT * FROM websites WHERE id=?", (int(m.group(1)),)).fetchone()
            if not site:
                return self.send_html("<h1>Website not found</h1>", 404)
            lead = conn.execute("SELECT * FROM leads WHERE id=?", (site["lead_id"],)).fetchone()
        offer = None
        if lead and lead["osm_id"]:  # real businesses get the "Claim this website" bar with your prices
            offer = {**get_prices(), "url": claim_link(lead["id"], make=False), "agency": "WebTheory"}
        built = Path(site["built_dir"]) / "index.html" if site["built_dir"] else None
        if built and built.exists():
            if not urlparse(self.path).path.endswith("/"):  # fonts and pictures are linked relative to the page
                self.send_response(302)
                self.send_header("Location", path.rstrip("/") + "/")
                self.end_headers()
                return
            html = built.read_text(encoding="utf-8", errors="replace")
            extra = site_builder.demo_extras(site["name"], int(m.group(1)), offer)
            html = html.replace("</body>", extra + "</body>", 1) if "</body>" in html else html + extra
            return self.send_html(html)
        self.send_html(site_builder.render_site(dict(site), dict(lead) if lead else None, int(m.group(1)), offer))

    def preview_file(self, path):
        """Fonts, pictures and other files that belong to a built website."""
        m = re.fullmatch(r"/preview/(\d+)/(.+)", path)
        with db_lock:
            site = conn.execute("SELECT built_dir FROM websites WHERE id=?", (int(m.group(1)),)).fetchone() if m else None
        if not site or not site["built_dir"]:
            raise ApiError(404, "Not found")
        base = Path(site["built_dir"]).resolve()
        f = (base / m.group(2)).resolve()
        if base not in f.parents or not f.is_file():
            raise ApiError(404, "Not found")
        types = {**MIME, ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".woff": "font/woff"}
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", types.get(f.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # --- Stripe payments and settings ---
    # These talk to Stripe over the internet, so the database is only locked
    # for the short moments we read or write it.
    def stripe_key(self):
        with db_lock:
            r = conn.execute("SELECT value FROM settings WHERE key='stripe_secret_key'").fetchone()
        return r["value"] if r else None

    def locations_api(self, method, parts):
        if method == "GET" and len(parts) == 1:
            with db_lock:
                active = active_location(conn)
                out = rows(conn.execute("SELECT * FROM locations ORDER BY name"))
                for loc in out:
                    loc["leads"] = conn.execute("SELECT COUNT(*) FROM leads WHERE lat IS NOT NULL AND dist_mi(lat,lng,?,?) <= ?",
                                                (loc["lat"], loc["lng"], loc["radius"])).fetchone()[0]
                total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            return {"locations": out, "active_id": active["id"] if active else None, "total_leads": total}
        if method == "POST" and len(parts) == 1:
            b = self.body()
            try:
                radius = max(1, min(250, float(b.get("radius") or 25)))
            except (TypeError, ValueError):
                raise ApiError(400, "Radius must be a number of miles")
            if b.get("lat") is not None and b.get("lng") is not None:
                lat, lng, name = float(b["lat"]), float(b["lng"]), (b.get("name") or "").strip() or "Map area"
            else:
                try:
                    lat, lng, name = geo.geocode(b.get("query"))
                except geo.GeoError as e:
                    raise ApiError(400, str(e))
                name = (b.get("name") or "").strip() or name
            with db_lock:
                same = conn.execute("SELECT id FROM locations WHERE name=? AND abs(lat-?)<0.01 AND abs(lng-?)<0.01",
                                    (name[:80], lat, lng)).fetchone()
                if same:  # already saved: just switch to it with the new range
                    conn.execute("UPDATE locations SET radius=? WHERE id=?", (radius, same["id"]))
                    conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('active_location',?)", (str(same["id"]),))
                    conn.commit()
                    return dict(conn.execute("SELECT * FROM locations WHERE id=?", (same["id"],)).fetchone())
                cur = conn.execute("INSERT INTO locations (name,lat,lng,radius,created_at) VALUES (?,?,?,?,?)",
                                   (name[:80], lat, lng, radius, now()))
                conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('active_location',?)", (str(cur.lastrowid),))
                conn.commit()
                return dict(conn.execute("SELECT * FROM locations WHERE id=?", (cur.lastrowid,)).fetchone()), 201
        if method == "POST" and parts[1:] == ["activate"]:
            lid = self.body().get("id")
            with db_lock:
                if lid and not conn.execute("SELECT 1 FROM locations WHERE id=?", (lid,)).fetchone():
                    raise ApiError(404, "Location not found")
                conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('active_location',?)", (str(lid) if lid else "",))
                conn.commit()
            return {"ok": True}
        if len(parts) == 2 and parts[1].isdigit():
            lid = int(parts[1])
            if method == "PUT":
                b = self.body()
                with db_lock:
                    old = conn.execute("SELECT * FROM locations WHERE id=?", (lid,)).fetchone()
                    if not old:
                        raise ApiError(404, "Location not found")
                    radius = max(1, min(250, float(b.get("radius", old["radius"]))))
                    conn.execute("UPDATE locations SET name=?, lat=?, lng=?, radius=? WHERE id=?",
                                 ((b.get("name") or old["name"]).strip()[:80], float(b.get("lat", old["lat"])),
                                  float(b.get("lng", old["lng"])), radius, lid))
                    conn.commit()
                return {"ok": True}
            if method == "DELETE":
                with db_lock:
                    conn.execute("DELETE FROM locations WHERE id=?", (lid,))
                    r = conn.execute("SELECT value FROM settings WHERE key='active_location'").fetchone()
                    if r and r["value"] == str(lid):
                        conn.execute("UPDATE settings SET value='' WHERE key='active_location'")
                    conn.commit()
                return {"ok": True}
        raise ApiError(404, "Not found")

    def snapshot(self, key, message=""):
        """A compact picture of the business that the agent can read before answering."""
        with db_lock:
            s = summary(conn)
            fin = finance_summary(conn)
            snap = {
                "today": date.today().isoformat(),
                "search_area": (lambda l: f"{l['name']} within {l['radius']:.0f} miles" if l else "all areas")(active_location(conn)),
                "numbers": s["kpis"],
                "pipeline": {p["label"]: p["count"] for p in s["pipeline"]},
                "money_this_month": {"revenue": fin["this_month"]["income"], "expenses": fin["this_month"]["expense"],
                                     "recurring_per_month": fin["recurring"]},
                "agents": [{"name": a["name"], "status": a["status"], "doing": a["task"]} for a in s["agents"]],
                "your_tasks": [dict(title=r["title"], status=r["status"]) for r in conn.execute(
                    "SELECT title,status FROM agent_tasks WHERE agent_key=? ORDER BY id DESC LIMIT 15", (key,))],
                "recent_activity": [e["message"] for e in s["events"][:8]],
                "leads_in_your_area": [lead_brief(r) for r in conn.execute(
                    "SELECT l.* FROM leads l WHERE 1=1" + area_filter(conn, "l")[0] + " ORDER BY l.updated_at DESC LIMIT 40",
                    area_filter(conn, "l")[1])],
                "research": research_status_unlocked(),
                "pending_email_drafts": [r["subject"] for r in conn.execute("SELECT subject FROM drafts WHERE status='pending' LIMIT 5")],
            }
            # Full records for any business Dylan names in his message.
            words = (message or "").lower()
            named = [dict(r) for r in conn.execute("SELECT * FROM leads ORDER BY updated_at DESC LIMIT 2000")
                     if len(r["business"]) > 3 and r["business"].lower() in words]
            if named:
                snap["businesses_you_asked_about"] = [lead_full(r) for r in named[:5]]
        return snap

    def claude_path(self):
        with db_lock:
            r = conn.execute("SELECT value FROM settings WHERE key='claude_path'").fetchone()
        return agent_ai.find_claude(r["value"] if r else None)

    def payments_api(self, method, path):
        parts = path.strip("/").split("/")
        if parts[0] == "locations":
            return self.locations_api(method, parts)
        if parts[0] == "research":
            if method == "GET":
                return research_status()
            if method == "POST":
                b = self.body()
                ids = b.get("ids")
                if not ids:  # everything in the current area that hasn't been researched yet
                    with db_lock:
                        where, args = area_filter(conn, "l")
                        extra = (" OR (l.research_status='done' AND coalesce(l.email,'')='')" if b.get("missing_email") else "")
                        ids = [r["id"] for r in conn.execute(
                            "SELECT l.id FROM leads l WHERE (coalesce(l.research_status,'') IN ('','failed','paused')" + extra + ")"
                            + NOT_DEMO + where, args)]
                research_state["last_error"] = None
                queue_research(ids)
                return {"queued": len(ids), **research_status()}
        if parts[0] == "design":
            if method == "POST":
                ids = self.body().get("ids")
                with db_lock:
                    if not ids:
                        ids = [r["id"] for r in conn.execute(
                            "SELECT w.id FROM websites w JOIN leads l ON l.id=w.lead_id WHERE l.osm_id IS NOT NULL"
                            " AND coalesce(w.design_status,'') NOT IN ('queued','running','done')")]
                design_state["last_error"] = None
                queue_design(ids)
                return {"queued": len(ids)}
            with db_lock:
                counts = {r["s"]: r["n"] for r in conn.execute("SELECT coalesce(design_status,'') s, COUNT(*) n FROM websites GROUP BY 1")}
            return {**counts, "last_error": design_state["last_error"]}
        if parts[0] == "pitch" and method == "POST":
            res = pitch_all()
            return {**res, "summary": pitch_summary(res)}
        if parts[0] == "find-leads" and method == "POST":
            b = self.body()
            text = (b.get("text") or "").strip()
            out = hunt_leads(text, b.get("lat"), b.get("lng"), b.get("radius"))
            with db_lock:  # keep the Master Agent's chat in the loop
                ts = now()
                conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)",
                             ("master", "user", text or "Find new leads in my area", ts))
                conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)",
                             ("master", "assistant", out["summary"], ts))
                conn.commit()
            return out
        if parts[0] == "ai-status" and method == "GET":
            return {"claude_path": self.claude_path()}
        if parts[0] == "chat" and len(parts) == 2:
            key = parts[1]
            with db_lock:
                agent = conn.execute("SELECT * FROM agents WHERE key=?", (key,)).fetchone()
            if not agent:
                raise ApiError(404, "Agent not found")
            if method == "DELETE":
                with db_lock:
                    conn.execute("DELETE FROM chat_messages WHERE agent_key=?", (key,))
                    conn.commit()
                return {"ok": True}
            if method == "POST":
                message = (self.body().get("message") or "").strip()[:4000]
                if not message:
                    raise ApiError(400, "Type a message first")
                with db_lock:
                    history = rows(conn.execute(
                        "SELECT role,text FROM chat_messages WHERE agent_key=? ORDER BY id DESC LIMIT 12", (key,)))[::-1]
                    conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)", (key, "user", message, now()))
                    conn.execute("UPDATE agents SET status='working', task=?, updated_at=? WHERE key=? AND status!='working'",
                                 ("Chatting with you", now(), key))
                    conn.commit()
                if key in ("master", "design", "sales", "development") and PITCH_WORDS.search(message):
                    with db_lock:
                        agent_note("master", "design", "Build demo websites for every lead with an email")
                        agent_note("master", "sales", "Draft outreach emails for every lead with an email")
                        conn.commit()
                    reply = pitch_summary(pitch_all())
                    with db_lock:
                        cur = conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)",
                                           (key, "assistant", reply, now()))
                        conn.commit()
                        return dict(conn.execute("SELECT * FROM chat_messages WHERE id=?", (cur.lastrowid,)).fetchone())
                if key in ("master", "research", "lead_finder") and RESEARCH_WORDS.search(message):
                    with db_lock:
                        low = message.lower()
                        named = [r["id"] for r in conn.execute("SELECT id, business FROM leads") if len(r["business"]) > 3 and r["business"].lower() in low]
                        if not named:
                            where, args = area_filter(conn, "l")
                            named = [r["id"] for r in conn.execute(
                                "SELECT l.id FROM leads l WHERE (coalesce(l.research_status,'') IN ('','failed','paused') OR coalesce(l.email,'')='')"
                                " AND coalesce(l.research_status,'') NOT IN ('queued','running')" + NOT_DEMO + where, args)]
                        agent_note(key if key != "research" else "master", "research", f"Look up full details for {len(named)} businesses")
                        conn.commit()
                    research_state["last_error"] = None
                    if named:
                        queue_research(named)
                    reply = (f"On it. The **Research Agent** is looking up {len(named)} {'business' if len(named) == 1 else 'businesses'} on the web, one at a time: "
                             "owner, phone, email, address, hours, services, reviews and social pages. Each lead fills in as it finishes, "
                             "and you'll see it in the lead's **Business info** on the [Map](#map) or in [Leads](#leads). "
                             "This uses your Claude Pro limits, about one search session per business."
                             if named else "Every business in your area already has an email or is being looked up right now. Ask me about any of them by name.")
                    with db_lock:
                        cur = conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)",
                                           (key, "assistant", reply, now()))
                        conn.commit()
                        return dict(conn.execute("SELECT * FROM chat_messages WHERE id=?", (cur.lastrowid,)).fetchone())
                if key in ("master", "lead_finder") and wants_leads(message):
                    try:
                        out = hunt_leads(message)
                        reply = out["summary"]
                    except ApiError as e:
                        out, reply = {"found": 0}, f"I couldn't run the search: {e.message}"
                    with db_lock:
                        cur = conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)",
                                           (key, "assistant", reply, now()))
                        conn.commit()
                        msg = dict(conn.execute("SELECT * FROM chat_messages WHERE id=?", (cur.lastrowid,)).fetchone())
                    msg["leads_found"] = out.get("found", 0)
                    return msg
                prompt = agent_ai.build_prompt(dict(agent), self.snapshot(key, message), history, message)
                try:
                    reply = agent_ai.ask(self.claude_path(), prompt, str(DATA_DIR / "agent-chat"))
                except agent_ai.AIError as e:
                    with db_lock:
                        conn.execute("DELETE FROM chat_messages WHERE id=(SELECT MAX(id) FROM chat_messages WHERE agent_key=?)", (key,))
                        conn.commit()
                    raise ApiError(503, str(e))
                ts = now()
                with db_lock:
                    cur = conn.execute("INSERT INTO chat_messages (agent_key,role,text,created_at) VALUES (?,?,?,?)",
                                       (key, "assistant", reply, ts))
                    if key != "master":
                        conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                                     (key, "master", f"Answered a question from you", ts))
                    conn.commit()
                    return dict(conn.execute("SELECT * FROM chat_messages WHERE id=?", (cur.lastrowid,)).fetchone())
        if parts[0] == "settings":
            if method == "GET":
                key = self.stripe_key()
                with db_lock:
                    acct = conn.execute("SELECT value FROM settings WHERE key='stripe_account'").fetchone()
                return {"prices": get_prices(), "stripe": {"connected": bool(key), "mode": stripe_client.mode_of(key),
                                   "key_hint": (key[:8] + "…" + key[-4:]) if key else None,
                                   "account": acct["value"] if acct else None}}
            if method == "PUT" and "prices" in (b := self.body()):
                try:
                    p = {"setup": round(float(b["prices"]["setup"]), 2), "monthly": round(float(b["prices"]["monthly"]), 2)}
                except (TypeError, ValueError, KeyError):
                    raise ApiError(400, "Prices must be numbers")
                if p["setup"] < 0 or p["monthly"] < 0:
                    raise ApiError(400, "Prices can't be negative")
                with db_lock:
                    conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('prices',?)", (json.dumps(p),))
                    conn.commit()
                return {"ok": True, "prices": p}
            if method == "PUT":
                key = (b.get("stripe_secret_key") or "").strip()
                if not stripe_client.mode_of(key):
                    raise ApiError(400, "That doesn't look like a Stripe secret key. It should start with sk_test_ (or sk_live_).")
                try:
                    info = stripe_client.check_key(key)
                except stripe_client.StripeError as e:
                    raise ApiError(400, str(e))
                with db_lock:
                    conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('stripe_secret_key',?)", (key,))
                    conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('stripe_account',?)", (info["account"],))
                    conn.commit()
                return {"ok": True, **info}
            if method == "DELETE":
                with db_lock:
                    conn.execute("DELETE FROM settings WHERE key IN ('stripe_secret_key','stripe_account')")
                    conn.commit()
                return {"ok": True}

        if parts[0] == "payments":
            if method == "GET" and len(parts) == 1:
                with db_lock:
                    return rows(conn.execute(
                        "SELECT p.*, l.business, l.email, l.contact_name FROM payment_links p "
                        "LEFT JOIN leads l ON l.id=p.lead_id ORDER BY p.id DESC"))
            if method == "POST" and len(parts) == 1:
                b = self.body()
                key = self.stripe_key()
                try:
                    amount = float(b.get("amount"))
                except (TypeError, ValueError):
                    raise ApiError(400, "Amount must be a number")
                desc = (b.get("description") or "").strip() or ("Monthly website plan" if b.get("monthly") else "Website setup")
                with db_lock:
                    lead = conn.execute("SELECT * FROM leads WHERE id=?", (b.get("lead_id"),)).fetchone() if b.get("lead_id") else None
                try:
                    link = stripe_client.create_payment_link(
                        key, amount=amount, description=desc, monthly=bool(b.get("monthly")),
                        lead_id=lead["id"] if lead else None, customer_name=lead["business"] if lead else "")
                except stripe_client.StripeError as e:
                    raise ApiError(400, str(e))
                ts = now()
                with db_lock:
                    cur = conn.execute(
                        "INSERT INTO payment_links (lead_id,stripe_id,url,amount,monthly,description,mode,status,created_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        (lead["id"] if lead else None, link["stripe_id"], link["url"], amount, 1 if b.get("monthly") else 0,
                         desc, stripe_client.mode_of(key), "waiting", ts))
                    if lead:
                        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                                     (lead["id"], "payment", f"Payment link created: {desc}, ${amount:,.2f}{' per month' if b.get('monthly') else ''}.", ts))
                    conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                                 ("finance", "account", f"Payment link ready{' for ' + lead['business'] if lead else ''}", ts))
                    conn.commit()
                    return dict(conn.execute("SELECT * FROM payment_links WHERE id=?", (cur.lastrowid,)).fetchone()), 201
            if method == "POST" and parts[1:] == ["sync"]:
                key = self.stripe_key()
                with db_lock:
                    links = {r["stripe_id"]: dict(r) for r in conn.execute("SELECT * FROM payment_links")}
                if not links:
                    return {"added": 0, "total": 0}
                try:
                    paid = stripe_client.fetch_paid(key, set(links))
                except stripe_client.StripeError as e:
                    raise ApiError(400, str(e))
                added, total = 0, 0.0
                with db_lock:
                    for p in paid:
                        if conn.execute("SELECT 1 FROM stripe_payments WHERE object_id=?", (p["object_id"],)).fetchone():
                            continue
                        link = links[p["link_id"]]
                        lead = conn.execute("SELECT * FROM leads WHERE id=?", (link["lead_id"],)).fetchone() if link["lead_id"] else None
                        who = lead["business"] if lead else (p.get("email") or "a client")
                        category = "Monthly plan" if p["kind"] == "monthly" else (link["description"] or "Stripe payment")
                        cur = conn.execute(
                            "INSERT INTO transactions (kind,category,description,amount,date,lead_id) VALUES (?,?,?,?,?,?)",
                            ("income", category[:60], f"Paid on Stripe by {who}" + (" (test mode)" if link["mode"] == "test" else ""),
                             p["amount"], p["date"], link["lead_id"]))
                        conn.execute("INSERT INTO stripe_payments (object_id,link_id,transaction_id,created_at) VALUES (?,?,?,?)",
                                     (p["object_id"], p["link_id"], cur.lastrowid, now()))
                        conn.execute("UPDATE payment_links SET status='paid', paid_total=paid_total+? WHERE stripe_id=?",
                                     (p["amount"], p["link_id"]))
                        if lead:
                            ts = now()
                            conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                                         (lead["id"], "payment", f"Paid ${p['amount']:,.2f} on Stripe ({category}).", ts))
                            if p["kind"] == "monthly":
                                conn.execute("UPDATE leads SET monthly_fee=? WHERE id=?", (link["amount"], lead["id"]))
                            conn.execute("UPDATE leads SET stage='converted', has_website=1, updated_at=? WHERE id=?", (ts, lead["id"]))
                        conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                                     ("finance", "master", f"{who} paid ${p['amount']:,.2f} on Stripe", now()))
                        added += 1
                        total += p["amount"]
                    conn.commit()
                return {"added": added, "total": total}
            if method == "DELETE" and len(parts) == 2 and parts[1].isdigit():
                with db_lock:
                    conn.execute("DELETE FROM payment_links WHERE id=?", (int(parts[1]),))
                    conn.commit()
                return {"ok": True}
        raise ApiError(404, "Not found")

    # --- the API ---
    def api(self, method, path, q):
        parts = path.split("/")
        res, ident = parts[0], (int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None)
        sub = parts[2] if len(parts) > 2 else None

        if res == "inquiries" and method == "POST":
            b = self.body()
            name = (b.get("name") or "").strip()[:120]
            message = (b.get("message") or "").strip()[:4000]
            if not name or not message:
                raise ApiError(400, "Name and message are required")
            site = conn.execute("SELECT * FROM websites WHERE id=?", (b.get("website_id"),)).fetchone()
            if not site:
                raise ApiError(404, "Website not found")
            ts = now()
            contact = ", ".join(x for x in [(b.get("phone") or "").strip()[:40], (b.get("email") or "").strip()[:120]] if x)
            service = (b.get("service") or "").strip()[:120]
            text = f"Website message from {name}{' (' + contact + ')' if contact else ''}{' about ' + service if service else ''}: {message}"
            if site["lead_id"]:
                conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                             (site["lead_id"], "inquiry", text, ts))
                conn.execute("UPDATE leads SET updated_at=? WHERE id=?", (ts, site["lead_id"]))
            conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                         ("account", "master", f"New message from {name} on the {site['name']} website", ts))
            conn.commit()
            return {"ok": True}, 201

        if res == "reset" and method == "POST":
            b = self.body()
            if b.get("confirm") != "RESET" or b.get("mode") not in ("empty", "demo"):
                raise ApiError(400, "Type RESET to confirm")
            backup = reset_data(conn, b["mode"])
            return {"ok": True, "backup": backup}

        if res == "summary" and method == "GET":
            return summary(conn)

        if res == "leads":
            if method == "GET" and ident is None:
                loc = active_location(conn)
                sql = "SELECT l.*, (SELECT id FROM websites w WHERE w.lead_id=l.id LIMIT 1) website_id"
                args = []
                if loc:
                    sql += ", dist_mi(l.lat,l.lng,?,?) distance"
                    args += [loc["lat"], loc["lng"]]
                sql += " FROM leads l WHERE 1=1"
                if loc and q.get("area") != "all":
                    where, wargs = area_filter(conn, "l")
                    sql += where
                    args += wargs
                if q.get("stage"):
                    sql += " AND l.stage=?"
                    args.append(q["stage"])
                if q.get("q"):
                    sql += " AND (business LIKE ? OR city LIKE ? OR category LIKE ? OR contact_name LIKE ?)"
                    args += [f"%{q['q']}%"] * 4
                sql += " ORDER BY updated_at DESC, id DESC"
                return rows(conn.execute(sql, args))
            if method == "GET" and ident and not sub:
                lead = conn.execute("SELECT * FROM leads WHERE id=?", (ident,)).fetchone()
                if not lead:
                    raise ApiError(404, "Lead not found")
                out = dict(lead)
                out["activities"] = rows(conn.execute(
                    "SELECT * FROM activities WHERE lead_id=? ORDER BY created_at DESC, id DESC", (ident,)))
                out["websites"] = rows(conn.execute("SELECT * FROM websites WHERE lead_id=?", (ident,)))
                out["drafts"] = rows(conn.execute("SELECT * FROM drafts WHERE lead_id=?", (ident,)))
                return out
            if method == "POST" and ident is None:
                b = self.body()
                if not (b.get("business") or "").strip():
                    raise ApiError(400, "Business name is required")
                b.setdefault("stage", "discovered")
                b.setdefault("source", "Added by you")
                cols = [f for f in LEAD_FIELDS if f in b]
                ts = now()
                cur = conn.execute(
                    f"INSERT INTO leads ({','.join(cols)},created_at,updated_at) VALUES ({','.join('?' * len(cols))},?,?)",
                    [b[c] for c in cols] + [ts, ts])
                conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                             (cur.lastrowid, "note", "You added this lead.", ts))
                conn.commit()
                if b.get("lat") is None and (b.get("address") or b.get("city")):
                    geocode_lead_later(cur.lastrowid)
                return dict(conn.execute("SELECT * FROM leads WHERE id=?", (cur.lastrowid,)).fetchone()), 201
            if method == "PUT" and ident:
                b = self.body()
                old = conn.execute("SELECT * FROM leads WHERE id=?", (ident,)).fetchone()
                if not old:
                    raise ApiError(404, "Lead not found")
                if "stage" in b and b["stage"] not in STAGES:
                    raise ApiError(400, "Unknown stage")
                cols = [f for f in LEAD_FIELDS if f in b]
                if cols:
                    ts = now()
                    conn.execute(f"UPDATE leads SET {','.join(c + '=?' for c in cols)}, updated_at=? WHERE id=?",
                                 [b[c] for c in cols] + [ts, ident])
                    if any(k in b and (b[k] or "") != (old[k] or "") for k in ("address", "city")) and "lat" not in b:
                        geocode_lead_later(ident)
                    if "stage" in b and b["stage"] != old["stage"]:
                        conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                                     (ident, "stage", f"Moved from {STAGE_LABELS[old['stage']]} to {STAGE_LABELS[b['stage']]}.", ts))
                    conn.commit()
                return dict(conn.execute("SELECT * FROM leads WHERE id=?", (ident,)).fetchone())
            if method == "DELETE" and ident:
                conn.execute("DELETE FROM leads WHERE id=?", (ident,))
                conn.commit()
                return {"ok": True}
            if method == "POST" and ident and sub == "activities":
                b = self.body()
                text = (b.get("text") or "").strip()
                if not text:
                    raise ApiError(400, "Note text is required")
                ts = now()
                conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                             (ident, b.get("kind") or "note", text, ts))
                conn.execute("UPDATE leads SET updated_at=? WHERE id=?", (ts, ident))
                conn.commit()
                return {"ok": True}, 201

        if res == "websites":
            if method == "GET" and ident is None:
                where, args = area_filter(conn, "l")
                return rows(conn.execute(
                    "SELECT w.*, l.business, l.category, l.city, l.stage FROM websites w "
                    "LEFT JOIN leads l ON l.id=w.lead_id WHERE 1=1" + where + " ORDER BY w.updated_at DESC", args))
            if method == "POST" and ident is None:
                b = self.body()
                lead = conn.execute("SELECT * FROM leads WHERE id=?", (b.get("lead_id"),)).fetchone() if b.get("lead_id") else None
                name = (b.get("name") or (lead["business"] if lead else "")).strip()
                if not name:
                    raise ApiError(400, "Website name is required")
                ts = now()
                cur = conn.execute(
                    "INSERT INTO websites (lead_id,name,template,color,tagline,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (b.get("lead_id"), name, b.get("template") or "classic", b.get("color") or random.choice(SITE_COLORS),
                     b.get("tagline") or (TAGLINES.get(lead["category"]) if lead else ""), "draft", ts, ts))
                if lead:
                    if STAGES.index(lead["stage"]) < STAGES.index("demo"):
                        conn.execute("UPDATE leads SET stage='demo', updated_at=? WHERE id=?", (ts, lead["id"]))
                    conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                                 (lead["id"], "agent", "Demo website created.", ts))
                conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                             ("design", "development", f"Layout and colors ready for {name}", ts))
                conn.commit()
                return dict(conn.execute("SELECT * FROM websites WHERE id=?", (cur.lastrowid,)).fetchone()), 201
            if method == "PUT" and ident:
                b = self.body()
                cols = [f for f in SITE_FIELDS if f in b]
                if cols:
                    conn.execute(f"UPDATE websites SET {','.join(c + '=?' for c in cols)}, updated_at=? WHERE id=?",
                                 [b[c] for c in cols] + [now(), ident])
                    conn.commit()
                return dict(conn.execute("SELECT * FROM websites WHERE id=?", (ident,)).fetchone())
            if method == "DELETE" and ident:
                conn.execute("DELETE FROM websites WHERE id=?", (ident,))
                conn.commit()
                return {"ok": True}

        if res == "drafts":
            if method == "POST" and ident is None:
                b = self.body()
                if not (b.get("subject") or "").strip() or not (b.get("body") or "").strip():
                    raise ApiError(400, "Subject and message are required")
                cur = conn.execute("INSERT INTO drafts (lead_id,subject,body,status,created_at) VALUES (?,?,?,?,?)",
                                   (b.get("lead_id") or None, b["subject"].strip(), b["body"], "pending", now()))
                conn.commit()
                return {"id": cur.lastrowid}, 201
            if method == "DELETE" and ident:
                conn.execute("DELETE FROM drafts WHERE id=?", (ident,))
                conn.commit()
                return {"ok": True}
            if method == "GET":
                return rows(conn.execute(
                    "SELECT d.*, l.business, l.email, l.contact_name, (SELECT id FROM websites w WHERE w.lead_id=d.lead_id LIMIT 1) website_id"
                    " FROM drafts d LEFT JOIN leads l ON l.id=d.lead_id "
                    "ORDER BY d.status='pending' DESC, d.id DESC"))
            if method == "PUT" and ident:
                b = self.body()
                d = conn.execute("SELECT * FROM drafts WHERE id=?", (ident,)).fetchone()
                if not d:
                    raise ApiError(404, "Draft not found")
                status = b.get("status", d["status"])
                if status not in ("pending", "approved", "rejected"):
                    raise ApiError(400, "Unknown status")
                conn.execute("UPDATE drafts SET status=?, subject=?, body=? WHERE id=?",
                             (status, b.get("subject", d["subject"]), b.get("body", d["body"]), ident))
                ts = now()
                if status == "approved" and d["status"] != "approved":
                    conn.execute("UPDATE drafts SET approved_at=? WHERE id=?", (ts, ident))
                    conn.execute("UPDATE leads SET stage='contacted', updated_at=? WHERE id=? AND stage IN ('discovered','qualified','demo')",
                                 (ts, d["lead_id"]))
                    conn.execute("INSERT INTO activities (lead_id,kind,text,created_at) VALUES (?,?,?,?)",
                                 (d["lead_id"], "email", "You approved the outreach email.", ts))
                    conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                                 ("master", "sales", "CEO approved an outreach email", ts))
                pending = conn.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]
                if pending == 0:
                    conn.execute("UPDATE agents SET status='standby', task=NULL, progress=0 WHERE key='sales' AND status='awaiting_approval'")
                conn.commit()
                return dict(conn.execute("SELECT * FROM drafts WHERE id=?", (ident,)).fetchone())

        if res == "agents":
            if method == "GET" and ident is None and not parts[1:]:
                return rows(conn.execute("SELECT * FROM agents"))
            if method == "GET" and len(parts) == 3 and parts[2] == "detail":
                key = parts[1]
                a = conn.execute("SELECT * FROM agents WHERE key=?", (key,)).fetchone()
                if not a:
                    raise ApiError(404, "Agent not found")
                out = dict(a)
                out["default_instructions"] = agent_ai.DEFAULT_INSTRUCTIONS.get(key, "")
                out["tasks"] = rows(conn.execute(
                    "SELECT * FROM agent_tasks WHERE agent_key=? ORDER BY status='done', id DESC", (key,)))
                out["events"] = rows(conn.execute(
                    "SELECT * FROM agent_events WHERE from_agent=? OR to_agent=? ORDER BY id DESC LIMIT 60", (key, key)))
                out["chat"] = rows(conn.execute(
                    "SELECT * FROM chat_messages WHERE agent_key=? ORDER BY id DESC LIMIT 100", (key,)))[::-1]
                return out
            if method == "POST" and len(parts) > 1 and parts[1] == "simulate":
                return simulate_step(conn)
            if method == "PUT" and len(parts) > 1:
                key = parts[1]
                b = self.body()
                old = conn.execute("SELECT * FROM agents WHERE key=?", (key,)).fetchone()
                if not old:
                    raise ApiError(404, "Agent not found")
                status = b.get("status", old["status"])
                if status not in ("working", "standby", "awaiting_approval", "paused"):
                    raise ApiError(400, "Unknown status")
                if "task" in b:
                    task = (b.get("task") or "").strip() or None
                elif status != old["status"]:
                    task = "Activated by you" if status == "working" else None
                else:
                    task = old["task"]
                if "progress" in b:
                    progress = max(0, min(100, int(b.get("progress") or 0)))
                elif status != old["status"]:
                    progress = 5 if status == "working" else 0
                else:
                    progress = old["progress"]
                color = b.get("color", old["color"])
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", color or ""):
                    raise ApiError(400, "Color must look like #6366f1")
                name = (b.get("name") or old["name"]).strip()
                role = (b.get("role") or old["role"]).strip()
                if "instructions" in b:
                    conn.execute("UPDATE agents SET instructions=? WHERE key=?", ((b.get("instructions") or "").strip(), key))
                manual_until[key] = datetime.now().timestamp() + MANUAL_HOLD_SECONDS
                conn.execute("UPDATE agents SET name=?, role=?, color=?, status=?, task=?, progress=?, updated_at=? WHERE key=?",
                             (name, role, color, status, task, progress, now(), key))
                if status == "working" and old["status"] != "working" and key != "master":
                    conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                                 ("master", key, "Activated on your request", now()))
                conn.commit()
                return dict(conn.execute("SELECT * FROM agents WHERE key=?", (key,)).fetchone())

        if res == "agent-tasks":
            if method == "POST" and ident is None:
                b = self.body()
                title = (b.get("title") or "").strip()
                if not title or not conn.execute("SELECT 1 FROM agents WHERE key=?", (b.get("agent_key"),)).fetchone():
                    raise ApiError(400, "Task title and agent are required")
                ts = now()
                cur = conn.execute("INSERT INTO agent_tasks (agent_key,title,status,created_at,updated_at) VALUES (?,?,?,?,?)",
                                   (b["agent_key"], title, b.get("status") or "todo", ts, ts))
                conn.execute("INSERT INTO agent_events (from_agent,to_agent,message,created_at) VALUES (?,?,?,?)",
                             ("master", b["agent_key"], f"New task: {title}", ts))
                conn.commit()
                return {"id": cur.lastrowid}, 201
            if method == "PUT" and ident:
                b = self.body()
                old = conn.execute("SELECT * FROM agent_tasks WHERE id=?", (ident,)).fetchone()
                if not old:
                    raise ApiError(404, "Task not found")
                status = b.get("status", old["status"])
                if status not in ("todo", "doing", "done"):
                    raise ApiError(400, "Unknown status")
                title = (b.get("title") or old["title"]).strip()
                conn.execute("UPDATE agent_tasks SET title=?, status=?, updated_at=? WHERE id=?", (title, status, now(), ident))
                if status == "done" and old["status"] != "done":
                    conn.execute("UPDATE agents SET tasks_done=tasks_done+1 WHERE key=?", (old["agent_key"],))
                conn.commit()
                return {"ok": True}
            if method == "DELETE" and ident:
                conn.execute("DELETE FROM agent_tasks WHERE id=?", (ident,))
                conn.commit()
                return {"ok": True}

        if res == "events" and method == "GET":
            after = int(q.get("after") or 0)
            return rows(conn.execute("SELECT * FROM agent_events WHERE id>? ORDER BY id DESC LIMIT 40", (after,)))

        if res == "finance" and method == "GET":
            out = finance_summary(conn)
            out["transactions"] = rows(conn.execute(
                "SELECT t.*, l.business FROM transactions t LEFT JOIN leads l ON l.id=t.lead_id ORDER BY date DESC, id DESC"))
            return out

        if res == "transactions":
            def clean(b):
                try:
                    amount = float(b.get("amount"))
                except (TypeError, ValueError):
                    raise ApiError(400, "Amount must be a number")
                if b.get("kind") not in ("income", "expense") or amount <= 0:
                    raise ApiError(400, "Pick income or expense and a positive amount")
                d = b.get("date") or date.today().isoformat()
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
                    raise ApiError(400, "Date must look like 2026-11-29")
                return (b["kind"], (b.get("category") or "Other").strip(), b.get("description") or "", amount, d, b.get("lead_id") or None)
            if method == "POST":
                cur = conn.execute("INSERT INTO transactions (kind,category,description,amount,date,lead_id) VALUES (?,?,?,?,?,?)",
                                   clean(self.body()))
                conn.commit()
                return {"id": cur.lastrowid}, 201
            if method == "PUT" and ident:
                conn.execute("UPDATE transactions SET kind=?,category=?,description=?,amount=?,date=?,lead_id=? WHERE id=?",
                             clean(self.body()) + (ident,))
                conn.commit()
                return {"ok": True}
            if method == "DELETE" and ident:
                conn.execute("DELETE FROM transactions WHERE id=?", (ident,))
                conn.commit()
                return {"ok": True}

        if res == "activities" and ident:
            if method == "PUT":
                text = (self.body().get("text") or "").strip()
                if not text:
                    raise ApiError(400, "Note text is required")
                conn.execute("UPDATE activities SET text=? WHERE id=?", (text, ident))
                conn.commit()
                return {"ok": True}
            if method == "DELETE":
                conn.execute("DELETE FROM activities WHERE id=?", (ident,))
                conn.commit()
                return {"ok": True}

        raise ApiError(404, "Not found")


conn = None


def main():
    global conn
    reset = "--reset" in sys.argv
    port = PORT
    for a in sys.argv[1:]:
        if a.startswith("--port="):
            port = int(a.split("=", 1)[1])
    conn = init_db(reset=reset)
    waiting = [r["id"] for r in conn.execute("SELECT id FROM leads WHERE research_status='queued'")]
    if waiting:  # pick up research that was still waiting when the app last stopped
        queue_research(waiting)
    threading.Thread(target=safe_check_known_websites, daemon=True).start()
    redo = [r["id"] for r in conn.execute("SELECT id FROM websites WHERE design_status IN ('queued','running','paused')")]
    if not conn.execute("SELECT 1 FROM settings WHERE key='impeccable_rebuild'").fetchone():
        # once: rebuild the demos made with the old template, this time designed with Impeccable
        redo += [r["id"] for r in conn.execute(
            "SELECT w.id FROM websites w JOIN leads l ON l.id=w.lead_id WHERE w.built_dir IS NULL AND w.design_status='done'"
            " AND l.osm_id IS NOT NULL AND coalesce(l.email,'')!=''")]
        conn.execute("UPDATE websites SET design_status='queued' WHERE id IN (%s)" % ",".join(str(i) for i in redo) if redo else "SELECT 1")
        conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('impeccable_rebuild','1')")
        conn.commit()
    if redo:  # finish tailoring websites that were waiting when the app last stopped
        queue_design(redo)
    threading.Thread(target=followup_loop, daemon=True).start()
    server = ThreadingHTTPServer((HOST, port), Handler)
    url = f"http://localhost:{port}"
    print(f"\n  WebTheory Command Center is running at {url}")
    print("  Press Control+C to stop.\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. See you soon!")


if __name__ == "__main__":
    main()
