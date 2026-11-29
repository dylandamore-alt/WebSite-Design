"""
Website check: is a business's website missing, just a social page, or out of date?

Everything here is free: it simply opens the business's own web page the way a
browser would and looks at it. It also collects any email address written on
the home page or the contact page.
"""

import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
SOCIAL = ("facebook.com", "fb.com", "fb.me", "instagram.com", "linktr.ee", "yelp.com", "tiktok.com",
          "twitter.com", "x.com", "nextdoor.com", "google.com", "business.site", "squareup.com/appointments")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JUNK_EMAIL = ("example.", "sentry", "wixpress", "domain.com", "email.com", "yourname", "@2x", ".png", ".jpg", ".gif",
              ".webp", ".svg", "godaddy", "squarespace", "wix.com", "noreply", "no-reply")


def is_social(url):
    host = urllib.parse.urlparse(url if "//" in url else "http://" + url).netloc.lower()
    return any(host == s or host.endswith("." + s) or (s in url.lower() and "/" in s) for s in SOCIAL)


def _get(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        final = r.geturl()
        body = r.read(600_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
        return final, r.status, body


def emails_in(html):
    found = []
    for m in re.findall(r'mailto:([^"\'?>\s]+)', html, re.I) + EMAIL_RE.findall(html):
        e = urllib.parse.unquote(m).strip().strip(".").lower()
        if EMAIL_RE.fullmatch(e) and not any(j in e for j in JUNK_EMAIL) and e not in found:
            found.append(e)
    return found[:3]


def check(url):
    """Look at one website. Returns {url, ok, outdated, problems, emails}."""
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    res = {"url": url, "ok": False, "outdated": False, "problems": [], "emails": []}
    try:
        try:
            final, status, html = _get(url)
        except urllib.error.HTTPError:
            raise
        except Exception as first:
            if isinstance(first, ssl.SSLError) or isinstance(getattr(first, "reason", None), ssl.SSLError):
                raise ssl.SSLError(str(first))
            final, status, html = _get(url, timeout=12)  # one more try, slower
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429, 503):  # the site blocks automatic visitors: can't tell, so don't count it
            res["problems"].append("couldn't check (site blocks automatic visits)")
            return res
        res["problems"].append(f"website shows an error page ({e.code})")
        res["outdated"] = True
        return res
    except ssl.SSLError:
        res["problems"].append("security certificate is broken (browsers show a warning)")
        res["outdated"] = True
        return res
    except Exception:
        res["problems"].append("website doesn't load")
        res["outdated"] = True
        return res
    res["ok"] = True
    res["url"] = final
    low = html.lower()
    strong = []
    if any(w in low for w in ("domain is for sale", "buy this domain", "parked free", "this domain may be for sale", "domain parking")):
        strong.append("domain is parked or for sale (no real site)")
    if any(w in low for w in ("under construction", "coming soon", "launching soon", "site is being built")) and len(low) < 40_000:
        strong.append("site is unfinished (\"coming soon\")")
    if not final.startswith("https://"):
        res["problems"].append("not secure (no https)")
    if 'name="viewport"' not in low and "name='viewport'" not in low and "name=viewport" not in low:
        strong.append("not mobile-friendly")
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", low)]
    if years and max(years) <= date.today().year - 5:
        strong.append(f"last updated around {max(years)}")
    if ".swf" in low or "<frameset" in low or "<font " in low or "<marquee" in low:
        res["problems"].append("old-fashioned design")
    if low.count("<table") >= 4 and "<div" not in low[:5000]:
        res["problems"].append("very old page layout")
    res["problems"] = strong + res["problems"]
    res["outdated"] = bool(strong) or len(res["problems"]) >= 2
    res["emails"] = emails_in(html)
    if not res["emails"]:  # try the contact page
        m = re.search(r'href=["\']([^"\'>]*contact[^"\'>]*)["\']', html, re.I)
        if m:
            try:
                _, _, chtml = _get(urllib.parse.urljoin(final, m.group(1).replace("&amp;", "&")), timeout=6)
                res["emails"] = emails_in(chtml)
                if res["emails"]:
                    res["email_page"] = urllib.parse.urljoin(final, m.group(1).replace("&amp;", "&"))
            except Exception:
                pass
    if res["emails"] and "email_page" not in res:
        res["email_page"] = final
    return res


def check_many(urls, workers=8):
    urls = list(dict.fromkeys(urls))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(zip(urls, pool.map(check, urls)))
