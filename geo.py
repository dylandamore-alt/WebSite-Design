"""
Locations: where your agency is looking for customers.

  * You save places (a city, a ZIP code or an address) and pick a search
    radius in miles. The dashboard then only shows businesses inside that
    circle, and the agents know which area you're working on.
  * Place names are turned into map coordinates with OpenStreetMap's free
    search service (Nominatim). No account or API key is needed.
"""

import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request

GEOCODER = os.environ.get("GEOCODER_URL", "https://nominatim.openstreetmap.org/search")
USER_AGENT = "AgencyCommandCenter/1.0 (local dashboard)"

# Demo data lives in made-up towns around this point, so the map has something to show.
DEMO_CENTER = (39.7392, -104.9903)
DEMO_TOWNS = {  # miles north, miles east of the demo center
    "Maple Grove": (8, -6), "Riverside": (-5, 9), "Cedar Falls": (14, 4), "Springfield": (-2, -3),
    "Lakewood": (-1, -10), "Fairview": (10, 12), "Georgetown": (-12, -14), "Franklin": (4, 6),
    "Clinton": (-9, 2), "Greenville": (18, -12),
}

_lock = threading.Lock()
_last_call = [0.0]


class GeoError(Exception):
    pass


MI_TO_M = 1609.34


def miles_between(lat1, lng1, lat2, lng2):
    if None in (lat1, lng1, lat2, lng2):
        return None
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def offset(center, north_mi, east_mi):
    lat = center[0] + north_mi / 69.0
    lng = center[1] + east_mi / (69.0 * math.cos(math.radians(center[0])))
    return lat, lng


def demo_coords(city, jitter):
    """Coordinates for a demo lead: its made-up town plus a little spread."""
    if city not in DEMO_TOWNS:
        return None, None
    n, e = DEMO_TOWNS[city]
    return offset(DEMO_CENTER, n + jitter[0], e + jitter[1])


def geocode(query):
    """Look up a place name. Returns (lat, lng, display_name)."""
    query = (query or "").strip()
    if not query:
        raise GeoError("Type a city, ZIP code or address.")
    with _lock:  # OpenStreetMap asks for at most one lookup per second
        wait = 1.05 - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        url = GEOCODER + "?" + urllib.parse.urlencode({"q": query, "format": "json", "limit": 1, "countrycodes": "us"})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read())
        except Exception:
            raise GeoError("Couldn't look up that place. Check that your Mac is online and try again.")
    if not data:
        raise GeoError(f"Couldn't find \"{query}\". Try adding the state, like \"Boulder, CO\".")
    hit = data[0]
    name = hit.get("display_name", query)
    parts = [p for p in name.split(", ") if p and p != "United States"]
    # "Boulder, Boulder County, Colorado" -> "Boulder, Colorado"
    short = ", ".join(dict.fromkeys([parts[0], parts[-1]])) if parts else query
    return float(hit["lat"]), float(hit["lon"]), short


def reverse(lat, lng):
    """Street address for a map point. Returns (street, city, postcode) or None."""
    url = GEOCODER.replace("/search", "/reverse") + "?" + urllib.parse.urlencode(
        {"lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "format": "json", "addressdetails": 1, "zoom": 18})
    with _lock:
        wait = 1.05 - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read())
        except Exception:
            return None
    a = (data or {}).get("address") or {}
    street = " ".join(x for x in [a.get("house_number"), a.get("road")] if x)
    city = a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or ""
    if not street and not city:
        return None
    return street, city, a.get("postcode") or ""
