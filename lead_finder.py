"""
Lead Finder: searches a map area for real local businesses that need a website:
no website at all, only a Facebook/Instagram page, or an old, broken website.

  * The data comes from OpenStreetMap through its free Overpass service.
    No account, no API key and no cost.
  * Chains (anything tagged with a brand) are skipped: they already have websites.
  * Business websites are opened directly (free) to see if they're out of date,
    and any email written on them is collected.
  * Each result comes back with its name, type, address, phone, opening hours,
    map position and a short list of reasons it's a good lead.
"""

import json
import os
import re
import urllib.parse
import urllib.request

import geo
import site_check

# Free public map search servers; if one is busy the next is tried.
OVERPASS = ([os.environ["OVERPASS_URL"]] if os.environ.get("OVERPASS_URL") else
            ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
             "https://maps.mail.ru/osm/tools/overpass/api/interpreter"])
MAX_SEARCH_MILES = 25

# Friendly names for OpenStreetMap tags.
LABELS = {
    "shop": {"bakery": "Bakery", "hairdresser": "Hair Salon", "beauty": "Beauty Salon", "florist": "Florist",
             "car_repair": "Auto Repair", "pet_grooming": "Pet Grooming", "pet": "Pet Store", "clothes": "Clothing Store",
             "butcher": "Butcher", "deli": "Deli", "tattoo": "Tattoo Studio", "bicycle": "Bike Shop", "jewelry": "Jeweler",
             "furniture": "Furniture Store", "hardware": "Hardware Store", "massage": "Massage", "nails": "Nail Salon",
             "tyres": "Tire Shop", "laundry": "Laundromat", "dry_cleaning": "Dry Cleaner", "gift": "Gift Shop",
             "convenience": "Convenience Store", "alcohol": "Liquor Store", "books": "Bookstore", "optician": "Optician"},
    "amenity": {"restaurant": "Restaurant", "cafe": "Cafe", "fast_food": "Takeout", "bar": "Bar", "pub": "Pub",
                "dentist": "Dentist", "veterinary": "Veterinarian", "car_wash": "Car Wash", "childcare": "Childcare",
                "ice_cream": "Ice Cream", "doctors": "Doctor's Office", "clinic": "Clinic", "pharmacy": "Pharmacy",
                "driving_school": "Driving School", "kindergarten": "Preschool"},
    "craft": {"plumber": "Plumbing", "electrician": "Electrician", "hvac": "Heating & Cooling", "roofer": "Roofing",
              "carpenter": "Carpentry", "gardener": "Landscaping", "painter": "Painting", "builder": "Contractor",
              "photographer": "Photography", "locksmith": "Locksmith", "tailor": "Tailor", "brewery": "Brewery",
              "caterer": "Catering", "cleaning": "Cleaning"},
    "office": {"lawyer": "Law Office", "accountant": "Accountant", "insurance": "Insurance", "estate_agent": "Real Estate",
               "tax_advisor": "Tax Advisor", "architect": "Architect"},
    "leisure": {"fitness_centre": "Gym", "dance": "Dance Studio"},
    "healthcare": {"physiotherapist": "Physical Therapy", "chiropractor": "Chiropractor", "dentist": "Dentist"},
}
AMENITIES = "|".join(LABELS["amenity"])
OFFICES = "|".join(LABELS["office"])

# Words you might type, and the OpenStreetMap tags they mean.
KEYWORDS = [
    (r"plumb", [("craft", "plumber")]),
    (r"electric", [("craft", "electrician")]),
    (r"hvac|heating|air ?condition", [("craft", "hvac")]),
    (r"roof", [("craft", "roofer")]),
    (r"landscap|lawn|garden", [("craft", "gardener")]),
    (r"contractor|builder|construction|handyman|carpent", [("craft", "builder"), ("craft", "carpenter")]),
    (r"paint", [("craft", "painter")]),
    (r"clean", [("craft", "cleaning"), ("shop", "dry_cleaning")]),
    (r"locksmith", [("craft", "locksmith")]),
    (r"photograph", [("craft", "photographer")]),
    (r"restaurant|diner|food|eat", [("amenity", "restaurant"), ("amenity", "fast_food")]),
    (r"cafe|coffee", [("amenity", "cafe")]),
    (r"bakery|bakeries|bake", [("shop", "bakery")]),
    (r"bar\b|bars\b|pub", [("amenity", "bar"), ("amenity", "pub")]),
    (r"barber|hair|salon", [("shop", "hairdresser")]),
    (r"beauty|spa|nail", [("shop", "beauty"), ("shop", "nails")]),
    (r"auto|mechanic|car repair|tire|garage", [("shop", "car_repair"), ("shop", "tyres")]),
    (r"car wash", [("amenity", "car_wash")]),
    (r"dentist|dental", [("amenity", "dentist")]),
    (r"vet\b|vets\b|veterin", [("amenity", "veterinary")]),
    (r"pet|dog|groom", [("shop", "pet_grooming"), ("shop", "pet")]),
    (r"florist|flower", [("shop", "florist")]),
    (r"gym|fitness", [("leisure", "fitness_centre")]),
    (r"lawyer|attorney|law firm", [("office", "lawyer")]),
    (r"accountant|bookkeep|tax", [("office", "accountant"), ("office", "tax_advisor")]),
    (r"real estate|realtor", [("office", "estate_agent")]),
    (r"tattoo", [("shop", "tattoo")]),
    (r"chiropract", [("healthcare", "chiropractor")]),
    (r"daycare|childcare|preschool", [("amenity", "childcare"), ("amenity", "kindergarten")]),
]


class FinderError(Exception):
    pass


def tags_for(text):
    """Turn 'find plumbers and bakeries' into the OpenStreetMap tags to search for (None = every kind)."""
    text = (text or "").lower()
    found = []
    for pattern, tags in KEYWORDS:
        if re.search(pattern, text):
            found += [t for t in tags if t not in found]
    return found or None


def describe(tags):
    if not tags:
        return "local businesses"
    names = []
    for k, v in tags:
        n = LABELS.get(k, {}).get(v, v.replace("_", " ").title())
        if n not in names:
            names.append(n)
    return ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]


SITE_KEYS = ("website", "contact:website", "url")


def _query(lat, lng, meters, tags, limit):
    """Independent businesses (no brand) that have a name. Both kinds come back:
    ones with no website at all, and ones whose website we then check (Facebook-only or outdated)."""
    no_site = '[!"website"][!"contact:website"][!"url"][!"brand"][!"brand:wikidata"]["name"]'
    has_site = '[~"^(website|contact:website|url)$"~"."][!"brand"][!"brand:wikidata"]["name"]'
    around = f"(around:{int(meters)},{lat:.6f},{lng:.6f})"
    if tags:
        kinds = [f'["{k}"="{v}"]' for k, v in tags]
    else:
        kinds = ['["shop"]', '["craft"]', f'["amenity"~"^({AMENITIES})$"]', f'["office"~"^({OFFICES})$"]',
                 '["leisure"~"^(fitness_centre|dance)$"]', '["healthcare"~"^(physiotherapist|chiropractor)$"]']
    parts = [f"nwr{around}{k}{f};" for k in kinds for f in (no_site, has_site)]
    return f"[out:json][timeout:60];({''.join(parts)});out center tags {limit};"


def _call(q):
    data = urllib.parse.urlencode({"data": q}).encode()
    busy = False
    for url in OVERPASS:
        req = urllib.request.Request(url, data=data, headers={"User-Agent": geo.USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read()).get("elements", [])
        except urllib.error.HTTPError as e:
            busy = busy or e.code in (429, 504)
        except Exception:
            pass
    if busy:
        raise FinderError("The free map search is busy right now. Try again in a minute.")
    raise FinderError("Couldn't reach the map search. Check that your Mac is online and try again.")


def _category(t):
    for key in ("craft", "shop", "amenity", "office", "healthcare", "leisure"):
        v = t.get(key)
        if v:
            return LABELS.get(key, {}).get(v, v.replace("_", " ").replace(";", ", ").title())
    return "Local business"


def _lead(el, center):
    t = el.get("tags", {})
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lng = el.get("lon") or (el.get("center") or {}).get("lon")
    if lat is None or lng is None or not t.get("name"):
        return None
    street = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street")] if x)
    city = t.get("addr:city") or ""
    phone = t.get("phone") or t.get("contact:phone") or ""
    email = t.get("email") or t.get("contact:email") or ""
    hours = t.get("opening_hours") or ""
    website = next((t[k] for k in SITE_KEYS if t.get(k)), "")
    social = t.get("facebook") or t.get("contact:facebook") or t.get("contact:instagram") or t.get("instagram") or ""
    if website and site_check.is_social(website):
        kind = "social_only"
        why = ["Only has a social media page, no real website"]
    elif website:
        kind = "outdated_site"  # confirmed (or dropped) later by site_check
        why = []
    elif social:
        kind = "social_only"
        why = ["Only on social media, no website"]
    else:
        kind = "no_website"
        why = ["No website listed anywhere on the map"]
    if phone:
        why.append("has a phone number you can call")
    if street:
        why.append("has a real street address")
    if hours:
        why.append("open regular hours, so it's active")
    if email:
        why.insert(0, "has an email address")
    why.append("independent, not a chain")
    return {
        "osm_id": f"{el['type']}/{el['id']}",
        "business": t["name"][:120],
        "category": _category(t),
        "address": street,
        "city": city,
        "phone": phone,
        "email": email,
        "email_source": "OpenStreetMap listing" if email else "",
        "kind": kind,
        "website": website or social,
        "site_problems": [],
        "hours_raw": hours,
        "lat": lat, "lng": lng,
        "distance": geo.miles_between(center[0], center[1], lat, lng),
        "why": why,
        "map_info": {k: v for k, v in t.items() if not k.startswith(("source", "check_date", "note:", "fixme", "survey"))},
    }


KIND_LABEL = {"no_website": "No website", "social_only": "Facebook only", "outdated_site": "Outdated site"}
MAX_SITE_CHECKS = 40  # websites opened per search (free, but each takes a few seconds)
_site_cache = {}      # website -> check result, so "find more" doesn't open the same sites again


def _check_sites(cands):
    todo = [c["website"] for c in cands if c["website"] not in _site_cache]
    if todo:
        _site_cache.update(site_check.check_many(todo))
    keep = []
    for c in cands:
        r = _site_cache.get(c["website"]) or {}
        if not r.get("outdated"):
            continue  # their website is fine: not a lead
        c["site_problems"] = r.get("problems", [])
        c["why"] = ["Their website is out of date: " + ", ".join(c["site_problems"][:3])] + c["why"]
        if r.get("emails") and not c["email"]:
            c["email"] = r["emails"][0]
            c["email_source"] = r.get("email_page") or c["website"]
            c["why"].insert(1, "email found on their website")
        keep.append(c)
    return keep


def search(lat, lng, radius_miles, tags=None, want=20, skip=()):
    """Find up to `want` independent businesses that need a website, nearest first:
    no website at all, only a Facebook/Instagram page, or a website that's broken or years out of date.
    Leads with an email come first. Starts close by and widens the circle (up to the chosen range)."""
    radius_miles = max(0.5, min(float(radius_miles or 10), MAX_SEARCH_MILES))
    skip = set(skip)
    steps = [r for r in (2, 5, 10, radius_miles) if r < radius_miles] + [radius_miles]
    seen, ready, sites = set(), [], []
    for r in steps:
        for el in _call(_query(lat, lng, r * geo.MI_TO_M, tags, 600)):
            lead = _lead(el, (lat, lng))
            if not lead or lead["osm_id"] in seen or lead["osm_id"] in skip:
                continue
            seen.add(lead["osm_id"])
            (sites if lead["kind"] == "outdated_site" else ready).append(lead)
        if len(ready) >= want and len(sites) >= want:
            break
    sites.sort(key=lambda x: x["distance"] or 0)
    out = ready + _check_sites(sites[:MAX_SITE_CHECKS])
    out.sort(key=lambda x: x["distance"] or 0)
    out.sort(key=lambda x: not x["email"])  # emails first, then nearest
    out = out[:want]
    out.sort(key=lambda x: x["distance"] or 0)
    return out, radius_miles


OSM_DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
NICE_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def hours_lines(osm):
    """'Mo-Fr 08:00-17:00; Sa 09:00-12:00' -> 'Mon: 08:00-17:00\\n...' for the customer website.
    Returns '' when the hours are written in a way we can't read safely."""
    if not osm:
        return ""
    if osm.strip() == "24/7":
        return "\n".join(f"{d}: 0:00-23:59" for d in NICE_DAYS)
    out = {}
    for rule in osm.split(";"):
        rule = rule.strip()
        if not rule:
            continue
        m = re.fullmatch(r"((?:(?:Mo|Tu|We|Th|Fr|Sa|Su)(?:-(?:Mo|Tu|We|Th|Fr|Sa|Su))?,?)+)\s+(off|closed|[\d:,\- ]+)", rule)
        if not m:
            return ""
        days = []
        for part in m.group(1).strip(",").split(","):
            a, _, b = part.partition("-")
            i, j = OSM_DAYS.index(a), OSM_DAYS.index(b or a)
            days += [OSM_DAYS[k % 7] for k in range(i, (j if j >= i else j + 7) + 1)]
        times = "Closed" if m.group(2) in ("off", "closed") else m.group(2).replace(" ", "").split(",")[0]
        for d in days:
            out[d] = times
    if not out:
        return ""
    return "\n".join(f"{NICE_DAYS[i]}: {out.get(d, 'Closed')}" for i, d in enumerate(OSM_DAYS))
