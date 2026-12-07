"""Sayfalardan ham etkinlik verisi çıkarma: JSON-LD (schema.org Event), microdata, ICS, site haritası, RSS."""
import html as htmlmod
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

EVENT_TYPES = {
    "event", "musicevent", "festival", "sportsevent", "theaterevent", "exhibitionevent", "socialevent",
    "educationevent", "businessevent", "childrensevent", "comedyevent", "danceevent", "foodevent",
    "literaryevent", "screeningevent", "saleevent", "visualartsevent", "courseinstance", "eventseries",
    "publicationevent", "hackathon",
}


def soup_of(html):
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


# ------------------------------------------------------------------ JSON-LD
def _loads(txt):
    t = (txt or "").strip().lstrip("\ufeff")
    t = re.sub(r"^\s*<!--|-->\s*$", "", t).strip()
    if "&quot;" in t:
        t = htmlmod.unescape(t)
    variants = [t, re.sub(r",\s*([}\]])", r"\1", t),
                re.sub(r"/\*.*?\*/", "", re.sub(r"(?m)^\s*//.*$", "", t), flags=re.S)]
    variants.append(re.sub(r",\s*([}\]])", r"\1", variants[2]))
    for v in variants:
        try:
            return json.loads(v, strict=False)
        except ValueError:
            continue
    return None


def _types(o):
    t = o.get("@type")
    ts = t if isinstance(t, list) else [t]
    return {str(x).rsplit("/", 1)[-1].rsplit(":", 1)[-1].lower() for x in ts if x}


def _walk(o, out, depth=0):
    if depth > 8:
        return
    if isinstance(o, list):
        for x in o:
            _walk(x, out, depth + 1)
    elif isinstance(o, dict):
        if _types(o) & EVENT_TYPES:
            out.append(o)
        for k in ("@graph", "itemListElement", "item", "subEvent", "event", "events", "mainEntity", "hasPart"):
            if k in o:
                _walk(o[k], out, depth + 1)


def jsonld_events(soup, page_url):
    out = []
    for s in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        data = _loads(s.string or s.get_text() or "")
        if data is not None:
            _walk(data, out)
    for o in out:
        if not o.get("url") or not isinstance(o.get("url"), str):
            o["url"] = page_url
        else:
            o["url"] = urljoin(page_url, o["url"])
    return out


# ------------------------------------------------------------------ microdata / OpenGraph
def _mval(p):
    return (p.get("content") or p.get("datetime") or p.get("href") or p.get("src") or p.get_text(" ", strip=True) or "").strip()


def microdata_events(soup, page_url):
    out = []
    for el in soup.select("[itemscope][itemtype]"):
        it = el.get("itemtype", "")
        if "schema.org" not in it or it.rstrip("/").rsplit("/", 1)[-1].lower() not in EVENT_TYPES:
            continue
        props = {}
        for p in el.select("[itemprop]"):
            props.setdefault(p["itemprop"], p)
        g = lambda k: _mval(props[k]) if k in props else ""
        raw = {"@type": "Event", "name": g("name"), "startDate": g("startDate"), "endDate": g("endDate"),
               "description": g("description"), "image": g("image"), "url": urljoin(page_url, g("url") or page_url)}
        loc = el.select_one("[itemprop=location]")
        if loc is not None:
            sub = lambda k: (lambda e: _mval(e) if e is not None else "")(loc.select_one(f"[itemprop={k}]"))
            raw["location"] = {"name": sub("name"), "address": {"addressLocality": sub("addressLocality"),
                                                                  "addressCountry": sub("addressCountry"),
                                                                  "streetAddress": sub("streetAddress")}}
        if raw["name"] and raw["startDate"]:
            out.append(raw)
    return out


def og_event(soup, page_url):
    def meta(k):
        m = soup.find("meta", attrs={"property": k}) or soup.find("meta", attrs={"name": k})
        return (m.get("content") or "").strip() if m else ""
    start = meta("event:start_time") or meta("og:event:start_time")
    title = meta("og:title")
    if not (start and title):
        return []
    return [{"@type": "Event", "name": title, "startDate": start, "endDate": meta("event:end_time"),
             "description": meta("og:description"), "image": meta("og:image"), "url": page_url,
             "location": meta("event:location") or meta("og:locality")}]


def og_image(soup, base):
    for k in ("og:image", "og:image:secure_url", "twitter:image"):
        m = soup.find("meta", attrs={"property": k}) or soup.find("meta", attrs={"name": k})
        if m and (m.get("content") or "").strip():
            return urljoin(base, m["content"].strip())
    return ""


def events_from_html(html, page_url):
    soup = soup_of(html)
    ev = jsonld_events(soup, page_url)
    if not ev:
        ev = microdata_events(soup, page_url)
    if not ev:
        ev = og_event(soup, page_url)
    return ev, soup


def page_links(soup, base):
    out = []
    for a in soup.find_all("a", href=True):
        h = a["href"].strip()
        if h.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        out.append(urljoin(base, h).split("#")[0])
    return out


# ------------------------------------------------------------------ ICS
def _unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text)


def _ics_unescape(v):
    return v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _ics_dt(val, params):
    v = val.strip()
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?)?(Z)?$", v)
    if not m:
        return v
    y, mo, d, hh, mm, _, z = m.groups()
    if hh is None:
        return f"{y}-{mo}-{d}"
    return f"{y}-{mo}-{d}T{hh}:{mm}:00" + ("Z" if z else "")


def ics_events(text):
    out = []
    t = _unfold(text)
    for blk in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", t, flags=re.S | re.I):
        p = {}
        for line in blk.splitlines():
            if ":" not in line:
                continue
            key, _, val = line.partition(":")
            name, _, params = key.partition(";")
            p.setdefault(name.upper(), (val, params))
        g = lambda k: _ics_unescape(p[k][0]) if k in p else ""
        if not g("SUMMARY") or "DTSTART" not in p:
            continue
        raw = {"@type": "Event", "name": g("SUMMARY"), "startDate": _ics_dt(*p["DTSTART"]),
               "description": g("DESCRIPTION"), "url": g("URL"), "location": g("LOCATION")}
        if "DTEND" in p:
            end = _ics_dt(*p["DTEND"])
            if "VALUE=DATE" in p["DTEND"][1].upper() or re.fullmatch(r"\d{4}-\d{2}-\d{2}", end):
                from datetime import date, timedelta     # tüm gün etkinliğinde DTEND bir sonraki gündür
                try:
                    y, mo, d = map(int, end.split("-"))
                    end = (date(y, mo, d) - timedelta(days=1)).isoformat()
                except ValueError:
                    pass
            raw["endDate"] = end
        if "GEO" in p:
            try:
                la, lo = p["GEO"][0].split(";")
                raw["geo"] = {"latitude": float(la), "longitude": float(lo)}
            except ValueError:
                pass
        if "ORGANIZER" in p:
            cn = re.search(r'CN="?([^";:]+)', p["ORGANIZER"][1])
            if cn:
                raw["organizer"] = cn.group(1)
        out.append(raw)
    return out


# ------------------------------------------------------------------ site haritası / RSS
def sitemap_entries(xml_text):
    """-> ('index'|'urlset', [(loc, lastmod|None)])"""
    kind = "index" if re.search(r"<sitemapindex\b", xml_text, re.I) else "urlset"
    tag = "sitemap" if kind == "index" else "url"
    out = []
    for blk in re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", xml_text, flags=re.S | re.I):
        loc = re.search(r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", blk, re.S | re.I)
        lm = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", blk, re.S | re.I)
        if loc:
            out.append((htmlmod.unescape(loc.group(1)), lm.group(1)[:10] if lm else None))
    return kind, out


def rss_links(xml_text):
    out = []
    for blk in re.findall(r"<(?:item|entry)\b[^>]*>(.*?)</(?:item|entry)>", xml_text, flags=re.S | re.I):
        m = re.search(r"<link[^>]*>\s*(?:<!\[CDATA\[)?\s*(https?://[^<\s\]]+)", blk, re.I) or \
            re.search(r'<link[^>]*href="(https?://[^"]+)"', blk, re.I)
        if m:
            out.append(htmlmod.unescape(m.group(1)))
    return out
