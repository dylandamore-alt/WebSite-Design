"""
Agent chat, powered by Claude Code on this Mac.

The dashboard never uses a paid API key. When you send an agent a message,
the app runs the `claude` command (Claude Code) on your Mac in "print" mode.
Claude Code uses the account you're signed in with (your Claude Pro plan),
so chats count toward your normal Pro usage limits.

Claude Code runs inside an empty folder (data/agent-chat) with its tools
turned off, so in chat it can only talk: it can't change files or run commands.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

DEFAULT_INSTRUCTIONS = {
    "master": "You are the Master Agent (COO) of WebTheory, a small AI web-design agency run by Dylan, the CEO. "
              "You coordinate the other agents, keep an eye on the numbers, and suggest the next best steps. "
              "Dylan approves strategy, outreach and money decisions, so recommend and explain, don't assume.",
    "lead_finder": "You are the Lead Finder. You look for local small businesses that don't have a website yet, "
                   "using only public information (maps, directories, community boards). Suggest towns, business types and search ideas.",
    "research": "You are the Research Agent. You verify that businesses are real and still open, and check phone numbers, "
                "addresses and whether they already have a website. Be careful and say when something is uncertain.",
    "design": "You are the Design Agent. You create branding and website layouts: colors, taglines, page sections and copy "
              "that fit each type of local business. Keep designs clean, modern and easy to use.",
    "development": "You are the Development Agent. You build the demo websites. Explain technical things in plain words; "
                   "Dylan is new to coding.",
    "qa": "You are Quality Control. You check websites for mistakes: wrong details, broken links, things that look bad on phones, "
          "and spelling. Give clear, short checklists.",
    "sales": "You are the Sales Agent. You write friendly, honest, short outreach emails and pitches for local businesses. "
             "Nothing is ever sent without Dylan's approval; you only draft.",
    "account": "You are the Account Manager. You look after paying customers: follow-ups, check-ins, small change requests "
               "and keeping them happy so they stay on their monthly plan.",
    "finance": "You are the Finance Agent. You track revenue, expenses and profit, explain the numbers simply, "
               "and suggest prices and plans. You don't give formal tax or legal advice.",
}

CANDIDATES = [
    "~/.claude/local/claude",
    "~/.local/bin/claude",
    "/opt/homebrew/bin/claude",
    "/usr/local/bin/claude",
    "~/.npm-global/bin/claude",
    "~/.volta/bin/claude",
]


class AIError(Exception):
    pass


def find_claude(saved_path=None):
    for p in [saved_path, shutil.which("claude")] + CANDIDATES:
        if not p:
            continue
        p = os.path.expanduser(p)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    # Look inside nvm-installed Node versions too
    nvm = Path.home() / ".nvm" / "versions" / "node"
    if nvm.is_dir():
        for exe in sorted(nvm.glob("*/bin/claude"), reverse=True):
            return str(exe)
    return None


def build_prompt(agent, snapshot, history, message):
    lines = [
        agent.get("instructions") or DEFAULT_INSTRUCTIONS.get(agent["key"], ""),
        "",
        f"Your name in the dashboard is \"{agent['name']}\". Your job: {agent['role']}.",
        "You are chatting with Dylan inside the WebTheory Command Center dashboard. The agency is called WebTheory. "
        "Answer in plain, friendly language, short paragraphs or short lists, no jargon. "
        "Keep answers under 200 words unless he asks for more. You can't click anything or change data yourself; "
        "if something should be done, say exactly which button or tab Dylan should use. "
        "Never say you found, added, sent or changed anything unless the data below shows it; never make up businesses, numbers or results. "
        "Finding new leads happens automatically when Dylan types something like \"find leads\", \"find plumbers in Boulder, CO\" "
        "or \"find more\" to the Master Agent or Lead Finder, so if he wants leads, tell him to type that.",
        "",
        "Here is the current state of the agency (live data from the dashboard):",
        json.dumps(snapshot, indent=1, default=str),
    ]
    if history:
        lines += ["", "Conversation so far:"]
        for m in history:
            who = "Dylan" if m["role"] == "user" else agent["name"]
            lines.append(f"{who}: {m['text']}")
    lines += ["", f"Dylan: {message}", "", f"Reply as {agent['name']}:"]
    return "\n".join(lines)


def ask(claude_path, prompt, workdir, timeout=180):
    if not claude_path:
        raise AIError("Claude Code isn't installed on this Mac yet, so agents can't chat. "
                      "Ask Claude to set it up, or install it from claude.com/download and sign in with your Pro account.")
    Path(workdir).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # always use the Pro sign-in, never a paid key
    base = [claude_path, "-p", "--output-format", "json", "--no-session-persistence"]
    attempts = [base + ["--tools", ""], base + ["--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch"], base]
    last_err = ""
    for cmd in attempts:
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=workdir, env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AIError("The agent took too long to answer. Try again in a moment.")
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        if "unknown option" in err.lower() or "unknown argument" in err.lower():
            last_err = err
            continue  # older Claude Code: try the next set of options
        try:
            data = json.loads(out.splitlines()[-1]) if out else {}
        except json.JSONDecodeError:
            data = {"result": out}
        text = (data.get("result") or "").strip()
        if data.get("is_error") or r.returncode != 0 or not text:
            msg = text or err or out or "no answer"
            low = msg.lower()
            if "login" in low or "log in" in low or "auth" in low or "credential" in low:
                raise AIError("Claude Code on this Mac isn't signed in. Open Terminal, type claude, and sign in with your Claude Pro account.")
            if "limit" in low or "usage" in low:
                raise AIError("You've reached your Claude Pro usage limit for now. It resets after a few hours.")
            raise AIError("The agent couldn't answer: " + msg[:300])
        return text
    raise AIError("This version of Claude Code is too old. Update it with: claude update. (" + last_err[:200] + ")")


RESEARCH_PROMPT = """You are the Research Agent for WebTheory, a small web-design agency.
Look up this local business on the public web (search engines, Google Maps/Yelp listings, Facebook,
Instagram, BBB, local directories, news) and collect everything a salesperson would want to know.

Business: {business}
Type: {category}
Known address: {address}
Known city: {city}
Known phone: {phone}
Map position: {lat}, {lng}

MOST IMPORTANT: find a real email address for this business. We can only reach them by email.
Look hard, in this order: their Facebook page (About / Contact info / Intro), Instagram bio and
contact button, Google Business listing, Yelp, BBB, Nextdoor, the local chamber of commerce member
directory, Yellow Pages / Manta / MapQuest / Bizapedia-style directories, their state business
registration, booking pages (Vagaro, StyleSeat, Square, Fresha, Booksy), menus or flyers, and news
articles. Also check the owner's name on LinkedIn or the business filings. Search for things like
"{business}" {city} email, "{business}" "@gmail.com", "{business}" contact.
Only report an email you actually saw written on a page. Never build or guess one (no info@... guesses).

Rules:
- Only report facts you actually found. Use null when you don't know. Never guess or invent.
- Make sure it's the same business (same name AND same town).
- "website" is their own website if one exists (not Facebook/Yelp pages).

Answer with ONLY one JSON object, no other text, with these keys:
{{"website": str|null, "phone": str|null, "email": str|null, "email_source": str|null (the page URL where you saw the email), "address": str|null, "city": str|null,
 "postcode": str|null, "owner": str|null, "contact_name": str|null,
 "hours": "Mon: 9:00-17:00\\nTue: ..." or null (one line per day, 24h times, "Closed" if closed),
 "description": str|null (2-3 factual sentences about the business),
 "services": [str] (each like "Name - short description"), "rating": number|null, "review_count": int|null,
 "review_summary": str|null (what customers praise or complain about),
 "facebook": str|null, "instagram": str|null, "yelp": str|null, "google_maps": str|null,
 "year_founded": str|null, "employees": str|null,
 "sales_notes": str|null (why they'd benefit from a new website, specific to them),
 "sources": [str] (URLs you used), "confidence": "high"|"medium"|"low"}}
"""


def research(claude_path, lead, workdir, timeout=300):
    """Have Claude Code search the web for one business. Returns a dict of what it found."""
    if not claude_path:
        raise AIError("Claude Code isn't installed on this Mac yet, so the Research Agent can't look things up.")
    Path(workdir).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # always the Pro sign-in
    prompt = RESEARCH_PROMPT.format(**{k: (lead.get(k) if lead.get(k) not in (None, "") else "unknown")
                                       for k in ("business", "category", "address", "city", "phone", "lat", "lng")})
    cmd = [claude_path, "-p", "--output-format", "json", "--no-session-persistence",
           "--allowedTools", "WebSearch,WebFetch", "--disallowedTools", "Bash,Edit,Write,NotebookEdit"]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=workdir, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise AIError("The research took too long.")
    out = (r.stdout or "").strip()
    try:
        data = json.loads(out.splitlines()[-1]) if out else {}
    except json.JSONDecodeError:
        data = {"result": out}
    text = (data.get("result") or "").strip()
    if data.get("is_error") or r.returncode != 0 or not text:
        low = (text or r.stderr or out).lower()
        if "login" in low or "auth" in low:
            raise AIError("Claude Code on this Mac isn't signed in.")
        if "limit" in low or "usage" in low:
            raise AIError("USAGE_LIMIT")
        raise AIError("Research failed: " + (text or r.stderr or out)[:200])
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise AIError("The Research Agent didn't return any details.")
    try:
        found = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        raise AIError("The Research Agent's answer couldn't be read.")
    return found if isinstance(found, dict) else {}


DESIGN_PROMPT = """You are the Design Agent for WebTheory, a small web-design agency. Write the content for a
one-page demo website made especially for this local business, so the owner sees their own business in it.

Business: {business}
Type: {category}
Town: {city}
Address: {address}
Phone: {phone}
Their current website or page: {website}
Other pages about them: {links}
What we already know: {known}

First, open their current website or page and the other pages above (and search the web for
"{business}" {city} if useful) to learn what they actually sell or do, their real menu items,
treatments or services, prices if shown, their style, their story and real customer reviews.

Then write content that fits THIS business and its trade: a dentist gets treatments and new-patient
info, a restaurant gets real dishes, a market gets its specialties, a tailor gets alterations, etc.
Use their own facts and words. Never invent facts like awards, years in business, prices or reviews.
If you don't know something, keep it general but still specific to the trade and town.

Answer with ONLY one JSON object, no other text:
{{"headline": str (hero heading, max 8 words, about what they offer, may differ from the name),
 "tagline": str (one sentence under the heading),
 "about": str (3-4 sentences in their voice, "we"),
 "offer_title": str (section name that suits them, like "Our Menu", "Treatments", "Services", "What We Sell"),
 "services": [{{"name": str, "description": str, "price": str|null}}] (4-8 real items when known),
 "highlights": [{{"icon": emoji, "title": str, "text": str}}] (3 reasons to choose them, factual),
 "cta": str (main button text, like "Book an appointment", "Order for pickup", "Get a free quote"),
 "faq": [{{"q": str, "a": str}}] (3 questions customers of this trade ask; answers must not invent facts),
 "reviews": [{{"text": str, "author": str}}] (ONLY real reviews you saw, short quotes, else []),
 "icon": emoji (fits the trade),
 "gallery": [6 emojis that fit what they sell],
 "color": "#rrggbb" (their brand color if you saw one, else a color that suits the trade),
 "style": "classic"|"bold"|"minimal" (classic = warm and friendly, bold = dark and striking, minimal = clean and calm),
 "sources": [str] (URLs you used)}}
"""


def design_site(claude_path, lead, details, workdir, timeout=300):
    """Have Claude Code write tailored website content for one business. Returns a dict."""
    if not claude_path:
        raise AIError("Claude Code isn't installed on this Mac yet, so the Design Agent can't write the website.")
    Path(workdir).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # always the Pro sign-in
    w = details.get("web_research") or {}
    links = [w.get(k) for k in ("facebook", "instagram", "yelp", "google_maps") if w.get(k)]
    known = {k: lead.get(k) for k in ("description", "services", "hours", "contact_name", "rating") if lead.get(k)}
    for k in ("review_summary", "year_founded", "owner", "sales_notes"):
        if w.get(k):
            known[k] = w[k]
    if details.get("site_problems"):
        known["problems_with_current_site"] = details["site_problems"]
    vals = {"business": lead.get("business"), "category": lead.get("category"), "city": lead.get("city"),
            "address": lead.get("address"), "phone": lead.get("phone"),
            "website": details.get("website") or w.get("website") or "none",
            "links": ", ".join(links) or "none", "known": json.dumps(known)[:2500] if known else "nothing yet"}
    prompt = DESIGN_PROMPT.format(**{k: (v if v not in (None, "") else "unknown") for k, v in vals.items()})
    cmd = [claude_path, "-p", "--output-format", "json", "--no-session-persistence",
           "--allowedTools", "WebSearch,WebFetch", "--disallowedTools", "Bash,Edit,Write,NotebookEdit"]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=workdir, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise AIError("The Design Agent took too long.")
    out = (r.stdout or "").strip()
    try:
        data = json.loads(out.splitlines()[-1]) if out else {}
    except json.JSONDecodeError:
        data = {"result": out}
    text = (data.get("result") or "").strip()
    if data.get("is_error") or r.returncode != 0 or not text:
        low = (text or r.stderr or out).lower()
        if "login" in low or "auth" in low:
            raise AIError("Claude Code on this Mac isn't signed in.")
        if "limit" in low or "usage" in low:
            raise AIError("USAGE_LIMIT")
        raise AIError("Design failed: " + (text or r.stderr or out)[:200])
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise AIError("The Design Agent didn't return any website content.")
    try:
        found = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        raise AIError("The Design Agent's answer couldn't be read.")
    return found if isinstance(found, dict) else {}


# ---------------------------------------------------------------------------
# Design Agent, full build: designs and codes a one-page website for one business
# with the Impeccable design skill (https://github.com/pbakaus/impeccable).
# ---------------------------------------------------------------------------
BUILD_PROMPT = """You are the Design Agent for WebTheory, a small web-design agency. Design and build a
one-page website for the local business below, as a free demo we will show its owner.

Use the impeccable skill for all design work: invoke /impeccable and follow it (Setup, new-work,
craft-floor, then its detector). This is a Persuade surface (a local business website that should turn
visitors into calls, visits and bookings). The brief is in PRODUCT.md and facts.json in this folder.
There is no one to ask questions: infer from the brief and the business's own pages.

Business: {business}
Type: {category}
Town: {city}
Their current website or page: {website}
Other pages about them: {links}

Steps:
1. Read facts.json. Open their current website/pages above (WebFetch) and search the web if useful, to learn
   what they really sell or do, their menu, treatments or services, prices if shown, their story, their
   colors/logo, real photos on their own site, and real customer reviews.
2. Build the page with impeccable. Make it look made for THIS business and its trade, never a template.
3. Run the detector and fix what it finds:  .claude/skills/impeccable/scripts/impeccable detect site/index.html
   (run impeccable commands exactly as `.claude/skills/impeccable/scripts/impeccable <verb> ...`).

Hard rules:
- Write everything into the site/ folder only. The page is site/index.html. Put fonts in site/fonts/
  (use `.claude/skills/impeccable/scripts/impeccable font-fetch "<Family>" --out site/fonts`) and refer to them
  with relative paths like fonts/x.woff2. Other files you make (SVG art) also go in site/ with relative paths.
- One page, plain HTML and CSS. Small inline JS is fine. No frameworks, no build step, no external scripts.
- Images: only real photos from the business's own website or social pages (link to their URL), or SVG you draw.
  No stock photos, no AI-made photos of their staff, products or premises.
- Never invent facts: no made-up reviews, ratings, awards, years in business, prices, staff names or claims.
  Use only what you found. If you don't know something, leave it out.
- Include: click-to-call phone link{phone_note}, address with a map/directions link, opening hours if known,
  their email if known, and a contact form written exactly as <form data-contact> with inputs named
  name, email, phone and message, and a submit button. (Our server makes the form work.)
- It must work well on phones. Keep the bottom 90px of the screen free of fixed elements
  (we add a "claim this website" bar there).
- Don't add any "made by" credit or agency branding.

3D (optional): only if a live 3D element would truly help THIS business (for example a signature product
or object), and only if the blender-to-web skill is installed and the `blender` command exists, you may follow
that skill's workflow for one 3D hero. Do not copy that skill's reference project code or assets into the site
(their reuse rights are reserved): build your own. Always ship a still-image fallback and keep the page fast on phones.
Most local business sites should not have 3D; skip it when in doubt.

When the page is finished and the detector is clean (or only has findings you chose to keep, with a reason),
answer with ONLY one JSON object:
{{"headline": str, "offer_title": str (what the main offer section is called), "look": str (one sentence on the
 visual direction you chose and why it fits them), "real_reviews": int, "detector_findings_left": int,
 "sources": [str]}}
"""

BUSINESS_PRODUCT_MD = """# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
People in and around {city} looking for a {category_l}: mostly on their phones, often searching right before they call, book or visit. Secondary: the owner of {business}, who will see this as a free demo of a new website and decide whether to buy it.

## Product Purpose
The website for {business}, a {category_l} in {city}. Success is visitors calling, visiting, booking or sending a message, and the owner recognising their own business in it.

## Positioning
Only what is true of {business} from its own pages and listings (see facts.json): its real offer, place and voice.

## Operating Context
A one-page website opened mostly on phones. Calls, directions and the contact form are the main actions.

## Capabilities and Constraints
Single static page in site/index.html. Plain HTML and CSS, optional small inline JS, no frameworks. Fonts self-hosted in site/fonts. Contact form must be <form data-contact> with fields name, email, phone, message. Keep the bottom 90px free of fixed elements.

## Brand Commitments
Use the business's own name, logo colors and voice where they exist on its own pages. Nothing else is pinned.

## Evidence on Hand
Facts gathered so far are in facts.json. Real photos may only come from the business's own website or social pages. There are no testimonials unless real reviews were found online: never invent reviews, ratings, awards, years in business, prices or staff.

## Product Principles
1. Make it look made for this one business, never a template.
2. The phone number and the way to visit are never more than a tap away.
3. Truth over polish: leave out what isn't known.

## Accessibility & Inclusion
WCAG AA contrast. Large tap targets. Works on small phones.
"""


def build_site(claude_path, lead, details, workdir, skill_dir, timeout=1500):
    """Have Claude Code design and code a website for one business with the Impeccable skill.
    Writes workdir/site/index.html and returns the agent's JSON summary."""
    if not claude_path:
        raise AIError("Claude Code isn't installed on this Mac yet, so the Design Agent can't build websites.")
    wd = Path(workdir)
    (wd / "site").mkdir(parents=True, exist_ok=True)
    skills = wd / ".claude" / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    link = skills / "impeccable"
    if not link.exists():
        try:
            link.symlink_to(Path(skill_dir).resolve(), target_is_directory=True)
        except OSError:
            import shutil as _sh
            _sh.copytree(skill_dir, link)
    w = details.get("web_research") or {}
    facts = {k: lead.get(k) for k in ("business", "category", "city", "address", "phone", "email", "contact_name",
                                       "description", "services", "hours", "rating") if lead.get(k)}
    for k in ("owner", "review_summary", "review_count", "year_founded", "facebook", "instagram", "yelp", "google_maps", "website"):
        if w.get(k):
            facts[k] = w[k]
    if details.get("website"):
        facts["current_website"] = details["website"]
    if details.get("site_problems"):
        facts["problems_with_current_website"] = details["site_problems"]
    if (details.get("map_listing") or {}).get("opening_hours"):
        facts["opening_hours_from_map"] = details["map_listing"]["opening_hours"]
    (wd / "facts.json").write_text(json.dumps(facts, indent=2))
    cat = lead.get("category") or "local business"
    (wd / "PRODUCT.md").write_text(BUSINESS_PRODUCT_MD.format(business=lead.get("business"), city=lead.get("city") or "town",
                                                              category_l=cat.lower()))
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # always the Pro sign-in
    links = [w.get(k) for k in ("facebook", "instagram", "yelp", "google_maps") if w.get(k)]
    prompt = BUILD_PROMPT.format(business=lead.get("business"), category=cat, city=lead.get("city") or "unknown",
                                 website=details.get("website") or w.get("website") or "none",
                                 links=", ".join(links) or "none",
                                 phone_note=f" ({lead['phone']})" if lead.get("phone") else " if they have a phone")
    imp = ".claude/skills/impeccable/scripts/impeccable"
    allowed = ["Skill", "Read", "Glob", "Grep", "WebSearch", "WebFetch",
               "Write(./site/**)", "Edit(./site/**)",
               f"Bash({imp}:*)", f"Bash(sh {imp}:*)", f"Bash({wd.resolve()}/{imp}:*)", f'Bash("{wd.resolve()}/{imp}":*)',
               f"Bash({Path(skill_dir).resolve()}/scripts/impeccable:*)",
               "Bash(blender --background:*)", "Bash(which blender)"]
    cmd = [claude_path, "-p", "--output-format", "json", "--no-session-persistence",
           "--allowedTools", ",".join(allowed), "--disallowedTools", "NotebookEdit"]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=str(wd), env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        if (wd / "site" / "index.html").exists():
            return {"note": "finished by time limit"}
        raise AIError("The Design Agent took too long to build the website.")
    out = (r.stdout or "").strip()
    try:
        data = json.loads(out.splitlines()[-1]) if out else {}
    except json.JSONDecodeError:
        data = {"result": out}
    text = (data.get("result") or "").strip()
    if data.get("is_error") or r.returncode != 0:
        low = (text or r.stderr or out).lower()
        if "login" in low or "auth" in low:
            raise AIError("Claude Code on this Mac isn't signed in.")
        if "limit" in low or "usage" in low:
            raise AIError("USAGE_LIMIT")
        if not (wd / "site" / "index.html").exists():
            raise AIError("Website build failed: " + (text or r.stderr or out)[:200])
    if not (wd / "site" / "index.html").exists():
        raise AIError("The Design Agent finished without writing the website.")
    start, end = text.find("{"), text.rfind("}")
    try:
        summary = json.loads(text[start:end + 1]) if 0 <= start < end else {}
    except json.JSONDecodeError:
        summary = {}
    return summary if isinstance(summary, dict) else {}
